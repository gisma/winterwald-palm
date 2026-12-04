#!/usr/bin/env python3
"""Polygonale Baumartenreferenzen für QField und das lokale Webformular."""
from __future__ import annotations
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
from datetime import datetime,timezone
from uuid import uuid4
import kurs
import feldformular

ROOT=Path(__file__).resolve().parents[1]
# Derselbe geprüfte, kontounabhängige Feldvalidator wie beim Hubformular.
feldformular.check_sources()
sys.path.insert(0,str(ROOT/'quellen/ecowitt-formular'))
from ecowitt_hub.formular import clean_row


def schema():return json.loads((ROOT/'config/baumarten-formular.json').read_text(encoding='utf-8'))
def empty():return {'type':'FeatureCollection','schema_version':1,'features':[],'taxa':[]}
def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def on_segment(a,b,c):return abs(cross(a,b,c))<1e-14 and min(a[0],b[0])<=c[0]<=max(a[0],b[0]) and min(a[1],b[1])<=c[1]<=max(a[1],b[1])
def intersects(a,b,c,d):
    return ((cross(a,b,c)>0)!=(cross(a,b,d)>0) and (cross(c,d,a)>0)!=(cross(c,d,b)>0)) or any((on_segment(a,b,c),on_segment(a,b,d),on_segment(c,d,a),on_segment(c,d,b)))
def inside(point,ring):
    x,y=point;result=False
    for a,b in zip(ring,ring[1:]):
        if on_segment(a,b,point):return True
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:result=not result
    return result

def rings_touch(a,b):return any(intersects(p,q,r,s) for p,q in zip(a,a[1:]) for r,s in zip(b,b[1:]))
def geometry(value):
    if not isinstance(value,dict) or set(value)!={'type','coordinates'} or value['type']!='Polygon' or not isinstance(value['coordinates'],list) or not value['coordinates']:raise ValueError('Ein GeoJSON-Polygon mit WGS84-Koordinaten ist erforderlich.')
    rings=value['coordinates']
    for ring in rings:
        if not isinstance(ring,list) or len(ring)<4 or ring[0]!=ring[-1]:raise ValueError('Polygonringe brauchen mindestens drei Eckpunkte und müssen geschlossen sein.')
        for p in ring:
            if not isinstance(p,list) or len(p)!=2 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in p) or not -180<=p[0]<=180 or not -90<=p[1]<=90:raise ValueError('Polygonkoordinaten müssen Länge/Breite in EPSG:4326 sein.')
        n=len(ring)-1
        if any(ring[i]==ring[i+1] for i in range(n)) or abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:])))<1e-14:raise ValueError('Polygon ist degeneriert oder hat doppelte aufeinanderfolgende Eckpunkte.')
        for i in range(n):
            for j in range(i+1,n):
                if j==i+1 or (i==0 and j==n-1):continue
                if intersects(ring[i],ring[i+1],ring[j],ring[j+1]):raise ValueError('Polygonring schneidet oder berührt sich selbst.')
    for i,hole in enumerate(rings[1:],1):
        if not inside(hole[0],rings[0]) or rings_touch(hole,rings[0]):raise ValueError('Polygonloch liegt außerhalb oder berührt den Außenrand.')
        for previous in rings[1:i]:
            if rings_touch(hole,previous) or inside(hole[0],previous) or inside(previous[0],hole):raise ValueError('Polygonlöcher überschneiden sich.')
    return value

def polygons_touch(a,b):
    # Konservative Trennung: sich berührende Referenzen gehören nicht in gegensätzliche Rollen.
    ar,br=a['coordinates'],b['coordinates']
    if any(rings_touch(x,y) for x in ar for y in br):return True
    def in_poly(p,r):return inside(p,r[0]) and not any(inside(p,h) for h in r[1:])
    return in_poly(ar[0][0],br) or in_poly(br[0][0],ar)

