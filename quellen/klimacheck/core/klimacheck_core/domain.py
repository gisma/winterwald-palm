"""Domainaufbau für den LES-Lauf: vertikales Gitter und homogene Puffer.

Projektentscheidungen 2026-11-11 (docs/palm/sparsamer-aufbau-100m.md, 8.4–8.6):

* Anker h_max = höchste Oberkante (Gebäude, Kronen) über alle Szenarien eines
  Standorts; alle Szenarien eines Standorts bekommen dasselbe Gitter.
* 1 m (bzw. dz) gleichmäßig bis h_max + fein_puffer, darüber Streckung nach den
  alten PALM-Parametern dz_stretch_level / dz_stretch_factor / dz_max, die auch
  PALM-meteo kennt. Gesamthöhe mindestens hoehe_faktor · h_max (LES-Richtlinie
  7,5H nach Zheng et al. 2021).
* Puffer luv, lee und seitlich mit homogener Oberfläche, schrittweise zu
  erweitern und auf Stabilität über den Tag zu testen; in der GUI ausblendbar
  (Maske `kern`).

Höhenstufen: PALM (init_grid.f90) und PALM-meteo (palmmeteo_stdplugins/setup.py)
beginnen die Streckung nach unterschiedlichen Bedingungen. Sie stimmen nur dann
überein, wenn dz_stretch_level ein ganzzahliges Vielfaches von dz ist. Beide
Verfahren sind hier nachgebildet und werden verglichen.
"""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from .meldungen import Laufzeitfehler, Meldung
from .standort import Baum, Standort, modell_zu_welt, welt_zu_modell


def h_max(standorte: list[Standort]) -> float:
    """Höchste Oberkante aus Gebäuden und allen Vegetationsstufen über alle Szenarien."""
    from .vegetation import hoehe_max
    werte = [0.0]
    for s in standorte:
        werte.append(float(np.nanmax(s.gebaeude_hoehe)) if s.gebaeude_hoehe.size else 0.0)
        werte.append(hoehe_max(s))
    return max(werte)


def _zu_palm(dz, nz, level, faktor, dz_max):
    """zu(1..nz) nach PALM init_grid.f90 (alte Streckungsparameter)."""
    start = int((level - dz / 2.0) / dz) * dz + dz / 2.0          # auf zu-Ebene abgebildet
    zu = [0.0, dz / 2.0]
    dzs = dz
    for k in range(2, nz + 1):
        if start <= zu[k - 1]:
            dzs = min(dzs * faktor, dz_max)
        zu.append(zu[k - 1] + dzs)
    return np.array(zu[1:])


def _zu_palmmeteo(dz, nz, level, faktor, dz_max):
    """z_levels nach PALM-meteo setup.py."""
    z = [dz * 0.5]
    dzs, gestartet = dz, False
    for _ in range(1, nz):
        if gestartet or z[-1] + dzs >= level:
            dzs = min(dzs * faktor, dz_max)
            gestartet = True
        z.append(z[-1] + dzs)
    return np.array(z)


def vertikales_gitter(hmax: float, dz: float = 1.0, fein_puffer: float = 5.0,
                      faktor: float = 1.08, dz_max: float = 4.0, hoehe_faktor: float = 7.5,
                      mindest_hoehe: float = 30.0, nz_vielfaches: int = 1, relief: float = 0.0) -> dict:
    """Parameter für PALM (&initialization_parameters) und PALM-meteo (domain:).

    nz_vielfaches: nz auf ein Vielfaches aufrunden (Zerlegung für den FFT-Löser).
    relief: Geländeunterschied im Gebiet (m). Die Objekte stehen bis zu `relief` höher als der
    tiefste Punkt; feines Gitter und Gesamthöhe zählen ab dort. PALM-meteo verlangt, dass die
    Streckung über Gelände plus Oberkante plus nscl_free (3) Ebenen beginnt (setup_staticdriver.py).
    """
    if faktor > 1.12:
        raise Meldung("msg.case_build.stretch_factor_too_large",
                      "Streckfaktor über 1,12 (PALM-Doku: Diskretisierungsfehler)", max=1.12, stretch_factor=float(faktor))
    level = math.ceil((hmax + relief + fein_puffer) / dz) * dz     # ganzzahliges Vielfaches von dz
    if level <= 1.5 * dz:
        level = 2 * dz                                             # PAC0216: nicht in der Bodenschicht
    ziel = max(hoehe_faktor * hmax + relief, mindest_hoehe, level + 4 * dz)
    nz = int(level / dz) + 1
    while True:
        zu = _zu_palm(dz, nz, level, faktor, dz_max)
        dz_oben = zu[-1] - zu[-2] if nz > 1 else dz
        if zu[-1] + dz_oben / 2.0 >= ziel and nz % nz_vielfaches == 0:
            break
        nz += 1
    zm = _zu_palmmeteo(dz, nz, level, faktor, dz_max)
    if np.max(np.abs(zu - zm)) > 0.1 * dz:
        raise Laufzeitfehler("msg.case_build.vertical_levels_mismatch_palm_meteo", "Höhenstufen PALM und PALM-meteo weichen ab (DRV0005)")
    oben = zu[-1] + dz_oben / 2.0
    return {
        "dz": dz, "nz": nz, "dz_stretch_level": level, "dz_stretch_factor": faktor,
        "dz_max": dz_max, "zu": zu, "oberrand": oben, "h_max": hmax, "relief": relief,
        "fein_bis": level, "rayleigh_damping_height": round(2.0 / 3.0 * zu[-1], 1),
    }


