"""Standortpaket -> PALM-Static-Driver (PIDS).

Orientierung: Das Standortpaket speichert Raster in Kartenorientierung
(Zeile 0 = Norden). PALM erwartet Felder [y, x] mit y von Süden nach Norden.
Deshalb wird jede Zeilenachse gespiegelt. Variablennamen nach dem PALM Input
Data Standard, wie sie das PALM-Beispiel create_basic_static_driver.py
(PALM 25.10.1) schreibt. Alle Zuordnungen von Materialien und Kronendichten
stammen aus dem Materialkatalog und sind dort als Annahmen gekennzeichnet.
"""
from __future__ import annotations

from collections import deque
from functools import lru_cache

import numpy as np

from . import kronenvolumen
from .meldungen import Meldung, sammelmeldung
from .standort import Standort, standortbefunde
from .vegetation import zlad_achse  # noqa: F401  (früher hier definiert)

FILL_F, FILL_I1, FILL_I4 = -9999.0, -127, -9999


def gebaeude_ids(maske: np.ndarray) -> np.ndarray:
    """Zusammenhängende Gebäudeflächen (4er-Nachbarschaft) durchnummerieren."""
    ids = np.zeros(maske.shape, dtype=np.int32)
    n = 0
    for start in zip(*np.nonzero(maske)):
        if ids[start]:
            continue
        n += 1
        ids[start] = n
        q = deque([start])
        while q:
            i, j = q.popleft()
            for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if 0 <= a < maske.shape[0] and 0 <= b < maske.shape[1] and maske[a, b] and not ids[a, b]:
                    ids[a, b] = n
                    q.append((a, b))
    return ids


def kronen_lad(s: Standort, katalog: dict, dz: float) -> tuple[np.ndarray, np.ndarray]:
    """LAD aller Vegetationsstufen; Übersetzung in vegetation.lad_feld (Adapter)."""
    from .vegetation import lad_feld
    return lad_feld(s, katalog, dz)


def kronen_lad_bad(s: Standort, katalog: dict, dz: float):
    from .vegetation import lad_bad_feld
    return lad_bad_feld(s, katalog, dz)


# Fensteranteil der Wände je PALM-Gebäudetyp 1–7 (urban_surface_mod.f90, PALM 25.10.1, Zeile 6616–6619)
FENSTER_ANTEIL = {1: 0.18, 2: 0.25, 3: 0.29, 4: 0.18, 5: 0.25, 6: 0.29, 7: 0.0}
# Indizes in building_fraction (Zeile 300–310): Wand EG/OG/Dach, Fenster EG/OG/Dach, Grün EG/OG/Dach
I_WAND, I_FENSTER, I_GRUEN = (0, 1, 2), (3, 4, 5), (6, 7, 8)


def begruenung(s: Standort, typ: np.ndarray, fenster: dict | None = None) -> tuple[dict, list[Meldung], dict]:
    """building_fraction (9, y, x) und building_general_pars (2, y, x) aus den Grün-Rastern.

    Je begrünter Fläche werden Wand, Fenster und Grün gemeinsam gesetzt, damit ihre Summe 1 ist
    (PALM bricht sonst mit USM0011 ab): Fenster = Vorgabe des Gebäudetyps (oder fenster[stufe]
    aus paket-eigenen Gebäudesätzen, Stufe 0 EG, 1 OG, 2 Dach), Grün = Anteil, Wand = Rest.
    Unbegrünte Flächen bleiben Füllwert (Vorgaben des Gebäudetyps).
    """
    ny, nx = s.form
    frac = np.full((9, ny, nx), FILL_F, np.float32)
    gen = np.full((2, ny, nx), FILL_F, np.float32)
    befunde, zellen = [], {}
    win_typ = np.vectorize(lambda t: FENSTER_ANTEIL.get(int(t), 0.25))(typ)
    for stufe, raster in ((0, s.gruen_eg), (1, s.gruen_og)):
        if raster is None:
            continue
        win = fenster[stufe] if fenster is not None else win_typ
        sel = raster > 0
        zu = sel & (raster > 1.0 - win + 1e-6)
        if zu.any():
            n = int(zu.sum())
            befunde.append(Meldung("msg.case_build.facade_greening_exceeds_wall",
                                   f"Fassadengrün {'EG' if stufe == 0 else 'OG'}: {n} Zellen über 1 − Fensteranteil",
                                   floor="ground" if stufe == 0 else "upper", cell_count=n))
        g = np.minimum(raster, 1.0 - win)
        frac[I_GRUEN[stufe]][sel] = g[sel]
        frac[I_FENSTER[stufe]][sel] = win[sel]
        frac[I_WAND[stufe]][sel] = (1.0 - win - g)[sel]
        zellen["fassade_eg" if stufe == 0 else "fassade_og"] = int(sel.sum())
    if s.gruen_dach is not None:
        sel = s.gruen_dach > 0
        wd = fenster[2] if fenster is not None else np.zeros(s.form)
        zu = sel & (s.gruen_dach > 1.0 - wd + 1e-6)
        if zu.any():
            n = int(zu.sum())
            befunde.append(Meldung("msg.case_build.roof_greening_exceeds_roof",
                                   f"Dachgrün: {n} Zellen über 1 − Fensteranteil (Glasdach)", cell_count=n))
        g = np.minimum(s.gruen_dach, 1.0 - wd)
        frac[I_GRUEN[2]][sel] = g[sel]
        frac[I_FENSTER[2]][sel] = wd[sel]
        frac[I_WAND[2]][sel] = (1.0 - wd - g)[sel]
        if s.gruen_dach_art is not None:
            gen[1][sel] = np.where(s.gruen_dach_art[sel] > 0, s.gruen_dach_art[sel], 2)
        else:
            gen[1][sel] = 2
        zellen["dach"] = int(sel.sum())
    return {"building_fraction": frac, "building_general_pars": gen}, befunde, zellen


