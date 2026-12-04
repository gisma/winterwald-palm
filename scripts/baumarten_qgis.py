"""QGIS-Vorlage und GeoPackage-Austausch für Baumartenpolygone."""
from __future__ import annotations
import json,os
from pathlib import Path
import baumarten
_application=None

def definitions():
    s=baumarten.schema()
    return [('baumflaechen',s['reference_fields'],'reference_id',True),('arten',s['taxon_fields'],'taxon_id',False)]

def create_project(destination):
    global _application
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    from qgis import core as q
    from qgis.PyQt.QtCore import QVariant
    if q.QgsApplication.instance() is None:
        _application=q.QgsApplication([],False);_application.initQgis()
    project=q.QgsProject();project.setCrs(q.QgsCoordinateReferenceSystem('EPSG:25832'));project.setEllipsoid('WGS84')
    layers={};gpkg=destination/'baumarten.gpkg'
    for table,fields,primary,spatial in definitions():
        memory=q.QgsVectorLayer('Polygon?crs=EPSG:4326' if spatial else 'None',table,'memory')
        memory.dataProvider().addAttributes([q.QgsField(f['name'],{'number':QVariant.Double,'integer':QVariant.Int}.get(f['type'],QVariant.String)) for f in fields]);memory.updateFields()
        options=q.QgsVectorFileWriter.SaveVectorOptions();options.driverName='GPKG';options.layerName=table
        if gpkg.exists():options.actionOnExistingFile=q.QgsVectorFileWriter.CreateOrOverwriteLayer
        result=q.QgsVectorFileWriter.writeAsVectorFormatV3(memory,str(gpkg),project.transformContext(),options)
        if result[0]!=q.QgsVectorFileWriter.NoError:raise ValueError('Leeres Baumarten-GeoPackage konnte nicht erstellt werden.')
        layer=q.QgsVectorLayer(str(gpkg)+'|layername='+table,'Baumkronen und Bestandsflächen' if spatial else 'Artbestimmungen','ogr')
        if not layer.isValid():raise ValueError('Baumartenlayer konnte nicht geöffnet werden.')
        project.addMapLayer(layer);layers[table]=layer
        form=layer.editFormConfig();form.setLayout(q.QgsEditFormConfig.TabLayout);containers={};hard=q.QgsFieldConstraints.ConstraintStrengthHard
        layer.setEditorWidgetSetup(layer.fields().indexOf('fid'),q.QgsEditorWidgetSetup('Hidden',{}))
        for f in fields:
            name=f['name'];index=layer.fields().indexOf(name);layer.setFieldAlias(index,f['label'])
            if f['section'] not in containers:
                group=q.QgsAttributeEditorContainer(f['section'],form.invisibleRootContainer());form.invisibleRootContainer().addChildElement(group);containers[f['section']]=group
            containers[f['section']].addChildElement(q.QgsAttributeEditorField(name,index,containers[f['section']]))
            widget,config='TextEdit',{'IsMultiline':f['type']=='multiline'};rules=[]
            if f.get('required'):
                layer.setFieldConstraint(index,q.QgsFieldConstraints.ConstraintNotNull,hard);rules.append(f'length(trim(to_string("{name}"))) > 0')
            if name==primary:
                layer.setDefaultValueDefinition(index,q.QgsDefaultValue("uuid('WithoutBraces')"));layer.setFieldConstraint(index,q.QgsFieldConstraints.ConstraintUnique,hard)
            if f['type']=='select':
                widget,config='ValueMap',{'map':[{label:value} for value,label in f['options'].items()]};rules.append('"'+name+'" IN ('+','.join("'"+v+"'" for v in f['options'])+')')
            if f['type']=='reference':widget,config='ValueRelation',{'Layer':layers['baumflaechen'].id(),'Key':'reference_id','Value':'unit_id','AllowNull':False}
            if f['type']=='photo':widget,config='ExternalResource',{'RelativeStorage':1,'DocumentViewer':1,'StorageMode':0}
            if f['type'] in ('number','integer'):
                rules.append(f'"{name}" >= {f.get("min",-1e15)}')
                if 'max' in f:rules.append(f'"{name}" <= {f["max"]}')
            if f['type']=='timestamp':rules.append(f'''regexp_match("{name}", '^\\\\d{{4}}-\\\\d{{2}}-\\\\d{{2}}T\\\\d{{2}}:\\\\d{{2}}:\\\\d{{2}}(Z|[+-]\\\\d{{2}}:\\\\d{{2}})$') AND to_datetime("{name}") IS NOT NULL''')
            if name=='role':
                layer.setDefaultValueDefinition(index,q.QgsDefaultValue("'offen'"));rules.append('"role" = \'offen\' OR length(trim("block_id")) > 0')
            if name=='composition_complete':layer.setDefaultValueDefinition(index,q.QgsDefaultValue("'unklar'"))
            if rules:
                expression=' AND '.join('('+r+')' for r in rules)
                if not f.get('required'):expression=f'"{name}" IS NULL OR trim(to_string("{name}")) = \'\' OR ({expression})'
                layer.setConstraintExpression(index,expression,f.get('help',f['label']));layer.setFieldConstraint(index,q.QgsFieldConstraints.ConstraintExpression,hard)
            layer.setEditorWidgetSetup(index,q.QgsEditorWidgetSetup(widget,config))
        layer.setEditFormConfig(form);layer.setDisplayExpression('"unit_id" || \' · \' || "role"' if spatial else 'coalesce("scientific_name",\'Unbestimmt\') || \' · \' || "identification_status"')
        if spatial:
            symbol=q.QgsFillSymbol.createSimple({'color':'24,122,82,60','outline_color':'18,86,60,255','outline_width':'0.5'})
            layer.renderer().setSymbol(symbol)
    relation=q.QgsRelation(q.QgsRelationContext(project));relation.setId('polygon_arten');relation.setName('Artbestimmungen');relation.setReferencedLayer(layers['baumflaechen'].id());relation.setReferencingLayer(layers['arten'].id());relation.addFieldPair('reference_id','reference_id');project.relationManager().addRelation(relation)
    if not relation.isValid():raise ValueError('Polygon-/Artenbeziehung ist ungültig.')
    form=layers['baumflaechen'].editFormConfig();tab=q.QgsAttributeEditorContainer('Artbestimmungen',form.invisibleRootContainer());form.invisibleRootContainer().addChildElement(tab);tab.addChildElement(q.QgsAttributeEditorRelation('polygon_arten',relation,tab));layers['baumflaechen'].setEditFormConfig(form)
    project.setTitle('Winterwald · Baumarten-Groundtruth als Polygone');project.setFilePathStorage(q.Qgis.FilePathType.Relative)
    if not project.write(str(destination/'baumarten.qgs')):raise ValueError('Baumartenprojekt konnte nicht vollständig geschrieben werden.')
    project.clear()