def _seiten(richtung: float, grenzwinkel: float = 67.5) -> dict:
    """Ordnet N/O/S/W 'luv', 'lee' oder 'seite' zu (Windrichtung meteorologisch = Herkunft)."""
    rolle = {}
    for seite, normal in (("nord", 0.0), ("ost", 90.0), ("sued", 180.0), ("west", 270.0)):
        d = abs((richtung - normal + 180.0) % 360.0 - 180.0)
        rolle[seite] = "luv" if d < grenzwinkel else ("lee" if d > 180.0 - grenzwinkel else "seite")
    return rolle


def fft_guenstig(n: int) -> bool:
    """True, wenn n nur aus 2, 3, 5, 7 und höchstens je einmal 11 und 13 besteht (PALM-Doku PAC0203)."""
    for p in (2, 3, 5, 7):
        while n % p == 0:
            n //= p
    for p in (11, 13):
        if n % p == 0:
            n //= p
    return n == 1


def puffer_zellen(form: tuple[int, int], zelle: float, richtung: float, luv: float, lee: float,
                  seite: float, vielfaches: int = 1, fft: bool = False) -> tuple[dict, dict]:
    """Pufferbreiten in Zellen je Himmelsrichtung.

    form = (Zeilen, Spalten) des Kerns. Die Gesamtpunktzahl je Richtung wird auf ein
    Vielfaches von `vielfaches` aufgerundet (Zerlegung auf die Kerne); der Rest geht
    auf die Lee-Seite, sonst je zur Hälfte auf die Seitenpuffer. Mit fft=True wird
    zusätzlich so lange erhöht, bis die FFT-Länge (bei nicht-zyklischen Rändern
    Punktzahl - 1, fft_xy_mod.f90) günstig ist (PAC0203).
    """
    rolle = _seiten(richtung)
    breite = {"luv": luv, "lee": lee, "seite": seite}
    n = {k: int(round(breite[r] / zelle)) for k, r in rolle.items()}
    for a, b, n0 in (("west", "ost", form[1]), ("sued", "nord", form[0])):
        gesamt = n0 + n[a] + n[b]
        punkte = gesamt
        while punkte % vielfaches or (fft and not fft_guenstig(punkte - 1)):
            punkte += 1
        rest = punkte - gesamt
        if rolle[a] == "lee" or rolle[b] == "lee":
            n[a if rolle[a] == "lee" else b] += rest
        else:
            n[a] += rest // 2
            n[b] += rest - rest // 2
    return n, rolle