# --- Paket-eigene Materialsätze -> PALM-Parameterfelder (PIDS, PALM 25.10.1) -------------------
# Breitband-Albedo der PALM-Albedotypen 1–42 (radiation_model_mod.f90, albedo_pars Spalte 0).
ALBEDO_TYP = {1: 0.06, 2: 0.19, 3: 0.23, 4: 0.23, 5: 0.25, 6: 0.14, 7: 0.17, 8: 0.19, 9: 0.14, 10: 0.18,
              11: 0.43, 12: 0.32, 13: 0.19, 14: 0.77, 15: 0.77, 16: 0.82, 17: 0.08, 18: 0.25, 19: 0.08,
              20: 0.35, 21: 0.30, 22: 0.25, 23: 0.30, 24: 0.15, 25: 0.20, 26: 0.12, 27: 0.12, 28: 0.12,
              29: 0.20, 30: 0.31, 31: 0.08, 32: 0.33, 33: 0.17, 34: 0.60, 35: 0.30, 36: 0.07, 37: 0.12,
              38: 0.17, 39: 0.48, 40: 0.60, 41: 0.30, 42: 0.07}
# Indizes (land_surface_model_mod.f90, PALM 25.10.1, Zeile 417–443)
NV, NP, NW, NS, NA = 12, 4, 7, 8, 7          # vegetation_pars, pavement_pars, water_pars, soil_pars, albedo_pars
V_LAI, V_Z0, V_EMIS, P_Z0, P_EMIS, W_Z0, W_EMIS = 1, 4, 11, 0, 3, 1, 6
# vegetation_pars-Vorgaben je vegetation_type: (z0, z0h = z0q) in m (land_surface_model_mod.f90, PALM 25.10.1,
# Zeile 447–466, Spalten ind_v_z0 = 4 und ind_v_z0qh = 5)
VEG_Z0 = {1: (0.005, 0.5e-4), 2: (0.10, 0.001), 3: (0.03, 0.3e-4), 4: (2.0, 2.0), 5: (2.0, 2.0), 6: (2.0, 2.0),
          7: (2.0, 2.0), 8: (0.47, 0.47e-2), 9: (0.013, 0.013e-2), 10: (0.034, 0.034e-2), 11: (0.5, 0.5e-2),
          12: (0.17, 0.17e-2), 13: (1.3e-3, 1.3e-4), 14: (0.83, 0.83e-2), 15: (0.10, 0.10e-2), 16: (0.25, 0.25e-2),
          17: (2.0, 2.0), 18: (1.10, 1.10)}
SOIL_PARS = ("alpha_vangenuchten", "l_vangenuchten", "n_vangenuchten", "hydraulic_conductivity",
             "saturation_moisture", "field_capacity", "wilting_point", "residual_moisture")
NZ_SOIL = 8                                  # dz_soil_default (Pflicht, sobald Belag aus dem Treiber kommt)
DZ_SOIL = (0.01, 0.02, 0.04, 0.06, 0.14, 0.26, 0.54, 1.86)
NZW = 4                                      # Wandschichten urban_surface_mod (nzw)


SPEZ_PARS = {
    "vegetation_pars": ("f4", FILL_F, ("nvegetation_pars", "y", "x")),
    "pavement_pars": ("f4", FILL_F, ("npavement_pars", "y", "x")),
    "water_pars": ("f4", FILL_F, ("nwater_pars", "y", "x")),
    "albedo_pars": ("f4", FILL_F, ("nalbedo_pars", "y", "x")),
    "soil_pars": ("f4", FILL_F, ("nsoil_pars", "zsoil", "y", "x")),
    "pavement_subsurface_pars": ("f4", FILL_F, ("npavement_subsurface_pars", "zsoil", "y", "x")),
    "building_heat_capacity": ("f4", FILL_F, ("building_surface_type", "building_surface_layer", "y", "x")),
    "building_heat_conductivity": ("f4", FILL_F, ("building_surface_type", "building_surface_layer", "y", "x")),
    "building_thickness": ("f4", FILL_F, ("building_surface_type", "building_surface_layer", "y", "x")),
    "building_albedo_type": ("i4", FILL_I4, ("building_surface_type", "y", "x")),
    "building_emissivity": ("f4", FILL_F, ("building_surface_type", "y", "x")),
    "building_roughness_length": ("f4", FILL_F, ("building_surface_level", "y", "x")),
    "building_transmissivity": ("f4", FILL_F, ("building_surface_level", "y", "x")),
}


def albedo_typ(a: float) -> tuple[int, float]:
    """Nächstliegender PALM-Albedotyp (1–42) und seine Breitband-Albedo."""
    t = min(ALBEDO_TYP, key=lambda k: (abs(ALBEDO_TYP[k] - a), k))
    return t, ALBEDO_TYP[t]