def validate(value):
    if not isinstance(value,dict) or set(value)!={'type','schema_version','features','taxa'} or value.get('type')!='FeatureCollection' or value.get('schema_version')!=1 or not isinstance(value['features'],list) or not isinstance(value['taxa'],list):raise ValueError('Baumarten-Austauschdatei hat ein unbekanntes Schema.')
    result=empty();references={};units={};blocks={};definition=schema()
    for item in value['features']:
        if not isinstance(item,dict) or set(item)!={'type','id','properties','geometry'} or item['type']!='Feature':raise ValueError('Polygonobjekt ist kein vollständiges GeoJSON-Feature.')
        row=clean_row(item['properties'],definition['reference_fields']);key=row['reference_id']
        if item['id']!=key or key in references:raise ValueError('Aufnahme-ID fehlt, ist doppelt oder widerspricht der Feature-ID.')
        polygon=geometry(item['geometry'])
        if row['role']!='offen':
            if not row['block_id']:raise ValueError('Training und Prüfung benötigen einen räumlichen Block.')
            for lookup,identity in [(units,row['unit_id']),(blocks,row['block_id'])]:
                if identity in lookup and lookup[identity]!=row['role']:raise ValueError('Dieselbe Einheit oder derselbe Block liegt in Training und Prüfung.')
                lookup[identity]=row['role']
            for previous in result['features']:
                if previous['properties']['role'] not in ('offen',row['role']) and polygons_touch(previous['geometry'],polygon):raise ValueError('Trainings- und Prüfpolygone berühren oder überschneiden sich.')
        feature={'type':'Feature','id':key,'properties':row,'geometry':polygon};references[key]=feature;result['features'].append(feature)
    ids=set();by_reference={}
    for item in value['taxa']:
        row=clean_row(item,definition['taxon_fields']);key=row['taxon_id']
        if key in ids or row['reference_id'] not in references:raise ValueError('Bestimmungs-ID ist doppelt oder das zugehörige Polygon fehlt.')
        ids.add(key)
        if row['taxon_rank']!='unbestimmt' and not row['scientific_name']:raise ValueError('Art- oder Gattungsbestimmung benötigt einen wissenschaftlichen Namen.')
        if row['identification_status']=='bestaetigt' and (row['taxon_rank']=='unbestimmt' or not row['taxon_reference']):raise ValueError('Bestätigte Bestimmung benötigt Niveau, Namen und Taxon-/Schlüsselreferenz.')
        peers=by_reference.setdefault(row['reference_id'],[])
        if row['scientific_name'] and any(p['scientific_name'].casefold()==row['scientific_name'].casefold() for p in peers):raise ValueError('Dieselbe Art/Gattung ist auf demselben Polygon mehrfach eingetragen.')
        peers.append(row);result['taxa'].append(row)
    for key,feature in references.items():
        rows=by_reference.get(key,[]);props=feature['properties']
        if props['kind']=='baumkrone' and len(rows)>1:raise ValueError('Eine Einzelbaumkrone erhält genau eine Bestimmung; Mischflächen als Bestand erfassen.')
        if props['composition_complete']=='ja' and (not rows or any(not row['share_percent'] for row in rows) or abs(sum(float(row['share_percent']) for row in rows)-100)>.01):raise ValueError('Vollständige Artenanteile müssen gemeinsam 100 % ergeben.')
    return result

def load(path):return validate(json.loads(Path(path).read_text(encoding='utf-8-sig')))
def html():
    template=(ROOT/'scripts/baumarten.html').read_text(encoding='utf-8')
    original=(ROOT/'quellen/ecowitt-formular/ecowitt_hub/formular.html').read_text(encoding='utf-8')
    style=original.split('<style>',1)[1].split('</style>',1)[0]
    core=original[original.index('function parseTime'):original.index('function validate(input)')]
    return template.replace('__FORM_STYLE__',style).replace('__SCALAR_VALIDATORS__',core).replace('__BAUMARTEN_SCHEMA__',json.dumps(schema(),ensure_ascii=False).replace('<','\\u003c'))
