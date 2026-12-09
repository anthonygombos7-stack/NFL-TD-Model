import sys
from src.tdmodel.download import downloadAll
from src.tdmodel.weather import updateWeather
from src.tdmodel.build import buildFeatures
from src.tdmodel.train import trainModel, refitModel
from src.tdmodel.export import exportSite
from src.tdmodel.health import check
from src.tdmodel.props import updateProps
# python -m src.tdmodel.run          full: download data, build features, backtest every model version, train, export the site
# python -m src.tdmodel.run --daily  daily: sync new games, rebuild features, refit the chosen version, export (what the GitHub Action runs)
if __name__ == "__main__":
    downloadAll()
    updateWeather()
    buildFeatures()
    if "--daily" in sys.argv:
        refitModel()
    else:
        trainModel()
    exportSite()
    updateProps()
    check()