# Gründach auf Dächern mit sehr leitfähiger, dünner Außenschicht (Metall): PALM koppelt die Grünschicht direkt an
# die äußerste Dachschicht (urban_surface_mod.f90, usm_wall_heat_model, Z. 3733–3768); der Kopplungsterm geht nicht
# in die Zeitschrittregel ein (usm_timestep, Z. 5326–5354). Bei 1 cm Stahl (lambda 45) schaukelt die explizite
# Rechnung auf (Liebig 15.11.2026: SIGFPE urban_surface_mod.f90:5097). Festlegung Projektleiter 15.11.2026
# (Option B): unter Gründach statt eines solchen Dachs den häufigsten gedämmten Dachsatz des Pakets mit
# unkritischer Außenschicht (sonst den häufigsten unkritischen); sichtbar als Modellanpassung (palm_anpassungen).
GEDAEMMT_LAMBDA = 0.1             # W/(m K): Dämmschicht
GRUEN_LEITWERT_MAX = 100.0          # W/(m² K): lambda/Dicke der Außenschicht; Stahl 1 cm: 4500, Bitumen 1 cm: 23


def leitwert_aussen(sz: dict) -> float:
    lg = sz["schichten"][0]
    return float(lg["lambda"]) / float(lg["dicke"])


def gruendach_unterbau(s: Standort, gs: dict, geb: np.ndarray) -> tuple[dict, list[dict]]:
    """Ersatzsatz je Gründachzelle mit kritischem Dach: (dach_code-Raster für die Schichten, Bericht)."""
    if s.dach_code is None or s.gruen_dach is None:
        return {}, []
    gruen = geb & (s.gruen_dach > 0)
    if not gruen.any():
        return {}, []
    kritisch = {c: sz for c, sz in gs.items() if leitwert_aussen(sz) > GRUEN_LEITWERT_MAX
                and (gruen & (s.dach_code == int(c))).any()}
    if not kritisch:
        return {}, []
    # Vorrang: gedämmte Dächer (eine Schicht mit lambda <= 0,1, ein Gründach liegt auf einem Flachdach mit Dämmung),
    # darunter der im Paket häufigste; ohne solchen Satz der häufigste unkritische
    kandidaten = [(min(lg["lambda"] for lg in sz["schichten"]) <= GEDAEMMT_LAMBDA,
                   int((geb & (s.dach_code == int(c))).sum()), c) for c, sz in gs.items()
                  if leitwert_aussen(sz) <= GRUEN_LEITWERT_MAX and float(sz.get("fenster", 0.0)) == 0.0
                  and (geb & (s.dach_code == int(c))).any()]
    if not kandidaten:
        raise Meldung("msg.case_build.green_roof_no_suitable_roof_set",
                      "Gründach auf Metalldach, aber kein Dachsatz mit unkritischer Außenschicht im Paket")
    ersatz = max(kandidaten)[2]
    ersetzt, bericht = {}, []
    for c, sz in kritisch.items():
        sel = gruen & (s.dach_code == int(c))
        ersetzt[c] = (sel, ersatz)
        bericht.append({"satz": c, "name": sz.get("name", ""), "zellen": int(sel.sum()),
                        "leitwert": round(leitwert_aussen(sz), 1), "ersatz": ersatz,
                        "ersatz_name": gs[ersatz].get("name", ""), "ersatz_leitwert": round(leitwert_aussen(gs[ersatz]), 1)})
    return ersetzt, bericht


def gruendach_text(b: dict) -> str:
    return (f"Gründach auf Dachsatz {b['satz']} ({b['name']}), {b['zellen']} Zellen: Außenschicht lambda/Dicke "
            f"{b['leitwert']} W/(m²K) > {GRUEN_LEITWERT_MAX:g}; Dachschichten unter Grün aus Satz {b['ersatz']} "
            f"({b['ersatz_name']}, {b['ersatz_leitwert']} W/(m²K)), sonst instabile Kopplung Grün–Dach in PALM")


def gruendach_meldung(b: dict) -> Meldung:
    return Meldung("msg.case_build.green_roof_substructure_replaced", gruendach_text(b),
                  set=int(b["satz"]), set_name=b["name"], cell_count=int(b["zellen"]),
                  outer_conductance_w_m2k=b["leitwert"], conductance_max_w_m2k=GRUEN_LEITWERT_MAX,
                  replacement_set=int(b["ersatz"]), replacement_name=b["ersatz_name"],
                  replacement_conductance_w_m2k=b["ersatz_leitwert"])


