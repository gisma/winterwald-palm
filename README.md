# Winterliches Bestandsklima in einem Siefen

Kursmaterial und technische Unterstützung für das Qualifikationsprojekt. Die Aufgabenstellung steht im [Exposé](pages/expose.qmd). Das Messnetz plant die Betreuung; der Kandidat dokumentiert und betreut die vereinbarten Stationen und bringt sie gegebenenfalls aus.

## Einstieg auf einem Windows-Rechner

Die Anleitung beginnt beim Herunterladen und Entpacken, führt durch die Installation von R, RStudio, Python und QGIS und erklärt die ersten eigenen Schritte:

1. [Projekt einrichten](pages/start.qmd): Programme installieren, Datenordner anlegen, Karte öffnen, erstes R-Skript ausführen.
2. [Daten](pages/daten.qmd): Geodaten und Klimadaten selbst herunterladen und prüfen.
3. [Daten aufbereiten](pages/aufbereitung.qmd): mit den kommentierten R-Skripten von TLS-Strukturprofilen über RF bis zur Klimadatenzuordnung arbeiten.
4. [QField und Webformular](pages/qfield.qmd): eine Hub-Installation mit getrennten Sensorstandorten aufnehmen; Vorbereitung über `python3 scripts/feldformular.py vorbereiten --kennung meine-installation`.

Zusätzlich: [Baumarten-Groundtruth als Polygone](pages/baumarten.qmd), mit QField-/Webformular unter `templates/baumarten/` und Vorbereitung über `python3 scripts/baumarten.py vorbereiten --kennung meine-artenaufnahme`.

Im vollständig entpackten Projektordner startet `Projekt einrichten.cmd` die Einrichtung; `Datenordner oeffnen.cmd` öffnet anschließend den tatsächlich gespeicherten Datenordner. Die Hilfen verwenden Python 3.13. Die lesbaren R-Einstiegsskripte stehen unter `R/`. Windows-Installation und Bedienung müssen noch auf einem tatsächlichen Windows-Rechner abgenommen werden; lokale Prüfungen ersetzen das nicht.

Große Geodaten und Aufnahmen liegen außerhalb des Kursrepos. Eine wiederholte Einrichtung erhält vorhandene Tabellen und QGIS-Karten. Die erste Karte enthält nur den Orientierungspunkt, kein fertiges Feldaufnahmeprojekt.

## Bereitstellung durch die Betreuung

[Technische Bereitstellung](pages/betreuung.qmd) beschreibt die Abnahme, reale Standortdaten, Quellstände und den Anschluss des separaten Ecowitt-Datenhubs. Der Kurs enthält nur einen lesenden Hub-Aufruf. Worker, Ecowitt-Schlüssel und Stationsarchive gehören in das eigenständige Repo `ecowitt-datenhub`. Die tatsächlichen Kursstationen sind noch nicht zugeordnet; der Kandidat trägt die vereinbarten Stations-IDs im kommentierten R-Skript ein; Ecowitt-Schlüssel braucht er nicht.

Weitere Quellen: [Feldaufnahme](pages/feldaufnahme.qmd), [Auswertung](pages/auswertung.qmd), [Quellrepos](pages/quellrepos.qmd), [Literatur](pages/literatur.qmd) und [Stand](pages/stand.qmd). Die QField-/Webvorlage für Hub und Sensoren ist unter `templates/feldaufnahme/` enthalten. Die Abnahme auf dem Mobilgerät und der automatische Übergang in die Kursauswertung sind noch offen.

## Website und Prüfungen

Die Website wird vom Nutzer mit Quarto erzeugt:

```bash
quarto render --to all
```

HTML und PDF liegen unter `docs/`, die Word-Fassung des Exposés unter `docs/pages/expose.docx`. Formate und Links werden in den YAML-Köpfen deklariert. Nur einen Renderlauf gleichzeitig im selben Projekt ausführen. Die Quarto-Quellen liegen unter `pages/`; generiertes HTML nicht von Hand bearbeiten.

Lokale Code- und Quellenprüfungen:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/kurs.py kurs-pruefen
Rscript R/00_start.R
```

Prüfumfang und Grenzen stehen im [Prüfbericht](PRUEFBERICHT.md). Die QGIS-Vorlage `templates/orientierung.qgs` wurde mit QGIS 3.34 erzeugt und mit dessen Projektleser geprüft. Die Einstiegshilfen verändern keine Quellrepos. Die benötigten Quellteile sind mit eigenen Lizenzen und Herkunft unter quellen/ gebündelt. Die Geo-/RF-Verarbeitung benötigt keine privaten lokalen Checkouts. Details und Grenzen stehen in quellen/README.md.

Lehrtexte, Vorlagen und eigens geschaffene Grafiken: CC BY-SA 4.0, Chris Reudenbach, 2026. Neue Hilfsskripte: MIT, siehe LICENSE-CODE. Quellrepos und Geodaten behalten ihre eigenen Lizenzen. Der eingebundene Luftbild-Screenshot dient der Standortorientierung; seine Bildherkunft ist vor einer Veröffentlichung zu klären. Der Link darunter führt zur unabhängigen amtlichen NRW-Datenquelle.
