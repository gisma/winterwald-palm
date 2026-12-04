"""Ausschließlich synthetische Polygone und Taxonbezeichnungen; kein Feld-/Mobiltest."""
from pathlib import Path
import copy,json,sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import baumarten,baumarten_qgis
from test_baumarten import synthetic
from qgis.core import QgsProject,QgsExpression,QgsExpressionContext,QgsExpressionContextUtils

with tempfile.TemporaryDirectory(prefix='winterwald-arten-qgis-') as td:
    base=Path(td);project=baumarten.build_template(base/'Vorlage mit Umlaut Ä')
    p=QgsProject();assert p.read(str(project/'baumarten.qgs'))
    assert p.crs().authid()=='EPSG:25832'
    assert len(p.mapLayers())==2 and all(l.isValid() and l.featureCount()==0 for l in p.mapLayers().values())
    rels=p.relationManager().relations();assert len(rels)==1 and next(iter(rels.values())).isValid()
    p.clear()
    value=synthetic('bestand');first=value['features'][0];first['properties']['composition_complete']='ja'
    second=copy.deepcopy(value['taxa'][0]);second.update(taxon_id='SYNTHETISCH-T2',scientific_name='SYNTHETISCHES TAXON B',share_percent='40');value['taxa'][0]['share_percent']='60';value['taxa'].append(second)
    incoming=base/'SYNTHETISCH.json';incoming.write_text(json.dumps(value));expected=baumarten.validate(value)
    assert baumarten_qgis.exchange(project,incoming,True)==3
    output=base/'SYNTHETISCH-export.json';assert baumarten_qgis.exchange(project,output,False)==3
    actual=baumarten.load(output)
    assert actual['features']==expected['features']
    assert [t['taxon_id'] for t in actual['taxa']]==[t['taxon_id'] for t in expected['taxa']]
    assert [float(t['share_percent']) for t in actual['taxa']]==[60,40]
    assert [t['scientific_name'] for t in actual['taxa']]==[t['scientific_name'] for t in expected['taxa']]
    try:baumarten_qgis.exchange(project,incoming,True);raise AssertionError('Doppelimport zugelassen')
    except ValueError:pass
    p=QgsProject();assert p.read(str(project/'baumarten.qgs'))
    for layer in p.mapLayers().values():
        context=QgsExpressionContext();context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        for feature in layer.getFeatures():
            context.setFeature(feature)
            for field in layer.fields():
                expr=field.constraints().constraintExpression()
                if expr:
                    expression=QgsExpression(expr);assert not expression.hasParserError(),expr;assert expression.evaluate(context),(field.name(),expr,expression.evalErrorString())
    p.clear()
print('QGIS/GDAL: Polygonlayer, Artenbeziehung, leere Vorlage, gültige Feldbedingungen, synthetischer Mischbestand, JSON-Rundlauf und Doppelimport geprüft. Kein realer Arten-/Mobilnachweis.')
