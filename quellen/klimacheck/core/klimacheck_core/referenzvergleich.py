"""Feldweiser Parallelvergleich; keine Modellvalidierung oder Ergebnisrechnung."""
from __future__ import annotations

import numpy as np
import hashlib
from pathlib import Path

from .palm_treiber import FILL_F, FILL_I1, FILL_I4, pids_felder


def _daten_maske(value):
    a = np.ma.getdata(value)
    mask = np.ma.getmaskarray(value).copy()
    fill = FILL_F if a.dtype.kind == "f" else (FILL_I1 if a.dtype.itemsize == 1 else FILL_I4)
    mask |= a == fill
    if a.dtype.kind == "f":
        mask |= ~np.isfinite(a)
    return a, mask


def vergleiche_felder(a, b, *, atol=0., rtol=0.):
    """Alle Felder vergleichen; Toleranzen sind explizit und im Bericht enthalten."""
    if not np.isfinite([atol, rtol]).all() or min(atol, rtol) < 0:
        raise ValueError("Toleranzen müssen endlich und nicht negativ sein")
    records = []
    for name in sorted(set(a) | set(b)):
        if name not in a or name not in b:
            records.append({"feld": name, "status": "fehlt", "fehlt_in": "A" if name not in a else "B"})
            continue
        x, mx = _daten_maske(a[name])
        y, my = _daten_maske(b[name])
        rec = {"feld": name, "form_a": list(x.shape), "form_b": list(y.shape),
               "dtype_a": x.dtype.str, "dtype_b": y.dtype.str}
        if x.shape != y.shape:
            rec["status"] = "abweichend"
            rec["grund"] = "andere Form"
        else:
            valid = ~(mx | my)
            xv, yv = x[valid], y[valid]
            same = xv == yv if atol == rtol == 0 else np.isclose(xv, yv, atol=atol, rtol=rtol)
            rec.update(maskenabweichungen=int(np.count_nonzero(mx != my)),
                       gueltige_werte_a=int(np.count_nonzero(~mx)),
                       gueltige_werte_b=int(np.count_nonzero(~my)),
                       werteabweichungen=int(np.count_nonzero(~same)),
                       verglichene_werte=int(valid.sum()),
                       max_abs_diff=float(np.max(np.abs(xv.astype(float) - yv.astype(float)))) if valid.any() else None)
            rec["status"] = "gleich" if (x.dtype == y.dtype and not rec["maskenabweichungen"] and not rec["werteabweichungen"]) else "abweichend"
        records.append(rec)
    counts = {status: sum(r["status"] == status for r in records) for status in ["gleich", "abweichend", "fehlt"]}
    return {"toleranz": {"atol": atol, "rtol": rtol}, **counts, "felder": records}


def palm_parallel(standort, referenz, *, dz=None):
    """Bisheriger Adapter auf Original und eingefrorener Kopie, gleiche Stufe.

    Keine unabhängige Neuimplementierung. Externe palm_csd-Nutzung durch den
    bestehenden Adapter nur bei entsprechenden Pflanzen und expliziter Freigabe.
    """
    katalog = referenz.metadaten["katalog"]
    a = pids_felder(standort, katalog, dz=dz)
    b = pids_felder(referenz.standort(), katalog, dz=dz)
    return {"referenzkennung": referenz.kennung, "stufe": "Standort_vor_Fallanpassungen",
            "pruefung": "Transportparität mit demselben bestehenden PALM-Adapter",
            "dz_m": dz if dz is not None else standort.zelle,
            **vergleiche_felder(a["felder"], b["felder"]),
            "grenze": "Keine unabhängige Modellvalidierung; kein Vergleich mit archiviertem Static Driver"}


def static_vergleichen(pfad_a, pfad_b):
    """Archivierte Static Driver feldweise/streamend vergleichen, rein lesend."""
    from netCDF4 import Dataset

    def source(path):
        digest = hashlib.sha256()
        with Path(path).open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return {"pfad": str(path), "sha256": digest.hexdigest()}

    records = []
    metadata = []
    with Dataset(pfad_a, "r") as a, Dataset(pfad_b, "r") as b:
        for name in sorted(set(a.variables) | set(b.variables)):
            left = {name: a.variables[name][:]} if name in a.variables else {}
            right = {name: b.variables[name][:]} if name in b.variables else {}
            row = vergleiche_felder(left, right)["felder"][0]
            if name in a.variables and name in b.variables:
                da, db = a.variables[name].dimensions, b.variables[name].dimensions
                row.update(dimensionen_a=list(da), dimensionen_b=list(db))
                if da != db:
                    row["status"] = "abweichend"
            records.append(row)
        for name in ["origin_x", "origin_y", "origin_z", "origin_lat", "origin_lon", "rotation_angle", "origin_time"]:
            va, vb = getattr(a, name, None), getattr(b, name, None)
            va = va.item() if isinstance(va, np.generic) else va
            vb = vb.item() if isinstance(vb, np.generic) else vb
            metadata.append({"attribut": name, "a": va, "b": vb, "gleich": va == vb})
    counts = {status: sum(r["status"] == status for r in records) for status in ["gleich", "abweichend", "fehlt"]}
    return {"pruefung": "Archivierte INPUT-Static-Driver untereinander",
            "grenze": "Kein Vergleich mit neuem Referenzzustand und keine Ergebnis-/Laufstatusprüfung",
            "a": source(pfad_a), "b": source(pfad_b), "felder": records, **counts,
            "metadaten": metadata, "metadatenabweichungen": sum(not r["gleich"] for r in metadata)}
