"""Aufträge und Status zwischen Webknoten und Rechenknoten als Dateien (docs/verteilter-betrieb.md, Abschnitt 3).

Der Webknoten legt einen **signierten Auftrag** in ``<wurzel>/neu/`` ab. Ein Rechenknoten übernimmt ihn durch
atomares Umbenennen nach ``<wurzel>/laeuft/<knoten>/`` (wer die Umbenennung gewinnt, hat ihn) und legt ihn am
Ende mit Ergebnis nach ``fertig/`` oder ``fehler/``. Der Rechenknoten schreibt den Status eines Falls nach
``<jobordner>/status.json`` und seinen Herzschlag nach ``<wurzel>/knoten/<knoten>.json``.

Vertrauen: Die Signatur (HMAC-SHA256 mit dem Knotenschlüssel, der nicht auf der gemeinsamen Ablage liegt) belegt,
dass der Auftrag vom gekoppelten Webknoten stammt. Der Rechenknoten führt nur bekannte Auftragsarten aus und
erzeugt die Befehle selbst; Skripte von der Ablage führt er nicht aus.

Nur Standardbibliothek; keine Annahme über Dateisperren im Netz, nur atomares ``os.replace``/``os.rename``.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path

ARTEN = ("paket_bauen", "fall_bauen", "lauf", "batch", "rohpaket", "stoppen")
ORDNER = ("neu", "laeuft", "fertig", "fehler", "knoten")
MAX_ALTER_S = 7 * 24 * 3600          # älter: verworfen (verhindert das Wiedereinspielen alter Aufträge)
HERZSCHLAG_S = 180                    # älter: Knoten gilt als nicht erreichbar
KENNUNG = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class Ungueltig(ValueError):
    """Auftrag unsigniert, falsch signiert, zu alt oder unbekannter Art."""


def jetzt_s() -> int:
    return int(datetime.now(timezone.utc).timestamp())


# ---------------------------------------------------------------- Knotenschlüssel

def schluessel_erzeugen(pfad: Path) -> bytes:
    """Neuen Knotenschlüssel schreiben (nur für den Besitzer lesbar); beim Koppeln auf beide Rechner kopieren."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    s = secrets.token_hex(32)
    tmp = pfad.with_name(pfad.name + ".neu")
    tmp.write_text(s + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)
    return s.encode()


def schluessel_laden(pfad: Path) -> bytes:
    s = pfad.read_text(encoding="utf-8").strip()
    if len(s) < 32:
        raise Ungueltig(f"Knotenschlüssel {pfad} zu kurz")
    return s.encode()


# ---------------------------------------------------------------- Signatur

def _kanonisch(d: dict) -> bytes:
    return json.dumps({k: v for k, v in d.items() if k != "signatur"}, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode()


def signieren(d: dict, schluessel: bytes) -> dict:
    return {**d, "signatur": hmac.new(schluessel, _kanonisch(d), hashlib.sha256).hexdigest()}


def pruefen(d: dict, schluessel: bytes, jetzt: int | None = None, max_alter: int = MAX_ALTER_S) -> dict:
    if not isinstance(d, dict) or not isinstance(d.get("signatur"), str):
        raise Ungueltig("Auftrag ohne Signatur")
    if not hmac.compare_digest(d["signatur"], hmac.new(schluessel, _kanonisch(d), hashlib.sha256).hexdigest()):
        raise Ungueltig("Signatur passt nicht (anderer Knotenschlüssel oder veränderter Auftrag)")
    if d.get("art") not in ARTEN:
        raise Ungueltig(f"Unbekannte Auftragsart {d.get('art')!r}")
    t = jetzt_s() if jetzt is None else jetzt
    if type(d.get("erstellt")) is not int or not t - max_alter <= d["erstellt"] <= t + 300:
        raise Ungueltig("Auftrag zu alt oder mit Zeit in der Zukunft")
    return d


# ---------------------------------------------------------------- Warteschlange

def anlegen(wurzel: Path) -> None:
    for o in ORDNER:
        (wurzel / o).mkdir(parents=True, exist_ok=True)


def _schreiben(pfad: Path, d: dict) -> None:
    tmp = pfad.with_name("." + pfad.name + "." + uuid.uuid4().hex[:8])
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, pfad)


def ablegen(wurzel: Path, art: str, daten: dict, schluessel: bytes, *, erteiler: str,
            jetzt: int | None = None, kennung: str | None = None) -> Path:
    """Auftrag signiert in neu/ ablegen. erteiler: nichtsprechende Kennung (Zugangs-id), kein Name."""
    if art not in ARTEN:
        raise Ungueltig(f"Unbekannte Auftragsart {art!r}")
    anlegen(wurzel)
    t = jetzt_s() if jetzt is None else jetzt
    kennung = uuid.uuid4().hex if kennung is None else kennung
    if not re.fullmatch(r"[a-f0-9]{32}", kennung):
        raise Ungueltig("Auftragskennung ungültig")
    d = signieren({"kennung": kennung, "art": art, "daten": daten, "erstellt": t, "erteiler": erteiler,
                   "format": 1}, schluessel)
    ziel = wurzel / "neu" / f"{t:012d}_{art}_{kennung}.json"
    _schreiben(ziel, d)
    return ziel


def wartend(wurzel: Path) -> list[Path]:
    return sorted(p for p in (wurzel / "neu").glob("*.json") if not p.name.startswith("."))


