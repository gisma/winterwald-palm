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

## Verbundene Repos und eigenständiger Arbeitsablauf · 03.12.2026

Der Standardweg ist auf mitgelieferte Rechenbausteine unter **quellen/** umgestellt.
Das Manifest nennt Ursprung, Git-Commit, Dateiprüfsummen und übernommene lokale
Abweichungen. Die Originalrepos bleiben unverändert. TLS-, RF- und KlimaCheck-
Lizenzen sind jeweils enthalten; diese Dateien werden nicht pauschal als MIT
bezeichnet. Private Checkout-Pfade und der historische lokale Source-Lock sind
keine Laufvoraussetzung mehr.

Die nummerierten R-Skripte 02–07 verbinden den eigenständigen Download mit
Waldstruktur, RF, Zuordnung der Klimadaten und einer geometrischen PALM-Übergabe.
Die Kandidatenanleitung beschreibt diese Aufrufe; die Betreuung unterstützt bei
Auswahl und Prüfung statt sämtliche Dateien fertig zu übergeben.

Ausgeführt:

- 19 Python-Prüffälle einschließlich Download → Manifest → Dateiprüfung,
  Wiederverwendung vorhandener Dateien, Erkennung veränderter Quellteile und
  geometrischer NetCDF-Übergabe an originale KlimaCheck-Funktionen.
- Synthetischer R-Integrationstest über die tatsächlichen Python-Kursaufrufe:
  ALS/RGBI → DGM/CHM und neun Kronen → TLS-Rücklaufprofile → übernommene
  envimetR-FFS-Funktion und finales RF-Modell → drei unabhängige Prüfreferenzen.
  Ergebnisordner: /tmp/winterwald-verbunden-02. Analytisch bekannte Bodenhöhe,
  Kronenhöhe, Kronenzahl und Erhaltung der Rücklaufanzahl wurden geprüft.
  Die künstlichen Klassen und internen Gütewerte sind kein empirischer Nachweis.
- Die ältere RF-Funktion akzeptiert mit der vorhandenen caret-Version das Argument
  verbose nicht. Die getrennt dokumentierte Anpassung verwendet verboseIter,
  macht ntree steuerbar und vermeidet bei einem Kern einen unnötigen PSOCK-Cluster.
  Original und Anpassung sind separat mit Prüfsummen enthalten.
- R-Klimadatenprüfung: UTC-Versatz, ausgeschlossene Einsatz-Endgrenze, fehlende
  Werte, abweichende Einheiten/Intervalle und doppelte Zuordnungen. Neu importierte
  Werte bleiben zunächst verdächtig; es erfolgt keine automatische Kalibrierung.
- Geometrische KlimaCheck-Übergabe: Nord-/Südorientierung, Dichtewerte, BAD,
  vertikale Verlagerung bei unterschiedlichen Geländehöhen und Erhalt der absoluten
  Bodenhöhe über zt + origin_z. Die Datei enthält ausdrücklich keine vollständige
  Oberflächen-/Bodenbelegung, Wetterantriebe oder Solverkonfiguration.
- Zusätzlich R/07_palm_uebergabe.R in einer getrennten Projektkopie unter einem
  Pfad mit Leerzeichen tatsächlich ausgeführt: synthetische GeoTIFFs → binäre
  R/Python-Schnittstelle → KlimaCheck-Writer → NetCDF und Herkunftsbericht.
- Alle R-Arbeitsskripte syntaktisch und lokale Quarto-Quellenverweise geprüft.
  Im gemeinsamen Projektordner wurde kein Quarto-Renderlauf gestartet.

Wiederholbare Entwicklerprüfungen:

~~~bash
python3 -m unittest discover -s tests -v
python3 scripts/quellen.py
Rscript tests/integration_geo.R /tmp/winterwald-verbunden-neuer-ordner
Rscript tests/integration_klima.R
python3 scripts/kurs.py kurs-pruefen
~~~

Offen bleiben: echter vollständiger NRW-Standortdownload, veröffentlichter Hub
und konkrete Stations-IDs, Abnahme des verbundenen Ablaufs unter Windows,
QField-Projekt, fachlich begründete Winter-LAD/BAD-Erzeugung und Kalibrierung,
flächenhafte offene Vegetation sowie vollständiger PALM-Fall und Solververgleich.
Die geometrische Übergabeschnittstelle ersetzt diese Schritte nicht.


## Hub-/Sensorformulare und Baumartenpolygone · 04.12.2026

Die zusätzliche Feldaufnahme trennt zwei Projekte: eine Hub-Installation mit 18 Sensorgruppentabs und ein polygonales Baumarten-Groundtruthprojekt mit einer Beziehung zu den Artbestimmungen. Beide stehen als leere QField-/GeoPackage-Vorlagen und als Webformulare bereit; eigene Aufnahmen liegen im externen Datenordner. Die Hubbausteine sind unverändert aus ecowitt-datenhub, Commit c9bfc29bae73d8a0a67188a8002e14ff5d31618a, mit MIT-Lizenz und Dateiprüfsummen übernommen. Der Baumartenadapter ist neuer Kurscode. Seine Vorlagendateien halten die erzeugenden Quelldateien und Prüfsummen fest.

27 lokale Python-Tests bestehen. Die neuen Fälle prüfen externe Vorbereitung ohne Überschreiben eigener Inhalte, manipulierte Vorlagen, Polygon-Selbstüberschneidungen und Löcher, Referenzrollen/Blöcke, sich berührende oder überlappende gegensätzliche Rollen, unbestimmte Taxa, fehlende Polygonverweise sowie Einzelkronen gegenüber gemischten Bestandsflächen und vollständige Anteilssummen. Alle neuen Geometrien und Taxonbezeichnungen sind ausdrücklich synthetisch. Die vorhandenen Kursprüfungen bleiben bestanden. Die Quellenprüfung schließt die sechs übernommenen Formularquelldateien ein.

Die QGIS-/GDAL-Zusatzprüfung erzeugt ein leeres Polygonprojekt, prüft zwei Layer, die gültige Artenbeziehung und die gespeicherten Formularausdrücke an gültigen Eingaben. Ein synthetischer Mischbestand wird als Polygon mit zwei Bestimmungsdatensätzen importiert und exportiert; Geometrien, IDs, Namen und numerische Anteile bleiben erhalten. Ein Doppelimport wird abgewiesen. Neun Browserbedingungen für Erfassung, Polygonzeichnung und -schluss, Artzuordnung, Änderung, Import, Fehlererhalt und horizontale Breite bestehen bei 1440 und 430 Pixel Fensterbreite. Die native QField-/Web-Hubvorlage wurde zuvor im Datenhub mit vollständiger synthetischer Referenzbelegung geprüft.

Die Kursanleitungen pages/qfield.qmd und pages/baumarten.qmd beschreiben Vorbereitung, mobile Erfassung, Fotos, QField-Arbeitskopie, Rückübertragung und JSON-Austausch. HTML wird aus den Quarto-Quellen in einer isolierten Kopie erzeugt; die neue Feldaufnahme-PDF wird ebenfalls gerendert. QField auf einem echten Mobilgerät, Windows-Bedienung, richtige botanische Artbestimmungen und Live-Kanalzuordnungen sind damit nicht nachgewiesen. Eine eigene Besuchshistorie, ein automatischer Installations-JSON-Adapter zu den Analyse-CSVs und die automatische Übernahme von Speziespolygonen in den bisherigen RF-Klassenschlüssel bleiben offen.
