# Winterliches Bestandsklima in einem Siefen

Kursrepo für das Qualifikationsprojekt von Chris Reudenbach. Die Aufgabenstellung steht zentral im [Exposé](pages/expose.qmd). Der Kandidat entwickelt sie anhand seiner Feldaufnahme und Auswertung weiter. Die Begleitseiten liefern Dateivorlagen, Datenverträge und ausführbare Hilfen.

- [Exposé](pages/expose.qmd) mit [Flowchart](assets/flowchart.svg)
- [Projekt einrichten](pages/start.qmd)
- [NRW-Daten](pages/daten.qmd), [Feldaufnahme](pages/feldaufnahme.qmd), [Auswertung](pages/auswertung.qmd)
- [Quellrepos](pages/quellrepos.qmd), [Literatur](pages/literatur.qmd), [Stand](pages/stand.qmd)

```bash
python3 scripts/kurs.py start
python3 scripts/kurs.py status
quarto render --to all
```

`start` legt standardmäßig neben dem Repo `winterwald-palm-daten` an. Ein anderer Ort wird mit `start --data-root /absoluter/pfad` gesetzt und nur in der ignorierten `config/local.json` gespeichert. Geodaten und Messungen gehören nicht ins Kursrepo.

Die Website liegt nach dem Rendern in `docs/index.html`. Die PDF-Dateien stehen neben den HTML-Seiten in `docs/`; die Word-Fassung liegt in `docs/pages/expose.docx`. Alle Formate werden in den YAML-Köpfen deklariert, wie in den vorhandenen Kursrepos. Die Quarto-Quelle bleibt `pages/expose.qmd`.

Prüfungen:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/kurs.py kurs-pruefen
quarto render --to all
```

Bei einem schreibgeschützten Quarto-Cache: `env XDG_CACHE_HOME=/tmp/winterwald-quarto-cache quarto render --to all`. Dieser Cachepfad ist nur eine lokale Buildhilfe.

Der Quarto-Stil folgt `a_gis_rs_2026` und `geo-mar-mod-2026`: deutsche Seiten, feste Navigation, Cerulean/Lumen. Das Repo wurde unter `~/dev/winterwald-palm` angelegt, weil `~/edu/gisma-courses` hier schreibgeschützt ist. Nach einem Umzug den Datenpfad erneut mit `start --data-root ...` setzen. Es ist kein Remote und keine Veröffentlichung eingerichtet.

Lehrtexte, Vorlagen und eigens geschaffene Grafiken: CC BY-SA 4.0, Chris Reudenbach, 2026. Neue Hilfsskripte: MIT, siehe LICENSE-CODE. Quellrepos und Geodaten behalten ihre eigenen Lizenzen. Der eingebundene Luftbild-Screenshot dient der Standortorientierung; seine Bildherkunft ist vor einer Veröffentlichung zu klären. Der Link darunter führt zur unabhängigen amtlichen NRW-Datenquelle.

## Ecowitt-Messdaten

Abrufworker, API-Schlüssel und Stationsarchive liegen im **eigenständigen Repo `ecowitt-datenhub`**. Dieses Kursrepo verwendet nur den installierten Hub-Downloadclient. `config/ecowitt-hub.json` bestimmt die Stationsauswahl; `Messdaten laden.cmd` lädt sie in den externen Datenordner. Die Ecowitt-Schlüssel werden hier nicht benötigt.

Für eine andere Station: `py -3 scripts/messdaten.py --station DEINE-STATIONS-ID --jahr 2026`. Der Platzhalter muss einer eingerichteten Hub-ID entsprechen. Die tatsächliche Kurszuordnung steht noch aus. Die [Datenseite](pages/daten.qmd) erklärt Installation, Datenstände und Ausgabeordner.