def uebernehmen(wurzel: Path, knoten: str, schluessel: bytes, arten: tuple[str, ...] = ARTEN,
                jetzt: int | None = None) -> tuple[Path, dict] | None:
    """Ältesten passenden Auftrag übernehmen. Ungültige Aufträge landen begründet in fehler/."""
    if not KENNUNG.fullmatch(knoten) or knoten in (".", ".."):
        raise ValueError("Knotenname ungültig")
    (wurzel / "laeuft" / knoten).mkdir(parents=True, exist_ok=True)
    for p in wartend(wurzel):
        ziel = wurzel / "laeuft" / knoten / p.name
        try:
            os.rename(p, ziel)                       # atomar; verliert ein anderer Knoten, ist p schon weg
        except FileNotFoundError:
            continue
        if any((wurzel / stand / ziel.name).exists() for stand in ("fertig", "fehler")):
            ziel.unlink()
            continue
        try:
            if ziel.is_symlink():
                raise Ungueltig("Auftrag ist ein symbolischer Link")
            d = pruefen(json.loads(ziel.read_text(encoding="utf-8")), schluessel, jetzt)
            erwartet = f'{d["erstellt"]:012d}_{d["art"]}_{d.get("kennung")}.json'
            if erwartet != ziel.name or not re.fullmatch(r"[a-f0-9]{32}", str(d.get("kennung"))):
                raise Ungueltig("Dateiname passt nicht zur signierten Auftragskennung")
        except (ValueError, OSError) as e:
            abschliessen(wurzel, ziel, {"fehler": str(e)}, ok=False, knoten=knoten, auftrag={})
            continue
        if d["art"] not in arten:                    # diese Art führt der Knoten nicht aus: zurücklegen
            os.rename(ziel, wurzel / "neu" / p.name)
            continue
        return ziel, d
    return None


def abschliessen(wurzel: Path, pfad: Path, ergebnis: dict, *, ok: bool, knoten: str,
                 jetzt: int | None = None, auftrag: dict | None = None) -> Path:
    d = json.loads(pfad.read_text(encoding="utf-8")) if auftrag is None else dict(auftrag)
    d["ergebnis"] = {**ergebnis, "knoten": knoten, "beendet": jetzt_s() if jetzt is None else jetzt, "ok": ok}
    ziel = wurzel / ("fertig" if ok else "fehler") / pfad.name
    _schreiben(ziel, d)
    pfad.unlink(missing_ok=True)
    return ziel


def auftrag_status(wurzel: Path, kennung: str) -> dict | None:
    """Wo steht ein Auftrag? {"stand": neu|laeuft|fertig|fehler, "knoten"?, "ergebnis"?}"""
    if not re.fullmatch(r"[a-f0-9]{32}", kennung):
        return None
    for p in (wurzel / "neu").glob(f"*_{kennung}.json"):
        if p.is_file():
            return {"stand": "neu"}
    for p in (wurzel / "laeuft").glob(f"*/*_{kennung}.json"):
        if p.is_file():
            return {"stand": "laeuft", "knoten": p.parent.name}
    for stand in ("fertig", "fehler"):
        for p in (wurzel / stand).glob(f"*_{kennung}.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except FileNotFoundError:
                continue
            return {"stand": stand, "ergebnis": d.get("ergebnis")}
    return None


# ---------------------------------------------------------------- Status und Herzschlag

def status_schreiben(jobordner: Path, *, phase: str, knoten: str, jetzt: int | None = None, **felder) -> None:
    _schreiben(jobordner / "status.json", {"phase": phase, "knoten": knoten,
                                            "zeit": jetzt_s() if jetzt is None else jetzt, **felder})


def status_lesen(jobordner: Path, jetzt: int | None = None, max_alter: int = HERZSCHLAG_S) -> dict | None:
    p = jobordner / "status.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    t = jetzt_s() if jetzt is None else jetzt
    laufend = d.get("phase") not in ("fertig", "abgebrochen")
    d["veraltet"] = bool(laufend and t - int(d.get("zeit", 0)) > max_alter)
    return d


def knoten_name() -> str:
    return os.environ.get("KC_KNOTEN") or re.sub(r"[^A-Za-z0-9_.-]", "_", socket.gethostname())[:64]


def herzschlag(wurzel: Path, knoten: str, *, kerne: int, ram_gib: float, kerne_je_lauf: int,
               arten: tuple[str, ...] = ARTEN, laeuft: list[str] | None = None, jetzt: int | None = None) -> None:
    if not KENNUNG.fullmatch(knoten) or knoten in (".", ".."):
        raise ValueError("Knotenname ungültig")
    anlegen(wurzel)
    _schreiben(wurzel / "knoten" / f"{knoten}.json",
               {"knoten": knoten, "zeit": jetzt_s() if jetzt is None else jetzt, "kerne": kerne,
                "ram_gib": round(ram_gib, 1), "kerne_je_lauf": kerne_je_lauf, "arten": list(arten),
                "laeuft": laeuft or []})


def knoten_lesen(wurzel: Path, jetzt: int | None = None, max_alter: int = HERZSCHLAG_S) -> list[dict]:
    t = jetzt_s() if jetzt is None else jetzt
    aus = []
    for p in sorted((wurzel / "knoten").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or type(d.get("zeit")) is not int or not isinstance(d.get("arten"), list):
            continue
        d["erreichbar"] = t - max_alter <= d["zeit"] <= t + 300
        aus.append(d)
    return aus


def passt(knoten: list[dict], kerne_noetig: int, art: str) -> bool:
    """Gibt es einen erreichbaren Knoten, der diese Art ausführt und genug Kerne hat (Kerne minus zwei)?"""
    return any(k["erreichbar"] and art in k.get("arten", ()) and k.get("kerne", 0) - 2 >= kerne_noetig
               for k in knoten)
