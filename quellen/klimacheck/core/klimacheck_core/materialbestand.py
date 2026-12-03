"""Gemeinsame Materialdatenbank: offener Teil im Repository, ENVI-met-Teil nur lokal.

Der offene Teil (``materialdatenbank.json`` neben diesem Modul) enthält PALM-, SOLWEIG-, Katalog- und
Legacy-Einträge sowie die belegten Projektmaterialien als flache Einträge (``material:``, ``aufbau:``,
``boden:``, ``pflanze_1d:``). Er trägt keine Werte aus einer ENVI-met-Datenbank; ENVI-met-Kennungen
stehen dort nur als Zuordnung (``zuordnungen.envimet_klasse``/``envimet_id``).

Der lokale Teil (``<KC_DATEN>/gemeinsam/envimet/materialdatenbank_envimet.json``, nicht versioniert)
enthält alle ``envimet:*``-Einträge mit den Rohwerten der ENVI-met-Datenbank, die daraus abgeleiteten
Legacy-Reduktionen, die ENVI-met-Regeln und -Quellen. Er dient dem Nachvollzug und der Rückübertragung
nach ENVI-met, nicht der PALM-Parametrisierung.

``laden()`` gibt den offenen Teil zurück, mit ``lokal=True`` beide Teile zusammengeführt. Vorrang bei
der Parametrisierung: PALM vor Literatur-Projektwerten vor anderen Modellfamilien (``VORRANG``); ENVI-met-
Einträge sind nie Parametrisierungsquelle für PALM.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from pathlib import Path

from .meldungen import Meldung

OFFEN = Path(__file__).with_name("materialdatenbank.json")
LOKAL_NAME = "materialdatenbank_envimet.json"
VORRANG = ("palm", "material", "aufbau", "boden", "pflanze_1d", "klimacheck", "pflanze", "solweig", "legacy", "envimet")
LOKALE_REGELN = ("envimet_",)
# Quellen mit ENVI-met-Datenbankinhalt (die Projektlisten selbst sind Projektdateien und bleiben neutral)
ENVI_QUELLEN = re.compile(r"\.edb$|envi_materials\.py$|plant_library/catalog\.json$|material_library/catalog\.json$")


def lokaler_pfad() -> Path:
    """KC_MATERIAL_ENVIMET, sonst <KC_DATEN>/gemeinsam/envimet/materialdatenbank_envimet.json."""
    v = os.environ.get("KC_MATERIAL_ENVIMET")
    if v:
        return Path(v).expanduser()
    from .ablage import wurzel
    return wurzel() / "gemeinsam" / "envimet" / LOKAL_NAME


def _alle_belege(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("belege", "belege_material", "belege_dicke", "weitere_belege") and isinstance(v, list):
                for ev in v:
                    if isinstance(ev, dict):
                        yield ev
            yield from _alle_belege(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _alle_belege(v)


def ist_envimet(ident: str, rec: dict) -> bool:
    """Eintrag gehört in den lokalen Teil: ENVI-met-Rohdaten oder daraus abgeleitet."""
    if ident.startswith("envimet:"):
        return True
    for ev in _alle_belege(rec):
        if str(ev.get("originalquelle", "")).startswith("ENVI-met") or ENVI_QUELLEN.search(str(ev.get("quelle", ""))):
            return True
    for lg in rec.get("schichten", []) or []:
        if str(lg.get("material_ref") or "").startswith("envimet:"):
            return True
    return any(str(v).startswith("envimet:") for v in (rec.get("referenzen") or {}).values())


def _quellen_in(obj) -> set[str]:
    return {str(ev["quelle"]) for ev in _alle_belege(obj) if ev.get("quelle")}


def aufteilen(daten: dict) -> tuple[dict, dict]:
    """Gesamtbestand -> (offen, lokal). Rohwerte der ENVI-met-Datenbank landen nur im lokalen Teil."""
    offen = {k: copy.deepcopy(v) for k, v in daten.items() if k not in ("eintraege", "quellen", "regeln", "abdeckung", "aufbereitung")}
    lokal = {"schema_version": daten["schema_version"], "teil": "lokal_envimet",
             "hinweis": "ENVI-met-Datenbankinhalte; nicht weitergeben, nicht versionieren. Nur Nachvollzug und Rückübertragung."}
    e_off = {k: v for k, v in daten["eintraege"].items() if not ist_envimet(k, v)}
    e_lok = {k: v for k, v in daten["eintraege"].items() if ist_envimet(k, v)}
    r_off = {k: v for k, v in daten["regeln"].items() if not k.startswith(LOKALE_REGELN)}
    r_lok = {k: v for k, v in daten["regeln"].items() if k.startswith(LOKALE_REGELN)}
    q_off = _quellen_in(e_off) | _quellen_in(r_off) | _quellen_in(daten.get("befunde", []))
    q_lok = _quellen_in(e_lok) | _quellen_in(r_lok)
    offen.update(teil="offen", eintraege=dict(sorted(e_off.items())), regeln=r_off,
                 quellen={k: v for k, v in daten["quellen"].items() if k in q_off})
    lokal.update(eintraege=dict(sorted(e_lok.items())), regeln=r_lok,
                 quellen={k: v for k, v in daten["quellen"].items() if k in q_lok or ENVI_QUELLEN.search(k)})
    familien = lambda e: {k.split(":")[0] for k in e}
    offen["abdeckung"] = [c for c in daten["abdeckung"] if not c["komponente"].startswith("ENVI-met")]
    lokal["abdeckung"] = [c for c in daten["abdeckung"] if c["komponente"].startswith("ENVI-met")]
    auf = copy.deepcopy(daten.get("aufbereitung", {}))
    korr = auf.pop("einheitenkorrekturen", [])
    offen["aufbereitung"] = dict(auf, einheitenkorrekturen=[c for c in korr if c["id"] in e_off])
    lokal["aufbereitung"] = dict(auf, einheitenkorrekturen=[c for c in korr if c["id"] in e_lok])
    fehlend = sorted(q_off - set(offen["quellen"]))
    if fehlend:
        raise ValueError(f"Open subset: evidence without a source {fehlend[:5]}")
    if any(ENVI_QUELLEN.search(k) for k in offen["quellen"]):
        raise ValueError("Open subset uses values from an ENVI-met database")
    offen_text = json.dumps(offen, ensure_ascii=False)
    rest = sorted(set(re.findall(r'"(envimet:[A-Z0-9]+:[^"]+)"', offen_text)))
    if rest:
        raise ValueError(f"Open subset references ENVI-met records: {rest[:5]}")
    lokal["offener_teil_sha256"] = hashlib.sha256(_kanonisch(offen)).hexdigest()
    lokal["familien"] = sorted(familien(e_lok))
    return offen, lokal


def zusammenfuehren(offen: dict, lokal: dict | None) -> dict:
    """Offener und lokaler Teil zu einem Bestand (nur zum Nachvollzug; PALM-Parametrisierung bleibt offen)."""
    daten = copy.deepcopy(offen)
    if not lokal:
        return daten
    doppelt = sorted(set(daten["eintraege"]) & set(lokal["eintraege"]))
    if doppelt:
        raise Meldung("msg.case_build.material_db_ids_in_both_parts",
                      f"Kennungen in beiden Teilen: {doppelt[:5]}", ids=doppelt[:5], id_count=len(doppelt))
    daten["eintraege"] = dict(sorted({**daten["eintraege"], **lokal["eintraege"]}.items()))
    daten["quellen"] = {**daten["quellen"], **lokal["quellen"]}
    daten["regeln"] = {**daten["regeln"], **lokal["regeln"]}
    daten["abdeckung"] = daten["abdeckung"] + lokal["abdeckung"]
    auf = daten.setdefault("aufbereitung", {})
    auf["einheitenkorrekturen"] = auf.get("einheitenkorrekturen", []) + lokal.get("aufbereitung", {}).get("einheitenkorrekturen", [])
    daten["teil"] = "offen+lokal_envimet"
    return daten


def _kanonisch(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def laden(lokal: bool | Path = False, pfad: Path | None = None) -> dict:
    """Offener Bestand; lokal=True (oder Pfad) führt den ENVI-met-Teil hinzu, falls vorhanden."""
    offen = json.loads((pfad or OFFEN).read_text(encoding="utf-8"))
    if not lokal:
        return offen
    lp = lokal if isinstance(lokal, Path) else lokaler_pfad()
    if not lp.exists():
        return offen
    return zusammenfuehren(offen, json.loads(lp.read_text(encoding="utf-8")))


def vorrang(ident: str) -> int:
    """Kleiner = höherer Vorrang bei konkurrierenden Definitionen (PALM zuerst, ENVI-met zuletzt)."""
    fam = ident.split(":")[0]
    return VORRANG.index(fam) if fam in VORRANG else len(VORRANG)
