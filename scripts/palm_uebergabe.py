#!/usr/bin/env python3
"""Geprüfte Gelände-/LAD-/BAD-Felder über den KlimaCheck-Writer nach NetCDF übergeben.

Dies erzeugt eine geometrische Übergabedatei. Boden, Oberflächen, Wetterantrieb,
Modellränder und Solverkonfiguration sind gesonderte Schritte.
"""
from pathlib import Path
import argparse
import hashlib
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from quellen import pruefen
sys.path.insert(0,str(ROOT/'quellen/klimacheck/core'))
from klimacheck_core.standort import Standort
from klimacheck_core.kronenvolumen import befunde, lagen_ueber_grund, verschieben
from klimacheck_core.palm_treiber import schreibe_static


def exportieren(terrain, lad, bad, meta, out):
    provenance = pruefen(ROOT)
    out = Path(out)
    if out.exists():
        raise ValueError('Die Übergabedatei existiert bereits; einen neuen Laufordner verwenden.')
    if meta.get('parameterisierung_geprueft') is not True or not meta.get('density_source'):
        raise ValueError('LAD/BAD-Parameter und Herkunft zuerst fachlich prüfen und dokumentieren.')
    if meta.get('epsg') != 25832:
        raise ValueError('EPSG:25832 wird für diese Schnittstelle erwartet.')
    from datetime import datetime
    origin = datetime.fromisoformat(meta['origin_time'].replace('Z','+00:00'))
    if origin.tzinfo is None:
        raise ValueError('origin_time braucht Z oder einen UTC-Versatz.')
    if terrain.ndim != 2 or not np.isfinite(terrain).all():
        raise ValueError('Geländeraster enthält Lücken oder ungültige Werte.')
    if not np.isfinite(meta['dx']) or meta['dx'] <= 0:
        raise ValueError('Ungültige Rasterweite.')
    reference = float(terrain.min())
    shape = terrain.shape
    # KlimaCheck erwartet Kartenorientierung (Zeile 0 = Norden) und Dichte je AGL-Schicht.
    s = Standort(name='Winterwald – geometrische Übergabe', breite=meta['origin_lat'],
                 laenge=meta['origin_lon'], epsg=25832, x0=meta['x0'], y0=meta['y0'],
                 zelle=meta['dx'], gebaeude_hoehe=np.zeros(shape),
                 boden_code=np.zeros(shape,dtype=np.int16), herkunft=np.zeros(shape,dtype=np.uint8),
                 gelaende=terrain-reference, kronen_lad=lad, kronen_bad=bad,
                 kronen_dz_m=meta['dz'])
    errors = befunde(s)
    if errors:
        raise ValueError('; '.join(errors))
    z, l, b, _ = lagen_ueber_grund(s, meta['dz'])
    z, l, b = verschieben(l,b,s.gelaende,meta['dz'])
    ny,nx=shape
    fill=-9999.
    fields={'x':((np.arange(nx)+.5)*s.zelle).astype('f4'),
            'y':((np.arange(ny)+.5)*s.zelle).astype('f4'), 'zlad':z,
            'zt':s.gelaende[::-1,:].astype('f4'),
            'lad':np.where(l>0,l,fill)[:,::-1,:].astype('f4'),
            'bad':np.where(b>0,b,fill)[:,::-1,:].astype('f4')}
    result={'felder':fields,
            'bericht':{'lad_vertikalbezug':'model_grid','drehung_grad':0,
                       'katalog_version':'geometrische Übergabe ohne Materialkatalog'},
            'meta':{'title':'Winterwald: Gelände und Kronendichten – keine vollständige Solver-Eingabe',
                    'origin_lat':s.breite,'origin_lon':s.laenge,'origin_x':s.x0,'origin_y':s.y0}}
    out.parent.mkdir(parents=True,exist_ok=True)
    schreibe_static(str(out),result,meta['origin_time'])
    from netCDF4 import Dataset
    with Dataset(out,'a') as nc:
        # Original-DGM im Höhenbezug der Quelle erhalten: zt + origin_z = Geländehöhe.
        nc.origin_z=reference
        nc.winterwald_scope='geometry_only; soil, surfaces, forcing and model setup required'
        nc.density_source=meta['density_source']
    report={'scope':'Geometrische Übergabe; kein vollständiger PALM-Fall und kein Solverlauf',
            'meta':meta,'origin_z':reference,'source_provenance':provenance,
            'course_scripts_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                                     for name in ('scripts/palm_uebergabe.py','R/07_palm_uebergabe.R','R/lib/projekt.R')},
            'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),
            'python':sys.version,'numpy':np.__version__}
    out.with_suffix('.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    folder=args.folder
    meta=json.loads((folder/'metadaten.json').read_text(encoding='utf-8'))
    nx,ny,nz=(int(meta[n]) for n in ('nx','ny','nz'))
    terrain=np.fromfile(folder/'gelaende.bin',dtype='<f4').reshape(ny,nx)
    lad=np.fromfile(folder/'lad.bin',dtype='<f4').reshape(nz,ny,nx)
    bad=np.fromfile(folder/'bad.bin',dtype='<f4').reshape(nz,ny,nx)
    out=exportieren(terrain,lad,bad,meta,folder/'geometrie.nc')
    print('Geometrische PALM-Übergabedatei:',out)
    print('Boden, Oberflächen, Wetterantrieb und Solverkonfiguration sind darin noch nicht enthalten.')


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError) as error:raise SystemExit(str(error))
