"""Leere Vorlagen im externen Datenordner; ausschließlich synthetische Eingaben."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import feldformular
import kurs


class FeldformularTests(unittest.TestCase):
    def fixture(self, folder):
        root=folder/'Kurs mit Umlaut Ä'
        root.mkdir()
        for name in ('config','templates','assets'):
            shutil.copytree(kurs.ROOT/name,root/name)
        (root/'config/local.json').unlink(missing_ok=True)
        source=kurs.ROOT/'quellen/ecowitt-formular'
        shutil.copytree(source,root/'quellen/ecowitt-formular')
        manifest=json.loads((kurs.ROOT/'quellen/manifest.json').read_text())
        (root/'quellen/manifest.json').write_text(json.dumps({'sources':{'ecowitt-formular':manifest['sources']['ecowitt-formular']}}))
        return root

    def test_external_project_is_empty_and_existing_work_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            root=self.fixture(Path(td));base=Path(td)/'Externe Felddaten'
            args=argparse.Namespace(kennung='synthetische-pruefung',data_root=str(base))
            with patch.object(feldformular,'ROOT',root),patch.object(kurs,'ROOT',root),contextlib.redirect_stdout(io.StringIO()):
                project=feldformular.prepare(args)
                self.assertEqual(project,base/'feld/ecowitt/synthetische-pruefung')
                with sqlite3.connect(project/'feldaufnahme.gpkg') as db:
                    tables=[row[0] for row in db.execute('select table_name from gpkg_contents')]
                    self.assertEqual(len(tables),20)
                    for table in tables:
                        self.assertEqual(db.execute('select count(*) from "'+table+'"').fetchone()[0],0)
                saved=project/'webformular.html';saved.write_text('SYNTHETISCHER EIGENER ARBEITSSTAND')
                with self.assertRaisesRegex(ValueError,'existiert bereits'):
                    feldformular.prepare(args)
                self.assertEqual(saved.read_text(),'SYNTHETISCHER EIGENER ARBEITSSTAND')
                self.assertTrue((base/'protokolle/feldformular-synthetische-pruefung.json').exists())
                args.data_root=str(root/'Feldaufnahmen')
                with self.assertRaisesRegex(ValueError,'außerhalb'):
                    feldformular.prepare(args)

    def test_modified_template_is_rejected_before_copying(self):
        with tempfile.TemporaryDirectory() as td:
            root=self.fixture(Path(td));base=Path(td)/'Externe Felddaten'
            path=root/'templates/feldaufnahme/formular-schema.json'
            path.write_text('SYNTHETISCH BESCHAEDIGTE VORLAGE')
            with patch.object(feldformular,'ROOT',root),patch.object(kurs,'ROOT',root):
                with self.assertRaisesRegex(ValueError,'verändert'):
                    feldformular.prepare(argparse.Namespace(kennung='synthetische-pruefung',data_root=str(base)))
                self.assertFalse(base.exists())


if __name__=='__main__':
    unittest.main()
