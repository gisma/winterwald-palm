# 06: Heruntergeladene Hub-Werte den dokumentierten Temperaturfühlern zuordnen.
#
# Erst "uebersicht" ausführen: Die Ausgabe nennt Station, Kanal, Einheitencode,
# Intervall und Zeitraum der tatsächlich heruntergeladenen Tabellen.
# Dann die Zuordnung gemeinsam mit Aufstellungsdokumentation und Betreuung prüfen.
# "vorbereiten" schreibt eine neue Tabelle im Laufordner, ohne Originale zu verändern.
# Fehlende/ungültige Werte werden protokolliert, aber nicht mit Null aufgefüllt.

aktion <- "uebersicht"     # "uebersicht" oder "vorbereiten"
messwertstatus <- "verdacht" # Erst nach dokumentierter Datenprüfung auf "ok" setzen

# Eine Zeile je Verbindung aus Hub-Kanal und Geräteeinsatz.
# Die Platzhalter unten durch tatsächliche Angaben ersetzen. Für zwei Einsätze
# jede Spalte gleich lang befüllen, z. B. hub_station=c("ID1","ID2").
# kanal, einheit_code und zyklus aus der Übersicht übernehmen.
# deployment_id bezeichnet den Einsatz aus feld/stationen.csv.
# faktor/offset rechnen in die dort dokumentierte Zieleinheit degC um.
# Bei bereits in °C gelieferten Werten: faktor 1 und offset 0.
zuordnung <- data.frame(
  hub_station = c("HUB-ID"), kanal = c("KANAL"), deployment_id = c("EINSATZ-ID"),
  einheit_code = c("CODE"), zyklus = c("5min"), faktor = 1, offset = 0
)

source("R/lib/projekt.R")
source("R/lib/klimadaten.R")
daten <- winterwald_daten()
hub <- hub_lesen(daten)

if (aktion == "uebersicht") {
  print(hub_uebersicht(hub$werte), row.names = FALSE)
} else if (aktion == "vorbereiten") {
  einsaetze <- read.csv(file.path(daten, "feld/stationen.csv"), colClasses = "character")
  import <- hub_zuordnen(hub$werte, einsaetze, zuordnung, messwertstatus)
  lauf <- file.path(daten, "laeufe", paste0(format(Sys.time(), "%Y%m%d-%H%M%S"), "-klima"))
  if (dir.exists(lauf)) stop("Laufordner existiert bereits; erneut starten.")
  dir.create(lauf, recursive = TRUE)
  write.csv(import$werte, file.path(lauf, "messungen.csv"), row.names = FALSE, na = "")
  write.csv(import$bericht, file.path(lauf, "kanalzuordnung.csv"), row.names = FALSE)
  quellpfade <- unique(hub$werte$source_file)
  write.csv(data.frame(datei = quellpfade, md5 = unname(tools::md5sum(quellpfade))),
            file.path(lauf, "eingabedateien.csv"), row.names = FALSE)
  file.copy("R/06_klimadaten_aufbereiten.R", file.path(lauf, "verwendetes_skript.R"))
  file.copy("R/lib/klimadaten.R", file.path(lauf, "verwendete_importfunktionen.R"))
  capture.output(sessionInfo(), file = file.path(lauf, "R-session.txt"))
  jsonlite::write_json(hub$stand, file.path(lauf, "hub-datenstand.json"), pretty = TRUE, auto_unbox = TRUE)
  cat("Vorbereitete Messungen und Zuordnungsbericht:\n", lauf, "\n")
  cat("Nach Prüfung messungen.csv nach messung/import übernehmen; vorhandene Fassung vorher sichern.\n")
} else {
  stop("aktion muss uebersicht oder vorbereiten sein.")
}
