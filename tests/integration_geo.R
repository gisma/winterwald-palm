suppressPackageStartupMessages({library(lidR);library(sf);library(terra);library(jsonlite)})
args <- commandArgs(trailingOnly=TRUE)
root <- normalizePath('.')
base <- if(length(args)) args[1] else tempfile('winterwald-integration-')
if (dir.exists(base)) stop('Testziel existiert bereits; einen neuen Ordner verwenden.')
dir.create(file.path(base,'basis/raw/als'),recursive=TRUE,showWarnings=FALSE);dir.create(file.path(base,'basis/raw/dop'),recursive=TRUE,showWarnings=FALSE);dir.create(file.path(base,'basis/geodaten'),recursive=TRUE,showWarnings=FALSE)
set.seed(8)
g<-expand.grid(X=seq(384500,384580,1),Y=seq(5632900,5632980,1));g$Z<-100;g$Classification<-2L
forest<-do.call(rbind,lapply(1:9,function(i){cx<-384510+((i-1)%%3)*25;cy<-5632910+((i-1)%/%3)*25;x<-runif(2000,-6,6);y<-runif(2000,-6,6);keep<-x*x+y*y<36;x<-x[keep];y<-y[keep];data.frame(X=cx+x,Y=cy+y,Z=100+18-0.25*(x*x+y*y)+rnorm(length(x),0,.1),Classification=1L)}))
d<-rbind(g,forest);d$ReturnNumber<-1L;d$NumberOfReturns<-1L
las<-LAS(d);st_crs(las)<-25832;writeLAS(las,file.path(base,'basis/raw/als/synthetisch.laz'))
im<-rast(ncols=400,nrows=400,xmin=384500,xmax=384580,ymin=5632900,ymax=5632980,nlyrs=4,crs='EPSG:25832');values(im)<-matrix(sample(30:200,ncell(im)*4,replace=TRUE),ncol=4)
writeRaster(im,file.path(base,'basis/raw/dop/synthetisch.jp2'),filetype='JP2OpenJPEG',datatype='INT1U')
# Alle leeren Feldtabellen anlegen, ohne die persönliche Projektkonfiguration zu ändern.
schema <- fromJSON(file.path(root,'config/field-schema.json'))
for (name in names(schema)) {
 folder <- switch(name, messungen='messung/import', vergleich='auswertung', 'feld')
 dir.create(file.path(base,folder),recursive=TRUE,showWarnings=FALSE)
 empty <- as.data.frame(setNames(rep(list(character()),length(schema[[name]])),schema[[name]]))
 write.csv(empty,file.path(base,folder,paste0(name,'.csv')),row.names=FALSE)
}
python <- Sys.which('python3')
if (!nzchar(python)) stop('Für diesen Entwicklertest wird python3 benötigt.')
run_step <- function(mode) {
 status <- system2(python,c(shQuote(file.path(root,'scripts/kurs.py')),mode,'--data-root',shQuote(base)))
 stopifnot(status==0)
}
run_step('geo')
cfg <- list(run_dir=fromJSON(file.path(base,'basis/geodaten/geo-aktuell.json'))$run_dir)
# Analytische Eigenschaften des synthetischen Inputs: ebener Boden bei 100 m,
# neun voneinander getrennte Kronen mit einer Höhe von ungefähr 18 m.
dem<-rast(file.path(cfg$run_dir,'dem.tif')); chm<-rast(file.path(cfg$run_dir,'chm.tif'))
stopifnot(abs(global(dem,'min',na.rm=TRUE)[1,1]-100)<0.001)
stopifnot(abs(global(dem,'max',na.rm=TRUE)[1,1]-100)<0.001)
stopifnot(global(chm,'max',na.rm=TRUE)[1,1]>17,global(chm,'max',na.rm=TRUE)[1,1]<19)
x<-st_read(file.path(cfg$run_dir,'kronen.gpkg'),quiet=TRUE)
stopifnot(nrow(x)==9)
profiles<-readRDS(file.path(cfg$run_dir,'ruecklaufprofile.rds'))
segmented<-readLAS(file.path(cfg$run_dir,'normalisiert_segmentiert.laz'))
stopifnot(sum(as.matrix(profiles[,!colnames(profiles)%in%c('X','Y')]),na.rm=TRUE)==nrow(segmented@data))
xy<-st_coordinates(suppressWarnings(st_point_on_surface(x)))
refs<-data.frame(reference_id=paste0('R',seq_len(nrow(x))),unit_id=paste0('B',seq_len(nrow(x))),class=rep(c('nadel_immergruen','laub_sommergruen'),length.out=nrow(x)),role=ifelse(seq_len(nrow(x))<=6,'entwicklung','pruefung'),block_id=ifelse(seq_len(nrow(x))<=6,paste0('E',ceiling(seq_len(nrow(x))/2)),'P1'),easting=xy[,1],northing=xy[,2],position_uncertainty_m=1,date='2027-01-01',phenology='SYNTHETISCH',confidence='SYNTHETISCH',basis='Funktionsprobe, keine echten Klassen',photo_id='')
dir.create(file.path(base,'feld'),showWarnings=FALSE);write.csv(refs,file.path(base,'feld/referenzen.csv'),row.names=FALSE)
for (mode in c('rf','rf-pruefen')) {
 run_step(mode)
 if (mode=='rf') {
  rf_run<-fromJSON(file.path(base,'basis/geodaten/rf-aktuell.json'))$run_dir
 }
}
checks <- list.files(file.path(base,'laeufe'),pattern='pruefung.json',recursive=TRUE,full.names=TRUE)
stopifnot(length(checks)==1)
check<-fromJSON(checks[1]);stopifnot(check$n==3)
provenance<-fromJSON(file.path(rf_run,'config.json'))
stopifnot(nzchar(provenance$source_provenance$manifest_sha256))
stopifnot(grepl('quellen/envimetR',provenance$upstream_paths$rf,fixed=TRUE))
cat('ALS/RF-Integration bestanden, ausschließlich synthetische Daten:',base,'\n')