def parameterfelder(s: Standort, geb: np.ndarray) -> tuple[dict, dict]:
    """PIDS-Parameterfelder aus s.materialien (Kartenorientierung) und Bericht.

    Füllwert bedeutet: PALM nimmt den Wert des Basistyps (pavement_type, vegetation_type, …).
    Gebäude: Schichten außen -> innen; building_thickness enthält die Dicke jeder Schicht. PALM bildet
    daraus selbst die Tiefen der Schichtgrenzen: zw(0) = Dicke(0), zw(k) = zw(k-1) + Dicke(k)
    (urban_surface_mod.f90, PALM 25.10.1, Z. 2624–2645; palm_csd: "building surface layer thicknesses").
    Bis 15.11.2026 stand hier die kumulierte Tiefe; PALM addierte sie noch einmal (Wände zu dick). Albedo der Gebäudeflächen über
    den nächstliegenden Albedotyp (PALM kennt dort keine freie Albedo je Fläche).
    """
    ny, nx = s.form
    m = s.materialien or {}
    F = FILL_F
    f = {"vegetation_pars": np.full((NV, ny, nx), F, np.float32),
         "pavement_pars": np.full((NP, ny, nx), F, np.float32),
         "water_pars": np.full((NW, ny, nx), F, np.float32),
         "albedo_pars": np.full((NA, ny, nx), F, np.float32),
         "soil_pars": np.full((NS, NZ_SOIL, ny, nx), F, np.float32),
         "pavement_subsurface_pars": np.full((2, NZ_SOIL, ny, nx), F, np.float32)}
    typen = {"pavement_type": np.full((ny, nx), FILL_I1, np.int8), "vegetation_type": np.full((ny, nx), FILL_I1, np.int8),
             "water_type": np.full((ny, nx), FILL_I1, np.int8), "soil_type": np.full((ny, nx), FILL_I1, np.int8)}
    bericht = {"boden_saetze": 0, "gebaeude_saetze": 0, "albedo_abweichung_max": 0.0}
    for code, sz in m.get("boden", {}).items():
        sel = (s.boden_code == int(code)) & ~geb
        if not sel.any():
            continue
        bericht["boden_saetze"] += 1
        art = sz["art"]
        if sz.get("albedo") is not None:
            f["albedo_pars"][0][sel] = sz["albedo"]
        if art == "pavement":
            typen["pavement_type"][sel] = sz.get("pavement_type", 1)
            for i, k in ((P_Z0, "z0"), (P_EMIS, "emissivity")):
                if sz.get(k) is not None:
                    f["pavement_pars"][i][sel] = sz[k]
        elif art == "vegetation":
            typen["vegetation_type"][sel] = sz.get("vegetation_type", 1)
            for i, k in ((V_Z0, "z0"), (V_EMIS, "emissivity"), (V_LAI, "lai")):
                if sz.get(k) is not None:
                    f["vegetation_pars"][i][sel] = sz[k]
        elif art == "water":
            typen["water_type"][sel] = sz.get("water_type", 1)
            for i, k in ((W_Z0, "z0"), (W_EMIS, "emissivity")):
                if sz.get(k) is not None:
                    f["water_pars"][i][sel] = sz[k]
            continue
        typen["soil_type"][sel] = sz.get("soil_type", 2)
        lagen = sz.get("schichten", [])
        if lagen and len(lagen) != NZ_SOIL:
            raise Meldung("msg.case_build.soil_set_layer_count", f"Bodensatz {code}: {len(lagen)} Schichten, PALM verlangt {NZ_SOIL}",
                          code=int(code), layer_count=len(lagen), required_count=NZ_SOIL)
        for k, lg in enumerate(lagen):
            if lg["art"] == "pavement":
                f["pavement_subsurface_pars"][0, k][sel] = lg["lambda_h"]
                f["pavement_subsurface_pars"][1, k][sel] = lg["rho_c"]
            else:
                for i, n in enumerate(SOIL_PARS):
                    if lg.get(n) is not None:
                        f["soil_pars"][i, k][sel] = lg[n]
    # Gebäude
    gs = m.get("gebaeude", {})
    if gs and (s.wand_code is not None or s.dach_code is not None):
        g = {"building_heat_capacity": np.full((9, NZW, ny, nx), F, np.float32),
             "building_heat_conductivity": np.full((9, NZW, ny, nx), F, np.float32),
             "building_thickness": np.full((9, NZW, ny, nx), F, np.float32),
             "building_albedo_type": np.full((9, ny, nx), FILL_I4, np.int32),
             "building_emissivity": np.full((9, ny, nx), F, np.float32),
             "building_roughness_length": np.full((3, ny, nx), F, np.float32),
             "building_transmissivity": np.full((3, ny, nx), F, np.float32),
             "building_fraction": np.full((9, ny, nx), F, np.float32)}
        fenster = {i: np.zeros((ny, nx)) for i in range(3)}
        for raster, typen_idx, stufen in ((s.wand_code, (0, 1), (0, 1)), (s.dach_code, (2,), (2,))):
            if raster is None:
                continue
            for code, sz in gs.items():
                sel = geb & (raster == int(code))
                if not sel.any():
                    continue
                bericht["gebaeude_saetze"] += 1
                lagen = sz["schichten"]
                if len(lagen) != NZW:
                    raise Meldung("msg.case_build.building_set_layer_count", f"Gebäudesatz {code}: {len(lagen)} Schichten, PALM verlangt {NZW}",
                                  code=int(code), layer_count=len(lagen), required_count=NZW)
                tiefe = [lg["dicke"] for lg in lagen]          # Dicke je Schicht, nicht kumuliert
                w = float(sz.get("fenster", 0.0))
                at, ab = albedo_typ(sz["albedo"])
                bericht["albedo_abweichung_max"] = max(bericht["albedo_abweichung_max"], abs(ab - sz["albedo"]))
                # Fenster: eigene Schichten und Optik (fenster_schichten, fenster_albedo, fenster_emissivity),
                # sonst wie die Wand dieser Ebene. fenster_palm_vorgabe: Fensterfelder bleiben leer, PALM nimmt
                # Schichten, Optik und Transmissivität des building_type (urban_surface_mod.f90, usm_define_pars).
                palm_fenster = bool(sz.get("fenster_palm_vorgabe"))
                fl = sz.get("fenster_schichten") or lagen
                if len(fl) != NZW:
                    raise Meldung("msg.case_build.building_set_window_layer_count",
                                  f"Gebäudesatz {code}: {len(fl)} Fensterschichten, PALM verlangt {NZW}",
                                  code=int(code), layer_count=len(fl), required_count=NZW)
                ftiefe = [lg["dicke"] for lg in fl]
                fat, fab = albedo_typ(sz.get("fenster_albedo", sz["albedo"]))
                if "fenster_albedo" in sz and not palm_fenster:
                    bericht["albedo_abweichung_max"] = max(bericht["albedo_abweichung_max"], abs(fab - sz["fenster_albedo"]))
                for t, st in zip(typen_idx, stufen):
                    flaechen = [(t, lagen, tiefe, at, sz["emissivity"])]
                    if not palm_fenster:
                        flaechen.append((t + 3, fl, ftiefe, fat, sz.get("fenster_emissivity", sz["emissivity"])))
                    for ti, ls, ts, a_t, em in flaechen:
                        for k, lg in enumerate(ls):
                            g["building_heat_capacity"][ti, k][sel] = lg["rho_c"]
                            g["building_heat_conductivity"][ti, k][sel] = lg["lambda"]
                            g["building_thickness"][ti, k][sel] = ts[k]
                        g["building_albedo_type"][ti][sel] = a_t
                        g["building_emissivity"][ti][sel] = em
                    g["building_roughness_length"][st][sel] = sz["z0"]
                    if sz.get("transmissivitaet") is not None and not palm_fenster:
                        g["building_transmissivity"][st][sel] = sz["transmissivitaet"]
                    g["building_fraction"][t][sel] = 1.0 - w
                    g["building_fraction"][t + 3][sel] = w
                    g["building_fraction"][t + 6][sel] = 0.0
                    fenster[st][sel] = w
        ersetzt, bericht["gruendach_unterbau"] = gruendach_unterbau(s, gs, geb)
        for c, (sel, e) in ersetzt.items():           # nur die thermischen Dachschichten (Index 2); Wandanteil ist 0
            for k, lg in enumerate(gs[e]["schichten"]):
                g["building_heat_capacity"][2, k][sel] = lg["rho_c"]
                g["building_heat_conductivity"][2, k][sel] = lg["lambda"]
                g["building_thickness"][2, k][sel] = lg["dicke"]
        f.update(g)
        f["_fenster"] = fenster
    f.update(typen)
    return f, bericht


