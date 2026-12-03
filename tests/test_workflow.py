import csv
import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC=importlib.util.spec_from_file_location('kurs',Path(__file__).resolve().parents[1]/'scripts/kurs.py')
k=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(k)

class WorkflowTests(unittest.TestCase):
    def test_tiles_half_open_and_north_boundary(self):
        self.assertEqual(k.tile_keys([384200,5632500,385000,5633400]),[(384,5632),(384,5633)])
        self.assertEqual(k.tile_keys([384000,5632000,385000,5633000]),[(384,5632)])
    def test_catalog_only_selected_official_products(self):
        body='''<a href="3dm_32_384_5632_1_nw.laz">x</a><a href="3dm_32_385_5632_1_nw.laz">x</a>
        <a href="https://evil.example/3dm_32_384_5632_1_nw.laz">x</a>
        <a href="dop10rgbi_32_384_5632_1_nw_2025.jp2">x</a>'''
        got=k.catalog_assets(body,'https://www.opengeodata.nrw.de/test/',{(384,5632)},'als')
        self.assertEqual(len(got),1);self.assertEqual(got[0]['filename'],'3dm_32_384_5632_1_nw.laz')
        self.assertIsNone(got[0]['acquisition_date'])
    def test_common_pairs_and_equal_station_weight(self):
        rows=[]
        for station,values in [('S1',[1,3]),('S2',[10])]:
            for i,error in enumerate(values):
                for variant,factor in [('simple-1d',1),('als-3d',.5)]:
                    rows.append(dict(timestamp_utc=f'2027-01-01T0{i}:00:00Z',deployment_id=station,variant=variant,observed_c='0',simulated_c=str(error*factor)))
        # Dieses Paar fehlt einer Variante und muss für beide ausgeschlossen werden.
        rows.append(dict(timestamp_utc='2027-01-01T02:00:00Z',deployment_id='S1',variant='simple-1d',observed_c='0',simulated_c='999'))
        metrics,summary=k.comparison_metrics(rows,[(k.utc('2027-01-01T00:00:00Z'),k.utc('2027-01-02T00:00:00Z'))])
        self.assertEqual(summary['common_pairs'],3)
        self.assertEqual(summary['excluded_incomplete_pairs'],1)
        self.assertEqual(summary['station_mean_mae_k']['simple-1d'],6)
        self.assertEqual(summary['station_mean_mae_k']['als-3d'],3)
        s1=next(r for r in metrics if r['deployment_id']=='S1' and r['variant']=='simple-1d')
        self.assertAlmostEqual(s1['rmse_k'],5**.5)
    def test_time_support_requires_timezone(self):
        with self.assertRaises(ValueError):k.utc('2027-01-01T00:00:00')
        self.assertEqual(k.utc('2027-01-01T01:00:00+01:00'),k.utc('2027-01-01T00:00:00Z'))
    def test_inconsistent_observation_rejected(self):
        rows=[dict(timestamp_utc='2027-01-01T00:00:00Z',deployment_id='S',variant=v,observed_c=str(i),simulated_c='0') for i,v in enumerate(['a','b'])]
        with self.assertRaisesRegex(ValueError,'Unterschiedliche Beobachtung'):
            k.comparison_metrics(rows,[(k.utc('2027-01-01T00:00:00Z'),k.utc('2027-01-02T00:00:00Z'))])
    def prepare(self,base):
        for name,cols in k.SCHEMA.items():k.write_csv(k.field_path(base,name),cols,[])
    def test_reference_roles_cannot_share_unit_or_block(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);self.prepare(base)
            ref={key:'' for key in k.SCHEMA['referenzen']}
            ref.update(unit_id='B1',block_id='P1',easting='384595',northing='5632950',position_uncertainty_m='1',date='2027-01-01',**{'class':'nadel_immergruen'})
            rows=[dict(ref,reference_id='R1',role='entwicklung'),dict(ref,reference_id='R2',role='pruefung')]
            k.write_csv(k.field_path(base,'referenzen'),k.SCHEMA['referenzen'],rows)
            errors,_,_=k.field_findings(base)
            self.assertTrue(any('dieselbe Einheit' in e for e in errors))
            self.assertTrue(any('räumlicher Block' in e for e in errors))
    def test_windows_half_open_and_overlap(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);self.prepare(base)
            rows=[dict(window_id='E',role='entwicklung',start_utc='2027-01-01T00:00:00Z',end_utc='2027-01-02T00:00:00Z',reason=''),dict(window_id='P',role='pruefung',start_utc='2027-01-02T00:00:00Z',end_utc='2027-01-03T00:00:00Z',reason='')]
            k.write_csv(k.field_path(base,'zeitfenster'),k.SCHEMA['zeitfenster'],rows)
            self.assertFalse(k.field_findings(base)[0])
            rows[1]['start_utc']='2027-01-01T23:59:00Z'
            k.write_csv(k.field_path(base,'zeitfenster'),k.SCHEMA['zeitfenster'],rows)
            self.assertTrue(any('Fenster überlappen' in e for e in k.field_findings(base)[0]))
    def test_empty_templates_are_not_observations(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);self.prepare(base)
            errors,notes,_=k.field_findings(base)
            self.assertFalse(errors);self.assertEqual(len(notes),len(k.SCHEMA))
    def test_field_measurement_deployment_and_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);self.prepare(base)
            d={key:'' for key in k.SCHEMA['stationen']}
            d.update(deployment_id='E1',station_id='S1',sensor_id='T1',variable='air_temperature',unit='degC',easting='384595',northing='5632950',height_agl_m='1.5',start_utc='2027-01-01T00:00:00Z',end_utc='2027-01-02T00:00:00Z',role='bestand',time_support='instant',interval_seconds='60')
            k.write_csv(k.field_path(base,'stationen'),k.SCHEMA['stationen'],[d])
            m=dict(timestamp_utc='2027-01-01T01:00:00Z',deployment_id='E1',value='2',qc='ok',source_file='synthetisch.csv')
            k.write_csv(k.field_path(base,'messungen'),k.SCHEMA['messungen'],[m,m])
            self.assertTrue(any('doppelter Zeitpunkt' in e for e in k.field_findings(base)[0]))

if __name__=='__main__':unittest.main()
