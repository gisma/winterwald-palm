#!/usr/bin/env python3
"""Projektordner anlegen und das verwendete R finden; installiert keine Software."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

import kurs


def r_candidates():
    """PATH, Windows-R-Registrierung und übliche Installationsorte durchsuchen."""
    found = shutil.which('Rscript')
    if found:
        yield Path(found)
    if sys.platform != 'win32':
        return
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for name in ('Software\\R-core\\R', 'Software\\R-core\\R64'):
            try:
                with winreg.OpenKey(hive, name) as key:
                    root = Path(winreg.QueryValueEx(key, 'InstallPath')[0])
                yield root / 'bin' / 'Rscript.exe'
                yield root / 'bin' / 'x64' / 'Rscript.exe'
            except OSError:
                continue
    for variable in ('ProgramFiles', 'LOCALAPPDATA'):
        value = os.environ.get(variable)
        if not value:
            continue
        for folder in (Path(value) / 'R', Path(value) / 'Programs' / 'R'):
            yield from sorted(folder.glob('R-*/bin/Rscript.exe'), reverse=True)


def find_rscript(candidates):
    for path in dict.fromkeys(Path(p) for p in candidates):
        if not path.is_file():
            continue
        try:
            result = subprocess.run([str(path), '--version'], capture_output=True,
                                    text=True, timeout=15, errors='replace')
        except (OSError, subprocess.TimeoutExpired):
            continue
        output = (result.stdout + result.stderr).strip()
        if result.returncode == 0 and 'Rscript' in output:
            return str(path.resolve()), output
    return None, None


def setup(args):
    # kurs.start respektiert vorhandene Tabellen, Karten und Datenpfade.
    kurs.start(argparse.Namespace(data_root=args.data_root))
    cfg = kurs.local()
    candidates = ([args.rscript] if args.rscript else [])
    if cfg.get('rscript'):
        candidates.append(cfg['rscript'])
    candidates.extend(r_candidates())
    path, version = find_rscript(candidates)
    if path:
        cfg['rscript'] = path
    else:
        cfg.pop('rscript', None)
    kurs.write_json(kurs.ROOT / 'config/local.json', cfg)
    base = Path(cfg['data_root'])
    check = {'created_utc': kurs.stamp(), 'python': sys.version,
             'python_executable': sys.executable, 'rscript': path, 'r_version': version,
             'data_root': str(base), 'windows_execution_tested': False}
    kurs.write_json(base / 'protokolle/rechner.json', check)
    print('\n[OK] Datenordner und leere Aufnahmevorlagen sind angelegt.')
    print('[OK] Vorhandene Aufnahmen und Karten bleiben erhalten.')
    if path:
        print(f'[OK] R gefunden: {version}')
    else:
        print('[NOCH OFFEN] R wurde nicht gefunden. In der Anleitung Schritt 3 prüfen.')
    print('\nDein Datenordner:\n' + str(base))
    print('\nNächster Schritt: Projekt einrichten, Abschnitt 6: Projekt in RStudio öffnen.')
    print('Der Rechnerbericht liegt im Datenordner unter protokolle/rechner.json.')
    return 0 if path else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root')
    parser.add_argument('--rscript', help='Betreuung: Pfad zu Rscript bei Sonderinstallation')
    parser.add_argument('--ordner', action='store_true', help='Den eingerichteten Datenordner öffnen')
    args = parser.parse_args(argv)
    try:
        if not args.ordner:
            return setup(args)
        base = kurs.data_root(args)
        if not base.is_dir():
            raise ValueError('Der gespeicherte Datenordner fehlt. Projekt einrichten.cmd erneut öffnen.')
        print('Datenordner: ' + str(base))
        if sys.platform == 'win32':
            os.startfile(str(base))
        else:
            print('Ordner im Dateimanager öffnen; automatisches Öffnen ist für Windows vorgesehen.')
        return 0
    except (OSError, ValueError, KeyError) as error:
        print('Einrichtung nicht abgeschlossen: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