W_TEMP = 0                                       # water_pars(0): Wassertemperatur in K (land_surface_model_mod.f90)


def wasserzellen(felder: dict) -> int:
    w = felder.get("water_type")
    return 0 if w is None else int(np.sum((w != FILL_I1) & (w > 0)))


def wassertemperatur_setzen(felder: dict, t_c: float) -> int:
    """Wassertemperatur je Wasserzelle in water_pars (PALM-Orientierung); Rückgabe: Zahl der Zellen.

    PALM setzt sonst für jeden water_type 283,0 K (land_surface_model_mod.f90, water_pars) und hält
    sie fest (lambda_surface 1e10, c_surface 0): ein Fluss im Hochsommer bei 9,85 °C.
    """
    w = felder["water_type"]
    sel = (w != FILL_I1) & (w > 0)
    if not sel.any():
        return 0
    wp = felder.get("water_pars")
    if wp is None:
        wp = np.full((NW,) + w.shape, FILL_F, np.float32)
    wp = wp.copy()
    wp[W_TEMP][sel] = t_c + 273.15
    felder["water_pars"] = wp
    return int(sel.sum())


@lru_cache(maxsize=None)
def belag_unterbau(pavement_type: int) -> tuple[tuple[float, float], ...]:
    """PALM-Vorgabeschichten (lambda_h, rho_c) eines pavement_type, von oben bis zur letzten definierten Schicht.

    Quelle: materialdatenbank.json (palm:belagaufbau:<typ>, aus pavement_subsurface_pars_1/_2 in
    land_surface_model_mod.f90 gelesen, mit Zeilenbelegen). Gebraucht für Belagzellen ohne eigene Schichten,
    sobald der Static Driver pavement_subsurface_pars enthält: PALM setzt dann für jede Belagfläche
    nzt_pavement = nzt_soil und überschreibt nur definierte Schichten (land_surface_model_mod.f90,
    PALM 25.10.1, Z. 3216–3263); ganz leere Zellen behalten lambda_h = 0 und brechen im Spinup mit
    SIGFPE ab (lsm_timestep, Z. 5992).
    """
    from .materialbestand import laden
    e = laden()["eintraege"]
    r = e.get(f"palm:belagaufbau:{pavement_type}")
    if r is None:
        raise Meldung("msg.case_build.pavement_build_up_missing",
                      f"pavement_type {pavement_type}: kein PALM-Belagaufbau in der Materialdatenbank",
                      pavement_type=int(pavement_type))
    out = []
    for lg in r["schichten"]:
        if not lg.get("material_ref"):
            break
        m = e[lg["material_ref"]]["eigenschaften"]
        out.append((float(m["waermeleitfaehigkeit"]["wert"]), float(m["volumetrische_waermekapazitaet"]["wert"])))
    if not out:
        raise Meldung("msg.case_build.pavement_build_up_empty",
                      f"pavement_type {pavement_type}: Belagaufbau ohne Schichten", pavement_type=int(pavement_type))
    return tuple(out)


def unterbau_ergaenzen(par: dict, pav: np.ndarray) -> int:
    """Belagzellen ohne Schichtwerte in pavement_subsurface_pars mit dem PALM-Aufbau ihres Typs füllen."""
    ps = par.get("pavement_subsurface_pars")
    if ps is None:
        return 0
    leer = (pav > 0) & np.all(ps[0] == FILL_F, axis=0)
    for t in np.unique(pav[leer]):
        sel = leer & (pav == t)
        for k, (lam, rc) in enumerate(belag_unterbau(int(t))):
            ps[0, k][sel] = lam
            ps[1, k][sel] = rc
    return int(leer.sum())


