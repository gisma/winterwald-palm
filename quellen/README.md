# Zusammengeführte Rechenbausteine

Diese Quellkopien machen den Kurs unabhängig von privaten lokalen Checkouts.
Die Originalrepos werden durch die Kursaufrufe nicht verändert.

| Quelle | Tatsächlicher Aufruf |
|---|---|
| tls-tree-climate | scripts/geo.R lädt pointsByZSlice und preprocess_voxels aus tls/src/new_utils.R |
| envimetR | scripts/geo.R lädt anpassung/ffs_train.R; diese stammt aus src/functions/funs_rs_classify.R |
| KlimaCheck | scripts/palm_uebergabe.py verwendet Standort, die Kronenvolumen-Funktionen und palm_treiber.schreibe_static |

manifest.json hält Git-Ursprung, Commit, Prüfsummen und übernommene lokale Abweichungen fest.
Ein lokaler Checkout wird damit nicht als veröffentlichter Release bezeichnet.
scripts/quellen.py prüft die Kopien vor der Verwendung. Beim Erneuern der Quellen müssen
Original, Anpassungen und Manifest zusammen geprüft werden.

## RF-Anpassungen

Das unveränderte Original steht unter envimetR/src/functions. Die auf die Funktion
ffs_train begrenzte Kursfassung steht unter envimetR/anpassung:

- caret::trainControl verwendet verboseIter statt des nicht mehr akzeptierten verbose.
- ntree ist als Parameter zugänglich.
- Mit einem Kern wird sequentiell gerechnet. Für mehrere Kerne wird der Cluster auch
  im Fehlerfall freigegeben und foreach danach zurückgesetzt.

Die Eingabe enthält ausschließlich Entwicklungsreferenzen. pVal=1 vermeidet eine
weitere zufällige Reduktion dieser bereits getrennten Auswahl. Räumliche Blöcke werden
vor dem Aufruf auf ausreichende Klassenabdeckung geprüft. Die binäre Optimierung
verwendet wie das Original ROC, mehrklassig Kappa. Der abschließende Prüfdatensatz
bleibt außerhalb von Merkmalsauswahl und Training.

## Lizenzgrenzen

Die Original-Lizenzdateien sind mitgeliefert: TLS GPL-3.0, envimetR MIT.
Der ursprüngliche RF-Kontrollskriptkopf nennt zusätzlich GPL-3.0-or-later; die
übernommene und angepasste RF-Funktion wird ausdrücklich unter GPL-3.0-or-later
bereitgestellt, mit der vollständigen Lizenz unter envimetR/anpassung/LICENSE.
KlimaCheck steht unter AGPL-3.0. Diese Dateien sind nicht pauschal durch LICENSE-CODE
des Kursrepos abgedeckt. Bei Verteilung bleiben Quellen, Hinweise und Lizenzen zusammen.

## Fachliche Grenzen

Rücklaufprofile sind keine gemessene LAD. Die ältere Funktion convert_to_LAD_beer
skaliert jede Rücklaufspalte relativ zu deren Maximum und verwendet eine Begrenzung;
eine physikalische Winterparametrisierung ist dadurch nicht nachgewiesen.
Die PALM-Übergabe verlangt deshalb explizit festgelegte LAD-/BAD-Raster und dokumentierte
Herkunft. Sie enthält nur Geometrie, keine vollständige Solverkonfiguration.


## Ecowitt-Feldformular

`ecowitt-formular/` enthält unveränderte Formularbausteine aus dem eigenständigen Datenhub, mit dessen MIT-Lizenz, Commit und Prüfsummen im Manifest. Der kleine Kursstarter kopiert leere Vorlagen in den externen Datenordner und verwendet diese lokalen Bausteine für JSON-Prüfung und QField-Austausch. Er benötigt keine benachbarten Checkouts und keine Ecowitt-Zugangsdaten. Worker und Messdatenabruf bleiben im Datenhub.
