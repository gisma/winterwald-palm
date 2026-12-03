#!/usr/bin/env python3
"""Mitgelieferte Rechenbausteine prüfen, ohne fremde Checkouts oder Git zu benötigen."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]


def pruefen(root=ROOT):
    folder = Path(root) / 'quellen'
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    records = dict(manifest.get('adaptations', {}))
    for name, info in manifest['sources'].items():
        records.update({f'{name}/{rel}': item for rel, item in info['files'].items()})
    for rel, info in records.items():
        path = (folder / rel).resolve()
        if folder.resolve() not in path.parents:
            raise ValueError('Ungültiger Quellpfad im Manifest: ' + rel)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != info['sha256']:
            raise ValueError('Rechenbaustein fehlt oder wurde verändert: ' + rel +
                             '. Änderungen zuerst mit der Betreuung prüfen und dokumentieren.')
    return {'manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            'sources': manifest['sources'], 'adaptations': manifest.get('adaptations', {})}


if __name__ == '__main__':
    try:
        state = pruefen()
        for name, record in state['sources'].items():
            changed = [p for p, item in record['files'].items() if item['differs_from_commit']]
            print(f'{name}: {record["commit"]}, {len(record["files"])} Quelldateien geprüft')
            if changed:
                print('  Mit übernommene lokale Änderungen: ' + ', '.join(changed))
        print('Die geprüften Bausteine liegen im Projekt unter quellen/.')
    except (ValueError, OSError, KeyError) as error:
        raise SystemExit(str(error))
