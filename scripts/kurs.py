#!/usr/bin/env python3
"""Lokale Projekthilfe. Keine Änderung an Rohdaten oder Quellrepos."""
from __future__ import annotations
import argparse
import csv
import hashlib
import html
import importlib.util
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ('basis/raw/als', 'basis/raw/dop', 'basis/metadaten', 'basis/geodaten', 'feld/fotos',
           'messung/raw', 'messung/import', 'auswertung', 'laeufe', 'protokolle', 'upstream')
SCHEMA = json.loads((ROOT/'config/field-schema.json').read_text(encoding='utf-8'))

def stamp(): return datetime.now(timezone.utc).isoformat()
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def write_json(path,obj):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name(p.name+'.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
def table(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        if r.fieldnames is None: raise ValueError(f'{path}: Spaltenüberschrift fehlt')
        return list(r.fieldnames),list(r)
def write_csv(path,columns,rows):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=columns);w.writeheader();w.writerows(rows)
def utc(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('UTC-Versatz fehlt')
    return d.astimezone(timezone.utc)
def finite(value):
    v=float(value)
    if not math.isfinite(v):raise ValueError('keine endliche Zahl')
    return v
def local():
    p=ROOT/'config/local.json'
    return read_json(p) if p.exists() else {}
def data_root(args):
    value=getattr(args,'data_root',None) or local().get('data_root')
    if not value:raise ValueError('Datenordner fehlt. Unter Windows: Projekt einrichten.cmd im entpackten Projektordner öffnen.')
    p=Path(value).expanduser().resolve()
    if p==ROOT or ROOT in p.parents:raise ValueError('Datenordner muss außerhalb des Kursrepos liegen')
    return p
def field_path(base,name):
    return base/({'messungen':'messung/import','vergleich':'auswertung'}.get(name,'feld'))/(name+'.csv')
def report(base,name,obj):
    write_json(base/'protokolle'/(name+'.json'),{'created_utc':stamp(),**obj})
def start(args):
    cfg=local(); path=args.data_root or cfg.get('data_root') or str(ROOT.parent/'winterwald-palm-daten')
    args.data_root=path;base=data_root(args)
    for sub in FOLDERS:(base/sub).mkdir(parents=True,exist_ok=True)
    for name in SCHEMA:
        target=field_path(base,name);target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():shutil.copyfile(ROOT/'templates'/(name+'.csv'),target)
    dst=base/'basis/geodaten/orientierung.geojson'
    if not dst.exists():shutil.copyfile(ROOT/'assets/standort.geojson',dst)
    cfg['data_root']=str(base)
    write_json(ROOT/'config/local.json',cfg)
    qgis_project(base)
    print(f'Projekt eingerichtet: {base}\nQGIS: {base}/basis/geodaten/winterwald.qgs\nDateien und nächste Schritte: python3 scripts/kurs.py status')
def qgis_project(base):
    # Ein erneuter Start darf vom Kandidaten ergänzte Karten nicht überschreiben.
    if (base/'basis/geodaten/winterwald.qgs').exists():return
    # Native QGIS-Vorlage: CRS, Punktdarstellung und relativer Datenpfad sind enthalten.
    import xml.etree.ElementTree as ET
    tree=ET.parse(ROOT/'templates/orientierung.qgs')
    b=read_json(ROOT/'config/site.json')['acquisition_bbox_utm32']
    for extent in tree.iter('extent'):
        for key,value in zip(('xmin','ymin','xmax','ymax'),b):
            node=extent.find(key)
            if node is not None:node.text=str(value)
    for extent in tree.iter('DefaultViewExtent'):
        for key,value in zip(('xmin','ymin','xmax','ymax'),b):extent.set(key,str(value))
    tree.write(base/'basis/geodaten/winterwald.qgs',encoding='utf-8',xml_declaration=True)
def status(args):
    base=data_root(args);site=read_json(ROOT/'config/site.json')
    print(f'Daten: {base}\nWaldgrenze im Gelände bestätigt: {site["aoi_confirmed"]}')
    for name in SCHEMA:
        p=field_path(base,name)
        print(f'{name}: {len(table(p)[1]) if p.exists() else "FEHLT"} Zeilen – {p}')
    print('ALS-Dateien:',len(list((base/'basis/raw/als').glob('*.la[sz]'))))
    print('Luftbilder:',len(list((base/'basis/raw/dop').glob('*.jp2'))))
    print('Werkzeuge:',', '.join(k+'='+str(bool(shutil.which(k))) for k in ('Rscript','quarto','gdalinfo')))
    print('PALM-Adapter für diesen Standort: noch nicht angeschlossen. Kein Solverlauf erzeugt.')
def tile_keys(bbox):
    x0,y0,x1,y1=bbox
    if not x0<x1 or not y0<y1:raise ValueError('Ungültige Beschaffungsausdehnung')
    return [(x,y) for x in range(math.floor(x0/1000),math.ceil(x1/1000)) for y in range(math.floor(y0/1000),math.ceil(y1/1000))]
class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.links.extend(v for k,v in attrs if k=='href' and v)
def catalog_assets(body,base_url,tiles,product):
    parser=Links();parser.feed(body);out=[]
    pattern=re.compile(r'^(?:3dm|dop10rgbi)_32_(\d+)_(\d+)_1_nw(?:_(\d{4}))?\.(laz|jp2)$')
    for href in parser.links:
        url=urljoin(base_url,href);filename=unquote(Path(urlparse(url).path).name);m=pattern.fullmatch(filename)
        if not m or (int(m[1]),int(m[2])) not in tiles:continue
        if (product=='als' and m[4]!='laz') or (product=='dop' and m[4]!='jp2'):continue
        if urlparse(url).scheme!='https' or urlparse(url).hostname!='www.opengeodata.nrw.de':continue
        out.append({'product':product,'tile':f'{m[1]}_{m[2]}','filename':filename,'url':url,'acquisition_date':None,'leaf_state':None,'license':'dl-de/zero-2-0'})
    return sorted({x['filename']:x for x in out}.values(),key=lambda x:x['filename'])
def nrw_plan(args):
    base=data_root(args);site=read_json(ROOT/'config/site.json');tiles=tile_keys(site['acquisition_bbox_utm32']);assets=[]
    for product in ('als','dop'):
        index=getattr(args,product+'_index',None);url=site['catalogs'][product]
        if index:body=Path(index).read_text(encoding='utf-8')
        elif args.online:
            with urlopen(url,timeout=60) as r:body=r.read().decode('utf-8')
        else:continue
        found=catalog_assets(body,url,set(tiles),product);assets+=found
        present={x['tile'] for x in found}
        missing=[f'{x}_{y}' for x,y in tiles if f'{x}_{y}' not in present]
        if missing:raise ValueError(f'{product}: Kacheln fehlen im Katalog: {missing}. Kein vollständiger Downloadplan gespeichert.')
    plan={'schema_version':1,'created_utc':stamp(),'site_config_sha256':sha(ROOT/'config/site.json'),'bbox_utm32':site['acquisition_bbox_utm32'],'tiles':tiles,'resolved':bool(assets),'assets':assets,'note':'Aufnahmedatum aus Produktmetadaten nachtragen; Jahreszahl im DOP-Dateinamen ist kein exaktes Aufnahmedatum.'}
    write_json(base/'basis/metadaten/nrw-plan.json',plan)
    print('Downloadplan:',base/'basis/metadaten/nrw-plan.json')
    for asset in assets:print(asset['product'].upper(),asset['tile'],asset['filename'])
def nrw_download(args):
    base=data_root(args);p=base/'basis/metadaten/nrw-plan.json';plan=read_json(p)
    if not plan['assets']:raise ValueError('Plan enthält noch keine aus dem Katalog aufgelösten URLs. nrw-plan --online ausführen.')
    if plan['site_config_sha256']!=sha(ROOT/'config/site.json'):raise ValueError('Standortkonfiguration geändert. Downloadplan neu erzeugen.')
    manifest_path=base/'basis/metadaten/downloads.json';records=read_json(manifest_path) if manifest_path.exists() else []
    by_name={r['filename']:r for r in records}
    for asset in plan['assets']:
        filename=asset['filename'];p=base/'basis/raw'/asset['product']/filename
        u=urlparse(asset['url'])
        if u.scheme!='https' or u.hostname!='www.opengeodata.nrw.de' or Path(filename).name!=filename:raise ValueError('Unzulässige Downloadadresse oder Dateiname')
        if p.exists():
            previous=by_name.get(filename)
            if previous and sha(p)==previous['sha256']:print('Bereits geprüft:',filename);continue
            raise ValueError(f'{p}: vorhandene Datei ohne passende Prüfsumme; Original nicht überschrieben')
        p.parent.mkdir(parents=True,exist_ok=True);part=p.with_suffix(p.suffix+'.part')
        with urlopen(asset['url'],timeout=120) as r,part.open('wb') as f:
            shutil.copyfileobj(r,f)
        if not part.stat().st_size:raise ValueError(f'Leerer Download: {filename}')
        part.replace(p);record={**asset,'retrieved_utc':stamp(),'sha256':sha(p),'bytes':p.stat().st_size};records.append(record)
        write_json(manifest_path,records);print('Gespeichert:',filename)
def nrw_check(args):
    """Originaldateien mit dem vereinbarten Downloadplan und Manifest vergleichen."""
    base=data_root(args)
    plan=read_json(base/'basis/metadaten/nrw-plan.json')
    if plan['site_config_sha256']!=sha(ROOT/'config/site.json'):
        raise ValueError('Der Ausschnitt wurde verändert. Zuerst neu planen und die Auswahl prüfen.')
    if not plan.get('resolved') or not plan.get('assets'):
        raise ValueError('Es liegt noch kein aufgelöster Downloadplan vor. Schritt 02: planen.')
    manifest=read_json(base/'basis/metadaten/downloads.json')
    records={r['filename']:r for r in manifest}
    for asset in plan['assets']:
        filename=asset['filename'];record=records.get(filename)
        path=base/'basis/raw'/asset['product']/filename
        if not record or record.get('url')!=asset['url'] or not path.is_file():
            raise ValueError('Datei oder Herkunft fehlt: '+filename+'. Schritt 02: laden.')
        if path.stat().st_size!=record['bytes'] or sha(path)!=record['sha256']:
            raise ValueError('Originaldatei weicht vom Download ab: '+filename)
        print('Geprüft:',filename)
    print('Die geplanten Originaldateien sind vollständig und unverändert vorhanden.')
def field_findings(base):
    errors=[];notes=[];rows={}
    for name,columns in SCHEMA.items():
        p=field_path(base,name)
        if not p.exists():errors.append(f'{name}: Datei fehlt');rows[name]=[];continue
        cols,data=table(p);rows[name]=data
        if cols!=columns:errors.append(f'{name}: Spalten weichen von der verlinkten Vorlage ab')
        if not data:notes.append(f'{name}: noch keine Einträge')
    for name,key in [('referenzen','reference_id'),('stationen','deployment_id'),('begehungen','visit_id'),('forschungslogbuch','decision_id'),('zeitfenster','window_id')]:
        seen=set()
        for i,r in enumerate(rows[name],2):
            value=r.get(key,'')
            if not value or value in seen:errors.append(f'{name}:{i}: {key} fehlt oder ist doppelt')
            seen.add(value)
    units={};blocks={}
    for i,r in enumerate(rows['referenzen'],2):
        role=r.get('role');unit=r.get('unit_id');block=r.get('block_id')
        if role not in ('entwicklung','pruefung'):errors.append(f'referenzen:{i}: role muss entwicklung oder pruefung sein')
        if r.get('class') not in read_json(ROOT/'config/site.json')['classes']:errors.append(f'referenzen:{i}: Klasse nicht im Klassenschlüssel')
        if not unit or not block:errors.append(f'referenzen:{i}: unit_id und block_id sind Pflicht')
        if unit in units and units[unit]!=role:errors.append(f'referenzen:{i}: dieselbe Einheit in Entwicklung und Prüfung')
        if block in blocks and blocks[block]!=role:errors.append(f'referenzen:{i}: räumlicher Block in Entwicklung und Prüfung')
        units[unit]=role;blocks[block]=role
        try:
            if finite(r['position_uncertainty_m'])<0:raise ValueError()
            datetime.fromisoformat(r['date'])
        except (ValueError,KeyError):errors.append(f'referenzen:{i}: Datum oder Positionsunsicherheit ungültig')
    deployments={r.get('deployment_id'):r for r in rows['stationen']}
    for name in ('referenzen','stationen'):
        for i,r in enumerate(rows[name],2):
            try:
                x,y=finite(r['easting']),finite(r['northing'])
                if not 200000<x<800000 or not 5400000<y<6000000:raise ValueError()
            except (ValueError,KeyError):errors.append(f'{name}:{i}: Koordinaten nicht plausibel für UTM32/NRW')
    for i,r in enumerate(rows['stationen'],2):
        try:
            begin=utc(r['start_utc']);end=utc(r['end_utc']) if r['end_utc'] else None
            if end and end<=begin:raise ValueError()
            if finite(r['interval_seconds'])<=0:raise ValueError()
            if r['role'] not in ('bestand','freiflaeche','vergleich'):raise ValueError()
            if r['time_support'] not in ('instant','interval_start','interval_center','interval_end'):raise ValueError()
            if bool(r['height_agl_m'])==bool(r['depth_m']):raise ValueError()
            if finite(r['height_agl_m'] or r['depth_m'])<0:raise ValueError()
            if not r['sensor_id'] or not r['variable'] or not r['unit']:raise ValueError()
        except (ValueError,KeyError):errors.append(f'stationen:{i}: Einsatzzeit, Höhe/Tiefe, Rolle, Messgröße oder Zeitunterstützung ungültig')
    seen=set()
    for i,r in enumerate(rows['messungen'],2):
        try:
            t=utc(r['timestamp_utc']);d=deployments[r['deployment_id']];finite(r['value'])
            if t<utc(d['start_utc']) or (d['end_utc'] and t>=utc(d['end_utc'])):raise ValueError('außerhalb Einsatzzeit')
            key=(t,r['deployment_id'])
            if key in seen:raise ValueError('doppelter Zeitpunkt pro Einsatz')
            seen.add(key)
            if r['qc'] not in ('ok','verdacht','verworfen'):raise ValueError('qc muss ok, verdacht oder verworfen sein')
        except (ValueError,KeyError) as e:errors.append(f'messungen:{i}: {e}')
    windows=[]
    for i,r in enumerate(rows['zeitfenster'],2):
        try:
            lo,hi=utc(r['start_utc']),utc(r['end_utc'])
            if hi<=lo or r['role'] not in ('entwicklung','pruefung'):raise ValueError()
            for other_lo,other_hi in windows:
                if max(lo,other_lo)<min(hi,other_hi):raise ValueError('Zeitfenster überlappen')
            windows.append((lo,hi))
        except (ValueError,KeyError):errors.append(f'zeitfenster:{i}: Rolle/Zeit ungültig oder Fenster überlappen')
    return errors,notes,rows

def field_check(args):
    base=data_root(args);errors,notes,_=field_findings(base);report(base,'feldpruefung',{'errors':errors,'notes':notes})
    for e in errors:print('FEHLER:',e)
    for n in notes:print('OFFEN:',n)
    if errors:raise ValueError(f'{len(errors)} Fehler; Details in protokolle/feldpruefung.json')
    print('Formale Prüfung bestanden. Leere Tabellen bedeuten noch keine vollständige Feldaufnahme.')
def sensor_compare(args):
    base=data_root(args);errors,_,rows=field_findings(base)
    if errors:raise ValueError('Zuerst feld-pruefen ausführen und die gemeldeten Fehler beheben')
    deps={r['deployment_id']:r for r in rows['stationen'] if r['role']=='vergleich' and r['variable']=='air_temperature' and r['unit']=='degC'}
    if len(deps)<2:raise ValueError('Mindestens zwei Vergleichseinsätze für air_temperature/degC in stationen.csv nötig')
    supports={(d['time_support'],d['interval_seconds']) for d in deps.values()}
    if len(supports)!=1:raise ValueError('Vergleichseinsätze brauchen gleiche Zeitunterstützung und Intervalle; vorab begründet harmonisieren')
    by_time=defaultdict(dict)
    for r in rows['messungen']:
        if r['deployment_id'] in deps and r['qc']=='ok':by_time[utc(r['timestamp_utc'])][r['deployment_id']]=finite(r['value'])
    common={t:v for t,v in by_time.items() if set(v)==set(deps)}
    if not common:raise ValueError('Keine gemeinsamen gültigen Zeitpunkte aller Vergleichseinsätze')
    output=[]
    for id_ in sorted(deps):
        diffs=[v[id_]-statistics.median(v.values()) for v in common.values()]
        output.append({'deployment_id':id_,'n':len(diffs),'mean_difference_k':statistics.mean(diffs),'mae_to_group_median_k':statistics.mean(map(abs,diffs)),'min_difference_k':min(diffs),'max_difference_k':max(diffs)})
    write_csv(base/'auswertung/sensorvergleich.csv',list(output[0]),output)
    report(base,'sensorvergleich',{'common_timestamps':len(common),'input_sha256':{'stationen':sha(field_path(base,'stationen')),'messungen':sha(field_path(base,'messungen'))},'reference':'Gruppenmedian; keine Referenzkalibrierung, keine automatische Korrektur'})
    print('Ergebnis: auswertung/sensorvergleich.csv; Differenzen zum Gruppenmedian, keine Kalibrierung.')
def comparison_metrics(records,windows):
    if not windows:raise ValueError('Kein Prüfzeitraum in zeitfenster.csv festgelegt')
    by_key={};variants=set();obs={}
    for r in records:
        t=utc(r['timestamp_utc'])
        if not any(a<=t<b for a,b in windows):continue
        station=r['deployment_id'];variant=r['variant'];key=(station,t,variant)
        if key in by_key:raise ValueError('Doppelter Stations-/Zeit-/Varianten-Eintrag')
        o,s=finite(r['observed_c']),finite(r['simulated_c'])
        if (station,t) in obs and abs(obs[station,t]-o)>1e-8:raise ValueError('Unterschiedliche Beobachtung für denselben Stationszeitpunkt')
        obs[station,t]=o;by_key[key]=s-o;variants.add(variant)
    if len(variants)<2:raise ValueError('Mindestens zwei Varianten im Prüfzeitraum erforderlich')
    common=[key for key in obs if all((*key,v) in by_key for v in variants)]
    if not common:raise ValueError('Keine gemeinsamen Stations-/Zeitpaare aller Varianten')
    groups=defaultdict(list)
    for station,t in common:
        for v in variants:groups[station,v].append(by_key[station,t,v])
    out=[]
    for (station,v),diff in sorted(groups.items()):out.append({'deployment_id':station,'variant':v,'n':len(diff),'mae_k':statistics.mean(map(abs,diff)),'rmse_k':math.sqrt(statistics.mean(d*d for d in diff)),'bias_k':statistics.mean(diff)})
    total={v:statistics.mean(r['mae_k'] for r in out if r['variant']==v) for v in sorted(variants)}
    return out,{'station_mean_mae_k':total,'common_pairs':len(common),'available_pairs':len(obs),'excluded_incomplete_pairs':len(obs)-len(common)}
def compare(args):
    base=data_root(args);errors,_,rows=field_findings(base)
    if errors:raise ValueError('Zuerst Fehler aus feld-pruefen beheben')
    windows=[(utc(r['start_utc']),utc(r['end_utc'])) for r in rows['zeitfenster'] if r['role']=='pruefung']
    ids={r['deployment_id'] for r in rows['stationen'] if r['role']=='bestand' and r['variable']=='air_temperature' and r['unit']=='degC'}
    if any(r['deployment_id'] not in ids for r in rows['vergleich']):raise ValueError('Vergleich enthält unbekannte oder nicht passende Bestands-Temperatureinsätze')
    out,summary=comparison_metrics(rows['vergleich'],windows)
    write_csv(base/'auswertung/temperaturfehler.csv',list(out[0]),out)
    report(base,'temperaturvergleich',{**summary,'vergleich_sha256':sha(field_path(base,'vergleich')),'zeitfenster_sha256':sha(field_path(base,'zeitfenster'))})
    print(json.dumps(summary,ensure_ascii=False,indent=2))
def source_state():
    result={}
    patterns={'tls':['src/*.R','src/*.py','LICENSE'],'rf':['src/*.R','src/functions/*.R','src/functions/*.r','LICENSE'],'klimacheck':['core/klimacheck_core/*.py','spec/standortpaket.md','LICENSE'],'engine':['metashape_qc_engine/**/*.py','pyproject.toml','LICENSE']}
    for key,path in local().get('upstream_paths',{}).items():
        p=Path(path)
        if not p.is_dir():result[key]={'available':False};continue
        def git(*args):return subprocess.run(['git','-C',str(p),*args],capture_output=True,text=True,check=True).stdout.strip()
        files=sorted({f for pattern in patterns[key] for f in p.glob(pattern) if f.is_file()})
        try:head=git('rev-parse','HEAD');dirty=bool(git('status','--porcelain'))
        except subprocess.CalledProcessError:head=None;dirty=True
        result[key]={'available':True,'commit':head,'dirty':dirty,'files':{str(f.relative_to(p)):sha(f) for f in files}}
    return result

def sources(args, required=None):
    state=source_state();lock=ROOT/'upstream.lock.json'
    if args.lock:write_json(lock,{'created_utc':stamp(),'sources':state});print('Quellstände festgehalten:',lock)
    elif lock.exists():
        expected=read_json(lock)['sources']
        keys=required or tuple(expected)
        if any(state.get(key)!=expected.get(key) for key in keys):raise ValueError('Quellstände weichen von upstream.lock.json ab. Betreuung: Änderungen prüfen und neuen Stand festlegen.')
        print('Quellstände stimmen mit upstream.lock.json überein.')
    else:raise ValueError('Noch kein upstream.lock.json. Betreuung: quellen-pruefen --lock')
    if args.snapshot:
        base=data_root(args)
        for key,s in state.items():
            if not s['available']:continue
            identity=hashlib.sha256(json.dumps(s,sort_keys=True).encode()).hexdigest()[:16]
            out=base/'upstream'/f'{key}-{identity}.tar.gz';out.parent.mkdir(parents=True,exist_ok=True)
            if not out.exists():
                with tarfile.open(out,'w:gz') as archive:
                    p=Path(local()['upstream_paths'][key])
                    for name in s['files']:archive.add(p/name,arcname=key+'/'+name)
            print('Quellsicherung:',out)
    for k,s in state.items():print(k,s['commit'] if s['available'] else 'FEHLT','lokal verändert' if s.get('dirty') else '')

def geo(args):
    base=data_root(args)
    if args.command in ('rf','rf-pruefen'):
        errors,_,_=field_findings(base)
        if errors:raise ValueError('Vor RF zuerst feld-pruefen ausführen: '+'; '.join(errors))
    # Keine privaten Git-Checkouts oder Rechnerpfade auf dem Kandidatenrechner voraussetzen.
    from quellen import pruefen
    provenance=pruefen(ROOT)
    run=base/'laeufe'/(stamp().replace(':','-')+'-'+uuid.uuid4().hex[:6]);run.mkdir(parents=True)
    config={'data_root':str(base),'site':read_json(ROOT/'config/site.json'),'upstream_paths':{'tls':str(ROOT/'quellen/tls'),'rf':str(ROOT/'quellen/envimetR')},'run_dir':str(run),'source_provenance':provenance,'course_scripts_sha256':{name:sha(ROOT/name) for name in ('scripts/geo.R','scripts/kurs.py','scripts/quellen.py')},'site_config_sha256':sha(ROOT/'config/site.json'),'input_sha256':{str(p.relative_to(base)):sha(p) for p in (list((base/'basis/raw/als').glob('*.la[sz]'))+list((base/'basis/raw/dop').glob('*.jp2'))+[field_path(base,'referenzen')]) if p.is_file()}}
    write_json(run/'config.json',config)
    with (run/'verarbeitung.log').open('w') as log:
        proc=subprocess.run([local().get('rscript') or 'Rscript',str(ROOT/'scripts/geo.R'),args.command,str(run/'config.json')],stdout=log,stderr=subprocess.STDOUT)
    if proc.returncode:raise ValueError(f'Verarbeitung abgebrochen. Protokoll: {run}/verarbeitung.log')
    print('Fertig. Protokoll:',run/'verarbeitung.log')
def course_check(args):
    qmd=[ROOT/'index.qmd',*(ROOT/'pages').glob('*.qmd')];bib=(ROOT/'references.bib').read_text();keys=set(re.findall(r'@\w+\{([^,]+),',bib));errors=[]
    for p in qmd:
        text=p.read_text()
        for key in re.findall(r'(?<![\w/])@([a-z][a-z0-9]+)',text):
            if key not in keys:errors.append(f'{p.name}: unbekannter Literaturverweis {key}')
        for target in re.findall(r'\]\(([^ )]+)',text):
            if ':' in target or target.startswith('#'):continue
            path=unquote(target.split('#')[0])
            if path and not (p.parent/path).exists() and not (Path(str(p.parent/path)).with_suffix('.qmd').exists() and Path(path).suffix in ('.pdf','.docx')):errors.append(f'{p.name}: Link fehlt: {target}')
    if errors:raise ValueError('\n'.join(errors))
    print(f'{len(qmd)} Quarto-Seiten: lokale Links und Literaturverweise geprüft.')
def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    for cmd in ('start','status','nrw-plan','nrw-download','nrw-pruefen','feld-pruefen','sensorvergleich','vergleichen','quellen-pruefen','geo','rf','rf-pruefen','kurs-pruefen'):
        p=sub.add_parser(cmd);p.add_argument('--data-root')
        if cmd=='nrw-plan':
            p.add_argument('--online',action='store_true');p.add_argument('--als-index');p.add_argument('--dop-index')
        if cmd=='quellen-pruefen':p.add_argument('--lock',action='store_true');p.add_argument('--snapshot',action='store_true')
    args=parser.parse_args(argv)
    functions={'start':start,'status':status,'nrw-plan':nrw_plan,'nrw-download':nrw_download,'nrw-pruefen':nrw_check,'feld-pruefen':field_check,'sensorvergleich':sensor_compare,'vergleichen':compare,'quellen-pruefen':sources,'geo':geo,'rf':geo,'rf-pruefen':geo,'kurs-pruefen':course_check}
    try:functions[args.command](args)
    except (ValueError,OSError,KeyError,json.JSONDecodeError) as e:print('ABBRUCH:',e,file=sys.stderr);return 2
    return 0
if __name__=='__main__':sys.exit(main())
