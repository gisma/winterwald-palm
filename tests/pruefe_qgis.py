"""Zusatzprüfung mit installiertem PyQGIS; keine grafische Sitzung nötig.

Auf dem Entwicklungsrechner:
QT_QPA_PLATFORM=offscreen /usr/bin/python3 tests/pruefe_qgis.py
"""
import argparse
import contextlib
import io
from pathlib import Path
import shutil
import sys
import tempfile

from qgis.core import QgsApplication, QgsProject, QgsCoordinateTransform

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import kurs

app = QgsApplication([], False)
app.initQgis()
original = kurs.ROOT
try:
    with tempfile.TemporaryDirectory(prefix='winterwald-qgis-') as td:
        root = Path(td) / 'Änne Beispiel' / 'winterwald-palm'
        root.mkdir(parents=True)
        for name in ('config', 'templates', 'assets'):
            shutil.copytree(original / name, root / name)
        (root / 'config/local.json').unlink(missing_ok=True)
        kurs.ROOT = root
        # Abweichenden Ausschnitt prüfen: Die Vorlage muss die Konfiguration übernehmen.
        site = kurs.read_json(root / 'config/site.json')
        bbox = [384300, 5632600, 384900, 5633300]
        site['acquisition_bbox_utm32'] = bbox
        kurs.write_json(root / 'config/site.json', site)
        with contextlib.redirect_stdout(io.StringIO()):
            kurs.start(argparse.Namespace(data_root=None))
        base = Path(kurs.local()['data_root'])
        project = QgsProject.instance()
        assert project.read(str(base / 'basis/geodaten/winterwald.qgs'))
        assert project.crs().authid() == 'EPSG:25832'
        layers = list(project.mapLayers().values())
        assert len(layers) == 1
        layer = layers[0]
        assert layer.isValid() and layer.featureCount() == 1
        assert layer.crs().authid() == 'EPSG:4326'
        point = next(layer.getFeatures()).geometry().asPoint()
        xy = QgsCoordinateTransform(layer.crs(), project.crs(), project).transform(point)
        assert abs(xy.x() - 384595.7) < 1 and abs(xy.y() - 5632952.7) < 1
        extent = project.viewSettings().defaultViewExtent()
        assert extent.contains(xy)
        assert [extent.xMinimum(), extent.yMinimum(), extent.xMaximum(), extent.yMaximum()] == bbox
        project.clear()
        layers.clear()
        layer = None
    print('QGIS: Projekt und Punkt gültig, CRS und transformierte Lage korrekt, konfigurierter Ausschnitt übernommen.')
finally:
    kurs.ROOT = original
    app.exitQgis()
