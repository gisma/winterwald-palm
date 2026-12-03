"""Szenario-Paket eines Falls: die GIS-Fassung des eingefrorenen Szenarios (docs/auswertung-konzept.md, Abschnitt 1).

Referenz ist die eingefrorene Szenariobeschreibung für PALM (<fall>_szenario.json) und der daraus gebaute Static
Driver. Dieses Paket wird beim Fallbau aus genau diesem Szenario erzeugt, nie von Hand, und trägt dessen
Prüfsumme. Der zusätzliche Domain-/Materialexport steht in modellexport.py;
eine automatische Übernahme von QGIS-Änderungen in bestehende Fälle gibt es nicht.

Inhalt von <job>/<fall>_szenario_paket/:
  massnahmen.gpkg   Ebenen massnahmen (Flächen wie gezeichnet), massnahmen_punkte (Bäume, Entfernen, Klickpunkte),
                    baeume (alle Bäume des Szenarios, Stufe 2), pflanzen (PALM-Bäume, Stufe 3),
                    untersuchungsgebiet (Kern ohne Umgebungsring)
  zustand.tif       Modellzustand nach den Maßnahmen, ein Band je Größe (Beschreibung = Name)
  unterschied.tif   Szenario − Basis je Größe, dazu das Band geaendert (1 = Zelle geändert)
  paket.json        Manifest: Fall, Szenario, Prüfsummen aller Dateien und des Szenarios, Code-Stand

Raster im Gitter des zugeschnittenen Standorts (Zeile 0 = Norden), Georeferenz aus x0/y0/Zelle/Drehung wie der
QGIS-Export (web/klimacheck_web/export.py). Schreiben braucht geopandas, shapely und rasterio (venv); die
Geometrie- und Rasterlogik hier kommt mit numpy aus.
"""
from __future__ import annotations

import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

KREIS_ECKEN = 64
FLAECHEN = ("kreis", "rechteck", "viereck", "polygon")


from .meldungen import DateiExistiert
from .ablage import sha256  # noqa: E402,F401  (eine Stelle für Prüfsummen)


def flaeche(m: dict) -> list[tuple[float, float]] | None:
    """Umriss einer Maßnahmenfläche als geschlossener Ring in Weltkoordinaten, sonst None."""
    if "kreis" in m:
        x, y, r = (float(v) for v in m["kreis"])
        ring = [(x + r * math.cos(2 * math.pi * k / KREIS_ECKEN), y + r * math.sin(2 * math.pi * k / KREIS_ECKEN))
                for k in range(KREIS_ECKEN)]
    elif "rechteck" in m:
        x0, y0, x1, y1 = (float(v) for v in m["rechteck"])
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif "viereck" in m:
        ring = [(float(p[0]), float(p[1])) for p in m["viereck"]]
    elif "polygon" in m:
        ring = [(float(p[0]), float(p[1])) for p in m["polygon"]]
    else:
        return None
    return ring + [ring[0]]


def _eigenschaften(nr: int, m: dict) -> dict:
    """Attribute einer Maßnahme: Skalare direkt, Listen und Wörterbücher als JSON-Text."""
    e = {"nr": nr, "typ": m.get("typ", "")}
    for k, v in m.items():
        if k in FLAECHEN or k in ("typ", "x", "y"):
            continue
        e[k] = json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
    e["form"] = next((f for f in FLAECHEN if f in m), "punkt" if "x" in m else "")
    return e


def geometrien(massnahmen: list[dict]) -> tuple[list[dict], list[dict]]:
    """(Flächen, Punkte): je Maßnahme {"eigenschaften", "ring"} bzw. {"eigenschaften", "punkt"}."""
    fl, pt = [], []
    for nr, m in enumerate(massnahmen, 1):
        r = flaeche(m)
        if r is not None:
            fl.append({"eigenschaften": _eigenschaften(nr, m), "ring": r})
        elif m.get("x") is not None and m.get("y") is not None:
            pt.append({"eigenschaften": _eigenschaften(nr, m), "punkt": (float(m["x"]), float(m["y"]))})
    return fl, pt


