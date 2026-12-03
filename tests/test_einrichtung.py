"""Projektstart an einem frischen Ort und Erhalt eigener Karten/Aufnahmen."""
import argparse
import contextlib
import importlib.util
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import einrichten
import kurs


class EinrichtungTests(unittest.TestCase):
    def fixture(self, folder):
        root = folder / 'Anfänger mit Leerzeichen' / 'winterwald-palm'
        root.mkdir(parents=True)
        for name in ('config', 'templates', 'assets'):
            shutil.copytree(kurs.ROOT / name, root / name)
        (root / 'config/local.json').unlink(missing_ok=True)
        return root

    def test_repeat_setup_preserves_fieldwork_and_edited_map_and_source_paths(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.fixture(Path(td))
            with patch.object(kurs, 'ROOT', root), \
                 patch.object(einrichten, 'r_candidates', return_value=iter([])):
                args = argparse.Namespace(data_root=None, rscript=None)
                with contextlib.redirect_stdout(io.StringIO()):
                    # No R available is reported; folder creation itself still succeeds.
                    self.assertEqual(einrichten.setup(args), 2)
                cfg = kurs.local()
                base = Path(cfg['data_root'])
                self.assertEqual(base.parent, root.parent)
                self.assertNotIn('upstream_paths', cfg)
                self.assertTrue((base / 'basis/geodaten/orientierung.geojson').exists())
                ref = base / 'feld/referenzen.csv'
                ref.write_text('EIGENE AUFNAHME: Höhe 1,5 m\n', encoding='utf-8')
                project = base / 'basis/geodaten/winterwald.qgs'
                project.write_text('KARTE MIT EIGENEN ERGÄNZUNGEN', encoding='utf-8')
                cfg['upstream_paths'] = {'tls': 'TATSAECHLICHER QUELLORT'}
                kurs.write_json(root / 'config/local.json', cfg)
                with contextlib.redirect_stdout(io.StringIO()):
                    einrichten.setup(args)
                self.assertEqual(ref.read_text(encoding='utf-8'), 'EIGENE AUFNAHME: Höhe 1,5 m\n')
                self.assertEqual(project.read_text(encoding='utf-8'), 'KARTE MIT EIGENEN ERGÄNZUNGEN')
                self.assertEqual(kurs.local()['upstream_paths'], cfg['upstream_paths'])
                report = kurs.read_json(base / 'protokolle/rechner.json')
                self.assertIsNone(report['rscript'])

    def test_configured_external_data_folder_is_reused(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.fixture(Path(td))
            base = Path(td) / 'Anderes Laufwerk' / 'Meine Messdaten'
            with patch.object(kurs, 'ROOT', root):
                kurs.write_json(root / 'config/local.json', {'data_root': str(base)})
                with contextlib.redirect_stdout(io.StringIO()):
                    kurs.start(argparse.Namespace(data_root=None))
                self.assertEqual(kurs.local()['data_root'], str(base.resolve()))
                with self.assertRaisesRegex(ValueError, 'außerhalb'):
                    kurs.start(argparse.Namespace(data_root=str(root / 'Daten')))

    def test_rscript_must_execute_successfully_before_path_is_saved(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / 'defektes Rscript.exe'
            good = Path(td) / 'R mit Leerzeichen' / 'bin' / 'Rscript.exe'
            good.parent.mkdir(parents=True)
            bad.touch(); good.touch()
            failure = subprocess.CompletedProcess([str(bad)], 1, '', 'Fehler')
            success = subprocess.CompletedProcess([str(good)], 0, '', 'Rscript (R) version TEST')
            with patch.object(einrichten.subprocess, 'run', side_effect=[failure, success]) as run:
                path, version = einrichten.find_rscript([Path(td) / 'fehlt.exe', bad, good])
            self.assertEqual(path, str(good.resolve()))
            self.assertEqual(version, 'Rscript (R) version TEST')
            self.assertEqual(run.call_args.args[0], [str(good), '--version'])


if __name__ == '__main__':
    unittest.main()
