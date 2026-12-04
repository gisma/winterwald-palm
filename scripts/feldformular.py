#!/usr/bin/env python3
"""Hub-/Sensorformulare im externen Kursdatenordner vorbereiten und austauschen."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
from pathlib import Path
import re
import shutil
import sys

import kurs

ROOT = Path(__file__).resolve().parents[1]


def check_files(folder, records):
    for relative, expected in records.items():
        path = (folder / relative).resolve()
        checksum = expected['sha256'] if isinstance(expected, dict) else expected
        if not path.is_relative_to(folder.resolve()) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError('Formularvorlage fehlt oder ist verändert. Herkunft mit der Betreuung prüfen: ' + relative)


def check_sources():
    info = json.loads((ROOT / 'quellen/manifest.json').read_text(encoding='utf-8'))['sources']['ecowitt-formular']
    check_files(ROOT / 'quellen/ecowitt-formular', info['files'])
    return info


def outside(path):
    path = Path(path).expanduser().resolve()
    if path == ROOT or path.is_relative_to(ROOT):
        raise ValueError('Feldaufnahmen außerhalb des Kursrepos speichern.')
    return path


def prepare(args):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}', args.kennung):
        raise ValueError('Kennung: 1–63 kleine Buchstaben/Ziffern/Bindestriche, Beginn mit Buchstabe oder Ziffer.')
    source = check_sources()
    template = ROOT / 'templates/feldaufnahme'
    provenance = json.loads((template / 'quelle.json').read_text(encoding='utf-8'))
    check_files(template, provenance['files'])
    destination = outside(kurs.data_root(args) / 'feld/ecowitt' / args.kennung)
    if destination.exists():
        raise ValueError('Projektordner existiert bereits; vorhandene Aufnahmen bleiben erhalten. Andere Kennung wählen.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(template, destination)
    kurs.report(kurs.data_root(args), 'feldformular-' + args.kennung, {
        'project_dir': str(destination), 'source_commit': source['commit'],
        'template_manifest_sha256': hashlib.sha256((template / 'quelle.json').read_bytes()).hexdigest(),
        'note': 'Leere Formularvorlage; keine realen Sensorbelegungen.'})
    print('Leeres Hub-/Sensorprojekt vorbereitet: ' + str(destination))
    print('QGIS/QField: feldaufnahme.qgs; Browser: webformular.html. Den gesamten Ordner übertragen.')
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    action = sub.add_parser('vorbereiten', help='Leere Vorlage ohne PyQGIS in den Datenordner kopieren')
    action.add_argument('--kennung', required=True)
    action.add_argument('--data-root')
    for command in ('importieren', 'exportieren'):
        action = sub.add_parser(command, help='JSON mit dem QField-GeoPackage austauschen')
        action.add_argument('--projekt', type=Path, required=True)
        action.add_argument('--json', type=Path, required=True)
    action = sub.add_parser('pruefen', help='Installations-JSON ohne Kontozugang prüfen')
    action.add_argument('--json', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'vorbereiten':
            prepare(args)
            return 0
        check_sources()
        sys.path.insert(0, str(ROOT / 'quellen/ecowitt-formular'))
        formular = importlib.import_module('ecowitt_hub.formular')
        forwarded = [args.command, '--json', str(args.json)]
        if args.command != 'pruefen':
            forwarded += ['--projekt', str(outside(args.projekt))]
        if args.command == 'exportieren':
            outside(args.json)
        return formular.main(forwarded)
    except (ValueError, OSError, KeyError) as error:
        print('Feldformular nicht vorbereitet: ' + str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