def pids_felder(s: Standort, katalog: dict, dz: float | None = None, streng: bool = True) -> dict:
    """Alle Felder des Static Drivers in PALM-Orientierung, plus Bericht."""
    befunde = standortbefunde(s, katalog)
    if befunde and streng:
        raise sammelmeldung("msg.case_build.site_package_unusable", "Standortpaket nicht verwendbar:\n  ", befunde)
    dz = dz or s.zelle
    ny, nx = s.form
    geb = s.gebaeude_hoehe > 0
    pav = np.full((ny, nx), FILL_I1, np.int8)
    veg = np.full((ny, nx), FILL_I1, np.int8)
    wat = np.full((ny, nx), FILL_I1, np.int8)
    soil = np.full((ny, nx), FILL_I1, np.int8)
    for code, m in katalog["materialien"].items():
        sel = (s.boden_code == int(code)) & ~geb
        p = m["palm"]
        if "pavement_type" in p:
            pav[sel] = p["pavement_type"]
            soil[sel] = katalog["unterbau_belag"]["soil_type"]
        if "vegetation_type" in p:
            veg[sel] = p["vegetation_type"]
            soil[sel] = p.get("soil_type", 2)
        if "water_type" in p:
            wat[sel] = p["water_type"]
    par, pbericht = parameterfelder(s, geb) if s.materialien else ({}, {})
    # Katalogbeläge mit eigenen PALM-Parametern je Zelle (materialkatalog: "palm_pars" = {Tabelle: {Index: Wert}}),
    # z. B. Sand mit dem Albedotyp „desert, sandy“ statt der dunklen Vorgabe für offenen Boden
    groesse = {"vegetation_pars": NV, "pavement_pars": NP, "water_pars": NW, "albedo_pars": NA}
    for code, m in katalog["materialien"].items():
        sel = (s.boden_code == int(code)) & ~geb
        for tab, werte in (m.get("palm_pars") or {}).items():
            if not sel.any():
                break
            if tab not in par:
                par[tab] = np.full((groesse[tab], ny, nx), FILL_F, np.float32)
            for i, w in werte.items():
                par[tab][int(i)][sel] = w
    for name, a in (("pavement_type", pav), ("vegetation_type", veg), ("water_type", wat), ("soil_type", soil)):
        if name not in par:
            continue
        b = par.pop(name)
        neu = b != FILL_I1
        if name != "soil_type":                         # ein Paket-Satz ersetzt die Katalogbelegung der Zelle
            for c in (pav, veg, wat):
                c[neu] = FILL_I1
        a[neu] = b[neu]
    unterbau = unterbau_ergaenzen(par, pav)
    frac = np.full((3, ny, nx), FILL_F, np.float32)
    frac[:, ~geb] = 0.0
    frac[0][veg > 0] = 1.0
    frac[1][pav > 0] = 1.0
    frac[2][wat > 0] = 1.0
    bid = gebaeude_ids(geb)
    zlad, lad, bad, vbericht = kronen_lad_bad(s, katalog, dz)
    terrain = s.gelaende if s.gelaende is not None else np.zeros(s.form)
    if s.kronen_lad is not None:
        zlad, lad, bad = kronenvolumen.verschieben(lad, bad, terrain, dz)
    lad = np.where(lad > 0, lad, FILL_F).astype(np.float32)
    bad = np.where(bad > 0, bad, FILL_F).astype(np.float32)
    flip = lambda a: a[..., ::-1, :]
    felder = {
        "x": (s.x0 - s.x0 + (np.arange(nx) + 0.5) * s.zelle).astype(np.float32),
        "y": ((np.arange(ny) + 0.5) * s.zelle).astype(np.float32),
        "zlad": zlad,
        "zt": flip(terrain).astype(np.float32),
        "building_id": flip(np.where(geb, bid, FILL_I4)).astype(np.int32),
        "buildings_2d": flip(np.where(geb, s.gebaeude_hoehe, FILL_F)).astype(np.float32),
        "building_type": flip(np.where(geb, s.gebaeude_typ if s.gebaeude_typ is not None
                                       else katalog["gebaeude"]["palm_building_type"], FILL_I1)).astype(np.int8),
        "pavement_type": flip(pav), "vegetation_type": flip(veg), "water_type": flip(wat),
        "soil_type": flip(soil), "surface_fraction": flip(frac), "lad": flip(lad),
    }
    if np.any(bad > 0):
        felder["bad"] = flip(bad)
    typ = s.gebaeude_typ if s.gebaeude_typ is not None else np.full((ny, nx), katalog["gebaeude"]["palm_building_type"])
    fenster = par.pop("_fenster", None)
    gfelder, gbefunde, gzellen = begruenung(s, typ, fenster)
    for name, a in par.items():                       # Paket-Parameterfelder nur, wenn etwas gesetzt ist
        if np.any(a != (FILL_I4 if a.dtype == np.int32 else FILL_F)):
            felder[name] = flip(a)
    if gzellen:
        bf = gfelder["building_fraction"]
        if "building_fraction" in par:                 # Grün überschreibt die Anteile der Materialsätze
            bf = np.where(bf != FILL_F, bf, par["building_fraction"])
            gruen = (bf[6:9] != FILL_F) & (gfelder["building_fraction"][6:9] != FILL_F)
            for st in range(3):                       # Ebene mit Grün: alle drei Anteile aus begruenung()
                for t in (st, st + 3, st + 6):
                    bf[t][gruen[st]] = gfelder["building_fraction"][t][gruen[st]]
        felder["building_fraction"] = flip(bf)
        felder["building_general_pars"] = flip(gfelder["building_general_pars"])
    if gbefunde and streng:
        raise sammelmeldung("msg.case_build.greening_unusable", "Begrünung nicht verwendbar:\n  ", gbefunde)
    bericht = {
        "befunde": [b.objekt() for b in befunde], "zellen": [nx, ny], "zelle_m": s.zelle, "dz_m": dz,
        "gebaeude_zellen": int(geb.sum()), "gebaeude_anzahl": int(bid.max()),
        "baeume_verwendet": int(sum(None not in (b.hoehe, b.kronenansatz, b.kronenradius, b.dichte) for b in s.baeume)),
        "baeume_ausgelassen": int(sum(None in (b.hoehe, b.kronenansatz, b.kronenradius, b.dichte) for b in s.baeume)),
        "kronen_zellen": int((lad > 0).any(axis=0).sum()),
        "vegetationszellen": int((s.veg_typ > 0).sum()) if s.veg_typ is not None else 0,
        "palm_baeume": vbericht["palm_baeume"],
        "katalog_version": katalog["katalog_version"],
        "fallback_anteil": float(np.mean(s.herkunft == 3)),
        "begruenung_zellen": gzellen,
        "paket_materialien": pbericht,
        "belag_unterbau_ergaenzt": unterbau,
        "drehung_grad": s.drehung_grad,
    }
    if s.kronen_lad is not None:
        bericht["lad_vertikalbezug"] = "model_grid"
    return {"felder": felder, "bericht": bericht,
            "meta": {"origin_lat": s.breite, "origin_lon": s.laenge, "origin_x": s.x0, "origin_y": s.y0,
                     "epsg": s.epsg, "title": f"KlimaCheck {s.name}"}}


