"""Offline-Webformular und QField für eine Hub-Installation mit Sensorstandorten."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


class FormularError(ValueError):
    """Formularfehler ohne Abhängigkeit von Kontozugang oder API-Client."""


RESOURCES = Path(__file__).resolve().parent
REPO = RESOURCES.parent
TIME_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$')
NUMBER_PATTERN = re.compile(r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$')


def schema():
    return json.loads((RESOURCES / 'formular_schema.json').read_text(encoding='utf-8'))


def empty():
    return {'schema_version': 2, 'hubs': [], 'deployments': {g['id']: [] for g in schema()['groups']}, 'mappings': []}


def timestamp(value):
    if not TIME_PATTERN.fullmatch(value):
        raise ValueError()
    if not value.endswith('Z') and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
        raise ValueError()
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def clean_row(row, fields):
    if not isinstance(row, dict) or set(row) != {f['name'] for f in fields}:
        raise FormularError('Datensatz hat andere Felder als die gemeinsame Formularvorlage.')
    result = {}
    for field in fields:
        name, value = field['name'], row[field['name']]
        if isinstance(value, bool) or (value is not None and not isinstance(value, (str, int, float))):
            raise FormularError(f'{field["label"]}: ungültiger Datentyp.')
        value = '' if value is None else str(value).strip()
        if field.get('required') and not value:
            raise FormularError(f'{field["label"]} fehlt.')
        if value:
            try:
                if field['type'] in ('number', 'integer'):
                    number = float(value)
                    if not NUMBER_PATTERN.fullmatch(value) or not math.isfinite(number) or not field.get('min', -math.inf) <= number <= field.get('max', math.inf):
                        raise ValueError()
                    if field['type'] == 'integer' and not number.is_integer():
                        raise ValueError()
                if field['type'] == 'timestamp':
                    timestamp(value)
                if field['type'] == 'select' and value not in field['options']:
                    raise ValueError()
                if field['type'] == 'photo' and (value.startswith(('/', '\\')) or ':' in value or '..' in value.replace('\\', '/').split('/')):
                    raise ValueError()
            except (ValueError, OverflowError):
                raise FormularError(f'{field["label"]} ist ungültig.') from None
        result[name] = value
    return result


def validate(value):
    definition = schema()
    if not isinstance(value, dict) or set(value) != {'schema_version', 'hubs', 'deployments', 'mappings'} or value.get('schema_version') != 2:
        raise FormularError('Installationsdatei benötigt das Formularschema Version 2.')
    if not isinstance(value['deployments'], dict) or set(value['deployments']) != {g['id'] for g in definition['groups']}:
        raise FormularError('Die Sensorgruppen entsprechen nicht der Vorlage.')
    if not all(isinstance(rows, list) for rows in [value['hubs'], value['mappings'], *value['deployments'].values()]):
        raise FormularError('Tabellen müssen Listen sein.')
    result = empty()
    def rows(records, fields, key):
        cleaned, seen = [], set()
        for record in records:
            row = clean_row(record, fields)
            if row[key] in seen:
                raise FormularError('Doppelte Datensatz-ID.')
            seen.add(row[key])
            cleaned.append(row)
        return cleaned
    result['hubs'] = rows(value['hubs'], definition['hub_fields'], 'hub_id')
    if len(result['hubs']) > 1:
        raise FormularError('Pro Projekt genau eine Hub-Installation führen; weitere Hubs in getrennten Projektordnern.')
    hubs = {h['hub_id']: h for h in result['hubs']}
    deployments, occupied = {}, {}
    for group in definition['groups']:
        group_rows = rows(value['deployments'][group['id']], definition['deployment_fields'], 'deployment_id')
        for row in group_rows:
            if row['hub_id'] not in hubs:
                raise FormularError('Sensorbelegung verweist auf eine fehlende Hub-Installation.')
            if row['deployment_id'] in deployments:
                raise FormularError('Einsatz-ID muss über alle Gruppen eindeutig sein.')
            channel = int(float(row['channel']))
            if channel > group['capacity']:
                raise FormularError(f'{group["label"]}: Kanal überschreitet die dokumentierte Gruppenkapazität.')
            if row['height_m'] and row['depth_m']:
                raise FormularError('Höhe und Bodentiefe nicht gleichzeitig befüllen.')
            start = timestamp(row['start_utc'])
            end = timestamp(row['end_utc']) if row['end_utc'] else None
            if end and end <= start:
                raise FormularError('Einsatzende muss nach dem Beginn liegen.')
            key = (row['hub_id'], group['id'], channel)
            for a, b in occupied.get(key, []) if row['use_status'] == 'aktiv' else []:
                if (end is None or a < end) and (b is None or start < b):
                    raise FormularError('Ein Gruppenkanal ist im gleichen Zeitraum mehrfach belegt.')
            if row['use_status'] == 'aktiv':
                occupied.setdefault(key, []).append((start, end))
            deployments[row['deployment_id']] = row
        result['deployments'][group['id']] = group_rows
    result['mappings'] = rows(value['mappings'], definition['mapping_fields'], 'mapping_id')
    cloud_fields = {}
    for row in result['mappings']:
        if row['deployment_id'] not in deployments:
            raise FormularError('Messgröße verweist auf einen fehlenden Einsatz.')
        if row['verification'] == 'bestaetigt':
            if not row['api_field'] or not row['evidence']:
                raise FormularError('Bestätigte Cloud-Zuordnung benötigt vollständiges API-Feld und Nachweis.')
            deployment = deployments[row['deployment_id']]
            if deployment['use_status'] != 'aktiv':
                raise FormularError('Eine bestätigte Cloud-Zuordnung benötigt die aktive Datenquelle der Gruppe.')
            key = deployment['hub_id'], row['api_field']
            start = timestamp(deployment['start_utc'])
            end = timestamp(deployment['end_utc']) if deployment['end_utc'] else None
            for a, b in cloud_fields.get(key, []):
                if (end is None or a < end) and (b is None or start < b):
                    raise FormularError('Ein bestätigtes Cloud-Feld ist zeitgleich mehrfach zugeordnet.')
            cloud_fields.setdefault(key, []).append((start, end))
    return result


def load(path):
    return validate(json.loads(Path(path).read_text(encoding='utf-8-sig')))


def web_html():
    definition = json.dumps(schema(), ensure_ascii=False).replace('<', '\\u003c')
    return (RESOURCES / 'formular.html').read_text(encoding='utf-8').replace('__FORMULAR_SCHEMA__', definition)


def outside_repo(path):
    path = Path(path).expanduser().resolve()
    if path == REPO or path.is_relative_to(REPO):
        raise FormularError('Projekt und Feldaufnahmen außerhalb des Code-Repos speichern.')
    return path


def create(destination, web_only=False):
    destination = outside_repo(destination)
    if destination.exists():
        raise FormularError('Ziel existiert bereits. Neuen Projektordner wählen; Aufnahmen werden nicht überschrieben.')
    if not web_only:
        from .formular_qgis import modules
        modules()
    destination.mkdir(parents=True)
    (destination / 'webformular.html').write_text(web_html(), encoding='utf-8')
    (destination / 'formular-schema.json').write_text(json.dumps(schema(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (destination / 'installation-leer.json').write_text(json.dumps(empty(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (destination / 'fotos').mkdir()
    if not web_only:
        from .formular_qgis import create_project
        create_project(destination)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    build = sub.add_parser('erstellen', help='Leeres Formularprojekt erstellen')
    build.add_argument('--ziel', type=Path, required=True)
    build.add_argument('--nur-web', action='store_true')
    for command in ('importieren', 'exportieren'):
        action = sub.add_parser(command, help='JSON mit dem QField-GeoPackage austauschen')
        action.add_argument('--projekt', type=Path, required=True)
        action.add_argument('--json', type=Path, required=True)
    check = sub.add_parser('pruefen', help='Installation, Verweise, Kanalgrenzen und Zeitüberschneidungen prüfen')
    check.add_argument('--json', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'erstellen':
            print(f'Leeres Formularprojekt erstellt: {create(args.ziel, args.nur_web)}')
        elif args.command == 'pruefen':
            value = load(args.json)
            print(f'{len(value["hubs"])} Installation(en) formal geprüft. Kein fachlicher Geräte- oder Standortnachweis.')
        else:
            from .formular_qgis import exchange
            project, path = outside_repo(args.projekt), outside_repo(args.json)
            count = exchange(project, path, args.command == 'importieren')
            provenance = {'schema_version': 2, 'operation': args.command,
                          'json_file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                          'records': count, 'created_utc': datetime.now(timezone.utc).isoformat()}
            (project / f'austausch-{uuid4().hex}.json').write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(f'{count} Datensätze {args.command}; Austauschherkunft im Projektordner gesichert.')
    except (FormularError, OSError, ValueError, KeyError) as exc:
        message = str(exc) if isinstance(exc, FormularError) else 'Dateizugriff oder Formularformat ungültig. Pfade und Inhalte lokal prüfen.'
        print(f'Abbruch: {message}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
