# Technischer Prüfstand · 03.12.2026

## Ausgeführt

- Neun Python-Tests für Kachelauswahl am Rand, Auswertung gespeicherter NRW-Kataloge, Schutz vor falschen Downloadhosts, unabhängige Referenzrollen, Zeitbezug, überlappende Zeitfenster, doppelte Messungen sowie Temperaturfehler auf gemeinsamen Paaren mit gleicher Stationsgewichtung.
- Projektstart mit externem Datenordner, Vorlagenerzeugung und QGIS-Projektdatei ausgeführt. QGIS-Datei nicht in einer grafischen QGIS-Sitzung geöffnet.
- Quellstände mit Commit und Dateiprüfsummen festgehalten und ausgewählte Quelldateien extern archiviert. Lokale Änderungen werden ausdrücklich erfasst.
- Synthetischer R-Integrationstest: ebener Boden bei 100 m, neun getrennte Kronen von ungefähr 18 m Höhe, künstliches Vierbandbild. Geodatenaufbereitung, TLS-Rücklaufprofile, RF/FFS mit räumlichen Entwicklungsblöcken und separate Auswertung zurückgehaltener Referenzen durchlaufen. Bodenhöhe, Kronenhöhe, Kronenzahl und Erhaltung der Rücklaufanzahl geprüft. Die Klassen des Beispiels sind künstlich und kein Klassifikationsgütenachweis.
- Quarto-HTML, PDF über LuaLaTeX und beim Exposé zusätzlich Word werden aus den YAML-Köpfen erzeugt. Die nativen Formatlinks ersetzen jede eigene Link- oder PDF-Logik.

## Wiederholen

```bash
python3 -m unittest discover -s tests -v
python3 scripts/kurs.py kurs-pruefen
Rscript tests/integration_geo.R /tmp/winterwald-integration-neuer-test
quarto render --to all
```

Für den R-Test muss `config/local.json` den tatsächlich verwendeten TLS-Checkout nennen. Das Testziel muss ein neuer Ordner sein; vorhandene Testausgaben werden nicht überschrieben. Benötigte R-Pakete: lidR, terra, sf, jsonlite, caret, CAST, randomForest; die TLS-Funktion benötigt außerdem data.table. Die verwendeten Paketversionen schreibt der Adapter als `R-session.txt` in jeden Laufordner.

In der eingeschränkten Ausführungsumgebung wurde der Quarto-Cache über `XDG_CACHE_HOME=/tmp/winterwald-quarto-cache` und der LaTeX-Cache über `TEXMFVAR=/tmp/winterwald-texmfvar` in beschreibbare Verzeichnisse gelegt. Es wurden keine Systempakete installiert. Die Warnung von R zu `timedatectl` betraf die nicht erreichbare lokale Systembus-Verbindung; der Integrationstest endete erfolgreich.

## Noch nicht nachgewiesen

- Echter NRW-Download und Verarbeitung der Standortkacheln: Netzwerkauflösung ist in der Ausführungsumgebung nicht verfügbar.
- Übereinstimmung von Aufnahmezeit, Belaubung und tatsächlichem Bestand: Gegenstand der Datenprüfung und Feldaufnahme.
- Sensorgenauer Loggerimport: Gerätetypen und Exportformat fehlen noch.
- Flächenhafte Klassifikation offener Bereiche: der erste RF-Adapter arbeitet mit Punktreferenzen innerhalb eindeutig zugeordneter ALS-Kronen.
- Winterliche LAD/BAD-Parametrisierung, Aufbau des standortspezifischen KlimaCheck-Pakets und echter PALM-Solververgleich.
- Bedienung der Website und des QGIS-Projekts in einer grafischen Sitzung. Statische Dateien, lokale Links und erzeugte Dokumente werden geprüft; dies ersetzt keine Browser-/QGIS-Sichtprüfung.

## Getrennter Ecowitt-Datenhub

