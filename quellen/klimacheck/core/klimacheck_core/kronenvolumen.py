"""Aufgelöste Kronendichten auf gleich dicken Schichten über lokalem Boden."""
import numpy as np

RASTER = {"kronen_lad": "kronen_lad.tif", "kronen_bad": "kronen_bad.tif"}


def befunde(s):
    lad, bad, dz = s.kronen_lad, s.kronen_bad, s.kronen_dz_m
    if lad is None:
        return ["Kronen-BAD und Schichtdicke benötigen LAD"] if bad is not None or dz is not None else []
    if type(dz) not in (int, float) or not np.isfinite(dz) or dz <= 0:
        return ["kronen_dz_m muss endlich und positiv sein"]
    findings = []
    for name in RASTER:
        values = getattr(s, name)
        if values is None:
            continue
        if (values.ndim != 3 or not values.shape[0] or values.shape[1:] != s.form
                or values.shape != lad.shape or values.dtype.kind not in "iuf"
                or not np.isfinite(values).all() or np.any(values < 0)
                or np.any(values > np.finfo(np.float32).max)):
            findings.append(f"{name}: ungültiges Kronenvolumen (Form oder Dichte)")
    if s.baeume or s.pflanzen:
        findings.append("Aufgelöstes Kronenvolumen und Baumgeneratoren benötigen getrennte Szenarien")
    if findings:
        return findings
    ground = np.zeros(s.form) if s.gelaende is None else s.gelaende
    if ground.shape != s.form or not np.isfinite(ground).all():
        return ["Aufgelöste Kronenvolumen benötigen ein endliches Geländeraster"]
    geb = s.gebaeude_hoehe
    if np.any(geb > 0):
        basis = np.arange(lad.shape[0])[:, None] * dz
        for values in (lad, bad):
            if values is not None and np.any((values[:, geb > 0] > 0) & (basis < geb[geb > 0])):
                return ["Kronenvolumen schneidet ein Gebäude"]
    return []


def lagen_ueber_grund(s, dz):
    """Erzeuge die PALM-Zellmitten mit einer zusätzlichen leeren Ebene am Boden."""
    if not np.isclose(dz, s.kronen_dz_m, rtol=0, atol=1e-8):
        raise ValueError("Aufgelöstes Kronenvolumen: Schichtdicke muss dem PALM-dz entsprechen")
    lad, bad = s.kronen_lad, s.kronen_bad
    mit_boden = np.pad(lad, ((1, 0), (0, 0), (0, 0)))
    basis = np.zeros_like(mit_boden) if bad is None else np.pad(bad, ((1, 0), (0, 0), (0, 0)))
    z = np.r_[0., (np.arange(len(lad)) + .5) * dz].astype(np.float32)
    return z, mit_boden, basis, {"palm_baeume": []}


def verschieben(lad, bad, terrain, dz):
    """Ordne AGL-Zellmittel auf dem PALM-Gitter über der tiefsten Geländezelle an."""
    offset = np.floor((terrain - terrain.min()) / dz + .5).astype(int)
    top = max((int(np.max(k + offset[i, j], initial=0))
               for k, i, j in (np.nonzero(lad), np.nonzero(bad))), default=0)

    def kopiere(values):
        k, i, j = np.nonzero(values)
        field = np.zeros((top + 1, *terrain.shape), dtype=values.dtype)
        field[k + offset[i, j], i, j] = values[k, i, j]
        return field

    z = np.r_[0., (np.arange(top) + .5) * dz].astype(np.float32)
    return z, kopiere(lad), kopiere(bad)
