# 03: Ausgewählte Messreihen selbst aus dem Ecowitt-Datenhub herunterladen.
#
# Der Hub betreibt den Ecowitt-Abruf. Hier werden nur seine veröffentlichten
# Stationspakete geladen. Du brauchst keine Ecowitt-API-Schlüssel.
#
# Einmalig:
# - Die WHL-Datei des Hub-Clients aus dem vereinbarten Code-Release herunterladen.
# - aktion auf "installieren" stellen, Source klicken und die WHL-Datei auswählen.
# Danach:
# - Stations-IDs und Jahre mit der Betreuung abstimmen und hier eintragen.
# - aktion auf "laden" stellen und Source klicken.
# Ein erneuter Abruf nutzt denselben festgehaltenen Datenstand. Für eine bewusste
# Aktualisierung aktualisieren auf TRUE setzen und den Wechsel dokumentieren.

aktion <- "laden"            # "installieren" oder "laden"
stationen <- character(0)    # Hier die vereinbarten Hub-IDs als c("ID1", "ID2") eintragen
jahre <- character(0)        # z. B. c("2026", "2027"); leer = alle Jahre dieser Stationen
datenstand <- "latest"       # Oder einen vereinbarten Namen wie data-... eintragen
aktualisieren <- FALSE       # TRUE nur bei bewusstem Wechsel des Datenstands

source("R/lib/projekt.R")
daten <- winterwald_daten()

if (aktion == "installieren") {
  # Die Dateiauswahl öffnet sich erst nach dem bewussten Start dieser Aktion.
  paket <- file.choose()
  if (!grepl("^ecowitt_datenhub-.*\\.whl$", basename(paket))) {
    stop("Bitte die WHL-Datei ecowitt_datenhub-... aus dem Hub-Code-Release auswählen.")
  }
  winterwald_python(c("-m", "pip", "install", "--user", "--no-deps", paket))
  cat("Hub-Client installiert. Jetzt aktion auf laden stellen und Stationen eintragen.\n")
} else if (aktion == "laden") {
  if (!length(stationen)) {
    stop("Unter stationen die vereinbarten Hub-IDs eintragen. Die tatsächliche Zuordnung ist noch offen.",
         call. = FALSE)
  }
  argumente <- c("scripts/messdaten.py", "--release", datenstand)
  for (station in stationen) argumente <- c(argumente, "--station", station)
  for (jahr in jahre) argumente <- c(argumente, "--jahr", jahr)
  # Explizit leere Jahre bedeuten alle Jahre; eine alte Kursvorgabe nicht übernehmen.
  if (!length(jahre)) argumente <- c(argumente, "--alle-jahre")
  if (aktualisieren) argumente <- c(argumente, "--aktualisieren")
  winterwald_python(argumente)
} else {
  stop("aktion muss installieren oder laden sein.")
}
