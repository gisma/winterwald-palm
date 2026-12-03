"""Vegetation in drei Bearbeitungsstufen und ihr Adapter auf die PALM-Felder LAD/BAD.

Das Bearbeitungsformat ist von PALM unabhängig; nur lad_bad_feld() übersetzt nach PALM
(Felder [zlad, Zeile, Spalte], Zeile 0 = Norden wie im Standortpaket; palm_treiber dreht).
Die Stufen lassen sich in einem Standort mischen:

  1 Zellvegetation (einfach, Legacy-Logik)
      Raster veg_typ (0 keine, 1 Baum, 2 Hecke) und veg_hoehe [m], mit Pinsel bemalbar.
      Übersetzung wie validation/palm/schulhof_synthetisch.py (szene_legacy):
      Baum LAD 1,0 m²/m³ für 0,4·h <= z <= h, Hecke LAD 2,0 m²/m³ für z <= h.
      Diese LAD-Werte und die 40-%-Regel sind Annahmen ohne Messgrundlage.
      Optional: veg_lad gibt die Hecken-LAD je Zelle vor (z. B. aus Literatur-LAI / Höhe),
      veg_typ 3 (Bestand) mit veg_lai: LAD-Profil von palm_csd (palm_baum.lad_flaeche).
  2 Parameterbaum (mittel)
      standort.Baum: Höhe, Kronenansatz, Kronenradius, Dichteklasse -> Rotationsellipsoid,
      LAD aus dem Materialkatalog (kronendichte_lad_m2_m3, Annahme).
  3 PALM-Baum (ernsthaft)
      standort.pflanzen: Gattung, Position und wahlweise Höhe, Kronendurchmesser,
      Stammdurchmesser, LAI, Form. LAD und BAD erzeugt der Baumgenerator von PALM
      (palm_csd), siehe palm_baum.py; fehlende Werte aus der projekteigenen
      Baumbibliothek (mit Literaturquelle) oder den palm_csd-Vorgaben.

Überlagerung: je Zelle und Höhe das Maximum. Kein Laub unterhalb der Gebäudehöhe einer Zelle.
"""
from __future__ import annotations

import numpy as np

from . import kronenvolumen

LEGACY_BAUM_LAD = 1.0          # m²/m³, Annahme (schulhof_synthetisch.szene_legacy)
LEGACY_BAUM_ANSATZ = 0.4       # Anteil der Höhe, Annahme
LEGACY_HECKE_LAD = 2.0         # m²/m³, Annahme
VEG_KEINE, VEG_BAUM, VEG_HECKE, VEG_BESTAND = 0, 1, 2, 3


def zlad_achse(hoehe_max: float, dz: float, mindest_ebenen: int = 0) -> np.ndarray:
    """Höhen der LAD-Achse auf den PALM-Zellmitten: 0, dz/2, 3dz/2, ..."""
    n = max(int(np.ceil(hoehe_max / dz)), mindest_ebenen - 1)
    return np.append(0.0, dz / 2 + dz * np.arange(n)).astype(np.float32)


def _zellmitten(s):
    """Zellmitten in Modellkoordinaten (Ursprung x0/y0, ungedreht); Zeile 0 = Norden."""
    ny, nx = s.form
    xc = s.x0 + (np.arange(nx) + 0.5) * s.zelle
    yc = s.y0 + (np.arange(ny)[::-1] + 0.5) * s.zelle            # Zeile 0 = Norden
    return np.meshgrid(xc, yc)


def _modell(s, x, y):
    """Weltkoordinaten eines Punkts in die Modellkoordinaten von _zellmitten (bei Drehung)."""
    if not getattr(s, "drehung_grad", 0.0):
        return x, y
    from .standort import welt_zu_modell
    u, v = welt_zu_modell(s, x, y)
    return s.x0 + float(u), s.y0 + float(v)


def hoehe_max(s) -> float:
    """Höchste Vegetationsoberkante aller Stufen [m]."""
    if s.kronen_lad is not None:
        aktiv = (s.kronen_lad > 0).any(axis=(1, 2))
        if s.kronen_bad is not None:
            aktiv |= (s.kronen_bad > 0).any(axis=(1, 2))
        return float(np.max(np.flatnonzero(aktiv) + 1, initial=0) * s.kronen_dz_m)
    h = [0.0]
    if s.veg_hoehe is not None and s.veg_typ is not None and np.any(s.veg_typ > 0):
        h.append(float(np.max(np.where(s.veg_typ > 0, s.veg_hoehe, 0.0))))
    h += [b.hoehe for b in s.baeume if b.hoehe is not None]
    if s.pflanzen:
        from .palm_baum import aufgeloest
        h += [float(aufgeloest(p)[0]["hoehe"]) for p in s.pflanzen]
    return max(h)


