# Erste eigene Ausführung in RStudio: Datei öffnen und auf Source klicken.
# Dieses Skript installiert nichts und verändert keine Daten.

cat("\nWinterwald: RStudio und Projektordner prüfen\n\n")
cat("1 + 1 ergibt:", 1 + 1, "\n")
cat("Dein Projektordner ist:\n", normalizePath(getwd(), winslash = "/"), "\n\n")

if (!file.exists("winterwald-palm.Rproj") || !dir.exists("scripts")) {
  stop("Noch nicht im Projekt: File > Open Project wählen und winterwald-palm.Rproj öffnen.",
       call. = FALSE)
}
cat("OK: Du arbeitest im Winterwald-Projekt.\n")
cat("R-Version:", as.character(getRversion()), "\n")
cat("Die Versionsnummer allein bestätigt noch keine vollständige Verarbeitung.\n")
