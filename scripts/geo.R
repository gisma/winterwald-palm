#!/usr/bin/env Rscript
# Neuer Kursadapter. Keine Kopie des TLS- oder envimetR-Kontrollskripts.
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2) stop('Aufruf über python3 scripts/kurs.py geo|rf|rf-pruefen')
suppressPackageStartupMessages({library(jsonlite); library(sf); library(terra)})
cfg <- fromJSON(args[2]); mode <- args[1]; base <- cfg$data_root; out <- cfg$run_dir
write_json <- function(x, file) jsonlite::write_json(x, file, auto_unbox=TRUE, pretty=TRUE, null='null')
need <- function(ok, message) if (!ok) stop(message, call.=FALSE)
# Nur ausdrücklich benannte Funktionsdefinitionen laden; keine Projektaufrufe ausführen.
load_functions <- function(file, names, env) {
  expressions <- parse(file)
  found <- character()
  for (expr in expressions) {
    if (!is.call(expr) || !as.character(expr[[1]]) %in% c('<-', '=')) next
    if (!is.symbol(expr[[2]]) || !is.call(expr[[3]]) || !identical(expr[[3]][[1]], as.name('function'))) next
    name <- as.character(expr[[2]])
    if (name %in% names) {eval(expr, env); found <- c(found, name)}
  }
  need(all(names %in% found), paste('TLS-Funktion fehlt:', paste(setdiff(names,found),collapse=', ')))
}
if (mode == 'geo') {
  suppressPackageStartupMessages(library(lidR))
  als <- list.files(file.path(base,'basis/raw/als'), '\\.la[sz]$', full.names=TRUE)
  dop <- list.files(file.path(base,'basis/raw/dop'), '\\.jp2$', full.names=TRUE)
  need(length(als)>0 && length(dop)>0, 'ALS/LAZ oder RGBI/JP2 fehlen; zuerst NRW-Daten beschaffen.')
  bbox <- cfg$site$acquisition_bbox_utm32; step <- cfg$site$raster_resolution_m
  clouds <- lapply(als, function(f) {
    x <- readLAS(f, filter='-drop_withheld -drop_class 7 18')
    need(!is.empty(x), paste('Leere Punktwolke:',f))
    need(st_crs(x)$epsg==25832, paste('Erwartet EPSG:25832, gefunden:',st_crs(x)$input))
    x <- clip_rectangle(x,bbox[1],bbox[2],bbox[3],bbox[4])
    if ('Synthetic_flag' %in% names(x@data)) x <- filter_poi(x, !Synthetic_flag)
    x
  })
  clouds <- Filter(function(x) !is.null(x) && !is.empty(x), clouds)
  need(length(clouds)>0, 'Keine Punkte im Ausschnitt')
  las <- do.call(rbind, clouds)
  need(sum(las@data$Classification==2)>20, 'Zu wenige echte Bodenpunkte der Klasse 2 für diesen Adapter; Klassen und DGM-Grundlage prüfen.')
  dem <- rasterize_terrain(las,res=step,algorithm=knnidw(k=6L,p=2))
  norm <- normalize_height(las,dem)
  norm <- filter_poi(norm,Z>=0)
  chm <- rasterize_canopy(norm,res=step,algorithm=p2r(subcircle=0.2))
  writeRaster(dem,file.path(out,'dem.tif')); writeRaster(chm,file.path(out,'chm.tif'))
  # Transparente Ausgangswerte für die Referenzzuordnung; noch keine optimierte Segmentierung.
  tops <- locate_trees(chm,lmf(ws=5,hmin=2))
  need(nrow(tops)>0,'Keine Baumspitzen; CHM und Erfassung prüfen')
  segmented <- segment_trees(norm,dalponte2016(chm,tops),uniqueness='incremental')
  crowns <- st_as_sf(delineate_crowns(segmented,type='concave',concavity=2,func=.stdmetrics))
  crowns$crown_id <- as.character(crowns$treeID)
  crowns$area_m2 <- as.numeric(st_area(crowns))
  st_write(crowns,file.path(out,'kronen.gpkg'),quiet=TRUE)
  writeLAS(segmented,file.path(out,'normalisiert_segmentiert.laz'))
  # Tatsächliche Downstream-Nutzung einer reinen TLS-Funktion; kein ENVI-met-Export.
  tls <- globalenv()
  load_functions(file.path(cfg$upstream_paths$tls,'src/new_utils.R'),c('pointsByZSlice','preprocess_voxels'),tls)
  voxels <- tls$preprocess_voxels(norm,res_xy=step,res_z=1,zmax=ceiling(max(norm@data$Z)))
  saveRDS(voxels,file.path(out,'ruecklaufprofile.rds'))
  metrics <- pixel_metrics(norm, ~list(p95=as.numeric(quantile(Z,.95)), return_fraction_above2=mean(Z>2), returns=length(Z)),res=cfg$site$structure_plot_m)
  writeRaster(metrics,file.path(out,'struktur.tif'))
  # Deckung hier aus CHM-Flächenanteil, nicht mit Rücklaufanteil verwechseln.
  cover <- aggregate(chm>cfg$site$canopy_threshold_m,fact=max(1,round(cfg$site$structure_plot_m/step)),fun='mean',na.rm=TRUE)
  writeRaster(cover,file.path(out,'kronendeckung.tif'))
  images <- lapply(dop,rast)
  need(all(vapply(images,nlyr,numeric(1))==4L), 'Vier RGBI-Bänder erwartet')
  need(all(vapply(images,function(x) same.crs(x,'EPSG:25832'),logical(1))), 'RGBI-Luftbilder nicht in EPSG:25832')
  image <- if (length(images)==1) images[[1]] else do.call(mosaic,images)
  image <- crop(image,ext(bbox[c(1,3,2,4)])); names(image)<-c('red','green','blue','nir')
  image <- c(image,(image$nir-image$red)/(image$nir+image$red),2*image$green-image$red-image$blue)
  names(image)[5:6]<-c('ndvi','exg')
  spectral <- terra::extract(image,vect(crowns),fun=mean,na.rm=TRUE,ID=FALSE)
  features <- data.frame(crown_id=crowns$crown_id,zmax=crowns$zmax,area_m2=crowns$area_m2,spectral)
  write.csv(features,file.path(out,'merkmale.csv'),row.names=FALSE)
  write_json(list(run_dir=out,kind='ALS/RGBI-Aufbereitung; keine LAD/BAD',profile_source='tls/src/new_utils.R: pointsByZSlice + preprocess_voxels',parameters=list(lmf_ws_m=5,min_tree_height_m=2,chm_method='p2r subcircle 0.2',ground_method='NRW Klasse 2; keine automatische Neuklassifikation'),outputs=c('dem.tif','chm.tif','kronen.gpkg','ruecklaufprofile.rds','struktur.tif','kronendeckung.tif','merkmale.csv')),file.path(out,'ergebnis.json'))
  write_json(list(run_dir=out),file.path(base,'basis/geodaten/geo-aktuell.json'))
} else {
  suppressPackageStartupMessages({library(caret);library(CAST);library(randomForest)})
  pointer <- file.path(base,'basis/geodaten/geo-aktuell.json')
  need(file.exists(pointer),'Zuerst geo ausführen')
  geo <- fromJSON(pointer)$run_dir
  crowns <- st_read(file.path(geo,'kronen.gpkg'),quiet=TRUE)
  features <- read.csv(file.path(geo,'merkmale.csv'),colClasses=c(crown_id='character'))
  refs <- read.csv(file.path(base,'feld/referenzen.csv'),colClasses='character')
  need(nrow(refs)>0,'Feldreferenzen fehlen')
  refs$easting<-as.numeric(refs$easting);refs$northing<-as.numeric(refs$northing)
  points <- st_as_sf(refs,coords=c('easting','northing'),crs=25832)
  hits <- st_intersects(points,crowns)
  need(all(lengths(hits)==1),'Referenzen liegen außerhalb oder in mehreren Kronen. Zuordnung im QGIS prüfen; keine automatische Nächster-Baum-Zuweisung.')
  refs$crown_id <- crowns$crown_id[vapply(hits,`[[`,integer(1),1)]
  need(!anyDuplicated(refs$crown_id),'Mehrere Referenzen derselben Krone: vor Training auf eine begründete Referenz je Krone zusammenführen.')
  refs <- merge(refs,features,by='crown_id',sort=FALSE)
  predictors <- setdiff(names(features),'crown_id')
  need(all(complete.cases(refs[,predictors])),'Referenzmerkmale enthalten NA; Bildabdeckung und Kronen prüfen')
  dev <- refs[refs$role=='entwicklung',]
  if (mode=='rf') {
    need(nrow(dev)>0 && length(unique(dev$class))>=2,'Entwicklungsdaten mit mindestens zwei Klassen nötig')
    need(length(unique(dev$block_id))>=3,'Mindestens drei räumliche Entwicklungsblöcke für die vorgesehene Prüfung nötig')
    dev$class<-factor(dev$class)
    groups <- split(seq_len(nrow(dev)),dev$block_id)
    idx <- lapply(groups,function(test)setdiff(seq_len(nrow(dev)),test))
    need(all(vapply(idx,function(i)length(unique(dev$class[i]))==nlevels(dev$class),logical(1))), 'Eine Klasse fehlt nach Zurückhalten eines Blocks im Training; Aufnahmeplan überarbeiten')
    # Alle Merkmalsentscheidungen verwenden nur Entwicklungsdaten.
    nz <- caret::nearZeroVar(dev[,predictors],saveMetrics=TRUE)
    predictors <- predictors[!nz$zeroVar]
    need(length(predictors)>=2,'Zu wenige veränderliche Merkmale')
    # Originalfunktion aus envimetR mit dokumentierter Kompatibilitätsanpassung.
    source(file.path(cfg$upstream_paths$rf,'anpassung/ffs_train.R'))
    set.seed(2026)
    dev$ID <- dev$class
    dev$FN <- dev$block_id
    fitted <- ffs_train(trainingDF=dev,predictors=predictors,response='ID',spaceVar='FN',
                        noLoc=length(groups),pVal=1,seed=2026,mtry=2,noClu=1,
                        ntree=if(is.null(cfg$rf_ntree)) 300 else cfg$rf_ntree)
    selected <- fitted[[1]]
    model <- fitted[[2]]
    saveRDS(list(model=model,predictors=names(model$trainingData)[names(model$trainingData)!='.outcome'],geo=geo,source='envimetR ffs_train; dokumentierte Kursanpassung'),file.path(out,'rf.rds'))
    write.csv(model$results,file.path(out,'entwicklung_cv.csv'),row.names=FALSE)
    need(all(complete.cases(features[,predictors])), 'Kronenmerkmale enthalten Lücken; Bildabdeckung und Datenausschnitt vor der flächenhaften Vorhersage prüfen.')
    allpred <- predict(model,features[,predictors,drop=FALSE])
    write.csv(data.frame(crown_id=features$crown_id,class=allpred),file.path(out,'klassifikation.csv'),row.names=FALSE)
    crowns$class <- as.character(allpred[match(crowns$crown_id,features$crown_id)])
    st_write(crowns,file.path(out,'klassifikation.gpkg'),quiet=TRUE)
    write_json(list(run_dir=out),file.path(base,'basis/geodaten/rf-aktuell.json'))
  } else {
    rp <- file.path(base,'basis/geodaten/rf-aktuell.json');need(file.exists(rp),'Zuerst rf ausführen')
    previous <- fromJSON(rp)$run_dir; bundle<-readRDS(file.path(previous,'rf.rds'))
    need(identical(bundle$geo,geo),'RF-Modell und aktueller Geodatenstand unterscheiden sich')
    test<-refs[refs$role=='pruefung',];need(nrow(test)>0,'Keine zurückgehaltenen Prüfreferenzen vorhanden')
    predicted<-predict(bundle$model,test[,predictors,drop=FALSE])
    truth<-factor(test$class,levels=levels(predicted));need(!anyNA(truth),'Prüfklasse nicht im Modell vertreten')
    cm<-caret::confusionMatrix(predicted,truth)
    write.csv(as.data.frame(cm$table),file.path(out,'pruefung_konfusionsmatrix.csv'),row.names=FALSE)
    write_json(list(overall=as.list(cm$overall),model_run=previous,n=nrow(test),note='Prüfergebnis erst nach abgeschlossener Modellwahl ansehen. Bei nachfolgender Anpassung Referenzen als Entwicklung einordnen.'),file.path(out,'pruefung.json'))
  }
}
writeLines(capture.output(sessionInfo()),file.path(out,'R-session.txt'))
cat('Verarbeitung abgeschlossen:',out,'\n')
