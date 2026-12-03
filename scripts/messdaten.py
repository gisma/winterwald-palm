#!/usr/bin/env python3
"""Gewählte Messstationen aus dem eigenständigen Ecowitt-Datenhub laden."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(args, *, loader=None):
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    station_ids = args.station or config.get('station_ids', [])
    if not station_ids:
        raise ValueError('Die Wetterdaten sind für dieses Projekt noch nicht eingerichtet. Bitte diese Meldung an die Betreuung geben. Die Betreuung ergänzt die Stations-IDs in config/ecowitt-hub.json; es werden nicht alle Hub-Stationen geladen.')
    years = args.jahr if args.jahr is not None else config.get('years', [])
    if loader is None:
        try:
            from ecowitt_hub.download import load_project
        except ImportError:
            raise ValueError('Das Programm zum Laden der Wetterdaten fehlt noch. Bitte die Betreuung um die Einrichtung des Hub-Clients bitten (Anleitung: Technische Bereitstellung). Du brauchst keine Ecowitt-Schlüssel.') from None
        loader = load_project
    if args.data_root:
        base = Path(args.data_root).expanduser().resolve()
    else:
        path = ROOT / 'config/local.json'
        if not path.exists():
            raise ValueError('Der Datenordner ist noch nicht eingerichtet. Erst das Kursprojekt einrichten oder --data-root PFAD angeben.')
        base = Path(json.loads(path.read_text(encoding='utf-8-sig'))['data_root']).expanduser().resolve()
    if base == ROOT or ROOT in base.parents:
        raise ValueError('Messdaten außerhalb des Kursrepos speichern.')
    return loader(config['repository'], station_ids, years, base / 'messung/ecowitt',
                  release=args.release or config.get('release', 'latest'), update=args.aktualisieren)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'config/ecowitt-hub.json')
    parser.add_argument('--station', action='append', help='Stations-ID; mehrfach möglich')
    parser.add_argument('--jahr', action='append', default=None, help='Jahr; mehrfach möglich')
    parser.add_argument('--release', help='Festgelegter data-Release; sonst Projektkonfiguration')
    parser.add_argument('--data-root', help='Externer Projektdatenordner')
    parser.add_argument('--aktualisieren', action='store_true', help='Bewusst einen neuen Hub-Datenstand auswählen')
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except (ValueError, KeyError, OSError) as exc:
        print(f'Abbruch: {exc}', file=sys.stderr)
        return 2
    except Exception as exc:
        # HubError enthält eine erklärende Meldung ohne URL/Schlüssel. Andere Fehler nicht blind ausgeben.
        try:
            from ecowitt_hub.api import HubError
        except ImportError:
            HubError = ()
        if isinstance(exc, HubError):
            print(f'Abbruch: {exc}', file=sys.stderr)
        else:
            print('Abbruch beim Laden des Hub-Datenpakets. Datenstand und Paketformat prüfen.', file=sys.stderr)
        return 2
    print(f'Datenstand: {result["release"]}')
    print(f'Stationen: {", ".join(result["stations"])}')
    print(f'Dateien: {result["snapshot_dir"]}')
    print('Die Messwerte wurden vom Hub geladen. Kein direkter Zugriff auf das Ecowitt-Konto.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
