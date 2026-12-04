"""Ausschließlich synthetische Polygone und Taxonbezeichnungen, keine Feldbeobachtungen."""
import argparse,copy,contextlib,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import baumarten

def synthetic(kind='baumkrone'):
    s=baumarten.schema();value=baumarten.empty();props={f['name']:'' for f in s['reference_fields']}
    props.update(reference_id='SYNTHETISCH-R1',unit_id='SYNTHETISCH-U1',kind=kind,role='entwicklung',block_id='SYNTHETISCH-B1',observed_utc='2026-01-01T10:00:00Z',observer='SYNTHETISCH',ground_verified='ja',geometry_basis='orthofoto_feld',geometry_source='SYNTHETISCHES PRUEFBILD, KEIN REALER BESTAND',composition_complete='unklar',notes='Ausschließlich synthetische Prüfdaten.')
    geom={'type':'Polygon','coordinates':[[[8,50],[8.0001,50],[8.0001,50.0001],[8,50.0001],[8,50]]]}
    value['features'].append({'type':'Feature','id':props['reference_id'],'properties':props,'geometry':geom})
    taxon={f['name']:'' for f in s['taxon_fields']}
    taxon.update(taxon_id='SYNTHETISCH-T1',reference_id=props['reference_id'],taxon_rank='art',scientific_name='SYNTHETISCHES TAXON A',identification_status='bestaetigt',identified_by='SYNTHETISCH',identified_utc='2026-01-01T10:00:00Z',identification_basis='SYNTHETISCHE MERKMALE, KEINE ECHTE BESTIMMUNG',taxon_reference='SYNTHETISCHER PRUEFNACHWEIS',share_percent='100',notes='Kein reales Taxon.')
    value['taxa'].append(taxon);return value

class BaumartenTests(unittest.TestCase):
    def test_polygon_with_species_or_explicitly_unknown_identification(self):
        value=synthetic();self.assertEqual(len(baumarten.validate(value)['features']),1)
        value['taxa'][0].update(taxon_rank='unbestimmt',scientific_name='',identification_status='unbestimmt',taxon_reference='')
        baumarten.validate(value)
        value['taxa'][0]['identification_status']='bestaetigt'
        with self.assertRaises(ValueError):baumarten.validate(value)
    def test_polygon_self_intersections_and_invalid_holes_are_rejected(self):
        value=synthetic();value['features'][0]['geometry']['coordinates'][0]=[[8,50],[8.0001,50.0001],[8.0001,50],[8,50.0001],[8,50]]
        with self.assertRaises(ValueError):baumarten.validate(value)
        value=synthetic();value['features'][0]['geometry']['coordinates'].append([[9,51],[9.00001,51],[9.00001,51.00001],[9,51]])
        with self.assertRaises(ValueError):baumarten.validate(value)
    def test_blocks_units_and_overlapping_roles_are_not_mixed(self):
        for mode in ('block','unit','geometry'):
            value=synthetic();second=copy.deepcopy(value['features'][0]);second['id']='SYNTHETISCH-R2';second['properties'].update(reference_id=second['id'],role='pruefung',unit_id='SYNTHETISCH-U2',block_id='SYNTHETISCH-B2')
            if mode=='block':second['properties']['block_id']='SYNTHETISCH-B1'
            if mode=='unit':second['properties']['unit_id']='SYNTHETISCH-U1'
            if mode!='geometry':second['geometry']['coordinates']=[[[x+.001,y] for x,y in ring] for ring in second['geometry']['coordinates']]
            value['features'].append(second)
            with self.assertRaises(ValueError):baumarten.validate(value)
    def test_mixed_stand_composition_and_single_crown_are_distinct(self):
        value=synthetic('bestand');second=copy.deepcopy(value['taxa'][0]);second.update(taxon_id='SYNTHETISCH-T2',scientific_name='SYNTHETISCHES TAXON B',share_percent='40');value['taxa'][0]['share_percent']='60';value['taxa'].append(second);value['features'][0]['properties']['composition_complete']='ja'
        baumarten.validate(value)
        second['share_percent']='30'
        with self.assertRaises(ValueError):baumarten.validate(value)
        second['share_percent']='40';value['features'][0]['properties']['kind']='baumkrone'
        with self.assertRaises(ValueError):baumarten.validate(value)
    def test_unknown_polygon_reference_and_duplicate_identification_are_rejected(self):
        value=synthetic();value['taxa'][0]['reference_id']='FEHLT'
        with self.assertRaises(ValueError):baumarten.validate(value)
        value=synthetic('bestand');second=copy.deepcopy(value['taxa'][0]);second['taxon_id']='SYNTHETISCH-T2';value['taxa'].append(second)
        with self.assertRaises(ValueError):baumarten.validate(value)
    def test_external_preparation_preserves_existing_work(self):
        with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()):
            args=argparse.Namespace(kennung='synthetische-pruefung',data_root=td);folder=baumarten.prepare(args)
            self.assertTrue((folder/'baumarten.qgs').exists());(folder/'webformular.html').write_text('SYNTHETISCHER EIGENER STAND')
            with self.assertRaises(ValueError):baumarten.prepare(args)
            self.assertEqual((folder/'webformular.html').read_text(),'SYNTHETISCHER EIGENER STAND')
if __name__=='__main__':unittest.main()