def _ogr():
    try:from osgeo import ogr
    except ImportError:raise ValueError('GDAL/OGR fehlt; Austausch in der QGIS-Python-Umgebung ausführen.') from None
    ogr.DontUseExceptions();return ogr

def read_dataset(dataset):
    value=baumarten.empty()
    for table,fields,primary,spatial in definitions():
        layer=dataset.GetLayerByName(table)
        if layer is None:raise ValueError('GeoPackage entspricht nicht der Baumartenvorlage.')
        layer.ResetReading()
        for feature in layer:
            row={f['name']:feature.GetField(f['name']) for f in fields}
            if spatial:
                geom=feature.GetGeometryRef()
                if geom is None or geom.IsEmpty() or not geom.IsValid():raise ValueError('Referenzpolygon fehlt oder ist geometrisch ungültig.')
                value['features'].append({'type':'Feature','id':row['reference_id'],'properties':row,'geometry':json.loads(geom.ExportToJson(['COORDINATE_PRECISION=15']))})
            else:value['taxa'].append(row)
    return baumarten.validate(value)

def exchange(project,path,importing):
    ogr=_ogr();dataset=ogr.Open(str(project/'baumarten.gpkg'),int(importing))
    if dataset is None:raise ValueError('Baumarten-GeoPackage fehlt oder ist nicht zugänglich.')
    current=read_dataset(dataset)
    if not importing:
        with path.open('x',encoding='utf-8') as stream:json.dump(current,stream,ensure_ascii=False,indent=2);stream.write('\n')
        return len(current['features'])+len(current['taxa'])
    incoming=baumarten.load(path);merged=baumarten.empty();merged['features']=current['features']+incoming['features'];merged['taxa']=current['taxa']+incoming['taxa'];baumarten.validate(merged)
    if dataset.StartTransaction()!=0:raise ValueError('GeoPackage-Transaktion konnte nicht gestartet werden.')
    count=0
    try:
        for table,fields,primary,spatial in definitions():
            layer=dataset.GetLayerByName(table)
            for record in incoming['features' if spatial else 'taxa']:
                row=record['properties'] if spatial else record;feature=ogr.Feature(layer.GetLayerDefn())
                for f in fields:
                    value=row[f['name']]
                    if value:
                        if f['type'] in ('number','integer'):value=int(float(value)) if f['type']=='integer' else float(value)
                        feature.SetField(f['name'],value)
                if spatial:
                    geom=ogr.CreateGeometryFromJson(json.dumps(record['geometry']))
                    if geom is None or not geom.IsValid():raise ValueError('Importpolygon ist geometrisch ungültig.')
                    feature.SetGeometry(geom)
                if layer.CreateFeature(feature)!=0:raise ValueError('Datensatz konnte nicht importiert werden.')
                count+=1
        if dataset.CommitTransaction()!=0:raise ValueError('Baumartenimport konnte nicht gespeichert werden.')
    except Exception:dataset.RollbackTransaction();raise
    finally:dataset=None
    return count