def transform(s) -> tuple[float, float, float, float, float, float]:
    """Affine (a, b, c, d, e, f) des Standortgitters, Zeile 0 = Norden (wie export.georeferenz)."""
    t, z, ny = math.radians(s.drehung_grad), s.zelle, s.form[0]
    return (z * math.cos(t), -z * math.sin(t), s.x0 + ny * z * math.sin(t),
            -z * math.sin(t), -z * math.cos(t), s.y0 + ny * z * math.cos(t))


def zelle_zu_welt(s, zeile: float, spalte: float) -> tuple[float, float]:
    a, b, c, d, e, f = transform(s)
    return a * spalte + b * zeile + c, d * spalte + e * zeile + f


def untersuchungsgebiet(s, ring: dict | None) -> list[tuple[float, float]]:
    """Umriss des Kerns (Standort ohne Umgebungsring) als geschlossener Ring."""
    r = ring or {}
    ny, nx = s.form
    z0, z1 = r.get("nord", 0), ny - r.get("sued", 0)
    s0, s1 = r.get("west", 0), nx - r.get("ost", 0)
    ecken = [zelle_zu_welt(s, z, sp) for z, sp in ((z1, s0), (z1, s1), (z0, s1), (z0, s0))]
    return ecken + [ecken[0]]


def zustand(s, katalog: dict | None = None, dz: float = 1.0) -> dict[str, np.ndarray]:
    """Modellzustand als 2D-Felder (float32): Gebäude, Belag, Vegetation, Begrünung, Kronen-LAI."""
    f = {"gebaeude_hoehe_m": s.gebaeude_hoehe, "boden_code": s.boden_code}
    for name, a in (("veg_typ", s.veg_typ), ("veg_hoehe_m", s.veg_hoehe), ("gruen_dach", s.gruen_dach)):
        if a is not None:
            f[name] = a
    if s.gruen_eg is not None or s.gruen_og is not None:
        f["gruen_fassade"] = np.maximum(*(a if a is not None else np.zeros(s.form) for a in (s.gruen_eg, s.gruen_og)))
    if katalog is not None:
        from .vegetation import lad_bad_feld
        _, lad, _, _ = lad_bad_feld(s, katalog, dz)
        f["lai_kronen"] = lad.sum(axis=0) * dz          # Blattfläche je Säule (m²/m²), alle Vegetationsstufen
    return {k: np.asarray(v, dtype=np.float32) for k, v in f.items()}


