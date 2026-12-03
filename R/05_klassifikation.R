# 05: Waldklassen mit den aufgenommenen Referenzbäumen klassifizieren.
#
# Voraussetzung:
# - Schritt 04 abgeschlossen; Kronen und Merkmale kontrolliert.
# - feld/referenzen.csv enthält eindeutig zugeordnete Referenzbäume.
# - Entwicklung und unabhängige Prüfung sind nach Aufnahmeplan getrennt.
#
# trainieren: Nur Entwicklungsreferenzen werden verwendet. Die aus envimetR
# übernommene Funktion ffs_train wählt Merkmale mit räumlichen Prüffaltungen
# und trainiert das RF-Modell. Unsere Kompatibilitätsänderungen sind dokumentiert.
# pruefen: Das festgelegte Modell auf die zurückgehaltenen Referenzen anwenden.
# Prüfergebnisse erst nach abgeschlossener Modellwahl ansehen.

aktion <- "trainieren"  # "trainieren" oder "pruefen"

source("R/lib/projekt.R")
if (!aktion %in% c("trainieren", "pruefen")) stop("Unbekannte Aktion.")
winterwald_schritt(if (aktion == "trainieren") "rf" else "rf-pruefen")

daten <- winterwald_daten()
if (aktion == "trainieren") {
  lauf <- jsonlite::fromJSON(file.path(daten, "basis/geodaten/rf-aktuell.json"))$run_dir
  cat("\nRF-Ergebnisse:\n", lauf, "\n")
  cat("klassifikation.gpkg in QGIS öffnen und mit Luftbild/Feldaufnahme vergleichen.\n")
  cat("entwicklung_cv.csv beschreibt die interne Prüfung; sie ersetzt keine unabhängige Prüfung.\n")
}
