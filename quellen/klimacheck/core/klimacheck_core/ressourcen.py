"""Zulassung nach physischen Kernen und real verfügbarem RAM, ohne Speicherabbrüche."""
from __future__ import annotations
import argparse
import fcntl
import hashlib
import json
import math
import os
import signal
import subprocess
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from .meldungen import Meldung

GIB = 1024**3
WAITING = "WAITING"
SPEICHERHINWEIS = ("Speicherhinweis: reale freie Reserve unterschritten; weitere Starts bleiben gesperrt. "
                   "Bestehende Simulationen werden nicht automatisch beendet.")


def wartemarker(datei, inhalt):
    # Lesende Web-Anfragen dürfen beim Wechsel des Grundes keine halbe JSON-Datei sehen.
    tmp = datei.with_suffix(".tmp")
    tmp.write_text(json.dumps(inhalt, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(datei)


def ressourcenfehler(detail, diagnose):
    return Meldung("msg.run.resource_state_invalid", detail, nur_protokoll={"diagnostic_detail": diagnose})

@dataclass(frozen=True)
class Grenzen:
    kerne: int | None = None
    ram_lauf: int = 16*GIB  # Deklarierter Ersatzbedarf, solange das Gitter fehlt.
    ram_reserve: int = 0

    @classmethod
    def umgebung(cls):
        cpu = os.environ.get("KC_RECHNER_KERNE")
        try:
            g = cls(int(cpu) if cpu else None, int(float(os.environ.get("KC_LAUF_RAM_GIB", "16"))*GIB),
                    int(float(os.environ.get("KC_RAM_RESERVE_GIB", "0"))*GIB))
        except (ValueError, OverflowError) as e:
            raise ressourcenfehler("Ungültige Ressourcengrenzen", f"Invalid resource configuration: {e}") from e
        if (g.kerne is not None and g.kerne < 1) or g.ram_lauf < 1 or g.ram_reserve < 0:
            raise ressourcenfehler("Ungültige Ressourcengrenzen", "Resource limits are out of range")
        return g

def physische_kerne(sysfs=Path("/sys/devices/system/cpu"), erlaubt=None):
    erlaubt = os.sched_getaffinity(0) if erlaubt is None else erlaubt
    gruppen = {}
    for cpu in sorted(erlaubt):
        t = sysfs/f"cpu{cpu}"/"topology"
        ident = ((t/"physical_package_id").read_text().strip(), (t/"core_id").read_text().strip())
        gruppen.setdefault(ident, []).append(cpu)
    return list(gruppen.values())

def prozesskennung(pid, proc=Path("/proc")):
    try:
        s = (proc/str(pid)/"stat").read_text().rsplit(")", 1)[1].split()
        return s[19] if s[0] != "Z" else None
    except (OSError, IndexError):
        return None

def _prozesse(proc):
    for p in proc.iterdir():
        if not p.name.isdigit():
            continue
        try:
            s = (p/"stat").read_text().rsplit(")", 1)[1].split()
            if s[0] != "Z":
                yield p, int(s[2]), int(s[3])                 # Prozessgruppe, Sitzung
        except FileNotFoundError:
            continue

def _pss(p):
    try:
        return next(int(z.split()[1])*1024 for z in (p/"smaps_rollup").read_text().splitlines() if z.startswith("Pss:"))
    except (OSError, StopIteration):
        return 0  # Nicht lesbar: gesamten offenen Bedarf reservieren, keine RSS-Doppelzählung.

def speicherbedarf(meta, kerne):
    """Planungsannahme, kein vollständiges PALM-Allokationsaudit und keine garantierte Obergrenze."""
    z = meta.get("zellen")
    if not isinstance(z, list) or len(z) != 3 or any(isinstance(n, bool) or not isinstance(n, (int, float))
            or not math.isfinite(n) or n <= 0 or int(n) != n for n in z):
        raise ressourcenfehler("Für die Speicherabschätzung fehlt ein gültiges dreidimensionales Gitter", "Memory estimate requires a valid three-dimensional grid")
    nx, ny, nz = (int(n) for n in z)
    volumen, flaeche = (nx+4)*(ny+4)*(nz+4), (nx+4)*(ny+4)
    treiber = (meta.get("puffer") or {}).get("treiber", {})
    gebaeude = int(treiber.get("gebaeude_zellen", nx*ny))
    gitter = meta.get("gitter") or {}
    hoehe, dz = float(gitter.get("h_max", nz)), float(gitter.get("dz", 1))
    if gebaeude < 0 or not math.isfinite(hoehe) or hoehe < 0 or not math.isfinite(dz) or dz <= 0:
        raise ressourcenfehler("Ungültige Oberflächenangaben für Speicherabschätzung", "Invalid surface data for memory estimate")
    oberflaechen = nx*ny+4*gebaeude*math.ceil(hoehe/dz)
    # Vorgaben ohne Messgrundlage: Zahl gleichzeitig gehaltener 64-Bit-Felder,
    # 512 Werte je geschätzter Oberfläche sowie 128 MiB Sockel je Prozess.
    bloecke = {"atmosphaere_und_arbeitsfelder": volumen*192*8,
               "horizontale_felder_und_schichten": flaeche*256*8,
               "strahlungs_und_oberflaechenfelder": oberflaechen*512*8,
               "prozesssockel": kerne*128*1024**2}
    roh = sum(bloecke.values())
    return {"bytes": (3*roh+1)//2, "bloecke_bytes": bloecke, "sicherheitsfaktor": 1.5,
            "grundlage": "Angenommene Feldzahlen; keine gemessene oder garantierte PALM-Speicherobergrenze"}

def momentaufnahme(eintraege, grenzen, proc=Path("/proc")):
    mem = {z.split(":")[0]: int(z.split()[1])*1024 for z in (proc/"meminfo").read_text().splitlines()
           if z.startswith(("MemTotal:", "MemAvailable:"))}
    nutzung = {e["id"]: 0 for e in eintraege}
    fremde_kerne = 0
    for p, gruppe, sitzung in _prozesse(proc):
        # Ein Lauf der Warteschlange hat eigene Sitzung (start_new_session); mpirun setzt die PALM-Ränge in
        # eigene Prozessgruppen, sie bleiben aber in der Sitzung. Sonst zählten sie als fremd und doppelt.
        e = next((e for e in eintraege if e.get("gruppe") in (gruppe, sitzung)), None)
        if e:
            nutzung[e["id"]] += _pss(p)
            continue
        try:
            name = (p/"comm").read_text().strip()
            if name == "palm":
                fremde_kerne += 1  # bisherige MPI-Konfiguration ohne OpenMP; Hilfsthreads nicht mitzählen
            elif name == "pmeteo":
                status = dict(z.split(":", 1) for z in (p/"status").read_text().splitlines() if ":" in z)
                fremde_kerne += max(1, int(status.get("Threads", "1")))
        except FileNotFoundError:
            continue
    return {"physische_kerne": len(physische_kerne()),
            "belegte_kerne": fremde_kerne+sum(e["kerne"] for e in eintraege),
            "ram_gesamt": mem["MemTotal"], "ram_verfuegbar": mem["MemAvailable"],
            "ram_offen_reserviert": sum(max(0, e["ram"]-nutzung[e["id"]]) for e in eintraege),
            "ram_reserve_laufend": max((e.get("reserve", 0) for e in eintraege), default=0)}

def zulassung(bild, grenzen, kerne):
    if isinstance(kerne, bool) or not isinstance(kerne, int) or kerne < 1:
        raise Meldung("msg.run.core_count_invalid", "Kernzahl muss eine positive ganze Zahl sein")
    budget = max(0, bild["physische_kerne"]-2)
    if grenzen.kerne is not None:
        budget = min(budget, grenzen.kerne)
    # Reale verfügbare Bytes; einmal gesetzte Reserve während einer laufenden Periode nicht abbauen.
    reserve = max(grenzen.ram_reserve, (bild["ram_verfuegbar"]+4)//5, bild.get("ram_reserve_laufend", 0))
    if kerne > budget:
        raise Meldung("msg.run.cores_exceed_budget", f"{kerne} Kerne angefordert, Rechnerbudget nur {budget}",
                      cores=kerne, budget=budget)
    if grenzen.ram_lauf+grenzen.ram_reserve > bild["ram_gesamt"]*4//5:
        raise Meldung("msg.run.ram_never_sufficient", "Geschätzter RAM-Bedarf passt grundsätzlich nicht neben die Mindestreserve")
    gruende = []
    if bild["belegte_kerne"]+kerne > budget:
        gruende.append(Meldung("msg.run.wait_cores", f"Kerne: {bild['belegte_kerne']} belegt, {kerne} benötigt, Budget {budget}",
                               cores_busy=bild["belegte_kerne"], cores=kerne, budget=budget))
    if grenzen.ram_lauf+reserve+bild["ram_offen_reserviert"] > bild["ram_verfuegbar"]:
        gruende.append(Meldung("msg.run.wait_ram", "RAM: real verfügbarer Speicher reicht neben geschätztem Bedarf und freizuhaltender Reserve nicht"))
    bereit = Meldung("msg.run.resources_available", "Kerne und RAM verfügbar")
    return {**bild, "startbar": not gruende, "hinweis": "; ".join(map(str, gruende)) or str(bereit),
            "reasons": [g.objekt() for g in gruende], "message": None if gruende else bereit.objekt(),
            "kerne_budget": budget, "ram_lauf": grenzen.ram_lauf, "ram_reserve": reserve}

class Planer:
    def __init__(self, ordner, grenzen=None, aufnehmen=momentaufnahme):
        self.ordner = Path(ordner)
        self.grenzen = grenzen or Grenzen.umgebung()
        self.aufnehmen = aufnehmen

    @contextmanager
    def tabelle(self):
        self.ordner.mkdir(parents=True, exist_ok=True)
        with (self.ordner/"sperre").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            datei = self.ordner/"reservierungen.json"
            try:
                eintraege = json.loads(datei.read_text()) if datei.exists() else []
            except (OSError, ValueError) as e:
                raise ressourcenfehler("Ungültige Reservierungstabelle", str(e)) from e
            if not isinstance(eintraege, list):
                raise ressourcenfehler("Ungültige Reservierungstabelle", "Expected a list of reservations")
            gruppen = {sitzung for _, _, sitzung in _prozesse(Path("/proc"))}
            sauber = [e for e in eintraege if prozesskennung(e["pid"]) == e["start"] or e.get("gruppe") in gruppen]
            yield sauber
            tmp = datei.with_suffix(".tmp")
            tmp.write_text(json.dumps(sauber, ensure_ascii=False)+"\n")
            tmp.replace(datei)

    def reservieren(self, key, kerne, token):
        with self.tabelle() as eintraege:
            if any(e["key"] == key and e["id"] != token for e in eintraege):
                raise Meldung("msg.run.already_reserved", "Dieser Lauf ist bereits reserviert")
            info = zulassung(self.aufnehmen(eintraege, self.grenzen), self.grenzen, kerne)
            if info["startbar"]:
                eintraege.append({"id": token, "key": key, "pid": os.getpid(), "start": prozesskennung(os.getpid()),
                                  "kerne": kerne, "ram": self.grenzen.ram_lauf, "reserve": info["ram_reserve"]})
            return info

    def freigeben(self, token):
        with self.tabelle() as eintraege:
            gruppen = {sitzung for _, _, sitzung in _prozesse(Path("/proc"))}
            eintraege[:] = [e for e in eintraege if e["id"] != token or e.get("gruppe") in gruppen]

def kernanforderung(optionen):
    import shlex
    try:
        teile = shlex.split(optionen)
    except ValueError as e:
        raise Meldung("msg.run.palmrun_process_count_invalid",
                      "palmrun-Optionen benötigen genau eine positive Prozesszahl -X") from e
    werte = [teile[i+1] if t == "-X" and i+1 < len(teile) else t[2:]
             for i, t in enumerate(teile) if t == "-X" or t.startswith("-X")]
    if len(werte) != 1 or not werte[0].isdigit() or int(werte[0]) < 1:
        raise Meldung("msg.run.palmrun_process_count_invalid", "palmrun-Optionen benötigen genau eine positive Prozesszahl -X")
    return int(werte[0])

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ordner", required=True, type=Path)
    ap.add_argument("--key", required=True)
    ap.add_argument("--kerne", required=True, type=int)
    ap.add_argument("--wartedatei", type=Path)
    ap.add_argument("--fallmetadaten", type=Path)
    ap.add_argument("befehl", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    befehl = a.befehl[1:] if a.befehl[:1] == ["--"] else a.befehl
    if not befehl:
        ap.error("Nutzbefehl hinter -- fehlt")
    g = Grenzen.umgebung()
    if a.fallmetadaten and a.fallmetadaten.exists():
        meta = json.loads(a.fallmetadaten.read_text())
        if meta.get("zellen"):
            bedarf = speicherbedarf(meta, a.kerne)
            g = replace(g, ram_lauf=bedarf["bytes"])
            print(json.dumps({"speicherplanung": bedarf}, ensure_ascii=False), flush=True)
    planer = Planer(a.ordner, g)
    planer.ordner.mkdir(parents=True, exist_ok=True)
    lock = (planer.ordner/(hashlib.sha256(a.key.encode()).hexdigest()+".lauf.lock")).open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as e:
        lock.close()
        raise Meldung("msg.run.already_reserved", "Dieser Lauf ist bereits reserviert") from e
    token = uuid.uuid4().hex
    reserviert, kind = False, None
    def signal_empfangen(signum, frame):
        if kind and kind.poll() is None:
            os.killpg(kind.pid, signum)  # nur die eigene neue Gruppe, bei explizitem Signal
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, signal_empfangen)
    signal.signal(signal.SIGINT, signal_empfangen)
    try:
        if a.wartedatei:
            a.wartedatei.with_name("starten.pid").write_text(str(os.getpid()))
        while True:
            info = planer.reservieren(a.key, a.kerne, token)
            if info["startbar"]:
                reserviert = True
                break
            if a.wartedatei:
                if a.wartedatei.name == WAITING:
                    wartemarker(a.wartedatei, {"reasons": info["reasons"]})
                else:  # bereits erzeugte Startskripte erwarten die bisherige Textdatei
                    a.wartedatei.write_text(info["hinweis"]+"\n")
            print("Warte auf Ressourcen: "+info["hinweis"], flush=True)
            time.sleep(5)
        if a.wartedatei:
            a.wartedatei.unlink(missing_ok=True)
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
        kind = subprocess.Popen(befehl, start_new_session=True, env=env)
        with planer.tabelle() as eintraege:
            next(e for e in eintraege if e["id"] == token)["gruppe"] = kind.pid
        gemeldet = False
        while kind.poll() is None:
            with planer.tabelle() as eintraege:
                bild = planer.aufnehmen(eintraege, g)
            kritisch = bild["ram_verfuegbar"] < info["ram_reserve"]
            if kritisch and not gemeldet:
                print(SPEICHERHINWEIS, flush=True)
            gemeldet = kritisch
            time.sleep(1)
        return kind.wait()
    except KeyboardInterrupt:
        if kind:
            kind.wait()
        return 130
    finally:
        if reserviert:
            planer.freigeben(token)
        if a.wartedatei:
            a.wartedatei.unlink(missing_ok=True)
        lock.close()