Der Hub ist als eigenständiges Repo unter `~/dev/ecowitt-datenhub` angelegt. Dieses Kursrepo enthält nur eine Stationsauswahl und den Aufruf des installierten Hub-Clients. Drei zusätzliche lokale Tests prüfen: ausschließlich konfigurierte Stationen aufrufen, explizite andere Station/Jahre übergeben und bei fehlender Zuordnung keinen Gesamtabruf starten. Die ursprünglichen neun Tests bleiben bestanden. Der Hub prüft Download, Datenstand und Pakete separat an synthetischen Beispielen.

Live-Abruf, entfernte GitHub-Workflows und tatsächliche Kursstationszuordnung sind noch nicht ausgeführt. Es liegen keine neuen realen Wetterdaten im Kursrepo. Quarto wird entsprechend der Absprache vom Nutzer gerendert.

## Überarbeiteter Windows-Einstieg · 03.12.2026

`pages/start.qmd` und `pages/daten.qmd` wurden als ausführliche Einsteigeranleitungen neu geschrieben. Die separate Seite `pages/betreuung.qmd` enthält Betreiberinstallation, Stationsauswahl und technische Freigaben. Die Seiten unterscheiden ausführbare Einstiegsschritte von noch nicht bereitgestellten realen Daten. Das generische Schema „Beobachtung – Modell“ wurde von der Datenseite entfernt. Die neue HTML-Vorschau wurde in einer isolierten Kopie unter /tmp erzeugt und im Browser bei 1440 und 420 Pixel Fensterbreite geprüft. Ein versehentlicher Aufruf im gemeinsamen Arbeitsverzeichnis brach nach dem Leeren von docs/ ab. Die bisherige Ausgabe wurde anschließend aus dem Git-Quellstand vor dieser Überarbeitung separat neu gebaut und nach docs/ zurückkopiert; frühere Zeitstempel und Binärfassungen konnten dabei nicht exakt erhalten werden. Die neuen Seiten sind in docs/ noch nicht gebaut.

Zusätzliche fachlich relevante Prüfungen:

- Projektstart in einem frischen temporären Projekt unter einem Pfad mit Umlaut und Leerzeichen. Externer Datenordner, Vorlagen und Rechnerbericht wurden angelegt; ein tatsächlich ausführbares Rscript wurde gefunden und gespeichert.
- Wiederholte Einrichtung: eigene Aufnahmeinhalte, eine ergänzte Karte, bereits gesetzte Quellpfade und ein abweichender externer Datenordner bleiben erhalten. Datenablage im Kursrepo wird abgelehnt.
- Eine bloß vorhandene Rscript-Datei reicht nicht: der Versionsaufruf muss erfolgreich sein. Die Erkennung wird auch mit fehlgeschlagenem Kandidaten und einem Pfad mit Leerzeichen geprüft.
- Insgesamt 15 Python-Tests bestanden. `R/00_start.R` tatsächlich ausgeführt. `R/01_pakete.R` syntaktisch geprüft, ohne in dieser Sitzung Pakete zu installieren. Eine vollständige Windows-Paketinstallation ist damit nicht nachgewiesen.
- Beim Öffnen der alten minimalen QGIS-Datei stellte sich heraus, dass deren CRS nicht korrekt übernommen wurde. Die neue native QGIS-Vorlage wurde im Projektleser von QGIS 3.34 ohne grafische Sitzung geöffnet. Geprüft: Projekt-CRS EPSG:25832, Punktlayer gültig, ein Orientierungspunkt in EPSG:4326, transformierte Lage innerhalb von 1 m bei den dokumentierten UTM-Koordinaten und Punkt innerhalb des Startausschnitts. Der Datenpfad ist relativ. Bereits vorhandene Karten werden nicht stillschweigend ersetzt. Wiederholbar mit `QT_QPA_PLATFORM=offscreen /usr/bin/python3 tests/pruefe_qgis.py` bei installiertem PyQGIS.

Noch erforderlich: Abnahme der Installations- und Bedienungsfolge auf einem echten Windows-Rechner, Installation der R-Pakete dort, Freigabe des realen NRW-Datenpakets, Veröffentlichung und Stationszuordnung des Datenhubs sowie QField-Formulare. Es werden weder ein erfolgreicher Live-Download noch eine fertig angeschlossene Auswertung behauptet.
