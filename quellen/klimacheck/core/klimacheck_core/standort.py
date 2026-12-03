"""Standortpaket im Speicher und Prüfung gegen die Regeln aus spec/standortpaket.md.

Raster liegen als numpy-Arrays in Kartenorientierung vor (Zeile 0 = Norden,
wie in GeoTIFF). Das Einlesen von Dateien (GeoTIFF/GeoPackage) ist in
lade_paket() gekapselt und braucht rasterio/geopandas nur dort.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import kronenvolumen
from .meldungen import Meldung


@dataclass
class Baum:
    x: float                      # Rechtswert im Paket-CRS [m]
    y: float                      # Hochwert im Paket-CRS [m]
    hoehe: float | None           # Gesamthöhe [m]
    kronenansatz: float | None    # Höhe Kronenunterkante [m]
    kronenradius: float | None    # [m]
    dichte: str | None            # 'licht' | 'mittel' | 'dicht'
    herkunft: str = "unbekannt"


@dataclass
class Standort:
    name: str
    breite: float
    laenge: float
    epsg: int
    x0: float                     # Westkante des Rasters [m]
    y0: float                     # Südkante des Rasters [m]
    zelle: float                  # Zellgröße [m]
    gebaeude_hoehe: np.ndarray    # [zeilen, spalten], 0 = kein Gebäude
    boden_code: np.ndarray        # Materialcodes, 0 = Gebäude
    herkunft: np.ndarray          # 1 geprüft, 2 automatisch, 3 Fallback
    baeume: list[Baum] = field(default_factory=list)
    gelaende: np.ndarray | None = None
    katalog_version: str = "0.1"
    # Vegetation in Stufen (core/klimacheck_core/vegetation.py); alle optional
    veg_typ: np.ndarray | None = None        # Zellvegetation: 0 keine, 1 Baum, 2 Hecke
    veg_hoehe: np.ndarray | None = None      # Höhe der Zellvegetation [m]
    pflanzen: list[dict] = field(default_factory=list)   # PALM-Bäume: gattung, x, y, optional Maße, herkunft
    gebaeude_typ: np.ndarray | None = None   # PALM building_type je Zelle; sonst Katalogvorgabe
    # Gebäudebegrünung je Gebäudezelle (Anteil 0–1); PALM-Übersetzung in palm_treiber (building_fraction)
    gruen_eg: np.ndarray | None = None       # Fassade Erdgeschoss, Anteil der Wandfläche
    gruen_og: np.ndarray | None = None       # Fassade Obergeschosse, Anteil der Wandfläche
    gruen_dach: np.ndarray | None = None     # Dach, Anteil der Dachfläche
    gruen_dach_art: np.ndarray | None = None  # PALM green_type_roof: 2 extensiv, 1 intensiv
    # Paket-eigene Materialsätze (z. B. aus einem ENVI-met-Modell), siehe spec/standortpaket.md:
    # {"boden": {code: satz}, "gebaeude": {code: satz}}; Codes in boden_code bzw. wand_code/dach_code.
    materialien: dict | None = None
    wand_code: np.ndarray | None = None      # Gebäudezellen: Code aus materialien["gebaeude"], 0 = Vorgabe
    dach_code: np.ndarray | None = None
    veg_lad: np.ndarray | None = None        # LAD [m²/m³] der Hecken (veg_typ 2), konstant bis veg_hoehe
    veg_lai: np.ndarray | None = None        # LAI [m²/m²] der Bestände (veg_typ 3), Profil nach palm_csd
    drehung_grad: float = 0.0                # Modellnord gegen geografisch Nord, im Uhrzeigersinn (PALM rotation_angle)

    kronen_lad: np.ndarray | None = None   # [Schicht über Grund, Zeile, Spalte], m²/m³
    kronen_bad: np.ndarray | None = None
    kronen_dz_m: float | None = None

    @property
    def form(self) -> tuple[int, int]:
        return self.gebaeude_hoehe.shape


GRUEN = ("gruen_eg", "gruen_og", "gruen_dach", "gruen_dach_art")
PAKET_RASTER = ("wand_code", "dach_code", "veg_lad", "veg_lai")
VEG_TYPEN = {0, 1, 2, 3}                     # keine, Baum, Hecke, Bestand


def modell_zu_welt(s: "Standort", u, v):
    """Modellkoordinaten (u nach Modell-Ost, v nach Modell-Nord, ab Ursprung x0/y0) -> Welt [m]."""
    t = np.radians(s.drehung_grad)
    return s.x0 + u * np.cos(t) + v * np.sin(t), s.y0 - u * np.sin(t) + v * np.cos(t)


def welt_zu_modell(s: "Standort", x, y):
    """Umkehrung von modell_zu_welt."""
    t = np.radians(s.drehung_grad)
    dx, dy = np.asarray(x) - s.x0, np.asarray(y) - s.y0
    return dx * np.cos(t) - dy * np.sin(t), dx * np.sin(t) + dy * np.cos(t)


def _materialcodes(s: "Standort", art: str) -> set[int]:
    return {int(k) for k in (s.materialien or {}).get(art, {})}


def pruefe(s: Standort, katalog: dict) -> list[str]:
    """Deutsche Befundliste für vorhandene Werkzeuge und Paketprotokolle."""
    return [str(befund) for befund in standortbefunde(s, katalog)]


def standortbefunde(s: Standort, katalog: dict) -> list[Meldung]:
    """Strukturierte Liste von Befunden für Fallbau und Modellexport."""
    f: list[Meldung] = []
    if probleme := kronenvolumen.befunde(s):
        detail = "\n".join(probleme)
        f.append(Meldung("msg.case_build.canopy_volume_invalid", detail,
                         nur_protokoll={"diagnostic_detail": detail}))
    form = s.form
    for name in ("boden_code", "herkunft", "gelaende", "veg_typ", "veg_hoehe", "gebaeude_typ") + GRUEN + PAKET_RASTER:
        a = getattr(s, name)
        if a is not None and a.shape != form:
            f.append(Meldung("msg.case_build.raster_shape_mismatch", f"{name}: Form {a.shape} statt {form}",
                             raster=name, shape=list(a.shape), expected_shape=list(form)))
    if (s.veg_typ is None) != (s.veg_hoehe is None):
        f.append(Meldung("msg.case_build.vegetation_type_height_pair", "veg_typ und veg_hoehe nur gemeinsam"))
    if f:
        return f
    geb = s.gebaeude_hoehe > 0
    if np.any(np.isnan(s.gebaeude_hoehe)):
        f.append(Meldung("msg.case_build.building_height_nan", "gebaeude_hoehe enthält NaN"))
    n = int(np.count_nonzero(s.boden_code[geb]))
    if n:
        f.append(Meldung("msg.case_build.building_cells_with_ground_material",
                         f"{n} Gebäudezellen mit Bodenmaterial (erwartet Code 0)", cell_count=n))
    bekannt = {int(k) for k in katalog["materialien"]} | _materialcodes(s, "boden")
    doppelt = sorted({int(k) for k in katalog["materialien"]} & _materialcodes(s, "boden"))
    if doppelt:
        f.append(Meldung("msg.case_build.package_codes_overlap_catalog",
                         f"Paket-Materialcodes überschneiden den Katalog: {doppelt}", codes=doppelt))
    for name in ("wand_code", "dach_code"):
        a = getattr(s, name)
        if a is None:
            continue
        codes = set(np.unique(a[geb]).astype(int).tolist()) - {0}
        fehlt = sorted(codes - _materialcodes(s, "gebaeude"))
        if fehlt:
            f.append(Meldung("msg.case_build.building_codes_without_set",
                             f"{name}: Codes ohne Gebäudesatz in materialien: {fehlt}", raster=name, codes=fehlt))
        n = int(np.count_nonzero((a > 0) & ~geb))
        if n:
            f.append(Meldung("msg.case_build.building_material_outside_buildings",
                             f"{name}: {n} Zellen ohne Gebäude", raster=name, cell_count=n))
    frei_codes = set(np.unique(s.boden_code[~geb]).astype(int).tolist())
    if 0 in frei_codes:
        n = int(np.count_nonzero((s.boden_code == 0) & ~geb))
        f.append(Meldung("msg.case_build.cells_without_material",
                         f"{n} Zellen ohne Gebäude und ohne Material (Code 0)", cell_count=n))
    unbekannt = sorted(frei_codes - bekannt - {0})
    version = katalog["katalog_version"]
    if unbekannt:
        f.append(Meldung("msg.case_build.material_codes_unknown", f"Materialcodes nicht im Katalog {version}: {unbekannt}",
                         catalog_version=version, codes=unbekannt))
    if s.katalog_version != version:
        f.append(Meldung("msg.case_build.catalog_version_mismatch",
                         f"Paket nennt Katalog {s.katalog_version}, geladen ist {version}",
                         package_version=s.katalog_version, loaded_version=version))
    if not set(np.unique(s.herkunft).astype(int).tolist()) <= {1, 2, 3}:
        f.append(Meldung("msg.case_build.provenance_values_invalid", "herkunft enthält Werte außer 1, 2, 3", allowed=[1, 2, 3]))
    if s.veg_typ is not None:
        if not set(np.unique(s.veg_typ).astype(int).tolist()) <= VEG_TYPEN:
            f.append(Meldung("msg.case_build.vegetation_type_values_invalid",
                             "veg_typ enthält Werte außer 0, 1, 2, 3", allowed=sorted(VEG_TYPEN)))
        if np.any(s.veg_typ == 3) and (s.veg_lai is None or np.any((s.veg_typ == 3) & ~(s.veg_lai > 0))):
            f.append(Meldung("msg.case_build.stand_cells_without_lai", "Bestandszellen (veg_typ 3) ohne LAI (veg_lai)"))
        if s.veg_lad is not None and np.any(s.veg_lad < 0):
            f.append(Meldung("msg.case_build.lad_negative", "veg_lad negativ"))
        n = int(np.count_nonzero((s.veg_typ > 0) & ~(s.veg_hoehe > 0)))
        if n:
            f.append(Meldung("msg.case_build.vegetation_cells_without_height",
                             f"{n} Vegetationszellen ohne Höhe", cell_count=n))
        n = int(np.count_nonzero((s.veg_typ > 0) & geb))
        if n:
            f.append(Meldung("msg.case_build.vegetation_cells_on_buildings",
                             f"{n} Vegetationszellen auf Gebäuden", cell_count=n))
    for name in ("gruen_eg", "gruen_og", "gruen_dach"):
        a = getattr(s, name)
        if a is None:
            continue
        if np.any((a < 0) | (a > 1)):
            f.append(Meldung("msg.case_build.greening_fraction_out_of_range", f"{name}: Anteile außerhalb 0–1", raster=name))
        n = int(np.count_nonzero((a > 0) & ~geb))
        if n:
            f.append(Meldung("msg.case_build.greening_outside_buildings",
                             f"{name}: {n} Zellen ohne Gebäude", raster=name, cell_count=n))
    if s.gruen_dach_art is not None and not set(np.unique(s.gruen_dach_art).astype(int).tolist()) <= {0, 1, 2}:
        f.append(Meldung("msg.case_build.green_roof_kind_invalid", "gruen_dach_art: nur 1 (intensiv) oder 2 (extensiv)"))
    palm_felder = {"gattung": "palm_tree.palm_csd_default_species", "x": "palm_tree.x", "y": "palm_tree.y"}
    for i, p in enumerate(s.pflanzen):
        fehlt = [code for name, code in palm_felder.items() if name not in p]
        if fehlt:
            f.append(Meldung("msg.case_build.palm_tree_fields_missing",
                             f"PALM-Baum {i}: gattung, x, y nötig", tree_number=i + 1, fields=fehlt))
        elif any(p.get(k) is not None and not float(p[k]) > 0
                 for k in ("hoehe", "kronendurchmesser", "stammdurchmesser", "lai")):
            f.append(Meldung("msg.case_build.palm_tree_dimensions_not_positive",
                             f"PALM-Baum {i}: Maße müssen > 0 sein", tree_number=i + 1))
    dichten = set(katalog["kronendichte_lad_m2_m3"]) - {"hinweis"}
    baum_felder = {"hoehe": "tree.height_m", "kronenansatz": "tree.crown_base_height_m",
                   "kronenradius": "tree.crown_radius_m", "dichte": "tree.density"}
    for i, b in enumerate(s.baeume):
        fehlt = [name for name in baum_felder if getattr(b, name) is None]
        if fehlt:
            f.append(Meldung("msg.case_build.tree_incomplete",
                             f"Baum {i} ({b.x:.1f}, {b.y:.1f}): fehlende Angaben {fehlt} – wird nicht ergänzt",
                             tree_number=i + 1, x_m=float(b.x), y_m=float(b.y),
                             fields=[baum_felder[name] for name in fehlt]))
            continue
        if not (0 <= b.kronenansatz < b.hoehe) or b.kronenradius <= 0:
            f.append(Meldung("msg.case_build.tree_dimensions_implausible",
                             f"Baum {i}: unplausible Maße (Höhe {b.hoehe}, Ansatz {b.kronenansatz}, Radius {b.kronenradius})",
                             tree_number=i + 1, height_m=float(b.hoehe),
                             crown_base_height_m=float(b.kronenansatz), crown_radius_m=float(b.kronenradius)))
        if b.dichte not in dichten:
            f.append(Meldung("msg.case_build.tree_density_unknown", f"Baum {i}: Dichteklasse {b.dichte!r} unbekannt",
                             tree_number=i + 1, density=b.dichte))
    return f


def _affin(zelle: float, drehung: float) -> tuple[float, float, float, float]:
    """Koeffizienten a, b, d, e der GeoTIFF-Transformation (Spalte nach Modell-Ost, Zeile nach
    Modell-Süd) bei Drehung des Modellnords im Uhrzeigersinn."""
    t = np.radians(drehung)
    return (zelle * np.cos(t), -zelle * np.sin(t), -zelle * np.sin(t), -zelle * np.cos(t))


def lade_katalog(pfad: str | Path | None = None) -> dict:
    p = Path(pfad) if pfad else Path(__file__).with_name("materialkatalog_v0_1.json")
    return json.loads(p.read_text(encoding="utf-8"))


def lage_synthetisch(kopf: dict) -> bool:
    """Fiktiven Kartenbezug auch in älteren Beispielpaketen erkennen."""
    if kopf.get("lage_synthetisch") is True or kopf.get("name") == "legacy_hof_v08":
        return True
    # Kopien des alten Schulhofs können unter einem anderen Namen gespeichert sein.
    beispielquellen = (
        "legacy/klimacheck-v0.8/app/geometry.json (synthetischer Hof, kein realer Standort)",
        "Synthetische Geometrie aus `validation/palm/schulhof_synthetisch.py`.",
    )
    return any(isinstance(q, dict) and q.get("quelle") in beispielquellen
               for q in (kopf.get("quellen") or ()))


def lade_paket(ordner: str | Path) -> Standort:
    """Standortpaket aus Dateien lesen (braucht rasterio und geopandas)."""
    import rasterio
    o = Path(ordner)
    kopf = json.loads((o / "paket.json").read_text(encoding="utf-8"))

    bezug = {}

    def raster(name):
        with rasterio.open(o / name) as r:
            a = r.read(1).astype(float)
            t = r.transform
            drehung = kopf.get("drehung_grad", 0.0)
            soll = _affin(kopf["zelle_m"], float(drehung))
            if any(abs(x - y) > 1e-6 for x, y in zip((t.a, t.b, t.d, t.e), soll)):
                raise Meldung("msg.case_build.raster_grid_mismatch",
                              f"{name}: Raster passt nicht zu Zellgröße {kopf['zelle_m']} m und Drehung {drehung}°",
                              raster=name, cell_size_m=float(kopf["zelle_m"]), rotation_deg=float(drehung))
            epsg = r.crs.to_epsg() if r.crs is not None else None
            if epsg is not None and epsg != int(kopf["epsg"]):
                raise Meldung("msg.case_build.raster_crs_mismatch",
                              f"{name}: CRS EPSG:{epsg}, Paket verlangt EPSG:{kopf['epsg']}",
                              raster=name, epsg=epsg, expected_epsg=int(kopf["epsg"]))
            if not bezug:                                   # erstes Raster (Gebäudehöhe) ist der Bezug
                bezug.update(c=t.c, f=t.f, name=name)
            elif abs(t.c - bezug["c"]) > 1e-6 or abs(t.f - bezug["f"]) > 1e-6:
                raise Meldung("msg.case_build.raster_origin_mismatch",
                              f"{name}: Ursprung ({t.c}, {t.f}) weicht von {bezug['name']} "
                              f"({bezug['c']}, {bezug['f']}) ab; Raster wären gegeneinander verschoben",
                              raster=name, origin_x=t.c, origin_y=t.f, reference_raster=bezug["name"],
                              reference_origin_x=bezug["c"], reference_origin_y=bezug["f"])
            return a, t

    geb, t = raster("gebaeude_hoehe_m.tif")
    volumen = {}
    for attr, name in kronenvolumen.RASTER.items():
        if (o / name).is_file():
            with rasterio.open(o / name) as r:
                if (r.shape != geb.shape or r.crs is None or r.crs.to_epsg() != kopf["epsg"]
                        or not r.transform.almost_equals(t, precision=1e-6) or r.nodata is not None):
                    raise ValueError(f"{name}: Gitter, CRS oder NoData passt nicht zum Standortpaket")
                volumen[attr] = r.read()
    boden, _ = raster("boden_code.tif")
    herk, _ = raster("herkunft.tif")
    gel = raster("gelaende_m.tif")[0] if (o / "gelaende_m.tif").exists() else None
    vt = raster("veg_typ.tif")[0].astype(int) if (o / "veg_typ.tif").exists() else None
    vh = raster("veg_hoehe_m.tif")[0] if (o / "veg_hoehe_m.tif").exists() else None
    gt = raster("gebaeude_typ.tif")[0].astype(int) if (o / "gebaeude_typ.tif").exists() else None
    gr = {n: (raster(f"{n}.tif")[0] if (o / f"{n}.tif").exists() else None) for n in GRUEN}
    if gr["gruen_dach_art"] is not None:
        gr["gruen_dach_art"] = gr["gruen_dach_art"].astype(int)
    extra = {n: (raster(f"{n}.tif")[0] if (o / f"{n}.tif").exists() else None) for n in PAKET_RASTER}
    for n in ("wand_code", "dach_code"):
        if extra[n] is not None:
            extra[n] = extra[n].astype(int)
    mat = (json.loads((o / "materialien.json").read_text(encoding="utf-8"))
           if (o / "materialien.json").exists() else None)
    pfl = (json.loads((o / "pflanzen.json").read_text(encoding="utf-8"))["pflanzen"]
           if (o / "pflanzen.json").exists() else [])
    baeume: list[Baum] = []
    if (o / "baeume.gpkg").exists():
        import geopandas as gpd
        for _, z in gpd.read_file(o / "baeume.gpkg").iterrows():
            g = lambda k: (None if k not in z or z[k] is None or (isinstance(z[k], float) and np.isnan(z[k])) else z[k])
            baeume.append(Baum(z.geometry.x, z.geometry.y, g("hoehe_m"), g("kronenansatz_m"),
                               g("kronenradius_m"), g("dichteklasse"), str(g("herkunft") or "unbekannt")))
    dr = float(kopf.get("drehung_grad", 0.0))
    hoehe = geb.shape[0] * kopf["zelle_m"]                   # Ursprung = linke untere Ecke des Modellgitters
    x0, y0 = t.c - hoehe * np.sin(np.radians(dr)), t.f - hoehe * np.cos(np.radians(dr))
    return Standort(name=kopf["name"], breite=kopf["breite"], laenge=kopf["laenge"], epsg=kopf["epsg"],
                    x0=float(x0), y0=float(y0), zelle=kopf["zelle_m"], materialien=mat, drehung_grad=dr, **extra,
                    gebaeude_hoehe=geb, boden_code=boden.astype(int), herkunft=herk.astype(int),
                    baeume=baeume, gelaende=gel, katalog_version=str(kopf.get("katalog_version", "0.1")),
                    veg_typ=vt, veg_hoehe=vh, pflanzen=pfl, gebaeude_typ=gt,
                    kronen_dz_m=kopf.get("kronen_dz_m"), **volumen, **gr)


def schreibe_paket(s: Standort, ordner: str | Path, kopf_extra: dict | None = None,
                   quellen: list[dict] | None = None) -> Path:
    """Standort als Standortpaket schreiben (braucht rasterio). Gegenstück zu lade_paket."""
    import datetime as _dt

    import rasterio
    from rasterio.transform import from_origin
    o = Path(ordner)
    o.mkdir(parents=True, exist_ok=True)
    ny, nx = s.form
    from rasterio.transform import Affine
    dr = np.radians(s.drehung_grad)
    a, b, d, e = _affin(s.zelle, s.drehung_grad)
    tr = (from_origin(s.x0, s.y0 + ny * s.zelle, s.zelle, s.zelle) if not s.drehung_grad else
          Affine(a, b, s.x0 + ny * s.zelle * np.sin(dr), d, e, s.y0 + ny * s.zelle * np.cos(dr)))
    prof = dict(driver="GTiff", width=nx, height=ny, count=1, crs=f"EPSG:{s.epsg}", transform=tr,
                compress="deflate")
    raster = {"gebaeude_hoehe_m.tif": s.gebaeude_hoehe.astype("float32"),
              "boden_code.tif": s.boden_code.astype("uint16" if s.boden_code.max() > 255 else "uint8"),
              "herkunft.tif": s.herkunft.astype("uint8")}
    if s.gelaende is not None:
        raster["gelaende_m.tif"] = s.gelaende.astype("float32")
    if s.veg_typ is not None:
        raster["veg_typ.tif"] = s.veg_typ.astype("uint8")
        raster["veg_hoehe_m.tif"] = s.veg_hoehe.astype("float32")
    if s.gebaeude_typ is not None:
        raster["gebaeude_typ.tif"] = s.gebaeude_typ.astype("uint8")
    for n in GRUEN:
        if getattr(s, n) is not None:
            raster[f"{n}.tif"] = getattr(s, n).astype("uint8" if n == "gruen_dach_art" else "float32")
    for n in PAKET_RASTER:
        if getattr(s, n) is not None:
            raster[f"{n}.tif"] = getattr(s, n).astype("int32" if n in ("wand_code", "dach_code") else "float32")
    if s.materialien:
        (o / "materialien.json").write_text(json.dumps(s.materialien, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
    for name, arr in raster.items():
        with rasterio.open(o / name, "w", dtype=arr.dtype, **prof) as r:
            r.write(arr, 1)
    for attr, name in kronenvolumen.RASTER.items():
        values = getattr(s, attr)
        if values is not None:
            with rasterio.open(o / name, "w", **dict(prof, count=len(values), dtype=values.dtype)) as r:
                r.write(values)
    if s.pflanzen:
        (o / "pflanzen.json").write_text(json.dumps({"pflanzen": s.pflanzen}, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    if s.baeume:
        import geopandas as gpd
        from shapely.geometry import Point
        gpd.GeoDataFrame({"hoehe_m": [b.hoehe for b in s.baeume],
                          "kronenansatz_m": [b.kronenansatz for b in s.baeume],
                          "kronenradius_m": [b.kronenradius for b in s.baeume],
                          "dichteklasse": [b.dichte for b in s.baeume],
                          "herkunft": [b.herkunft for b in s.baeume]},
                         geometry=[Point(b.x, b.y) for b in s.baeume], crs=f"EPSG:{s.epsg}"
                         ).to_file(o / "baeume.gpkg", driver="GPKG")
    kopf = {"schema_version": "0.1", "name": s.name, "breite": s.breite, "laenge": s.laenge,
            "zeitzone": "Europe/Berlin", "epsg": s.epsg, "zelle_m": s.zelle, "spalten": nx, "zeilen": ny,
            "nordrichtung_grad": 0, "drehung_grad": s.drehung_grad,
            "hoehenbezug": "nur Höhen über Grund", "katalog_version": s.katalog_version,
            "erstellt": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "quellen": quellen or []}
    kopf.update(kopf_extra or {})
    if s.kronen_lad is not None:
        kopf["kronen_dz_m"] = s.kronen_dz_m
    (o / "paket.json").write_text(json.dumps(kopf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return o
