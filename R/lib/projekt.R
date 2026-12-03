# Gemeinsame Aufrufe für die nummerierten Arbeitsskripte.
# Die fachlichen Funktionen stehen in scripts/geo.R und den mitgelieferten Quellen.
# Dieses Skript ändert keine Rohdaten und installiert keine Pakete.

if (!file.exists("winterwald-palm.Rproj")) {
  stop("Zuerst winterwald-palm.Rproj mit File > Open Project in RStudio öffnen.", call. = FALSE)
}
if (!requireNamespace("jsonlite", quietly = TRUE)) {
  stop("Zuerst R/01_pakete.R ausführen.", call. = FALSE)
}

winterwald_daten <- function() {
  if (!file.exists("config/local.json")) {
    stop("Zuerst Projekt einrichten.cmd ausführen.", call. = FALSE)
  }
  cfg <- jsonlite::fromJSON("config/local.json")
  if (is.null(cfg$data_root) || !dir.exists(cfg$data_root)) {
    stop("Der gespeicherte Datenordner fehlt. Projekt einrichten.cmd prüfen.", call. = FALSE)
  }
  normalizePath(cfg$data_root, winslash = "/", mustWork = TRUE)
}

winterwald_python <- function(argumente) {
  # Python aus Schritt 4 der Einrichtung verwenden, unabhängig vom aktuellen Ordner.
  windows <- .Platform$OS.type == "windows"
  programm <- Sys.which(if (windows) "py" else "python3")
  if (!nzchar(programm)) stop("Python wurde nicht gefunden; Einrichtung Schritt 4 prüfen.", call. = FALSE)
  args <- c(if (windows) "-3.13", argumente)
  status <- system2(programm, vapply(args, shQuote, character(1)))
  if (status != 0) stop("Der Arbeitsschritt wurde abgebrochen. Die Meldung darüber nennt den Grund.",
                        call. = FALSE)
  invisible(status)
}

winterwald_schritt <- function(name) {
  winterwald_python(c("scripts/kurs.py", name))
}