def schreibe_static(pfad: str, ergebnis: dict, origin_time: str) -> None:
    """Static Driver als NetCDF schreiben (braucht netCDF4)."""
    from netCDF4 import Dataset
    f, m = ergebnis["felder"], ergebnis["meta"]
    nc = Dataset(pfad, "w", format="NETCDF4")
    nc.title = m["title"]; nc.Conventions = "CF-1.7"
    nc.origin_lat, nc.origin_lon = m["origin_lat"], m["origin_lon"]
    nc.origin_x, nc.origin_y, nc.origin_z = m["origin_x"], m["origin_y"], 0.0
    # PALM verlangt 0–360° (DRV0041, netcdf_data_input_init); −0,39° (Stonemill) = 359,61° im Uhrzeigersinn
    if ergebnis["bericht"].get("lad_vertikalbezug") == "model_grid":
        nc.lad_vertical_reference = "model_grid"
    nc.origin_time = origin_time; nc.rotation_angle = float(ergebnis["bericht"].get("drehung_grad", 0.0)) % 360.0
    nc.source = f"KlimaCheck core palm_treiber, Katalog {ergebnis['bericht']['katalog_version']}"
    nc.createDimension("x", len(f["x"])); nc.createDimension("y", len(f["y"]))
    nc.createDimension("zlad", len(f["zlad"])); nc.createDimension("nsurface_fraction", 3)
    for n, achse in (("x", "X"), ("y", "Y"), ("zlad", "Z")):
        v = nc.createVariable(n, "f4", (n,)); v.units = "m"; v.axis = achse; v[:] = f[n]
    v = nc.createVariable("nsurface_fraction", "i4", ("nsurface_fraction",)); v[:] = np.arange(3)
    dims = {"building_surface_type": 9, "building_general_par": 2, "building_surface_layer": NZW,
            "building_surface_level": 3, "nvegetation_pars": NV, "npavement_pars": NP, "nwater_pars": NW,
            "nalbedo_pars": NA, "nsoil_pars": NS, "npavement_subsurface_pars": 2}
    noetig = set()
    for n, (_, _, d) in SPEZ_PARS.items():
        if n in f:
            noetig |= set(d) - {"y", "x", "zsoil"}
    if "building_fraction" in f:
        noetig |= {"building_surface_type", "building_general_par"}
    for d in sorted(noetig):                            # Dimensionsnamen wie in usm_init / netcdf_data_input
        nc.createDimension(d, dims[d])
        v = nc.createVariable(d, "i4", (d,)); v[:] = np.arange(dims[d])
    if any(n in f for n in ("soil_pars", "pavement_subsurface_pars")):
        nc.createDimension("zsoil", NZ_SOIL)
        v = nc.createVariable("zsoil", "f4", ("zsoil",)); v.units = "m"; v.positive = "down"
        v[:] = np.cumsum(DZ_SOIL) - np.array(DZ_SOIL) / 2
    spez = {"zt": ("f4", FILL_F, ("y", "x")), "building_id": ("i4", FILL_I4, ("y", "x")),
            "buildings_2d": ("f4", FILL_F, ("y", "x")), "building_type": ("i1", FILL_I1, ("y", "x")),
            "pavement_type": ("i1", FILL_I1, ("y", "x")), "vegetation_type": ("i1", FILL_I1, ("y", "x")),
            "water_type": ("i1", FILL_I1, ("y", "x")), "soil_type": ("i1", FILL_I1, ("y", "x")),
            "surface_fraction": ("f4", FILL_F, ("nsurface_fraction", "y", "x")),
            "lad": ("f4", FILL_F, ("zlad", "y", "x")), "bad": ("f4", FILL_F, ("zlad", "y", "x")),
            "building_fraction": ("f4", FILL_F, ("building_surface_type", "y", "x")),
            "building_general_pars": ("f4", FILL_F, ("building_general_par", "y", "x"))}
    spez.update(SPEZ_PARS)
    for n, (typ, fill, dims) in spez.items():
        if n not in f:
            continue
        v = nc.createVariable(n, typ, dims, fill_value=fill); v.units = "1"
        if n in ("buildings_2d", "zt"):
            v.units = "m"
        if n in ("lad", "bad"):
            v.units = "m2 m-3"
        if n in ("buildings_2d", "soil_type"):
            v.lod = np.int32(1)
        if n == "soil_pars":
            v.lod = np.int32(2)
        v[:] = f[n]
    nc.close()


