"""Geometrische Schnittstelle zu originalen KlimaCheck-Funktionen, synthetische Felder."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
import numpy as np
from netCDF4 import Dataset

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('palm_uebergabe',ROOT/'scripts/palm_uebergabe.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)


class PalmUebergabeTests(unittest.TestCase):
    def inputs(self):
        # Nordzeile auf 102 m, Südzeile auf 100 m; ein Kronenvoxel je Zeile.
        terrain=np.array([[102,102],[100,100]],dtype='f4')
        lad=np.zeros((2,2,2),dtype='f4');lad[0,0,0]=.5;lad[1,1,1]=.8
        bad=lad/10
        meta={'parameterisierung_geprueft':True,'density_source':'SYNTHETISCHER PRÜFFALL',
              'epsg':25832,'x0':384500,'y0':5632900,'dx':1,'dz':1,'origin_time':'2027-01-01T00:00:00Z',
              'origin_lat':50.,'origin_lon':7.}
        return terrain,lad,bad,meta

    def test_native_export_preserves_north_south_density_and_absolute_ground(self):
        with tempfile.TemporaryDirectory() as td:
            terrain,lad,bad,meta=self.inputs()
            output=p.exportieren(terrain,lad,bad,meta,Path(td)/'geometrie.nc')
            with Dataset(output) as nc:
                np.testing.assert_allclose(nc['zt'][:]+nc.origin_z,terrain[::-1])
                # Südliche Krone: z=1.5 m, y=0.5 m. Nördliche: z=2.5 m, y=1.5 m.
                self.assertAlmostEqual(float(nc['lad'][2,0,1]),.8,places=6)
                self.assertAlmostEqual(float(nc['lad'][3,1,0]),.5,places=6)
                np.testing.assert_allclose(nc['bad'][:].filled(0),nc['lad'][:].filled(0)/10,atol=1e-7)
                self.assertEqual(nc['lad'].units,'m2 m-3')
                self.assertIn('geometry_only',nc.winterwald_scope)
            self.assertTrue(output.with_suffix('.json').is_file())

    def test_unconfirmed_densities_and_mismatched_shapes_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            terrain,lad,bad,meta=self.inputs()
            meta['parameterisierung_geprueft']=False
            with self.assertRaisesRegex(ValueError,'fachlich'):
                p.exportieren(terrain,lad,bad,meta,Path(td)/'x.nc')
            meta['parameterisierung_geprueft']=True
            with self.assertRaises(ValueError):
                p.exportieren(terrain,lad[:,:1,:],bad,meta,Path(td)/'x.nc')


if __name__=='__main__':unittest.main()
