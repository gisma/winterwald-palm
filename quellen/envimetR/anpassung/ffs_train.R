# Aus envimetR/src/functions/funs_rs_classify.R: ffs_train.
# Copyright Chris Reudenbach. Herkunft und Originalprüfsumme: ../../manifest.json.
# Anpassung im Kurs: verboseIter statt verbose; ntree als Parameter; sichere Clusterfreigabe.
# Diese Anpassung steht unter GPL-3.0-or-later; siehe LICENSE in diesem Ordner.
ffs_train <- function(trainingDF = NULL, predictors = c("R", "G", "B"), response = "ID", spaceVar = "FN", names = c("ID", 
    "R", "G", "B", "A", "FN"), noLoc = NULL, sumFunction = "twoClassSummary", pVal = 0.5, prefin = "final_", preffs = "ffs_", 
    modelSaveName = "model.RData", runtest = FALSE, seed = 100, withinSE = TRUE, mtry = 2, noClu = 1, ntree = 500) {
    if (is.null(noLoc)) 
        noLoc <- length(unique(trainingDF$FN))
    trainIndex <- caret::createDataPartition(trainingDF$ID, p = pVal, list = FALSE)
    data_train <- trainingDF[trainIndex, ]
    if (runtest) 
        data_test <- trainingDF[-trainIndex, ]
    spacefolds <- CAST::CreateSpacetimeFolds(x = data_train, spacevar = spaceVar, k = noLoc, seed = seed)
    if (length(unique(eval(parse(text = paste("data_train$", response, sep = ""))))) > 2) 
        metric = "Kappa"
    else metric = "ROC"
    if (metric == "ROC") 
        ctrl <- caret::trainControl(method = "cv", savePredictions = TRUE, verboseIter = FALSE, index = spacefolds$index, 
            indexOut = spacefolds$indexOut, returnResamp = "all", classProbs = TRUE, summaryFunction = eval(parse(text = sumFunction)))
    else if (metric == "Kappa") 
        ctrl <- caret::trainControl(method = "cv", savePredictions = TRUE, verboseIter = FALSE, index = spacefolds$index, 
            indexOut = spacefolds$indexOut, returnResamp = "all", classProbs = FALSE)
    if (noClu > 1) {
        cl <- parallel::makeCluster(noClu)
        on.exit({parallel::stopCluster(cl); foreach::registerDoSEQ()}, add = TRUE)
        doParallel::registerDoParallel(cl)
    } else {
        foreach::registerDoSEQ()
    }
    ffs_model <- CAST::ffs(predictors = data_train[, predictors], response = eval(parse(text = paste("data_train$", 
        response, sep = ""))), method = "rf", metric = metric, trControl = ctrl, withinSE = withinSE, ntree = ntree, tuneGrid = expand.grid(mtry = mtry))
    predictors <- data_train[, names(ffs_model$trainingData)[-length(names(ffs_model$trainingData))]]
    model_final <- caret::train(predictors, data_train[, response], method = "rf", metric = metric, returnResamp = "all", 
        importance = TRUE, ntree = ntree, tuneLength = length(predictors), trControl = ctrl)
    return(list(ffs_model, model_final))
}
