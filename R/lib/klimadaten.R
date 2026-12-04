# Ecowitt-Tagestabellen mit dokumentierten Geräteeinsätzen verbinden.
# Keine Interpolation, automatische Ausreißerkorrektur oder zeitliche Aggregation.

hub_lesen <- function(daten) {
  pointer <- file.path(daten, "messung/ecowitt/aktuell.json")
  if (!file.exists(pointer)) stop("Zuerst Schritt 03: Klimadaten laden.", call. = FALSE)
  stand <- jsonlite::fromJSON(pointer)
  tabellen <- list()
  for (station in stand$stations) {
    ordner <- file.path(stand$snapshot_dir, "stations", station, "tables")
    dateien <- list.files(ordner, "\\.csv$", recursive = TRUE, full.names = TRUE)
    if (!length(dateien)) stop("Keine Tagestabellen für Station ", station, call. = FALSE)
    for (datei in dateien) {
      x <- read.csv(datei, colClasses = "character", check.names = FALSE)
      alt <- c("timestamp_utc", "field", "value", "unit_id", "cycle", "qc", "source_sha256")
      oeffentlich <- c("timestamp_utc", "field", "value", "unit_id", "unit", "cycle", "qc", "public_version")
      if (identical(names(x), alt)) {
        x$unit <- ""
        x$public_version <- NA_character_
        x$source_kind <- "api_original"
      } else if (identical(names(x), oeffentlich)) {
        if (anyNA(x$public_version) || any(!grepl("^[a-f0-9]{64}$", x$public_version))) {
          stop("Öffentliche Tabelle ohne gültige SQLite-Datenversion: ", datei)
        }
        # Der öffentliche Auszug enthält keine privaten API-Rohantworten.
        # Keine erfundene Rohantwort-Prüfsumme als Ersatz eintragen.
        x$source_sha256 <- NA_character_
        x$source_kind <- "public_sqlite"
      } else stop("Unerwartetes Tabellenformat: ", datei)
      x <- x[, c("timestamp_utc", "field", "value", "unit_id", "unit", "cycle", "qc",
                 "source_sha256", "public_version", "source_kind"), drop = FALSE]
      x$hub_station <- station
      x$source_file <- normalizePath(datei, winslash = "/", mustWork = TRUE)
      tabellen[[length(tabellen) + 1L]] <- x
    }
  }
  list(stand = stand, werte = do.call(rbind, tabellen))
}

hub_uebersicht <- function(x) {
  spalten <- c("hub_station", "field", "unit_id", if ("unit" %in% names(x)) "unit", "cycle")
  gruppen <- split(seq_len(nrow(x)), interaction(x[, spalten], drop = TRUE))
  do.call(rbind, lapply(gruppen, function(i) {
    teil <- x[i, , drop = FALSE]
    data.frame(teil[1, spalten], von = min(teil$timestamp_utc), bis = max(teil$timestamp_utc),
               werte = nrow(teil), empfangen = sum(teil$qc == "received"), row.names = NULL)
  }))
}

