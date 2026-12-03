"""Grobe Laufzeitschätzung für PALM-Läufe (Wandzeit, 8 Kerne). Einzige Quelle für Burntest und Batch.

Gemessen je Puffer-Faktor, Wandzeit-Minuten je LES-Minute:
- Puffer 2: kb_d_r180_ist_les (136 x 192 x 56 Punkte, Legacy-Hof), 459 LES-Minuten in rund 741 min
  Wandzeit (12.–13.11.2026) = 1,6.
- Puffer 5: kc_legacyho_ist_les_5 (328 x 176 Zellen) = 2,1 (docs/palm/burntest.md).
Andere Puffer: 2,1. FEST_MIN deckt Treiberbau, PALM-meteo, Vorlauf und Ausgabe ab.
Kurze LES-Fenster (10 min) liegen wegen des LES-Anlaufs deutlich höher (Stufe A: 3,5).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

FEST_MIN = 8.0
WAND_JE_LES_MIN = 2.1
WAND_JE_LES_MIN_PUFFER = {2.0: 1.6, 5.0: 2.1}


def rate(puffer, tabelle: dict | None = None) -> float:
    """Wandzeit je LES-Minute; tabelle (z. B. gemessene Mediane) geht der Vorgabe vor."""
    tab = {**WAND_JE_LES_MIN_PUFFER, **(tabelle or {})}
    try:
        return tab.get(float(puffer), WAND_JE_LES_MIN)
    except (TypeError, ValueError):
        return WAND_JE_LES_MIN


def schaetzung_min(les_minuten: float, puffer=2.0, tabelle: dict | None = None) -> float:
    return FEST_MIN + rate(puffer, tabelle) * max(0.0, les_minuten)


# --- Kernzahl (Regel 14.11.2026, Projektleiter: konservativ, unabhängig vom Rechner) --------------
# Zahl der physischen Leistungskerne: bei Hybrid-Prozessoren (Intel P/E, Linux /sys/devices/cpu_core)
# nur die P-Kerne, sonst alle physischen Kerne; Hyperthreads zählen nicht. Abgerundet auf eine
# Zweierpotenz, weil die Gitterpunkte je Richtung Vielfache von 8 sind (core.domain) und PALM das Gebiet
# in npex × npey Teile zerlegt; höchstens KC_KERNE. Ohne Erkennung 8 (hal2: 8 P-Kerne, i9-14900HX).
# PALM rechnet im Gleichschritt, der langsamste Prozess bestimmt das Tempo; auf E-Kernen brachen Läufe am
# 11.11.2026 ab (docs/palm/stand-und-naechste-schritte.md). Mehr als die P-Kerne nur nach Messung.
# Messung 14.11.2026 (validation/palm/kerne_test.sh, Steinmühle, Puffer 5, 216 x 320 x 80 Punkte, 5 LES-Minuten
# ab 12 Uhr, 876 Schritte): 8 Prozesse 2,59 min Wandzeit je LES-Minute, 16 Prozesse 2,66; 16 bringen nichts.
KERNE_VORGABE = 8


def _liste(text: str) -> list[int]:
    aus = []
    for teil in text.strip().split(","):
        if "-" in teil:
            a, b = teil.split("-")
            aus += range(int(a), int(b) + 1)
        elif teil:
            aus.append(int(teil))
    return aus


def leistungskerne(sysfs: Path = Path("/sys/devices")) -> int | None:
    """Physische Leistungskerne laut Linux-sysfs, None wenn nicht feststellbar."""
    try:
        hybrid = sysfs / "cpu_core" / "cpus"
        cpus = _liste((hybrid if hybrid.exists() else sysfs / "system" / "cpu" / "online").read_text())
        kerne = set()
        for c in cpus:
            topo = sysfs / "system" / "cpu" / f"cpu{c}" / "topology"
            kerne.add(((topo / "physical_package_id").read_text().strip(), (topo / "core_id").read_text().strip()))
        return len(kerne) or None
    except (OSError, ValueError):
        return None


def kerne(obergrenze: int | None = None, sysfs: Path = Path("/sys/devices")) -> int:
    n = leistungskerne(sysfs) or KERNE_VORGABE
    if obergrenze is None and os.environ.get("KC_KERNE", "").isdigit():
        obergrenze = int(os.environ["KC_KERNE"])
    if obergrenze:
        n = min(n, obergrenze)
    p = 1
    while p * 2 <= n:
        p *= 2
    return p


if __name__ == "__main__":
    if sys.argv[1:] == ["kerne"]:                    # Shell: install/lib.sh
        print(kerne())
    else:
        sys.exit("Aufruf: python3 core/klimacheck_core/laufzeit.py kerne")
