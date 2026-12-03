"""Gespeicherte Domain und vollständige Eingaben exportieren; keine Modellrechnung.

NetCDF-Zugriffe im Web müssen unter dessen gemeinsamer NetCDF-Sperre erfolgen.
Schreiber veröffentlichen atomar und überschreiben niemals vorhandene Dateien.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import fields
import hashlib
import itertools
import json
import os
from pathlib import Path
import sqlite3
import tempfile

import numpy as np

from .kronenvolumen import RASTER as KRONENRASTER
from .meldungen import DateiExistiert, Meldung
from .standort import Baum, Standort
from .szenario_paket import code_stand, transform, untersuchungsgebiet

BLOCK = 1024 * 1024
FORMAT = "KlimaCheck-Domain-1"


def _json(d):
    return json.dumps(d, ensure_ascii=False, allow_nan=False,
                      default=lambda x: x.item() if isinstance(x, np.generic) else vars(x))


@contextmanager
def neue_datei(pfad):
    p = Path(pfad)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        raise DateiExistiert("msg.export.target_exists", "Exportziel bereits vorhanden", nur_protokoll={"path": str(p)})
    fd, name = tempfile.mkstemp(prefix=".modellexport-", suffix=p.suffix, dir=p.parent)
    os.close(fd)
    try:
        yield Path(name)
        try:
            os.link(name, p)  # atomar, auch bei gleichzeitigem Export kein Überschreiben
        except FileExistsError as e:
            raise DateiExistiert("msg.export.target_exists", "Exportziel bereits vorhanden",
                                 nur_protokoll={"path": str(p)}) from e
    finally:
        Path(name).unlink(missing_ok=True)


def domain_schreiben(pfad, s: Standort, katalog: dict, *, metadaten=None):
    """Standortfelder einschließlich explizit gelieferter Kronenvolumen einfrieren."""
    from netCDF4 import Dataset
    from pyproj import CRS
    from .referenzzustand import RASTEREINHEITEN
    scalar, raster = {}, {}
    for f in fields(s):
        a = getattr(s, f.name)
        (raster if isinstance(a, np.ndarray) else scalar)[f.name] = a
    kronenform = None if s.kronen_lad is None else s.kronen_lad.shape
    if not raster or any(a.shape != (kronenform if name in KRONENRASTER else s.form)
                         for name, a in raster.items()):
        raise Meldung("msg.export.data_invalid", "Domainraster und Kronenvolumen müssen zum Standortgitter passen",
                      nur_protokoll={"diagnostic_detail": "Domain grids and canopy volumes must match the site grid"})
    if any(a.dtype.kind not in "biuf" or not np.isfinite(a).all() for a in raster.values()):
        raise Meldung("msg.export.data_invalid", "Nur endliche numerische Domainraster erlaubt",
                          nur_protokoll={"diagnostic_detail": "Domain grids must contain only finite numeric values"})
    with neue_datei(pfad) as tmp, Dataset(tmp, "w", format="NETCDF4") as out:
        out.format_kennung = FORMAT
        out.code_stand = code_stand()
        out.stufe = "Standort nach Maßnahmen, vor PALM-Puffer und Fallanpassungen"
        out.standort_json = _json(scalar)
        out.katalog_json = _json(katalog)
        out.metadaten_json = _json(metadaten or {})
        out.createDimension("zeile", s.form[0])
        out.createDimension("spalte", s.form[1])
        crs = out.createVariable("crs", "i4")
        crs.spatial_ref = CRS.from_epsg(s.epsg).to_wkt()
        crs.epsg_code = f"EPSG:{s.epsg}"
        a, b, c, d, e, f = transform(s)
        crs.GeoTransform = " ".join(str(x) for x in (c, a, b, f, d, e))
        for name, standard in (("ost", "projection_x_coordinate"), ("nord", "projection_y_coordinate")):
            v = out.createVariable(name, "f8", ("zeile", "spalte"), zlib=True)
            v.units, v.standard_name = "m", standard
            for i in range(s.form[0]):
                j = np.arange(s.form[1]) + .5
                v[i, :] = a * j + b * (i + .5) + c if name == "ost" else d * j + e * (i + .5) + f
        if s.kronen_lad is not None:
            out.createDimension("kronenschicht", len(s.kronen_lad))
            z = out.createVariable("kronenschicht", "f8", ("kronenschicht",))
            z.units = "m"
            z.long_name = "Schichtmitte über lokalem Boden"
            z[:] = (np.arange(len(s.kronen_lad)) + .5) * s.kronen_dz_m
        group = out.createGroup("domain")
        for name, values in raster.items():
            dtype = "u1" if values.dtype.kind == "b" else values.dtype
            dims = ("zeile", "spalte")
            if name in KRONENRASTER:
                dims = ("kronenschicht", *dims)
            v = group.createVariable(name, dtype, dims, zlib=True)
            v.original_dtype = values.dtype.str
            v.units = RASTEREINHEITEN.get(name, "1")
            v.bedeutung = "Kennung/Code, keine Stoffeigenschaft" if name not in RASTEREINHEITEN else name
            v.grid_mapping, v.coordinates = "/crs", "/ost /nord"
            v.orientierung = "Zeile 0 Norden im Modellrahmen"
            v[:] = values
    return Path(pfad)


def domain_laden(pfad):
    from netCDF4 import Dataset
    with Dataset(pfad) as src:
        if getattr(src, "format_kennung", "") != FORMAT:
            raise Meldung("msg.export.no_frozen_domain", "Kein gespeicherter KlimaCheck-Domainzustand")
        d = json.loads(src.standort_json)
        d["baeume"] = [Baum(**b) for b in d["baeume"]]
        for name, v in src.groups["domain"].variables.items():
            v.set_auto_maskandscale(False)
            d[name] = np.asarray(v[:]).astype(v.original_dtype)
        return Standort(**d), json.loads(src.katalog_json), json.loads(src.metadaten_json)


def _materialien(s, katalog):
    records = []
    for code, rec in katalog["materialien"].items():
        records.append(dict(referenz="katalog:boden:" + str(code), bereich="boden", code=int(code),
                            name=rec["name"], herkunft="Katalog", definition_json=_json(rec)))
    for art, values in (s.materialien or {}).items():
        for code, rec in values.items():
            records.append(dict(referenz=f"paket:{art}:{code}", bereich=art, code=int(code),
                                name=rec.get("name", str(code)), herkunft="Paket", definition_json=_json(rec)))
    records.append(dict(referenz="vorgabe:gebaeude", bereich="gebaeude", code=0,
                        name="PALM-Vorgabe / gebaeude_typ", herkunft="Adaptervorgabe",
                        definition_json=_json({"hinweis": "Kein eigener Paketsatz. PALM-Typ und Fallanpassungen gesondert beachten.",
                                               "katalog_gebaeude": katalog.get("gebaeude", {})})))
    return records


def domain_gpkg(pfad, domain_datei):
    """Zellpolygone streamen; keine große Liste mit 250000 Polygonen aufbauen."""
    import fiona
    from shapely.geometry import Polygon, mapping
    s, katalog, meta = domain_laden(domain_datei)
    raster = {f.name: getattr(s, f.name) for f in fields(s)
              if isinstance(getattr(s, f.name), np.ndarray) and f.name not in KRONENRASTER}
    props = {name: "float" if values.dtype.kind == "f" else "int" for name, values in raster.items()}
    props.update(zeile="int", spalte="int", boden_ref="str", wand_ref="str", dach_ref="str")
    mat = _materialien(s, katalog)
    available = {r["referenz"] for r in mat}
    a, b, c, d, e, f = transform(s)
    def welt(i, j):
        return a * j + b * i + c, d * j + e * i + f
    def ref(art, code):
        if art == "gebaeude" and not code:
            return "vorgabe:gebaeude"
        ident = f"paket:{art}:{code}"
        if ident not in available:
            ident = f"katalog:{art}:{code}"
        return ident if ident in available else f"unbekannt:{art}:{code}"
    with neue_datei(pfad) as tmp:
        # Fiona erwartet eine noch nicht vorhandene GeoPackage-Datei.
        tmp.unlink()
        with fiona.open(tmp, "w", driver="GPKG", layer="modellzellen", crs=f"EPSG:{s.epsg}",
                        schema={"geometry": "Polygon", "properties": props}) as dst:
            def features():
                for i, j in np.ndindex(s.form):
                    p = {name: values[i, j].item() for name, values in raster.items()}
                    geb = s.gebaeude_hoehe[i, j] > 0
                    p.update(zeile=i, spalte=j,
                             boden_ref=ref("boden", int(s.boden_code[i, j])) if not geb else "",
                             wand_ref=ref("gebaeude", int(p.get("wand_code", 0))) if geb else "",
                             dach_ref=ref("gebaeude", int(p.get("dach_code", 0))) if geb else "")
                    yield {"geometry": mapping(Polygon([welt(i,j),welt(i,j+1),welt(i+1,j+1),welt(i+1,j)])), "properties": p}
            dst.writerecords(features())
        with fiona.open(tmp, "w", driver="GPKG", layer="domain", crs=f"EPSG:{s.epsg}",
                        schema={"geometry": "Polygon", "properties": {"name": "str", "stufe": "str"}}) as dst:
            dst.write({"geometry": mapping(Polygon(untersuchungsgebiet(s, None))),
                       "properties": {"name": s.name, "stufe": "Standort nach Maßnahmen"}})
        for layer, trees in (("baeume", [vars(b) for b in s.baeume]), ("pflanzen", s.pflanzen)):
            with fiona.open(tmp, "w", driver="GPKG", layer=layer, crs=f"EPSG:{s.epsg}",
                            schema={"geometry": "Point", "properties": {"parameter_json": "str"}}) as dst:
                for tree in trees:
                    dst.write({"geometry": {"type": "Point", "coordinates": (tree["x"],tree["y"])},
                               "properties": {"parameter_json": _json(tree)}})
        with sqlite3.connect(tmp) as db:
            db.execute("CREATE TABLE materialien (id INTEGER PRIMARY KEY, referenz TEXT, bereich TEXT, code INTEGER, name TEXT, herkunft TEXT, definition_json TEXT)")
            db.executemany("INSERT INTO materialien (referenz,bereich,code,name,herkunft,definition_json) VALUES (:referenz,:bereich,:code,:name,:herkunft,:definition_json)", mat)
            db.execute("CREATE TABLE metadaten (id INTEGER PRIMARY KEY, inhalt_json TEXT)")
            db.execute("INSERT INTO metadaten (inhalt_json) VALUES (?)", (_json(dict(standort={f.name:getattr(s,f.name) for f in fields(s) if f.name not in raster and f.name not in KRONENRASTER}, katalog=katalog, kontext=meta)),))
            for table in ("materialien", "metadaten"):
                db.execute("INSERT INTO gpkg_contents (table_name,data_type,identifier,srs_id) VALUES (?, 'attributes', ?, NULL)", (table,table))
    return Path(pfad)


def _bloecke(form, itemsize):
    if not form:
        yield ()
        return
    rest, sizes = max(1, BLOCK // max(1,itemsize)), []
    for n in reversed(form):
        size = min(max(1,n),rest)
        sizes.append(size)
        rest = max(1,rest // size)
    sizes.reverse()
    for starts in itertools.product(*(range(0,n,size) for n,size in zip(form,sizes))):
        yield tuple(slice(start,min(start+size,n)) for start,size,n in zip(starts,sizes,form))


def _nc_kopie(src, dst, wurzel=None):
    """Datentyp, Dimensionen, Attribute und rohe Packwerte blockweise erhalten."""
    wurzel = dst.path if wurzel is None else wurzel
    dst.setncatts({k:src.getncattr(k) for k in src.ncattrs() if k != "_NCProperties"})
    for name, dim in src.dimensions.items():
        dst.createDimension(name, None if dim.isunlimited() else len(dim))
    for name, v in src.variables.items():
        if v.dtype != str and np.dtype(v.dtype).kind not in "biufS":
            raise Meldung("msg.export.data_invalid", "Nicht unterstützter NetCDF-Datentyp",
                          nur_protokoll={"diagnostic_detail": f"Unsupported NetCDF type: {v.name}: {v.dtype}"})
        attrs = {k:v.getncattr(k) for k in v.ncattrs()}
        for key in ("grid_mapping", "coordinates"):
            if key in attrs:
                attrs[key] = " ".join(wurzel + token if token.startswith("/") else token for token in attrs[key].split())
        fill = {"fill_value":attrs.pop("_FillValue")} if "_FillValue" in attrs else {}
        w = dst.createVariable(name, v.dtype, v.dimensions, **fill)
        if isinstance(v.chunking(), list):
            v.set_var_chunk_cache(size=BLOCK, nelems=1009, preemption=.75)
        if isinstance(w.chunking(), list):
            w.set_var_chunk_cache(size=BLOCK, nelems=1009, preemption=.75)
        w.setncatts(attrs)
        v.set_auto_maskandscale(False); w.set_auto_maskandscale(False)
        v.set_auto_chartostring(False); w.set_auto_chartostring(False)
        for block in _bloecke(v.shape, 8 if v.dtype == str else np.dtype(v.dtype).itemsize):
            w[block] = v[block]
    for name, group in src.groups.items():
        _nc_kopie(group, dst.createGroup(name), wurzel)


def eingaben_schreiben(pfad, job, fall):
    """Alle INPUT-Dateien plus eingefrorene Fallsteuerung; keine Ergebnisfelder."""
    from netCDF4 import Dataset
    job = Path(job)
    required = [job/f"{fall}_rezept.json",job/f"{fall}_fall.json",job/"INPUT"/f"{fall}_static",job/"INPUT"/f"{fall}_p3d"]
    for p in required:
        if not p.is_file():
            raise Meldung("msg.export.input_missing", f"Eingabearchiv unvollständig: {p.name} fehlt", input=p.name)
    fj = json.loads(required[1].read_text())
    if fj.get("modus") == "les" and not (job/"INPUT"/f"{fall}_dynamic").is_file():
        raise Meldung("msg.export.les_driver_not_ready", "LES-Meteotreiber noch nicht erzeugt; vollständiger Export erst nach dessen Vorbereitung")
    names = ["rezept.json","fall.json","szenario.json","antrieb.json","antrieb_reihe.json","strahlung.json","kennzeichnung.json","webprofil.json","domain.nc","kern.npy"]
    sources = [p for p in (job/f"{fall}_{n}" for n in names) if p.is_file()]
    if (job/f"{fall}.yaml").is_file():
        sources.append(job/f"{fall}.yaml")
    sources += sorted(p for p in (job/"INPUT").rglob("*") if p.is_file())
    for p in sources:
        if not p.resolve().is_relative_to(job.resolve()):
            raise Meldung("msg.export.input_outside_jobs", "Eingabeverweis außerhalb des Jobordners; kein Export",
                          nur_protokoll={"path": str(p)})
    manifest = []
    with neue_datei(pfad) as tmp, Dataset(tmp,"w",format="NETCDF4") as out:
        out.format_kennung = "KlimaCheck-Eingabearchiv-1"
        out.fall = fall
        out.hinweis = "Vollständige gespeicherte Falleingaben; keine Ergebnisdaten und kein ausführbares PALM-Jobverzeichnis. Originaldateien in /dateien bytegetreu; NetCDF-Felder zusätzlich lesbar unter /modell."
        original = out.createGroup("dateien")
        modell = out.createGroup("modell")
        for nr, p in enumerate(sources):
            before = p.stat()
            group = original.createGroup(f"datei_{nr:03d}")
            group.pfad = p.relative_to(job).as_posix()
            group.createDimension("bytes",before.st_size)
            v = group.createVariable("inhalt","u1",("bytes",),zlib=True)
            v.set_var_chunk_cache(size=BLOCK, nelems=1009, preemption=.75)
            h = hashlib.sha256()
            with p.open("rb") as fh:
                offset = 0
                for block in iter(lambda:fh.read(BLOCK),b""):
                    h.update(block)
                    v[offset:offset+len(block)] = np.frombuffer(block,dtype="u1")
                    offset += len(block)
            if p.name in (f"{fall}_static",f"{fall}_dynamic",f"{fall}_domain.nc"):
                name = "domain" if p.name.endswith("domain.nc") else p.name.removeprefix(fall+"_")
                with Dataset(p) as src:
                    _nc_kopie(src,modell.createGroup(name))
            after = p.stat()
            if (before.st_size,before.st_mtime_ns) != (after.st_size,after.st_mtime_ns):
                raise Meldung("msg.export.input_changed_during_export",
                              f"Eingabe während Export verändert: {p.name}", input=p.name)
            group.sha256 = h.hexdigest()
            manifest.append(dict(pfad=group.pfad,sha256=h.hexdigest(),bytes=offset))
        out.manifest_json = _json(manifest)
        out.rezept_json = required[0].read_text(encoding="utf-8")
        out.bauprotokoll_json = required[1].read_text(encoding="utf-8")
    return Path(pfad)
