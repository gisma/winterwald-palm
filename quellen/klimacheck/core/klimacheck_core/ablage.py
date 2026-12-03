"""Datenwurzel (docs/ablage.md): einzige Vorgabe in Python.

KC_DATEN ist die Wurzel des Datenordners; Pakete, Szenarien, Batches und Protokoll liegen darunter,
solange keine eigene Variable (KC_PAKETE, KC_SZENARIEN, KC_BATCHES, KC_PROTOKOLL) gesetzt ist.
Die Shell-Vorgabe steht in install/lib.sh, web/starten.sh und site/standort.sh und muss gleich sein
(geprüft in core/tests/test_ablage.py).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

VORGABE = "~/klimacheck_daten"           # außerhalb von dev/; auf hal2 setzt umgebung.sh /datadisk/klimacheck_daten


def wurzel() -> Path:
    return Path(os.environ.get("KC_DATEN") or VORGABE).expanduser().resolve()


LAEUFE = "~/dev/_palm_runs"              # Arbeitsordner von palmrun (KC_PALM_ARBEIT), Jobs darunter in JOBS/


def laeufe() -> Path:
    """PALM-Arbeitsordner: KC_PALM_ARBEIT, sonst LAEUFE (Shell-Vorgabe gleich, core/tests/test_ablage.py)."""
    return Path(os.environ.get("KC_PALM_ARBEIT") or LAEUFE).expanduser()


def jobs() -> Path:
    """PALM-Jobordner: KC_JOBS, sonst <laeufe()>/JOBS."""
    v = os.environ.get("KC_JOBS")
    return Path(v).expanduser() if v else laeufe() / "JOBS"


def unter(variable: str, teil: str) -> Path:
    """Eigene Variable, sonst <KC_DATEN>/<teil>."""
    v = os.environ.get(variable)
    return Path(v).expanduser() if v else wurzel() / teil


def sha256(pfad) -> str:
    """SHA-256 einer Datei, blockweise gelesen (eine Stelle für alle Prüfsummen von KlimaCheck;
    Ausnahme: site/gemeinsam/scripts/lauf_paket.py bleibt ohne Abhängigkeiten für Empfänger)."""
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