def unterschied(basis: dict[str, np.ndarray], szene: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Szenario − Basis je gemeinsamer Größe und Band geaendert (1, wo sich irgendeine Größe ändert)."""
    d = {f"d_{k}": szene[k] - basis[k] for k in szene if k in basis and szene[k].shape == basis[k].shape}
    ge = np.zeros(next(iter(szene.values())).shape, dtype=np.float32)
    for v in d.values():
        ge[np.abs(v) > 1e-6] = 1.0
    d["geaendert"] = ge
    return d


def code_stand(repo: Path | None = None) -> str:
    repo = repo or Path(__file__).resolve().parents[2]
    try:
        return subprocess.run(["git", "-C", str(repo), "describe", "--always", "--dirty", "--tags"],
                              capture_output=True, text=True, timeout=10).stdout.strip() or "unbekannt"
    except (OSError, subprocess.SubprocessError):
        return "unbekannt"


# --- Schreiben (geopandas, shapely, rasterio) ---------------------------------------------------------------
def _gpkg(pfad: Path, epsg: int, ebenen: dict[str, tuple[str, list[dict]]]) -> None:
    import geopandas as gpd
    from shapely.geometry import Point, Polygon
    for name, (art, feats) in ebenen.items():
        if not feats:
            continue
        geo = [Polygon(f["ring"]) if art == "Polygon" else Point(f["punkt"]) for f in feats]
        gpd.GeoDataFrame([f["eigenschaften"] for f in feats], geometry=geo, crs=f"EPSG:{epsg}").to_file(
            pfad, layer=name, driver="GPKG")


def _tif(pfad: Path, felder: dict[str, np.ndarray], s, tags: dict) -> None:
    import rasterio
    from rasterio.transform import Affine
    namen = list(felder)
    ny, nx = s.form
    with rasterio.open(pfad, "w", driver="GTiff", width=nx, height=ny, count=len(namen), dtype="float32",
                       crs=f"EPSG:{s.epsg}", transform=Affine(*transform(s)), nodata=np.nan,
                       compress="deflate") as d:
        for i, n in enumerate(namen, 1):
            d.write(felder[n].astype(np.float32), i)
            d.set_band_description(i, n)
        d.update_tags(**{k: str(v) for k, v in tags.items()})


def schreiben(ziel: Path, fall: str, szenario_datei: Path | None, massnahmen: list[dict], basis, szene,
              ring: dict | None, katalog: dict | None, dz: float, extra: dict | None = None) -> dict:
    """Szenario-Paket nach ziel schreiben; gibt das Manifest zurück. Vorhandenes Paket wird nicht überschrieben."""
    ziel = Path(ziel)
    if ziel.exists() and any(ziel.iterdir()):
        raise DateiExistiert("msg.export.scenario_package_exists",
                             f"{ziel.name} gibt es schon; ein Szenario-Paket wird nicht überschrieben",
                             package=ziel.name, nur_protokoll={"path": str(ziel)})
    ziel.mkdir(parents=True, exist_ok=True)
    sz_sha = sha256(szenario_datei) if szenario_datei and Path(szenario_datei).exists() else None
    fl, pt = geometrien(massnahmen)
    baeume = [{"eigenschaften": {k: v for k, v in vars(b).items() if k not in ("x", "y")}, "punkt": (b.x, b.y)}
              for b in szene.baeume]
    pflanzen = [{"eigenschaften": {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                                   for k, v in p.items() if k not in ("x", "y")}, "punkt": (p["x"], p["y"])}
                for p in szene.pflanzen]
    gebiet = [{"eigenschaften": {"name": "untersuchungsgebiet", "fall": fall}, "ring": untersuchungsgebiet(szene, ring)}]
    for f in fl + pt:
        f["eigenschaften"]["szenario_sha256"] = sz_sha or ""
    _gpkg(ziel / "massnahmen.gpkg", szene.epsg, {"massnahmen": ("Polygon", fl), "massnahmen_punkte": ("Point", pt),
                                                  "baeume": ("Point", baeume), "pflanzen": ("Point", pflanzen),
                                                  "untersuchungsgebiet": ("Polygon", gebiet)})
    zs, zb = zustand(szene, katalog, dz), zustand(basis, katalog, dz)
    tags = {"fall": fall, "szenario_sha256": sz_sha or "", "quelle": "klimacheck_core.szenario_paket"}
    _tif(ziel / "zustand.tif", zs, szene, tags)
    _tif(ziel / "unterschied.tif", unterschied(zb, zs), szene, dict(tags, inhalt="Szenario minus Basis"))
    manifest = {
        "fall": fall, "erstellt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_stand": code_stand(), "werkzeug": "klimacheck_core.szenario_paket",
        "szenario_datei": str(szenario_datei) if szenario_datei else None, "szenario_sha256": sz_sha,
        "massnahmen": len(massnahmen), "epsg": szene.epsg, "zelle_m": szene.zelle, "form": list(szene.form),
        "drehung_grad": szene.drehung_grad, "umgebungsring_zellen": ring or {},
        "hinweis": "Abgeleitet aus dem eingefrorenen Szenario; Referenz bleibt das Szenario und der Static Driver. "
                   "QGIS-Änderungen werden nicht automatisch in den Fall übernommen.",
        **(extra or {}),
        "dateien": {p.name: sha256(p) for p in sorted(ziel.iterdir()) if p.is_file()},
    }
    (ziel / "paket.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest
