"""QGIS-Projektaufbau und transaktionaler Austausch mit dem Feld-GeoPackage."""
from __future__ import annotations

import json
import os

from .formular import FormularError, empty, load, schema, validate

_application = None


def modules():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    try:
        from qgis import core
        from qgis.PyQt.QtCore import QVariant
    except ImportError:
        raise FormularError('PyQGIS fehlt. In der QGIS-Python-Umgebung ausführen; unter Linux häufig /usr/bin/python3. Für nur das Webformular --nur-web verwenden.') from None
    return core, QVariant


def tables():
    s = schema()
    return [('hubs', s['hub_fields'], 'hub_id', True),
            *[(g['id'], s['deployment_fields'], 'deployment_id', True) for g in s['groups']],
            ('mappings', s['mapping_fields'], 'mapping_id', False)]


def create_project(destination):
    global _application
    q, variant = modules()
    if q.QgsApplication.instance() is None:
        _application = q.QgsApplication([], False)
        _application.initQgis()
    project = q.QgsProject()
    project.setCrs(q.QgsCoordinateReferenceSystem('EPSG:4326'))
    layers = {}
    groups = {g['id']: g for g in schema()['groups']}
    gpkg = destination / 'feldaufnahme.gpkg'
    for table, fields, primary, spatial in tables():
        memory = q.QgsVectorLayer('Point?crs=EPSG:4326' if spatial else 'None', table, 'memory')
        types = {'number': variant.Double, 'integer': variant.Int}
        memory.dataProvider().addAttributes([q.QgsField(f['name'], types.get(f['type'], variant.String)) for f in fields])
        memory.updateFields()
        options = q.QgsVectorFileWriter.SaveVectorOptions()
        options.driverName, options.layerName = 'GPKG', table
        if gpkg.exists():
            options.actionOnExistingFile = q.QgsVectorFileWriter.CreateOrOverwriteLayer
        written = q.QgsVectorFileWriter.writeAsVectorFormatV3(memory, str(gpkg), project.transformContext(), options)
        if written[0] != q.QgsVectorFileWriter.NoError:
            raise FormularError('Leeres GeoPackage konnte nicht erstellt werden.')
        title = groups[table]['label'] if table in groups else {'hubs': 'Hub-Installationen', 'mappings': 'Messgrößen und Cloud-Zuordnung'}[table]
        layer = q.QgsVectorLayer(str(gpkg) + '|layername=' + table, title, 'ogr')
        if not layer.isValid():
            raise FormularError('Erzeugte Formulartabelle lässt sich nicht öffnen.')
        project.addMapLayer(layer)
        layers[table] = layer
        layer.setAbstract(groups[table]['models'] + '\n' + groups[table]['quantities'] if table in groups else schema()['capacity_reference'])
        form = layer.editFormConfig()
        form.setLayout(q.QgsEditFormConfig.TabLayout)
        containers = {}
        layer.setEditorWidgetSetup(layer.fields().indexOf('fid'), q.QgsEditorWidgetSetup('Hidden', {}))
        hard = q.QgsFieldConstraints.ConstraintStrengthHard
        for f in fields:
            name, index = f['name'], layer.fields().indexOf(f['name'])
            layer.setFieldAlias(index, f['label'])
            if f['section'] not in containers:
                container = q.QgsAttributeEditorContainer(f['section'], form.invisibleRootContainer())
                form.invisibleRootContainer().addChildElement(container)
                containers[f['section']] = container
            containers[f['section']].addChildElement(q.QgsAttributeEditorField(name, index, containers[f['section']]))
            widget, config = 'TextEdit', {'IsMultiline': f['type'] == 'multiline'}
            rules = []
            if f.get('required'):
                layer.setFieldConstraint(index, q.QgsFieldConstraints.ConstraintNotNull, hard)
                rules.append(f'length(trim(to_string("{name}"))) > 0')
            if name == primary:
                layer.setDefaultValueDefinition(index, q.QgsDefaultValue("uuid('WithoutBraces')"))
                layer.setFieldConstraint(index, q.QgsFieldConstraints.ConstraintUnique, hard)
            if f['type'] == 'select':
                widget, config = 'ValueMap', {'map': [{label: value} for value, label in f['options'].items()]}
                rules.append('"' + name + '" IN (' + ','.join("'" + v + "'" for v in f['options']) + ')')
            if f['type'] == 'hub':
                widget, config = 'ValueRelation', {'Layer': layers['hubs'].id(), 'Key': 'hub_id', 'Value': 'name', 'AllowNull': False}
            if f['type'] == 'photo':
                widget, config = 'ExternalResource', {'RelativeStorage': 1, 'DefaultRoot': '', 'DocumentViewer': 1, 'StorageMode': 0}
            if f['type'] in ('number', 'integer'):
                rules.append(f'"{name}" >= {f.get("min", -1e15)}')
                maximum = groups[table]['capacity'] if name == 'channel' else f.get('max')
                if maximum is not None:
                    rules.append(f'"{name}" <= {maximum}')
            if name in ('longitude', 'latitude'):
                axis = 'x' if name == 'longitude' else 'y'
                layer.setDefaultValueDefinition(index, q.QgsDefaultValue(f'{axis}($geometry)', True))
                form.setReadOnly(index, True)
            if f['type'] == 'timestamp':
                rules.append(f'''regexp_match("{name}", '^\\\\d{{4}}-\\\\d{{2}}-\\\\d{{2}}T\\\\d{{2}}:\\\\d{{2}}:\\\\d{{2}}(Z|[+-]\\\\d{{2}}:\\\\d{{2}})$') AND to_datetime("{name}") IS NOT NULL''')
            if name == 'height_m':
                rules.append('"depth_m" IS NULL OR "height_m" IS NULL')
            if name == 'end_utc':
                rules.append('to_datetime("end_utc") > to_datetime("start_utc")')
            if name == 'verification':
                rules.append('"verification" != \'bestaetigt\' OR (length(trim("api_field")) > 0 AND length(trim("evidence")) > 0)')
            if rules:
                expression = ' AND '.join('(' + r + ')' for r in rules)
                if not f.get('required'):
                    expression = f'"{name}" IS NULL OR trim(to_string("{name}")) = \'\' OR ({expression})'
                layer.setConstraintExpression(index, expression, f.get('help', f['label']))
                layer.setFieldConstraint(index, q.QgsFieldConstraints.ConstraintExpression, hard)
            layer.setEditorWidgetSetup(index, q.QgsEditorWidgetSetup(widget, config))
        layer.setEditFormConfig(form)
        layer.setDisplayExpression('"name"' if table == 'hubs' else ('"variable" || \' · \' || "api_field"' if table == 'mappings' else '"sensor_id" || \' · Kanal \' || "channel" || \' · \' || "site_id"'))
    def relation(parent, child, parent_key, child_key, relation_id, title, tab):
        rel = q.QgsRelation(q.QgsRelationContext(project))
        rel.setId(relation_id)
        rel.setName(title)
        rel.setReferencedLayer(parent.id())
        rel.setReferencingLayer(child.id())
        rel.addFieldPair(child_key, parent_key)
        project.relationManager().addRelation(rel)
        if not rel.isValid():
            raise FormularError('Formularbeziehung konnte nicht eingerichtet werden.')
        form = parent.editFormConfig()
        container = q.QgsAttributeEditorContainer(tab, form.invisibleRootContainer())
        form.invisibleRootContainer().addChildElement(container)
        container.addChildElement(q.QgsAttributeEditorRelation(relation_id, rel, container))
        parent.setEditFormConfig(form)
    for group in schema()['groups']:
        key = group['id']
        relation(layers['hubs'], layers[key], 'hub_id', 'hub_id', 'hub_' + key, group['label'], f'{group["label"]} · max. {group["capacity"]}')
        relation(layers[key], layers['mappings'], 'deployment_id', 'deployment_id', key + '_mappings', 'Messgrößen', 'Messgrößen und Cloud')
    project.setTitle('Ecowitt-Feldaufnahme · Hub und Sensorstandorte')
    project.setFilePathStorage(q.Qgis.FilePathType.Relative)
    if not project.write(str(destination / 'feldaufnahme.qgs')):
        raise FormularError('QField-Projekt konnte nicht vollständig geschrieben werden.')
    project.clear()


def _ogr():
    try:
        from osgeo import ogr
    except ImportError:
        raise FormularError('GDAL/OGR fehlt. Austausch in der QGIS-Python-Umgebung ausführen.') from None
    ogr.DontUseExceptions()
    return ogr


def _records(dataset):
    value = empty()
    for table, fields, _, spatial in tables():
        layer = dataset.GetLayerByName(table)
        if layer is None:
            raise FormularError('GeoPackage entspricht nicht der Formularvorlage.')
        layer.ResetReading()
        records = []
        for feature in layer:
            row = {f['name']: feature.GetField(f['name']) for f in fields}
            if spatial:
                geometry = feature.GetGeometryRef()
                if geometry is None or geometry.IsEmpty() or geometry.GetGeometryName() != 'POINT':
                    raise FormularError('Hub oder Sensorbelegung ohne gültige Punktgeometrie.')
                if row['longitude'] is None or row['latitude'] is None or abs(float(row['longitude']) - geometry.GetX()) > 1e-8 or abs(float(row['latitude']) - geometry.GetY()) > 1e-8:
                    raise FormularError('Punktgeometrie und Koordinatenfelder widersprechen sich.')
            records.append(row)
        if table in ('hubs', 'mappings'):
            value[table] = records
        else:
            value['deployments'][table] = records
    return validate(value)


def exchange(destination, path, importing):
    ogr = _ogr()
    dataset = ogr.Open(str(destination / 'feldaufnahme.gpkg'), int(importing))
    if dataset is None:
        raise FormularError('GeoPackage im Projektordner fehlt oder ist nicht zugänglich.')
    current = _records(dataset)
    if not importing:
        with path.open('x', encoding='utf-8') as stream:
            json.dump(current, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        return len(current['hubs']) + len(current['mappings']) + sum(map(len, current['deployments'].values()))
    incoming = load(path)
    merged = empty()
    # Append-only, vorhandene IDs und Zeitüberschneidungen werden abgewiesen.
    for key in ('hubs', 'mappings'):
        merged[key] = current[key] + incoming[key]
    for group in schema()['groups']:
        key = group['id']
        merged['deployments'][key] = current['deployments'][key] + incoming['deployments'][key]
    validate(merged)
    if dataset.StartTransaction() != 0:
        raise FormularError('GeoPackage-Transaktion konnte nicht gestartet werden.')
    count = 0
    try:
        for table, fields, _, spatial in tables():
            layer = dataset.GetLayerByName(table)
            records = incoming[table] if table in ('hubs', 'mappings') else incoming['deployments'][table]
            for row in records:
                feature = ogr.Feature(layer.GetLayerDefn())
                for f in fields:
                    value = row[f['name']]
                    if value:
                        if f['type'] in ('number', 'integer'):
                            value = int(float(value)) if f['type'] == 'integer' else float(value)
                        feature.SetField(f['name'], value)
                if spatial:
                    point = ogr.Geometry(ogr.wkbPoint)
                    point.AddPoint_2D(float(row['longitude']), float(row['latitude']))
                    feature.SetGeometry(point)
                if layer.CreateFeature(feature) != 0:
                    raise FormularError('Datensatz konnte nicht importiert werden.')
                count += 1
        if dataset.CommitTransaction() != 0:
            raise FormularError('GeoPackage konnte nicht gespeichert werden.')
    except Exception:
        dataset.RollbackTransaction()
        raise
    finally:
        dataset = None
    return count
