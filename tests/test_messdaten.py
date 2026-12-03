"""Kursauswahl testen, ohne Hub, Ecowitt-Zugang oder Internet zu benötigen."""
import argparse
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location('messdaten', Path(__file__).resolve().parents[1] / 'scripts/messdaten.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class SelectionTests(unittest.TestCase):
    def arguments(self, root, stations):
        config = root / 'hub.json'
        config.write_text(json.dumps({'schema_version': 1, 'repository': 'owner/hub', 'station_ids': stations,
                                      'years': ['2026'], 'release': 'data-synthetisch'}))
        return argparse.Namespace(config=config, station=None, jahr=None, release=None,
                                  data_root=str(root / 'data'), aktualisieren=False)

    def test_project_calls_only_configured_station(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            args = self.arguments(root, ['wald'])
            loader = Mock(return_value={'release': 'data-synthetisch'})
            m.run(args, loader=loader)
            loader.assert_called_once_with('owner/hub', ['wald'], ['2026'], root / 'data/messung/ecowitt',
                                           release='data-synthetisch', update=False)

    def test_explicit_other_station_does_not_change_project_config(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            args = self.arguments(root, ['wald'])
            before = args.config.read_bytes()
            args.station = ['wiese']
            args.jahr = ['2025']
            args.aktualisieren = True
            loader = Mock()
            m.run(args, loader=loader)
            self.assertEqual(loader.call_args.args[1:3], (['wiese'], ['2025']))
            self.assertTrue(loader.call_args.kwargs['update'])
            self.assertEqual(before, args.config.read_bytes())

    def test_unassigned_project_never_fetches_all_stations(self):
        with tempfile.TemporaryDirectory() as td:
            args = self.arguments(Path(td), [])
            loader = Mock()
            with self.assertRaisesRegex(ValueError, 'Stations-IDs'):
                m.run(args, loader=loader)
            loader.assert_not_called()


if __name__ == '__main__':
    unittest.main()
