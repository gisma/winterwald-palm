# 04: Gelände, Kronenhöhen, Kronenumrisse und Bildmerkmale ableiten.
#
# Voraussetzung: Schritt 02 wurde mit laden und anschließend pruefen ausgeführt.
# Aus den Bodenpunkten wird das Geländemodell berechnet. Die Höhen über Boden
# bilden die Grundlage für Kronenabgrenzung und vertikale Rücklaufprofile.
# Die Rücklaufprofile kommen aus tls-tree-climate/src/new_utils.R.
# Sie sind Strukturinformationen und werden hier nicht als gemessene LAD ausgegeben.
#
# Die gemeinsam verwendeten Raster- und Strukturvorgaben stehen in config/site.json.
# Vor einer Änderung die Auswirkung mit der Betreuung besprechen und festhalten.
# Source startet einen neuen Lauf; frühere Läufe bleiben erhalten.

source("R/lib/projekt.R")
winterwald_schritt("nrw-pruefen")
winterwald_schritt("geo")

daten <- winterwald_daten()
lauf <- jsonlite::fromJSON(file.path(daten, "basis/geodaten/geo-aktuell.json"))$run_dir
cat("\nErgebnisse dieses Laufs:\n", lauf, "\n")
cat("dem.tif: Gelände; chm.tif: Kronenhöhen; kronen.gpkg: abgegrenzte Kronen.\n")
cat("struktur.tif und kronendeckung.tif: Strukturmerkmale der Teilflächen.\n")
cat("merkmale.csv: Kronen- und Bildmerkmale für die spätere Klassifikation.\n")

# Dateien laden = Ergebnisse kontrollieren, keine neue Verarbeitung.
# QGIS: Die genannten TIF/GPKG-Dateien aus dem Ergebnisordner in die Karte ziehen.
# Eine falsche Krone zuerst im Luftbild und anhand der Feldaufnahme prüfen.
