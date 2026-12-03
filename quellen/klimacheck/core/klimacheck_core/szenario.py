"""Szenario = Ist-Standort + geordnete Liste von Maßnahmen.

Ein Szenario verändert nie das Standortpaket. Es wird beim Fallbau auf den
geladenen (und auf das dynamische Gebiet zugeschnittenen) Standort angewendet.
Alle Lagen in Metern im Paket-CRS.

Maßnahmen (dict, Schlüssel "typ"):

  belag           material (Name aus dem Materialkatalog) und entweder
                  kreis = [x, y, r], rechteck = [x0, y0, x1, y1] (achsparallel im CRS),
                  viereck = [[x, y] × 4] (konvex, z. B. ein Rechteck im gedrehten Gitter) oder
                  polygon = [[x, y], …] (mindestens 3 Ecken, auch konkav, ohne Selbstüberschneidung).
                  Betroffen sind Zellen, deren Mittelpunkt innen liegt.
                  Gebäudezellen bleiben unverändert und werden gezählt.
                  Herkunft der geänderten Zellen: 1 (festgelegt), denn der
                  Planwert ist vorgegeben und nicht aus einem Fallback.
  baum            x, y, hoehe, kronenansatz, kronenradius, dichte, optional art.
                  Alle Maße Pflicht; Stamm nicht auf einem Gebäude.
  baum_entfernen  x, y; entfernt den nächsten Baum innerhalb von
                  max(1 m, Zellgröße).
  vegetation_zellen
                  Zellvegetation mit Pinsel (Stufe 1, Legacy-Logik): art = "baum" |
                  "hecke" | "keine", hoehe (bei baum/hecke), kreis oder rechteck.
                  Gebäudezellen bleiben unverändert; der Belag darunter bleibt.
  palm_baum       Stufe 3: gattung (wie palm_csd tree_defaults), x, y, optional hoehe,
                  kronendurchmesser, stammdurchmesser [m], lai, form (1–6). Fehlendes
                  ergänzt palm_baum.aufgeloest (Baumbibliothek, sonst palm_csd-Vorgabe).
                  Stamm nicht auf einem Gebäude.
  palm_baum_entfernen
                  x, y; entfernt den nächsten PALM-Baum innerhalb von 2 m.
  fassadengruen   Fassadenbegrünung der Gebäude in kreis oder rechteck: anteil (0–1, Anteil
                  der Wandfläche; höchstens 1 − Fensteranteil des Gebäudetyps, geprüft im
                  PALM-Treiber), geschoss = "eg" | "og" | "beide". Nur Gebäudezellen.
  dachgruen       Dachbegrünung in kreis oder rechteck: anteil (0–1), art = "extensiv" |
                  "intensiv". Nur Gebäudezellen. anteil 0 entfernt die Begrünung.
  gebaeude        Neubau auf einer Fläche (rechteck, viereck oder polygon): hoehe [m], optional
                  gebaeudetyp (PALM building_type 1–6, urban_surface_mod.f90 building_type_name;
                  sonst Katalogvorgabe), wand und dach (Code eines Gebäudesatzes aus den
                  Paket-Materialien; 0 oder fehlend = Vorgabe des Gebäudetyps). Alle Zellen der
                  Fläche werden Gebäude (auch bestehende: dann neue Höhe); Zellvegetation, Begrünung
                  und Bäume mit Stamm in der Fläche entfallen und werden berichtet.
  abriss          Gebäudezellen in der Fläche werden Boden mit material (Name aus dem Katalog).
  gebaeude_aendern
                  x, y: das ganze zusammenhängende Gebäude an dieser Stelle (4er-Nachbarschaft wie
                  building_id) bekommt die angegebenen Werte: hoehe, gebaeudetyp, wand, dach (je optional,
                  mindestens einer).

Welche Stufe eine Maßnahme nutzt, ist Sache der Bearbeitung; die Übersetzung nach
PALM für alle Stufen macht vegetation.lad_feld.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from .meldungen import Meldung
from .standort import Baum, Standort, modell_zu_welt, welt_zu_modell

TYPEN = ("belag", "baum", "baum_entfernen", "vegetation_zellen", "palm_baum", "palm_baum_entfernen",
         "fassadengruen", "dachgruen", "gebaeude", "abriss", "gebaeude_aendern")
GEBAEUDETYPEN = range(1, 7)                     # PALM building_type 1–6 (7 = Brücke, nicht als Gebäude)
HOEHE_MAX = 300.0
GESCHOSSE = ("eg", "og", "beide")
DACHARTEN = {"intensiv": 1, "extensiv": 2}      # PALM green_type_roof (urban_surface_mod.f90, Z. 2104–2124)
VEG_ARTEN = {"keine": 0, "baum": 1, "hecke": 2}
FORMEN = ("kreis", "rechteck", "viereck", "polygon")

# Öffentliche Meldungsparameter für die unveränderten 1.0-Szenariodateien.
MASSNAHMENCODES = {
    "belag": "pavement", "baum": "tree", "baum_entfernen": "remove_tree",
    "vegetation_zellen": "paint_vegetation", "palm_baum": "palm_tree",
    "palm_baum_entfernen": "remove_palm_tree", "fassadengruen": "green_facade",
    "dachgruen": "green_roof", "gebaeude": "new_building", "abriss": "demolition",
    "gebaeude_aendern": "modify_building",
}
FLAECHENCODES = {"kreis": "circle", "rechteck": "rectangle", "viereck": "quadrilateral", "polygon": "polygon"}
PALMBAUMFELDER = {
    "gattung": "palm_csd_default_species", "x": "x", "y": "y", "hoehe": "height_m",
    "kronendurchmesser": "crown_diameter_m", "stammdurchmesser": "trunk_diameter_m", "lai": "lai",
}
BAUMFELDER = {"x": "x", "y": "y", "hoehe": "height_m", "kronenansatz": "crown_base_height_m",
              "kronenradius": "crown_radius_m", "dichte": "density"}
GEBAEUDEFELDER = {"wand": "building.wall_record_id", "dach": "building.roof_record_id"}
DICHTECODES = {"licht": "light", "mittel": "medium", "dicht": "dense"}


def _flaeche(m: dict, formen=FORMEN) -> None:
    if sum(k in m for k in FORMEN) != 1 or not any(k in m for k in formen):
        raise Meldung("msg.scenario.intervention_area_one_of", f"{m['typ']} braucht genau eines von {', '.join(formen)}",
                              intervention_kind=MASSNAHMENCODES[m["typ"]], allowed=[FLAECHENCODES[k] for k in formen])
    if "polygon" in m and (len(m["polygon"]) < 3 or any(len(p) != 2 for p in m["polygon"])):
        raise Meldung("msg.scenario.polygon_invalid", "polygon = [[x, y], …] mit mindestens 3 Ecken",
                              min_vertices=3)
    if "viereck" in m and (len(m["viereck"]) != 4 or any(len(p) != 2 for p in m["viereck"])):
        raise Meldung("msg.scenario.quadrilateral_invalid", "viereck = [[x, y], [x, y], [x, y], [x, y]]")
    if "kreis" in m and (len(m["kreis"]) != 3 or m["kreis"][2] <= 0):
        raise Meldung("msg.scenario.circle_invalid", "kreis = [x, y, r] mit r > 0")
    if "rechteck" in m and (len(m["rechteck"]) != 4 or m["rechteck"][0] >= m["rechteck"][2]
                            or m["rechteck"][1] >= m["rechteck"][3]):
        raise Meldung("msg.scenario.rectangle_invalid", "rechteck = [x0, y0, x1, y1] mit x0 < x1, y0 < y1")


def _maske(m: dict, X, Y):
    if "kreis" in m:
        x, y, r = m["kreis"]
        return (X - x) ** 2 + (Y - y) ** 2 <= r ** 2
    if "viereck" in m:                                  # konvex: alle Kreuzprodukte gleiches Vorzeichen
        p = np.asarray(m["viereck"], float)
        k = [(p[(i + 1) % 4, 0] - p[i, 0]) * (Y - p[i, 1]) - (p[(i + 1) % 4, 1] - p[i, 1]) * (X - p[i, 0])
             for i in range(4)]
        return np.all([a >= 0 for a in k], axis=0) | np.all([a <= 0 for a in k], axis=0)
    if "polygon" in m:                                  # Strahlverfahren (gerade Zahl Schnitte = außen)
        p = np.asarray(m["polygon"], float)
        innen = np.zeros(np.shape(X), bool)
        for (xa, ya), (xb, yb) in zip(p, np.roll(p, -1, axis=0)):
            quert = (ya > Y) != (yb > Y)
            with np.errstate(divide="ignore", invalid="ignore"):
                xs = xa + (Y - ya) * (xb - xa) / (yb - ya)
            innen ^= quert & (X < xs)
        return innen
    x0, y0, x1, y1 = m["rechteck"]
    return (X >= x0) & (X < x1) & (Y >= y0) & (Y < y1)


def _zellmitten(s: Standort):
    """Weltkoordinaten der Zellmitten [Zeile, Spalte], Zeile 0 = Modell-Nordrand (auch bei gedrehtem Gitter)."""
    ny, nx = s.form
    u = (np.arange(nx) + 0.5) * s.zelle
    v = (np.arange(ny)[::-1] + 0.5) * s.zelle
    U, V = np.meshgrid(u, v)
    return modell_zu_welt(s, U, V)


def _zelle(s: Standort, x: float, y: float) -> tuple[int, int]:
    """Weltpunkt -> (Zeile, Spalte) im Modellgitter; auch außerhalb, Zeile 0 = Modell-Nord."""
    u, v = welt_zu_modell(s, x, y)
    return s.form[0] - 1 - int(np.floor(v / s.zelle)), int(np.floor(u / s.zelle))


def _code(katalog: dict, name: str) -> int:
    for c, m in katalog["materialien"].items():
        if m["name"] == name:
            return int(c)
    raise Meldung("msg.scenario.material_not_in_catalog", f"Material {name!r} nicht im Katalog {katalog['katalog_version']}",
                              material=name, catalog_version=katalog["katalog_version"])


def pruefe_massnahme(m: dict, katalog: dict) -> None:
    typ = m.get("typ")
    if typ not in TYPEN:
        raise Meldung("msg.scenario.intervention_kind_unknown", f"Unbekannte Maßnahme {typ!r}; erlaubt: {TYPEN}",
                              intervention_kind=typ, allowed=list(MASSNAHMENCODES.values()))
    if typ == "belag":
        _code(katalog, m.get("material"))
        _flaeche(m)
    elif typ == "vegetation_zellen":
        _flaeche(m)
        if m.get("art") not in VEG_ARTEN:
            raise Meldung("msg.common.value_not_allowed", f"vegetation_zellen: art {m.get('art')!r}; erlaubt {list(VEG_ARTEN)}",
                              field="paint_vegetation.vegetation_kind", value=m.get("art"), allowed=["tree", "hedge", "none"])
        if m["art"] != "keine" and not (m.get("hoehe") or 0) > 0:
            raise Meldung("msg.common.must_be_positive", "vegetation_zellen: hoehe > 0 nötig",
                              field="paint_vegetation.height_m")
    elif typ in ("fassadengruen", "dachgruen"):
        _flaeche(m)
        a = m.get("anteil")
        if a is None or not 0 <= float(a) <= 1:
            raise Meldung("msg.common.out_of_range", f"{typ}: anteil 0 bis 1",
                              field=f"{MASSNAHMENCODES[typ]}.fraction", min=0, max=1)
        if typ == "fassadengruen" and m.get("geschoss", "beide") not in GESCHOSSE:
            raise Meldung("msg.common.value_not_allowed", f"fassadengruen: geschoss {m.get('geschoss')!r}; erlaubt {GESCHOSSE}",
                              field="green_facade.floor", value=m.get("geschoss"), allowed=["ground", "upper", "both"])
        if typ == "dachgruen" and m.get("art", "extensiv") not in DACHARTEN:
            raise Meldung("msg.common.value_not_allowed", f"dachgruen: art {m.get('art')!r}; erlaubt {list(DACHARTEN)}",
                              field="green_roof.green_roof_kind", value=m.get("art"), allowed=["extensive", "intensive"])
    elif typ in ("gebaeude", "abriss"):
        _flaeche(m, ("rechteck", "viereck", "polygon"))
        if typ == "abriss":
            _code(katalog, m.get("material"))
        else:
            _gebaeudewerte(m, pflicht_hoehe=True)
    elif typ == "gebaeude_aendern":
        if m.get("x") is None or m.get("y") is None:
            raise Meldung("msg.scenario.position_required", "gebaeude_aendern: x und y nötig",
                              intervention_kind=MASSNAHMENCODES[typ])
        if not any(m.get(k) is not None for k in ("hoehe", "gebaeudetyp", "wand", "dach")):
            raise Meldung("msg.scenario.modify_building_nothing_set", "gebaeude_aendern: mindestens eines von hoehe, gebaeudetyp, wand, dach")
        _gebaeudewerte(m, pflicht_hoehe=False)
    elif typ == "palm_baum":
        for k in ("gattung", "x", "y"):
            if m.get(k) is None:
                raise Meldung("msg.common.field_required", f"palm_baum: {k} fehlt",
                              field=f"palm_tree.{PALMBAUMFELDER[k]}")
        for k in ("hoehe", "kronendurchmesser", "stammdurchmesser", "lai"):
            if m.get(k) is not None and not float(m[k]) > 0:
                raise Meldung("msg.common.must_be_positive", f"palm_baum: {k} muss > 0 sein",
                              field=f"palm_tree.{PALMBAUMFELDER[k]}")
        if m.get("form") is not None and int(m["form"]) not in range(1, 7):
            raise Meldung("msg.common.out_of_range", "palm_baum: form 1–6",
                              field="palm_tree.shape", min=1, max=6)
        from .palm_baum import aufgeloest
        aufgeloest(m)                                   # prüft die Gattung gegen palm_csd
    elif typ == "baum":
        for k in ("x", "y", "hoehe", "kronenansatz", "kronenradius", "dichte"):
            if m.get(k) is None:
                raise Meldung("msg.common.field_required", f"baum: {k} fehlt",
                              field=f"tree.{BAUMFELDER[k]}")
        if not 0 <= m["kronenansatz"] < m["hoehe"] or m["kronenradius"] <= 0:
            raise Meldung("msg.scenario.tree_dimensions_invalid", "baum: 0 <= kronenansatz < hoehe und kronenradius > 0")
        dichten = set(katalog["kronendichte_lad_m2_m3"]) - {"hinweis"}
        if m["dichte"] not in dichten:
            raise Meldung("msg.common.value_not_allowed", f"baum: Dichteklasse {m['dichte']!r} unbekannt ({sorted(dichten)})",
                              field="tree.density", value=m["dichte"], allowed=[DICHTECODES.get(d, d) for d in sorted(dichten)])
    else:
        if m.get("x") is None or m.get("y") is None:
            raise Meldung("msg.scenario.position_required", f"{typ}: x und y nötig",
                              intervention_kind=MASSNAHMENCODES[typ])


def _gebaeudewerte(m: dict, pflicht_hoehe: bool) -> None:
    h = m.get("hoehe")
    if (h is None and pflicht_hoehe) or (h is not None and not 0 < float(h) <= HOEHE_MAX):
        raise Meldung("msg.scenario.building_height_out_of_range", f"{m['typ']}: hoehe über 0 bis {HOEHE_MAX:g} m",
                              max_m=HOEHE_MAX)
    if m.get("gebaeudetyp") is not None and int(m["gebaeudetyp"]) not in GEBAEUDETYPEN:
        raise Meldung("msg.common.out_of_range", f"{m['typ']}: gebaeudetyp 1–6 (PALM building_type)",
                              field="building.palm_building_type", min=GEBAEUDETYPEN.start, max=GEBAEUDETYPEN.stop - 1)
    for k in ("wand", "dach"):
        if m.get(k) is not None and int(m[k]) < 0:
            raise Meldung("msg.scenario.material_code_invalid", f"{m['typ']}: {k} ist ein Materialcode >= 0",
                              field=GEBAEUDEFELDER[k])


def _gebaeude_setzen(s: Standort, felder: dict, sel, m: dict, katalog: dict) -> None:
    """Gebäudewerte auf die Zellen sel schreiben (felder: Arbeitskopien, werden angelegt, wenn nötig)."""
    saetze = {int(c) for c in ((s.materialien or {}).get("gebaeude") or {})}
    for k in ("wand", "dach"):
        c = m.get(k)
        if c is not None and int(c) > 0 and int(c) not in saetze:
            raise Meldung("msg.scenario.building_set_unknown", f"{m['typ']}: {k} = {c} ist kein Gebäudesatz dieses Standorts ({sorted(saetze) or 'keine'})",
                              field=GEBAEUDEFELDER[k], code=int(c), allowed=sorted(saetze))
    if m.get("hoehe") is not None:
        felder["hoehe"][sel] = float(m["hoehe"])
    if felder["typ"] is None:
        felder["typ"] = np.where(s.gebaeude_hoehe > 0, katalog["gebaeude"]["palm_building_type"], 0).astype(int)
    if m.get("gebaeudetyp") is not None:
        felder["typ"][sel] = int(m["gebaeudetyp"])
    elif m["typ"] == "gebaeude":
        felder["typ"][sel] = np.where(felder["typ"][sel] > 0, felder["typ"][sel], katalog["gebaeude"]["palm_building_type"])
    for k, n in (("wand", "wand_code"), ("dach", "dach_code")):
        if m.get(k) is not None or (m["typ"] == "gebaeude" and felder[n] is not None):
            if felder[n] is None:
                felder[n] = np.zeros(s.form, int)
            felder[n][sel] = int(m.get(k) or 0)


def anwenden(s: Standort, massnahmen: list[dict], katalog: dict) -> tuple[Standort, dict]:
    """Neuer Standort mit allen Maßnahmen in Reihenfolge, plus Bericht je Maßnahme."""
    if s.kronen_lad is not None and any(
        m["typ"] in ("baum", "baum_entfernen", "palm_baum", "palm_baum_entfernen", "vegetation_zellen")
        for m in massnahmen
    ):
        raise ValueError("Vegetationsmaßnahmen benötigen eine neue aufgelöste LAD für dieses Szenario")
    boden, herkunft = s.boden_code.copy(), s.herkunft.copy()
    vt = None if s.veg_typ is None else s.veg_typ.copy()
    vh = None if s.veg_hoehe is None else s.veg_hoehe.copy()
    pflanzen = [dict(p) for p in s.pflanzen]
    baeume = [Baum(**vars(b)) for b in s.baeume]
    gruen = {n: (None if getattr(s, n) is None else getattr(s, n).copy())
             for n in ("gruen_eg", "gruen_og", "gruen_dach", "gruen_dach_art")}
    gf = {"hoehe": s.gebaeude_hoehe.copy(), "typ": None if s.gebaeude_typ is None else s.gebaeude_typ.copy(),
          "wand_code": None if s.wand_code is None else s.wand_code.copy(),
          "dach_code": None if s.dach_code is None else s.dach_code.copy()}
    geb = gf["hoehe"] > 0
    X, Y = _zellmitten(s)
    bericht = []
    for i, m in enumerate(massnahmen):
        pruefe_massnahme(m, katalog)
        if m["typ"] == "belag":
            innen = _maske(m, X, Y)
            sel = innen & ~geb
            boden[sel] = _code(katalog, m["material"])
            herkunft[sel] = 1
            bericht.append({"nr": i, "typ": "belag", "zellen": int(sel.sum()),
                            "gebaeudezellen_ausgelassen": int((innen & geb).sum())})
        elif m["typ"] == "vegetation_zellen":
            innen = _maske(m, X, Y)
            sel = innen & ~geb
            if vt is None:
                vt, vh = np.zeros(s.form, int), np.zeros(s.form)
            vt[sel] = VEG_ARTEN[m["art"]]
            vh[sel] = float(m.get("hoehe") or 0.0) if m["art"] != "keine" else 0.0
            bericht.append({"nr": i, "typ": "vegetation_zellen", "zellen": int(sel.sum()),
                            "gebaeudezellen_ausgelassen": int((innen & geb).sum())})
        elif m["typ"] in ("fassadengruen", "dachgruen"):
            sel = _maske(m, X, Y) & geb
            if not sel.any():
                raise Meldung("msg.scenario.intervention_hits_no_building", f"Maßnahme {i}: {m['typ']} trifft kein Gebäude",
                              index=i + 1, intervention_kind=MASSNAHMENCODES[m["typ"]])
            ziele = ({"eg": ["gruen_eg"], "og": ["gruen_og"], "beide": ["gruen_eg", "gruen_og"]}[m.get("geschoss", "beide")]
                     if m["typ"] == "fassadengruen" else ["gruen_dach"])
            for n in ziele:
                if gruen[n] is None:
                    gruen[n] = np.zeros(s.form)
                gruen[n][sel] = float(m["anteil"])
            if m["typ"] == "dachgruen":
                if gruen["gruen_dach_art"] is None:
                    gruen["gruen_dach_art"] = np.zeros(s.form, int)
                gruen["gruen_dach_art"][sel] = DACHARTEN[m.get("art", "extensiv")] if float(m["anteil"]) > 0 else 0
            bericht.append({"nr": i, "typ": m["typ"], "gebaeudezellen": int(sel.sum()), "anteil": float(m["anteil"])})
        elif m["typ"] == "gebaeude":
            sel = _maske(m, X, Y)
            if not sel.any():
                raise Meldung("msg.scenario.new_building_no_cell", f"Maßnahme {i}: Neubau trifft keine Zelle (Fläche kleiner als eine Zelle?)",
                              index=i + 1)
            neu = sel & ~geb
            _gebaeude_setzen(s, gf, sel, m, katalog)
            boden[sel] = 0
            herkunft[sel] = 1
            if vt is not None:
                vt[sel], vh[sel] = 0, 0.0
            for n in ("gruen_eg", "gruen_og", "gruen_dach", "gruen_dach_art"):
                if gruen[n] is not None:
                    gruen[n][neu] = 0
            drin = lambda x, y: (lambda z: 0 <= z[0] < s.form[0] and 0 <= z[1] < s.form[1] and sel[z])(_zelle(s, x, y))
            weg_b = [b for b in baeume if drin(b.x, b.y)]
            weg_p = [p for p in pflanzen if drin(p["x"], p["y"])]
            baeume = [b for b in baeume if b not in weg_b]
            pflanzen = [p for p in pflanzen if p not in weg_p]
            geb = gf["hoehe"] > 0
            bericht.append({"nr": i, "typ": "gebaeude", "zellen": int(sel.sum()), "davon_neu": int(neu.sum()),
                            "hoehe": float(m["hoehe"]), "baeume_entfernt": len(weg_b) + len(weg_p)})
        elif m["typ"] == "abriss":
            sel = _maske(m, X, Y) & geb
            if not sel.any():
                raise Meldung("msg.scenario.intervention_hits_no_building", f"Maßnahme {i}: Abriss trifft kein Gebäude",
                              index=i + 1, intervention_kind="demolition")
            gf["hoehe"][sel] = 0.0
            for n in ("typ", "wand_code", "dach_code"):
                if gf[n] is not None:
                    gf[n][sel] = 0
            for n in ("gruen_eg", "gruen_og", "gruen_dach", "gruen_dach_art"):
                if gruen[n] is not None:
                    gruen[n][sel] = 0
            boden[sel] = _code(katalog, m["material"])
            herkunft[sel] = 1
            geb = gf["hoehe"] > 0
            bericht.append({"nr": i, "typ": "abriss", "zellen": int(sel.sum()), "material": m["material"]})
        elif m["typ"] == "gebaeude_aendern":
            ze, sp = _zelle(s, m["x"], m["y"])
            if not (0 <= ze < s.form[0] and 0 <= sp < s.form[1]) or not geb[ze, sp]:
                raise Meldung("msg.scenario.no_building_at_point", f"Maßnahme {i}: an dieser Stelle steht kein Gebäude",
                              index=i + 1)
            from .palm_treiber import gebaeude_ids
            ids = gebaeude_ids(geb)
            sel = ids == ids[ze, sp]
            _gebaeude_setzen(s, gf, sel, m, katalog)
            herkunft[sel] = 1
            bericht.append({"nr": i, "typ": "gebaeude_aendern", "zellen": int(sel.sum()),
                            **{k: m[k] for k in ("hoehe", "gebaeudetyp", "wand", "dach") if m.get(k) is not None}})
        elif m["typ"] in ("baum", "palm_baum"):
            ze, sp = _zelle(s, m["x"], m["y"])
            if not (0 <= ze < s.form[0] and 0 <= sp < s.form[1]):
                raise Meldung("msg.scenario.tree_outside_domain", f"Maßnahme {i}: Baum außerhalb des Gebiets",
                              index=i + 1)
            if geb[ze, sp]:
                raise Meldung("msg.scenario.tree_on_building", f"Maßnahme {i}: Baumstamm steht auf einem Gebäude",
                              index=i + 1)
            if m["typ"] == "palm_baum":
                neu = {k: m[k] for k in ("gattung", "hoehe", "kronendurchmesser", "stammdurchmesser", "lai", "form")
                       if m.get(k) is not None}
                pflanzen.append(dict(neu, x=float(m["x"]), y=float(m["y"]), herkunft="Szenario: geplant"))
                bericht.append({"nr": i, "typ": "palm_baum", "gattung": m["gattung"]})
                continue
            baeume.append(Baum(float(m["x"]), float(m["y"]), float(m["hoehe"]), float(m["kronenansatz"]),
                               float(m["kronenradius"]), m["dichte"],
                               "Szenario: geplant" + (f" ({m['art']})" if m.get("art") else "")))
            bericht.append({"nr": i, "typ": "baum"})
        elif m["typ"] == "palm_baum_entfernen":
            # Treffer: Klick innerhalb der gezeichneten Krone (Radius aus palm_baum.aufgeloest wie in der Karte),
            # mindestens 2 m um den Stamm; bei mehreren Treffern der nächste Stamm.
            from .palm_baum import aufgeloest
            d = [np.hypot(p["x"] - m["x"], p["y"] - m["y"]) for p in pflanzen]
            treffer = [j for j, p in enumerate(pflanzen) if d[j] <= max(2.0, aufgeloest(p)[0]["kronendurchmesser"] / 2)]
            if not treffer:
                raise Meldung("msg.scenario.no_tree_within", f"Maßnahme {i}: kein PALM-Baum innerhalb von 2 m",
                              index=i + 1, radius_m=2, tree_kind="palm_tree")
            weg = pflanzen.pop(min(treffer, key=lambda j: d[j]))
            bericht.append({"nr": i, "typ": "palm_baum_entfernen", "baum": [weg["x"], weg["y"], weg["gattung"]]})
        else:
            if not baeume:
                raise Meldung("msg.scenario.no_tree_present", f"Maßnahme {i}: kein Baum vorhanden",
                              index=i + 1)
            d = [np.hypot(b.x - m["x"], b.y - m["y"]) for b in baeume]
            # Treffer: Klick innerhalb der Krone, mindestens max(1 m, Zellweite) um den Stamm; nächster Stamm zuerst
            treffer = [k for k, b in enumerate(baeume) if d[k] <= max(1.0, s.zelle, b.kronenradius)]
            j = min(treffer, key=lambda k: d[k]) if treffer else int(np.argmin(d))
            if not treffer:
                raise Meldung("msg.scenario.no_tree_within", f"Maßnahme {i}: kein Baum innerhalb von {max(1.0, s.zelle)} m",
                              index=i + 1, radius_m=max(1.0, s.zelle), tree_kind="tree")
            weg = baeume.pop(j)
            bericht.append({"nr": i, "typ": "baum_entfernen", "baum": [weg.x, weg.y, weg.herkunft]})
    return (replace(s, boden_code=boden, herkunft=herkunft, baeume=baeume, veg_typ=vt, veg_hoehe=vh,
                    pflanzen=pflanzen, gebaeude_hoehe=gf["hoehe"], gebaeude_typ=gf["typ"],
                    wand_code=gf["wand_code"], dach_code=gf["dach_code"], **gruen), {"massnahmen": bericht})
