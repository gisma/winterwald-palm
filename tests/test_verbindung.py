"""Verbundene Download- und Quellenprüfungen mit künstlichen Dateiinhalten."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import kurs
import quellen


class VerbindungTests(unittest.TestCase):
    def test_used_sources_are_complete_and_modifications_are_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            shutil.copytree(ROOT/'quellen',root/'quellen')
            state=quellen.pruefen(root)
            self.assertEqual(set(state['sources']),{'tls','envimetR','klimacheck','ecowitt-formular'})
            path=root/'quellen/tls/src/new_utils.R'
            path.write_bytes(path.read_bytes()+b'\n# unprotokollierte Aenderung\n')
            with self.assertRaisesRegex(ValueError,'verändert'):
                quellen.pruefen(root)

    def test_download_plan_files_checksums_and_repeat_use_form_one_workflow(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            assets=[
              {'product':'als','tile':'384_5632','filename':'3dm_32_384_5632_1_nw.laz',
               'url':'https://www.opengeodata.nrw.de/test/3dm_32_384_5632_1_nw.laz'},
              {'product':'dop','tile':'384_5632','filename':'dop10rgbi_32_384_5632_1_nw_2026.jp2',
               'url':'https://www.opengeodata.nrw.de/test/dop10rgbi_32_384_5632_1_nw_2026.jp2'}]
            plan={'resolved':True,'site_config_sha256':kurs.sha(ROOT/'config/site.json'),'assets':assets}
            kurs.write_json(root/'basis/metadaten/nrw-plan.json',plan)
            args=argparse.Namespace(data_root=str(root))
            with contextlib.redirect_stdout(io.StringIO()):
                with patch.object(kurs,'urlopen',side_effect=lambda *a,**kw:io.BytesIO(b'SYNTHETISCHER DOWNLOAD, KEINE GEODATEN')):
                    kurs.nrw_download(args)
                kurs.nrw_check(args)
                with patch.object(kurs,'urlopen',side_effect=AssertionError('Kein zweiter Download')):
                    kurs.nrw_download(args)
                (root/'basis/raw/als'/assets[0]['filename']).write_bytes(b'veraendert')
                with self.assertRaisesRegex(ValueError,'weicht'):
                    kurs.nrw_check(args)


if __name__=='__main__':unittest.main()
