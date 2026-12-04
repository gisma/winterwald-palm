# Ausschließlich synthetische Messwerte; keine Aussagen über reale Stationsgüte.
source("R/lib/klimadaten.R")
werte <- data.frame(timestamp_utc = c("2027-01-01T00:00:00Z", "2027-01-01T00:05:00Z",
                                     "2027-01-01T00:10:00Z", "2027-01-01T00:15:00Z"),
                    field = "outdoor.temperature", value = c("1.5", "2", "", "99"),
                    unit_id = "TEST-C", cycle = "5min", qc = c("received", "received", "missing", "received"),
                    source_sha256 = "synthetisch", hub_station = "testwald", source_file = "synthetisch.csv")
einsatz <- data.frame(deployment_id = "D1", variable = "air_temperature", unit = "degC",
                      start_utc = "2027-01-01T01:00:00+01:00", end_utc = "2027-01-01T00:15:00Z",
                      interval_seconds = "300", time_support = "interval_end")
z <- data.frame(hub_station = "testwald", kanal = "outdoor.temperature", deployment_id = "D1",
                einheit_code = "TEST-C", zyklus = "5min", faktor = 1, offset = 0)
out <- hub_zuordnen(werte, einsatz, z)
stopifnot(nrow(out$werte) == 2, identical(out$werte$value, c(1.5, 2)), all(out$werte$qc == "verdacht"))
stopifnot(out$bericht$ausserhalb_einsatz == 1, out$bericht$fehlend_ungueltig == 1)
muss_scheitern <- function(expr) stopifnot(inherits(tryCatch(expr, error=function(e)e), "error"))
falsch <- z; falsch$einheit_code <- "ANDERE EINHEIT"
muss_scheitern(hub_zuordnen(werte, einsatz, falsch))
muss_scheitern(hub_zuordnen(werte, einsatz, rbind(z,z)))
falsch <- einsatz; falsch$interval_seconds <- "60"
muss_scheitern(hub_zuordnen(werte, falsch, z))
cat("Klimadaten-Verbindung bestanden: UTC-Versatz, Einsatzgrenzen, fehlende Werte, Einheiten und Duplikate.\n")

# Öffentliche SQLite-Auszüge und ZIP-Vorlaufdaten gemeinsam lesen; nur synthetisch.
pruefpfad <- tempfile("synthetischer-hub-")
dir.create(file.path(pruefpfad, "messung/ecowitt"), recursive = TRUE)
pruefstand <- file.path(pruefpfad, "snapshot")
dir.create(file.path(pruefstand, "stations/testwald/tables"), recursive = TRUE)
jsonlite::write_json(list(stations = "testwald", snapshot_dir = pruefstand),
                     file.path(pruefpfad, "messung/ecowitt/aktuell.json"), auto_unbox = TRUE)
public <- data.frame(timestamp_utc = "2027-01-02T00:00:00Z", field = "outdoor.temperature",
                     value = "0", unit_id = "TEST-C", unit = "SYNTHETISCH-C", cycle = "5min",
                     qc = "received", public_version = paste(rep("a", 64), collapse = ""))
publicfile <- file.path(pruefstand, "stations/testwald/tables/2027-01-02.csv")
write.csv(public, publicfile, row.names = FALSE)
alt <- werte[1, c("timestamp_utc", "field", "value", "unit_id", "cycle", "qc", "source_sha256")]
write.csv(alt, file.path(pruefstand, "stations/testwald/tables/2027-01-01.csv"), row.names = FALSE)
gemischt <- hub_lesen(pruefpfad)$werte
stopifnot(nrow(gemischt) == 2, all(c("api_original", "public_sqlite") %in% gemischt$source_kind))
neue <- gemischt[gemischt$source_kind == "public_sqlite", , drop = FALSE]
stopifnot(is.na(neue$source_sha256), neue$unit == "SYNTHETISCH-C", neue$public_version == public$public_version)
stopifnot(nrow(hub_uebersicht(gemischt)) == 2)
public$public_version <- "ungueltig"
write.csv(public, publicfile, row.names = FALSE)
muss_scheitern(hub_lesen(pruefpfad))
unlink(pruefpfad, recursive = TRUE)
cat("SQLite-Import bestanden: öffentliche Herkunft, echte Einheit, Vorlaufkompatibilität und fehlende Versionsherkunft geprüft.\n")