hub_zuordnen <- function(werte, einsaetze, zuordnung, messwertstatus = "verdacht") {
  # Messort, Zielgröße und Zieleinheit stammen aus der Aufstellungsdokumentation.
  # Die explizite Kanalzuordnung verhindert, dass z. B. Gehäuse- und Außenfühler
  # oder zwei verschieden aufgestellte Geräte versehentlich zusammenfallen.
  erforderlich <- c("hub_station", "kanal", "deployment_id", "einheit_code", "zyklus", "faktor", "offset")
  if (!identical(names(zuordnung), erforderlich) || !nrow(zuordnung)) {
    stop("Kanalzuordnung im Skript ausfüllen.", call. = FALSE)
  }
  if (!messwertstatus %in% c("verdacht", "ok")) stop("Messwertstatus muss verdacht oder ok sein.")
  if (anyDuplicated(einsaetze$deployment_id)) stop("Geräteeinsatz doppelt dokumentiert.")
  zeit <- function(x) {
    # Hub-Zeiten liegen in UTC vor; Stationszeiten dürfen auch einen UTC-Versatz tragen.
    offset <- grepl("[+-][0-9]{2}:[0-9]{2}$", x)
    if (any(!offset & !grepl("Z$", x))) stop("Am Zeitstempel fehlt Z oder UTC-Versatz.")
    text <- sub("Z$", "+0000", x)
    text <- sub("([+-][0-9]{2}):([0-9]{2})$", "\\1\\2", text)
    out <- as.POSIXct(strptime(text, "%Y-%m-%dT%H:%M:%OS%z", tz = "UTC"))
    if (anyNA(out)) stop("Zeitstempel nicht lesbar.")
    as.numeric(out)
  }
  ergebnis <- list(); protokoll <- list()
  for (i in seq_len(nrow(zuordnung))) {
    z <- zuordnung[i, ]
    einsatz <- einsaetze[einsaetze$deployment_id == z$deployment_id, , drop = FALSE]
    if (nrow(einsatz) != 1L) stop("Geräteeinsatz fehlt: ", z$deployment_id)
    if (einsatz$variable != "air_temperature" || einsatz$unit != "degC") {
      stop("Dieser erste Import bearbeitet nur Lufttemperatur in degC: ", z$deployment_id)
    }
    intervalle <- c("5min" = 300, "30min" = 1800, "4hour" = 14400, "1day" = 86400)
    if (!z$zyklus %in% names(intervalle) ||
        as.numeric(einsatz$interval_seconds) != intervalle[[z$zyklus]]) {
      stop("Hub-Intervall und dokumentiertes Messintervall unterscheiden sich.")
    }
    if (!einsatz$time_support %in% c("instant", "interval_start", "interval_center", "interval_end")) {
      stop("Zeitbezug des Geräteeinsatzes fehlt.")
    }
    x <- werte[werte$hub_station == z$hub_station & werte$field == z$kanal &
                 werte$cycle == z$zyklus, , drop = FALSE]
    if (!nrow(x)) stop("Gewählter Kanal/Zeitschritt fehlt: ", z$hub_station, " / ", z$kanal)
    if (any(x$unit_id != z$einheit_code)) stop("Einheitencode weicht von der Zuordnung ab.")
    if (!is.finite(z$faktor) || z$faktor == 0 || !is.finite(z$offset)) {
      stop("Ungültige Einheitenumrechnung.")
    }
    t <- zeit(x$timestamp_utc)
    ende <- if (is.na(einsatz$end_utc) || !nzchar(einsatz$end_utc)) Inf else zeit(einsatz$end_utc)
    vorhanden <- t >= zeit(einsatz$start_utc) & t < ende
    wert <- suppressWarnings(as.numeric(x$value))
    verwendbar <- vorhanden & x$qc == "received" & is.finite(wert)
    ziel <- data.frame(timestamp_utc = x$timestamp_utc[verwendbar],
                       deployment_id = z$deployment_id,
                       value = wert[verwendbar] * z$faktor + z$offset,
                       qc = messwertstatus, source_file = x$source_file[verwendbar])
    if (any(!is.finite(ziel$value))) stop("Einheitenumrechnung ergibt nicht endliche Werte.")
    ergebnis[[i]] <- ziel
    protokoll[[i]] <- data.frame(zuordnung[i, ], gelesen = nrow(x),
                                 ausserhalb_einsatz = sum(!vorhanden),
                                 fehlend_ungueltig = sum(vorhanden & !verwendbar),
                                 uebernommen = sum(verwendbar))
  }
  out <- do.call(rbind, ergebnis)
  if (!nrow(out)) stop("Keine gültigen Werte im dokumentierten Einsatzzeitraum.")
  if (anyDuplicated(paste(out$timestamp_utc, out$deployment_id))) {
    stop("Doppelte Stationszeitpunkte nach Kanalzuordnung; Zuordnung prüfen.")
  }
  out <- out[order(out$deployment_id, out$timestamp_utc), ]
  list(werte = out, bericht = do.call(rbind, protokoll))
}
