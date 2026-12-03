# 02: Amtliche Luftbilder und Laserscans selbst herunterladen.
#
# Arbeitsweise:
# 1. Mit aktion = "planen" ausführen und die unten ausgegebene Dateiliste prüfen.
# 2. Danach auf "laden" umstellen und erneut Source klicken.
# 3. Mit "pruefen" Vollständigkeit und Dateiprüfsummen kontrollieren.
#
# Der Ausschnitt steht in config/site.json. Er umfasst aktuell die beiden Kacheln
# 384/5632 und 384/5633. Einen anderen Ausschnitt zuerst fachlich abstimmen.
# Es werden Originaldateien heruntergeladen. Bilder werden nicht umgerechnet.

aktion <- "planen"   # Möglichkeiten: "planen", "laden", "pruefen"

source("R/lib/projekt.R")
daten <- winterwald_daten()
if (!aktion %in% c("planen", "laden", "pruefen")) stop("Unbekannte Aktion.")

# Der Python-Adapter liest den NRW-Katalog und löst die echten Dateiadressen auf.
# Bei fehlenden Kacheln wird kein vollständiger Plan vorgetäuscht.
if (aktion == "planen") {
  winterwald_python(c("scripts/kurs.py", "nrw-plan", "--online"))
}
if (aktion == "laden") {
  winterwald_schritt("nrw-download")
}
if (aktion == "pruefen") {
  winterwald_schritt("nrw-pruefen")
}

plan_datei <- file.path(daten, "basis/metadaten/nrw-plan.json")
if (file.exists(plan_datei)) {
  plan <- jsonlite::fromJSON(plan_datei)
  cat("\nAuswahl für dieses Projekt:\n")
  if (length(plan$assets)) print(plan$assets[, c("product", "tile", "filename")], row.names = FALSE)
}
cat("\nLuftbilder: ", file.path(daten, "basis/raw/dop"), "\n", sep = "")
cat("Laserscans: ", file.path(daten, "basis/raw/als"), "\n", sep = "")
cat("Aufnahmezeit und Belaubung anhand der Produktmetadaten prüfen.\n")