def ausschneiden(s: Standort, z0: int, z1: int, s0: int, s1: int) -> Standort:
    """Zeilen z0:z1, Spalten s0:s1 (halboffen, Zeile 0 = Norden) eines Standorts.

    Bäume bleiben erhalten, wenn ihre Krone (bzw. ihr Punkt) den Ausschnitt berührt.
    breite/laenge werden nicht umgerechnet (kein CRS-Werkzeug in core).
    """
    ny, nx = s.form
    if not (0 <= z0 < z1 <= ny and 0 <= s0 < s1 <= nx):
        raise Meldung("msg.case_build.subset_outside_raster",
                      f"Ausschnitt {[z0, z1, s0, s1]} außerhalb des Rasters {s.form}",
                      subset=[int(z0), int(z1), int(s0), int(s1)], shape=list(s.form))
    z = s.zelle
    u0, v0 = s0 * z, (ny - z1) * z                     # neue Modellecke im alten Modellrahmen
    u1, v1 = s1 * z, (ny - z0) * z
    x0, y0 = (float(w) for w in modell_zu_welt(s, u0, v0))   # gedrehtes Gitter: entlang der Modellachsen

    def innen(x, y, rand):
        u, v = welt_zu_modell(s, x, y)
        return u0 - rand <= u <= u1 + rand and v0 - rand <= v <= v1 + rand
    cut = lambda a: None if a is None else a[..., z0:z1, s0:s1].copy()
    pfl = [dict(p) for p in s.pflanzen if innen(p["x"], p["y"], 15)]
    bleiben = [Baum(**vars(b)) for b in s.baeume if innen(b.x, b.y, b.kronenradius or 0)]
    return replace(s, x0=x0, y0=y0, gebaeude_hoehe=cut(s.gebaeude_hoehe), boden_code=cut(s.boden_code),
                   herkunft=cut(s.herkunft), gelaende=cut(s.gelaende), baeume=bleiben,
                   veg_typ=cut(s.veg_typ), veg_hoehe=cut(s.veg_hoehe), gebaeude_typ=cut(s.gebaeude_typ),
                   gruen_eg=cut(s.gruen_eg), gruen_og=cut(s.gruen_og), gruen_dach=cut(s.gruen_dach),
                   gruen_dach_art=cut(s.gruen_dach_art),
                   wand_code=cut(s.wand_code), dach_code=cut(s.dach_code), veg_lad=cut(s.veg_lad),
                   veg_lai=cut(s.veg_lai), pflanzen=pfl,
                   kronen_lad=cut(s.kronen_lad), kronen_bad=cut(s.kronen_bad))


def mit_puffer(s: Standort, richtung: float, luv: float, lee: float, seite: float,
               boden_code: int, vielfaches: int = 1, fft: bool = False) -> tuple[Standort, np.ndarray, dict]:
    """Standort mit homogenen Puffern (in m) und Kernmaske für Auswertung und GUI.

    Reihe 0 des Rasters ist Norden (wie im Standortpaket). Baumkoordinaten sind
    absolut im Paket-CRS und bleiben gültig; x0/y0 werden verschoben (bei gedrehtem Gitter
    entlang der Modellachsen), breite/laenge nicht (Umrechnung im Aufrufer, core hat kein CRS-Werkzeug).
    richtung: Windrichtung im Modellrahmen (bei gedrehtem Gitter: geografisch − drehung_grad).
    vielfaches: Punktzahl je Richtung aufrunden (siehe puffer_zellen); fft: zusätzlich so, dass
    PALM keine ungünstigen Primfaktoren meldet (PAC0203, siehe puffer_zellen).
    """
    n, rolle = puffer_zellen(s.form, s.zelle, richtung, luv, lee, seite, vielfaches, fft)
    pad = ((n["nord"], n["sued"]), (n["west"], n["ost"]))
    geb = np.pad(s.gebaeude_hoehe, pad, constant_values=0.0)
    bod = np.pad(s.boden_code, pad, constant_values=boden_code)
    her = np.pad(s.herkunft, pad, constant_values=2)
    gel = None if s.gelaende is None else np.pad(s.gelaende, pad, mode="edge")
    kern = np.pad(np.ones(s.form, bool), pad, constant_values=False)
    def opt(a, w):
        return None if a is None else np.pad(a, ((0, 0),) * (a.ndim - 2) + pad, constant_values=w)
    x0, y0 = (float(w) for w in modell_zu_welt(s, -n["west"] * s.zelle, -n["sued"] * s.zelle))
    neu = replace(s, x0=x0, y0=y0,
                  gebaeude_hoehe=geb, boden_code=bod, herkunft=her, gelaende=gel,
                  baeume=[Baum(**vars(b)) for b in s.baeume],
                  veg_typ=opt(s.veg_typ, 0), veg_hoehe=opt(s.veg_hoehe, 0.0),
                  gebaeude_typ=opt(s.gebaeude_typ, 0), pflanzen=[dict(p) for p in s.pflanzen],
                  gruen_eg=opt(s.gruen_eg, 0.0), gruen_og=opt(s.gruen_og, 0.0), gruen_dach=opt(s.gruen_dach, 0.0),
                  gruen_dach_art=opt(s.gruen_dach_art, 0),
                  wand_code=opt(s.wand_code, 0), dach_code=opt(s.dach_code, 0),
                  veg_lad=opt(s.veg_lad, 0.0), veg_lai=opt(s.veg_lai, 0.0),
                  kronen_lad=opt(s.kronen_lad, 0.0), kronen_bad=opt(s.kronen_bad, 0.0))
    return neu, kern, {"rollen": rolle, "zellen": n}
