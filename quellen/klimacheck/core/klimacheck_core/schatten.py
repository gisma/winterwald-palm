"""Geometrischer Schattenwurf für die Bearbeitungskarte (Didaktik, ohne PALM-Lauf).

Für jede Zelle wird ein Strahl zur Sonne verfolgt (Schritt 0,5 Zellen). Gebäude (und Gelände)
sind undurchsichtig; Kronen schwächen nach Beer-Lambert mit dem Extinktionskoeffizienten von
PALM (``ext_coef = 0,6`` in radiation_model_mod.f90, PALM 25.10.1, Zeile 890) und der LAD aller
drei Vegetationsstufen (vegetation.lad_bad_feld, wie im PALM-Treiber).
Ergebnis: Transmission der direkten Sonne in [0, 1] am Boden bzw. auf dem Dach (1 = volle Sonne).

Grenzen: nur das gezeigte Gebiet (Gebäude außerhalb werfen keinen Schatten, externe Prüfung E4),
wolkenloser Himmel, keine diffuse Strahlung und keine Reflexion; das macht PALM im Lauf.
Sonnenstand wie PALM (antrieb.sonnenstand).
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np

from .antrieb import sonnenstand
from .vegetation import lad_bad_feld

EXT_COEF = 0.6


def hindernisse(s, katalog: dict):
    """(Oberfläche über Grund [m], zlad, lad) in Kartenorientierung (Zeile 0 = Norden)."""
    gel = s.gelaende if s.gelaende is not None else np.zeros(s.form)
    oben = gel + s.gebaeude_hoehe
    zlad, lad, _, _ = lad_bad_feld(s, katalog, s.zelle)
    return oben, gel, np.asarray(zlad, float), np.asarray(lad, float)


def transmission(s, katalog: dict, hoehe_grad: float, azimut_grad: float, felder=None) -> np.ndarray:
    """Direkte Sonne je Zelle, 0 (Schatten) bis 1 (Sonne); bei Sonne unter dem Horizont überall 0."""
    ny, nx = s.form
    if hoehe_grad <= 0.5:
        return np.zeros((ny, nx))
    oben, gel, zlad, lad = felder or hindernisse(s, katalog)
    tan_e = math.tan(math.radians(hoehe_grad))
    az = azimut_grad - getattr(s, "drehung_grad", 0.0)                 # Azimut im Modellrahmen
    sx, sy = math.sin(math.radians(az)), math.cos(math.radians(az))     # Modell-Ost, Modell-Nord
    ds = 0.5 * s.zelle                                                  # horizontaler Schritt [m]
    weg3d = ds / math.cos(math.radians(hoehe_grad))
    jj, ii = np.meshgrid(np.arange(nx, dtype=float), np.arange(ny, dtype=float))
    z0 = oben.astype(float)                                             # Boden oder Dach
    hmax = float(max(oben.max(), (zlad[-1] if len(zlad) else 0.0) + gel.max()))
    tau = np.ones((ny, nx))
    aktiv = np.ones((ny, nx), bool)
    dz = float(zlad[2] - zlad[1]) if len(zlad) > 2 else s.zelle
    n = int(math.ceil(max(hmax - z0.min(), 0.0) / tan_e / ds)) + 1
    for k in range(1, n + 1):
        d = k * ds
        j = np.rint(jj + d * sx / s.zelle).astype(int)
        i = np.rint(ii - d * sy / s.zelle).astype(int)
        drin = aktiv & (i >= 0) & (i < ny) & (j >= 0) & (j < nx)
        if not drin.any():
            break
        z = z0 + d * tan_e
        ic, jc = np.clip(i, 0, ny - 1), np.clip(j, 0, nx - 1)
        zu = drin & (z < oben[ic, jc])
        tau[zu] = 0.0
        aktiv &= ~zu
        aktiv &= ~((~drin) & aktiv & ((i < 0) | (i >= ny) | (j < 0) | (j >= nx)))  # Strahl verlässt das Gebiet
        if len(zlad):
            hz = z - gel[ic, jc]                                       # Höhe über Grund
            kz = np.floor(hz / dz).astype(int) + 1                     # zlad: 0, dz/2, 3dz/2 … (Zelle k deckt (k−1)dz … k·dz)
            inkrone = drin & aktiv & (hz > 0) & (kz < len(zlad))
            if inkrone.any():
                l = lad[np.clip(kz, 0, len(zlad) - 1), ic, jc]
                tau[inkrone] *= np.exp(-EXT_COEF * l[inkrone] * weg3d)
        if (z.min() > hmax):
            break
    return tau


def sonne(s, tag: date, ortszeit_h: float, utc_versatz: int = 2) -> tuple[float, float]:
    return sonnenstand(s.breite, s.laenge, tag.timetuple().tm_yday, (ortszeit_h - utc_versatz) * 3600.0)


def sonnenstunden(s, katalog: dict, tag: date, utc_versatz: int = 2, schritt_h: float = 0.5,
                  von: float = 4.0, bis: float = 22.0) -> np.ndarray:
    """Summe der direkten Sonne über den Tag in Stunden (Transmission × Zeitschritt)."""
    felder = hindernisse(s, katalog)
    summe = np.zeros(s.form)
    for h in np.arange(von + schritt_h / 2, bis, schritt_h):
        e, a = sonne(s, tag, h, utc_versatz)
        if e > 0.5:
            summe += transmission(s, katalog, e, a, felder) * schritt_h
    return summe
