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
