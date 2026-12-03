"""Reine Laufmetadaten: keine Rechenparameter und keine Änderungen an Bestandsfällen."""
from __future__ import annotations

import re

from .meldungen import Meldung

TEXTLAENGE_MAX = 80
TAGS_MAX = 20


def _text(wert, feld):
    deutsch = {"purpose": "Zweck", "tag": "Tag"}[feld]
    if not isinstance(wert, str) or not 1 <= len(wert.strip()) <= TEXTLAENGE_MAX:
        raise Meldung("msg.case_recipe.run_label_text_length", f"{deutsch}: 1–{TEXTLAENGE_MAX} Zeichen erforderlich",
                      field=feld, max_length=TEXTLAENGE_MAX)
    if re.search(r"[\x00-\x1f\x7f<>]", wert):
        raise Meldung("msg.case_recipe.run_label_text_invalid", f"{deutsch}: keine Steuerzeichen oder HTML", field=feld)
    return " ".join(wert.strip().split())


def pruefen(zweck=None, tags=None):
    """Freie Kategorien zulassen, Umfang begrenzen; None bedeutet automatisch."""
    zweck = None if zweck is None else _text(zweck, "purpose")
    if tags is not None:
        if not isinstance(tags, list) or len(tags) > TAGS_MAX:
            raise Meldung("msg.case_recipe.run_label_too_many_tags", f"Tags: Liste mit höchstens {TAGS_MAX} Einträgen",
                          max_count=TAGS_MAX)
        tags = list(dict.fromkeys(_text(t, "tag").casefold() for t in tags))
    return zweck, tags


def erstellen(domain, *, zweck=None, tags=None, szenario=None, ensemble=0, typen=()):
    zweck, tags = pruefen(zweck, tags)
    automatisch = {"zweck": zweck is None, "tags": tags is None}
    if zweck is None:
        zweck = "Streuungsanalyse" if ensemble else "Maßnahmenvergleich" if szenario and szenario != "ist" else "Bezugsfall"
    if tags is None:
        namen = {"baum": "bäume", "palm_baum": "bäume", "belag": "beläge",
                 "dachgruen": "dachbegrünung", "fassadengruen": "fassadenbegrünung"}
        tags = list(dict.fromkeys(namen.get(t, t) for t in typen))
        if ensemble:
            tags.append("les-streuung")
        if not tags:
            tags = ["istzustand" if szenario == "ist" else "prüffall"]
        _, tags = pruefen(tags=tags)
    return {"version": 1, "domain": domain, "zweck": zweck, "tags": tags,
            "quelle": "hinterlegt", "automatisch": automatisch}


def lesen(d):
    """Eingefrorene Kennzeichnung prüfen, ohne sie neu zu klassifizieren."""
    if not isinstance(d, dict) or d.get("version") != 1 or not isinstance(d.get("domain"), str):
        raise Meldung("msg.case_recipe.run_label_invalid", "Ungültige Laufkennzeichnung")
    if d.get("zweck") is None or d.get("tags") is None:
        raise Meldung("msg.case_recipe.run_label_incomplete", "Laufkennzeichnung ohne Zweck oder Tags")
    zweck, tags = pruefen(d["zweck"], d["tags"])
    return {**d, "zweck": zweck, "tags": tags, "quelle": "hinterlegt"}