def outside(path):
    path=Path(path).expanduser().resolve()
    if path==ROOT or path.is_relative_to(ROOT):raise ValueError('Groundtruth-Aufnahmen außerhalb des Kursrepos speichern.')
    return path

def prepare(args):
    if not __import__('re').fullmatch(r'[a-z0-9][a-z0-9-]{0,62}',args.kennung):raise ValueError('Eine neue Ordnerkennung aus kleinen Buchstaben, Ziffern und Bindestrichen angeben.')
    template=ROOT/'templates/baumarten';meta=json.loads((template/'quelle.json').read_text());feldformular.check_files(template,meta['files'])
    destination=outside(kurs.data_root(args)/'feld/baumarten'/args.kennung)
    if destination.exists():raise ValueError('Projektordner existiert bereits; eigene Aufnahmen werden nicht überschrieben.')
    destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(template,destination)
    kurs.report(kurs.data_root(args),'baumarten-'+args.kennung,{'project_dir':str(destination),'template_sha256':hashlib.sha256((template/'quelle.json').read_bytes()).hexdigest()})
    print('Leeres Baumartenprojekt: '+str(destination));return destination

def build_template(destination):
    destination=outside(destination)
    if destination.exists():raise ValueError('Vorlagenziel existiert bereits; neuen Ordner wählen.')
    destination.mkdir(parents=True)
    (destination/'webformular.html').write_text(html(),encoding='utf-8')
    (destination/'formular-schema.json').write_text(json.dumps(schema(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (destination/'baumarten-leer.json').write_text(json.dumps(empty(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (destination/'fotos').mkdir();(destination/'fotos/.gitkeep').write_text('')
    import baumarten_qgis
    baumarten_qgis.create_project(destination)
    sources=['config/baumarten-formular.json','scripts/baumarten.py','scripts/baumarten_qgis.py','scripts/baumarten.html']
    meta={'schema_version':1,'note':'Leere Baumarten-Polygonvorlage; keine realen Beobachtungen. Neuer Kursadapter, kein veröffentlichter Quellrelease.',
          'source_files':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sources},
          'files':{str(p.relative_to(destination)):hashlib.sha256(p.read_bytes()).hexdigest() for p in destination.rglob('*') if p.is_file()}}
    (destination/'quelle.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Leere Polygonvorlage erstellt: '+str(destination));return destination

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('vorbereiten');p.add_argument('--kennung',required=True);p.add_argument('--data-root')
    p=sub.add_parser('pruefen');p.add_argument('--json',type=Path,required=True)
    p=sub.add_parser('vorlage-bauen');p.add_argument('--ziel',type=Path,required=True)
    for action in ('importieren','exportieren'):
        p=sub.add_parser(action);p.add_argument('--projekt',type=Path,required=True);p.add_argument('--json',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        if args.command=='vorbereiten':prepare(args)
        elif args.command=='vorlage-bauen':build_template(args.ziel)
        elif args.command=='pruefen':
            value=load(args.json);print(f'{len(value["features"])} Polygone und {len(value["taxa"])} Bestimmungen formal geprüft. Kein Nachweis richtiger Artbestimmung.')
        else:
            import baumarten_qgis
            project=outside(args.projekt);path=outside(args.json);count=baumarten_qgis.exchange(project,path,args.command=='importieren')
            kurs.write_json(project/('austausch-'+uuid4().hex+'.json'),{'created_utc':datetime.now(timezone.utc).isoformat(),'operation':args.command,'json_file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'records':count})
            print(f'{count} Datensätze {args.command}.')
    except (ValueError,OSError,KeyError) as error:print('Baumartenformular: '+str(error),file=sys.stderr);return 2
    return 0
if __name__=='__main__':sys.exit(main())