def lad_bad_feld(s, katalog: dict, dz: float):
    """(zlad, lad, bad, bericht) aus allen Vegetationsstufen; 0 = leer."""
    if s.kronen_lad is not None:
        if probleme := kronenvolumen.befunde(s):
            raise ValueError("\n".join(probleme))
        return kronenvolumen.lagen_ueber_grund(s, dz)
    ny, nx = s.form
    geb = s.gebaeude_hoehe
    palm = None
    if s.pflanzen:
        from .palm_baum import lad_bad
        pfl = [dict(p, x=_modell(s, p["x"], p["y"])[0], y=_modell(s, p["x"], p["y"])[1]) for p in s.pflanzen]
        palm = lad_bad(pfl, ny, nx, dz, s.zelle, s.x0, s.y0)
    zlad = zlad_achse(max(hoehe_max(s), dz), dz, palm[2] if palm else 0)
    nz = len(zlad)
    lad = np.zeros((nz, ny, nx), dtype=np.float32)
    bad = np.zeros((nz, ny, nx), dtype=np.float32)

    # Stufe 1: Zellen
    if s.veg_typ is not None:
        vt, vh = s.veg_typ, s.veg_hoehe
        for k, z in enumerate(zlad):
            baum = (vt == VEG_BAUM) & (z >= LEGACY_BAUM_ANSATZ * vh) & (z <= vh)
            hecke = (vt == VEG_HECKE) & (z <= vh)
            lad[k][baum] = np.maximum(lad[k][baum], LEGACY_BAUM_LAD)
            hl = np.where(s.veg_lad > 0, s.veg_lad, LEGACY_HECKE_LAD) if s.veg_lad is not None else LEGACY_HECKE_LAD
            lad[k][hecke] = np.maximum(lad[k][hecke], (hl[hecke] if np.ndim(hl) else hl))
        if np.any(vt == VEG_BESTAND):
            from .palm_baum import lad_flaeche
            best = vt == VEG_BESTAND
            lb = lad_flaeche(np.where(best, vh, 0.0), np.where(best, s.veg_lai, 0.0), dz, s.zelle)
            n = min(len(lb), nz)
            lad[:n] = np.maximum(lad[:n], lb[:n])

    # Stufe 2: Parameterbäume (Ellipsoid)
    X, Y = _zellmitten(s)
    werte = katalog["kronendichte_lad_m2_m3"]
    for b in s.baeume:
        if None in (b.hoehe, b.kronenansatz, b.kronenradius, b.dichte):
            continue
        hz = (b.hoehe - b.kronenansatz) / 2
        zc = b.kronenansatz + hz
        bx, by = _modell(s, b.x, b.y)
        d2 = (X - bx) ** 2 + (Y - by) ** 2
        for k, z in enumerate(zlad):
            q = 1 - ((z - zc) / hz) ** 2
            if q <= 0:
                continue
            innen = (d2 <= (b.kronenradius ** 2) * q) & (geb < z)
            lad[k][innen] = np.maximum(lad[k][innen], werte[b.dichte])

    # Stufe 3: PALM-Bäume (palm_csd, PALM-Orientierung -> Kartenorientierung)
    berichte = []
    if palm:
        l3, b3, n3, berichte = palm
        lad[:n3] = np.maximum(lad[:n3], l3[:, ::-1, :])
        bad[:n3] = np.maximum(bad[:n3], b3[:, ::-1, :])

    ueber = zlad[:, None] > geb[geb > 0][None, :]
    lad[:, geb > 0] = np.where(ueber, lad[:, geb > 0], 0.0)
    bad[:, geb > 0] = np.where(ueber, bad[:, geb > 0], 0.0)
    return zlad, lad, bad, {"palm_baeume": berichte}


def lad_feld(s, katalog: dict, dz: float):
    """(zlad, lad) wie lad_bad_feld, ohne BAD."""
    zlad, lad, _, _ = lad_bad_feld(s, katalog, dz)
    return zlad, lad
