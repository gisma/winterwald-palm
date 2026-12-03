# Bewusst ausführen, wenn die Anleitung Schritt 7 erreicht ist.
# R-Pakete sind zusätzliche Werkzeuge. Dieses Skript lädt sie von CRAN.
# Es liest keine Felddaten und startet keine Waldklassifikation.

if (!file.exists("winterwald-palm.Rproj")) {
  stop("Zuerst winterwald-palm.Rproj in RStudio öffnen.", call. = FALSE)
}

pakete <- c("jsonlite", "sf", "terra", "lidR", "data.table", "caret", "CAST", "randomForest", "foreach")
# jsonlite: gespeicherte Projekteinstellungen lesen
# sf: Punkte, Linien und Flächen bearbeiten
# terra: Luftbilder und Höhenraster bearbeiten
# lidR: Laserscans auswerten
# data.table: die Rücklauftabellen aus dem TLS-Workflow bearbeiten
# caret, CAST, randomForest, foreach: räumliche RF-Klassifikation aus envimetR

# Persönliche Bibliothek statt eines schreibgeschützten Systemordners verwenden.
bibliothek <- Sys.getenv("R_LIBS_USER")
if (!nzchar(bibliothek)) stop("R_LIBS_USER ist nicht gesetzt. Bitte die Betreuung informieren.")
bibliothek <- path.expand(strsplit(bibliothek, .Platform$path.sep, fixed = TRUE)[[1]][1])
dir.create(bibliothek, recursive = TRUE, showWarnings = FALSE)
if (!dir.exists(bibliothek) || file.access(bibliothek, 2) != 0) {
  stop("Die persönliche R-Paketbibliothek ist nicht beschreibbar: ", bibliothek,
       call. = FALSE)
}
.libPaths(c(bibliothek, .libPaths()))
fehlend <- pakete[!vapply(pakete, requireNamespace, logical(1), quietly = TRUE)]
if (length(fehlend)) {
  cat("Diese Pakete werden jetzt installiert:", paste(fehlend, collapse = ", "), "\n")
  # Windows: fertige Binärpakete; kein stiller Wechsel zum Kompilieren.
  install.packages(fehlend, repos = "https://cloud.r-project.org", lib = bibliothek,
                   type = if (.Platform$OS.type == "windows") "binary" else "source")
}
fehlt_weiter <- pakete[!vapply(pakete, requireNamespace, logical(1), quietly = TRUE)]
if (length(fehlt_weiter)) {
  stop("Noch nicht installiert: ", paste(fehlt_weiter, collapse = ", "),
       ". Bitte den ersten Installationsfehler an die Betreuung weitergeben.", call. = FALSE)
}
versionen <- data.frame(Paket = pakete,
                       Version = vapply(pakete, function(p) as.character(packageVersion(p)), character(1)))
print(versionen, row.names = FALSE)
if (file.exists("config/local.json")) {
  cfg <- jsonlite::fromJSON("config/local.json")
  bericht <- file.path(cfg$data_root, "protokolle", "R-einrichtung.txt")
  dir.create(dirname(bericht), showWarnings = FALSE, recursive = TRUE)
  capture.output(sessionInfo(), file = bericht)
  cat("Versionsbericht gespeichert:\n", bericht, "\n")
}
cat("\nOK: Die neun Pakete für Geodaten und Klassifikation lassen sich laden.\n")
cat("Als Nächstes: Anleitung Daten öffnen. Reale Standortdaten sind ein eigener Schritt.\n")