def rauigkeit_begrenzt(felder: dict, dz: float, namen: dict | None = None) -> list[dict]:
    """Natürliche Flächen, deren Rauigkeit PALM mit allow_roughness_limitation begrenzt.

    PALM (land_surface_model_mod.f90, lsm_init, Zeile 3868–3913) prüft je Fläche z0 >= 0,5 · z_mo und
    z0h, z0q >= z_mo, mit z_mo = Abstand der ersten Gitterebene von der Oberfläche (dz/2 für waagrechte
    Flächen). Ohne allow_roughness_limitation bricht PALM ab (LSM0048), mit setzt es z0 bzw. z0h, z0q auf
    0,5 · z_mo. Hier dieselbe Prüfung vorab für vegetation_type (Vorgaben VEG_Z0, Überschreibungen in
    vegetation_pars), damit jede Begrenzung im Fall steht (namen: vegetation_type -> Text).
    Senkrechte natürliche Flächen an Geländestufen (z_mo = dx/2) sind nicht erfasst.
    """
    z_mo = 0.5 * dz
    veg = np.asarray(felder["vegetation_type"])
    z0 = np.full(veg.shape, np.nan)
    z0h = np.full(veg.shape, np.nan)
    for t, (a, b) in VEG_Z0.items():
        z0[veg == t], z0h[veg == t] = a, b
    vp = felder.get("vegetation_pars")
    if vp is not None:
        o = np.asarray(vp[V_Z0])
        m = (o != FILL_F) & (veg > 0)
        z0[m] = o[m]
    zu_gross = (z0 >= 0.5 * z_mo) | (z0h >= z_mo)
    aus = []
    for t in sorted({int(v) for v in veg[zu_gross]}):
        for w in sorted({float(v) for v in z0[zu_gross & (veg == t)]}):
            sel = zu_gross & (veg == t) & (z0 == w)
            aus.append({"vegetation_type": t, "name": (namen or {}).get(t, f"vegetation_type {t}"),
                        "zellen": int(sel.sum()), "z0_m": round(w, 4), "z0_palm_m": round(min(w, 0.5 * z_mo), 4),
                        "z0h_m": round(float(np.nanmax(z0h[sel])), 5),
                        "z0h_palm_m": round(min(float(np.nanmax(z0h[sel])), 0.5 * z_mo)
                                            if float(np.nanmax(z0h[sel])) >= z_mo else float(np.nanmax(z0h[sel])), 5),
                        "grenze_m": round(0.5 * z_mo, 4)})
    return aus


def rauigkeit_text(b: dict, dz: float) -> str:
    """Ein Satz für Log, Fall und Oberfläche."""
    gleich = " (Wert bleibt gleich; PALM prüft mit >=)" if b["z0_palm_m"] == b["z0_m"] else ""
    return (f"PALM begrenzt die Rauigkeit: {b['name']} (vegetation_type {b['vegetation_type']}), {b['zellen']} Zellen, "
            f"z0 {b['z0_m']} -> {b['z0_palm_m']} m{gleich}; Grenze 0,5 · z_mo = {b['grenze_m']} m bei dz {dz:g} m "
            "(allow_roughness_limitation)")



def rauigkeit_meldung(b: dict, dz: float) -> Meldung:
    code = "roughness_limited_unchanged" if b["z0_palm_m"] == b["z0_m"] else "roughness_limited"
    return Meldung(f"msg.case_build.{code}", rauigkeit_text(b, dz),
                  vegetation_type=int(b["vegetation_type"]), cell_count=int(b["zellen"]),
                  z0_m=b["z0_m"], z0_palm_m=b["z0_palm_m"], limit_m=b["grenze_m"], dz_m=float(dz))


def fallanpassungen(fall: dict) -> list[dict]:
    """Modellanpassungen lesen. Alttexte nur bei eindeutiger Rekonstruktion zuordnen."""
    from collections import Counter

    alt = fall.get("palm_anpassungen") or []
    if not any(isinstance(e, str) for e in alt):
        return alt
    treiber = (fall.get("puffer") or {}).get("treiber") or {}
    dz = (fall.get("gitter") or {}).get("dz")
    rauigkeiten = treiber.get("rauigkeit_begrenzt") or []
    daecher = (treiber.get("paket_materialien") or {}).get("gruendach_unterbau") or []
    rekonstruiert = {}
    for eintraege, schluessel, umwandeln in (
        (rauigkeiten if dz is not None else [], "vegetation_type", lambda b: rauigkeit_meldung(b, dz)),
        (daecher, "satz", gruendach_meldung),
    ):
        vorkommen = Counter(e.get(schluessel) for e in eintraege if isinstance(e, dict))
        for e in eintraege:
            if isinstance(e, dict) and vorkommen[e.get(schluessel)] == 1:
                try:
                    meldung = umwandeln(e)
                except (KeyError, ValueError, TypeError):
                    continue
                rekonstruiert[str(meldung)] = meldung.objekt()
    return [rekonstruiert.get(e, {"code": "legacy_text", "text": {"de": e}}) if isinstance(e, str) else e
            for e in alt]
