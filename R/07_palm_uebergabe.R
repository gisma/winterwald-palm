# 07: Winterparametrisierung an den vorhandenen KlimaCheck-Export übergeben.
#
# Die Waldklassifikation ist keine LAD-Messung. Für diesen Schritt werden bereits
# fachlich festgelegte LAD- und BAD-Raster benötigt: ein Band pro Schicht über Grund,
# Dichte in m²/m³, unterste Schicht 0 bis dz_m. Beide Raster und das Gelände müssen
# denselben Ausschnitt und dieselbe Auflösung haben. Ein BAD-Raster voller Nullen
# ist eine explizite Modellannahme und muss entsprechend begründet werden.
#
# Dieser Schritt liefert die geometrische NetCDF-Übergabe, keinen fertigen PALM-Fall.
# Die Wahl/Kalibrierung der Winterprofile gehört zur Untersuchung. Die fragliche
# relative Maximalskalierung in älteren TLS-LAD-Funktionen wird hier nicht automatisch verwendet.
#
# Einmalig mit aktion="installieren" die beiden Python-Pakete installieren.
# Danach Pfade und Herkunft ausfüllen und mit aktion="exportieren" starten.

aktion <- "exportieren"       # "installieren" oder "exportieren"
lad_datei <- ""               # Mehrband-GeoTIFF der festgelegten LAD, m²/m³
bad_datei <- ""               # Mehrband-GeoTIFF der festgelegten BAD, m²/m³
dz_m <- 1                    # Dicke einer vertikalen Schicht, in Metern
parameterisierung_geprueft <- FALSE
herkunft_dichten <- ""       # Gewählte Parameter, Datengrundlage, Kalibrierung, Entscheidung
beginn_utc <- ""             # Beginn des vorgesehenen Falls mit Z oder UTC-Versatz

source("R/lib/projekt.R")
if (aktion == "installieren") {
  winterwald_python(c("-m","pip","install","--user","--only-binary=:all:","numpy","netCDF4"))
} else if (aktion == "exportieren") {
  if (!parameterisierung_geprueft || !nzchar(herkunft_dichten) || !nzchar(beginn_utc)) {
    stop("Zuerst Winterparameter, Herkunft und Beginn des Modellfalls festlegen.",call.=FALSE)
  }
  if (!file.exists(lad_datei) || !file.exists(bad_datei)) stop("LAD- und BAD-Raster fehlen.")
  daten <- winterwald_daten()
  geo <- jsonlite::fromJSON(file.path(daten,"basis/geodaten/geo-aktuell.json"))$run_dir
  dem <- terra::rast(file.path(geo,"dem.tif"))
  lad <- terra::rast(lad_datei); bad <- terra::rast(bad_datei)
  if (!terra::compareGeom(dem,lad,stopOnError=FALSE) ||
      !terra::compareGeom(lad,bad,stopOnError=FALSE) ||
      terra::nlyr(lad)!=terra::nlyr(bad) || terra::nlyr(dem)!=1) {
    stop("Gelände, LAD und BAD haben unterschiedliche Gitter oder Bandzahlen.")
  }
  if (!terra::same.crs(dem,"EPSG:25832") ||
      abs(diff(terra::res(dem)))>1e-8) stop("Ein quadratisches Gitter in EPSG:25832 wird erwartet.")
  lauf <- file.path(daten,"laeufe",paste0(format(Sys.time(),"%Y%m%d-%H%M%S"),"-palm-uebergabe"))
  if (dir.exists(lauf)) stop("Laufordner existiert bereits.")
  dir.create(lauf,recursive=TRUE)
  # Binäre Übergabe statt riesiger Texttabellen; Reihenfolge: Schicht, Nordzeile, Spalte.
  schreiben <- function(r,pfad) {
    con <- file(pfad,"wb"); on.exit(close(con))
    for (k in seq_len(terra::nlyr(r))) {
      writeBin(as.numeric(t(terra::as.matrix(r[[k]],wide=TRUE))),con,size=4,endian="little")
    }
  }
  schreiben(dem,file.path(lauf,"gelaende.bin"))
  schreiben(lad,file.path(lauf,"lad.bin")); schreiben(bad,file.path(lauf,"bad.bin"))
  e <- as.vector(terra::ext(dem))
  xy <- sf::st_transform(sf::st_sfc(sf::st_point(c(e[1],e[3])),crs=25832),4326)
  ll <- sf::st_coordinates(xy)[1,]
  meta <- list(nx=terra::ncol(dem),ny=terra::nrow(dem),nz=terra::nlyr(lad),x0=e[1],y0=e[3],
               dx=terra::res(dem)[1],dz=dz_m,epsg=25832,origin_lon=unname(ll[1]),
               origin_lat=unname(ll[2]),origin_time=beginn_utc,
               parameterisierung_geprueft=TRUE,density_source=herkunft_dichten,
               input_files=list(dem=normalizePath(file.path(geo,"dem.tif"),winslash="/"),
                                lad=normalizePath(lad_datei,winslash="/"),bad=normalizePath(bad_datei,winslash="/")),
               input_md5=as.list(tools::md5sum(c(file.path(geo,"dem.tif"),lad_datei,bad_datei))))
  jsonlite::write_json(meta,file.path(lauf,"metadaten.json"),auto_unbox=TRUE,pretty=TRUE)
  winterwald_python(c("scripts/palm_uebergabe.py",lauf))
} else stop("Unbekannte Aktion.")
