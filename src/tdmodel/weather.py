import os
import time
import datetime
import requests
import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo
from src.tdmodel.download import RAW, SEASONS, loadGames
# game-time weather for every outdoor game: rain, snow, wind and temperature over the three hours from kickoff
# past games come from the Open-Meteo historical archive, upcoming games (up to 16 days out) from the Open-Meteo forecast.
# Domes and retractable roofs get no weather (retractable roofs close in bad weather).
# Results are cached in data/seasons/weather.csv so only new games are fetched each day.
CACHE = SEASONS + "weather.csv"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
FORECAST = "https://api.open-meteo.com/v1/forecast"
HOURLY = "precipitation,rain,snowfall,wind_speed_10m,wind_gusts_10m,temperature_2m"
# open-air stadiums by nflverse stadium id: (latitude, longitude)
STADIUMS = {
    "BAL00": (39.278, -76.623), "BOS00": (42.091, -71.264), "BUF00": (42.774, -78.787), "CAR00": (35.226, -80.853),
    "CHI98": (41.862, -87.617), "CIN00": (39.095, -84.516), "CLE00": (41.506, -81.699), "DEN00": (39.744, -105.020),
    "FRA00": (50.069, 8.645), "GER00": (48.219, 11.625), "GNB00": (44.501, -88.062), "JAX00": (30.324, -81.637),
    "KAN00": (39.049, -94.484), "LAX97": (33.864, -118.261), "LAX99": (34.014, -118.288), "LON00": (51.556, -0.280),
    "LON01": (51.456, -0.342), "LON02": (51.604, -0.066), "MEX00": (19.303, -99.150), "MIA00": (25.958, -80.239),
    "MIN98": (44.976, -93.225), "NAS00": (36.166, -86.771), "NYC01": (40.814, -74.074), "OAK00": (37.752, -122.201),
    "PHI00": (39.901, -75.168), "PIT00": (40.447, -80.016), "SAO00": (-23.545, -46.474), "SDG00": (32.783, -117.120),
    "SEA00": (47.595, -122.332), "SFO00": (37.714, -122.386), "SFO01": (37.403, -121.970), "TAM00": (27.976, -82.503),
    "WAS00": (38.908, -76.864),
}
COLUMNS = ["game_id", "rain", "snow", "wind", "gust", "temp", "source"]
def get(url, params):
    for attempt in range(4):
        try:
            r = requests.get(url, params=params, timeout=120)
            if r.status_code == 429:
                time.sleep(20 * (attempt + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as error:
            print("  weather retry", error)
            time.sleep(5)
    return None
def kickoffUTC(games):
    eastern = ZoneInfo("America/New_York")
    times = []
    for day, t in zip(games["gameday"], games["gametime"].fillna("13:00")):
        local = datetime.datetime.fromisoformat(f"{day}T{t}").replace(tzinfo=eastern)
        times.append(local.astimezone(datetime.timezone.utc).replace(tzinfo=None))
    return pd.to_datetime(times)
def summarize(hourly, games):
    # average the three game hours (kickoff hour and the next two); precipitation is summed
    h = pd.DataFrame(hourly)
    h["time"] = pd.to_datetime(h["time"])
    h = h.set_index("time")
    rows = []
    for _, g in games.iterrows():
        window = h.loc[g["kick"].floor("h"): g["kick"].floor("h") + pd.Timedelta(hours=2)]
        if window.empty or window["precipitation"].isna().all():
            continue
        rows.append({"game_id": g["game_id"], "rain": window["rain"].sum(), "snow": window["snowfall"].sum(),
                     "wind": window["wind_speed_10m"].mean(), "gust": window["wind_gusts_10m"].max(), "temp": window["temperature_2m"].mean()})
    return rows
def outdoorGames():
    games = loadGames()
    games = games[(games["season"] >= 2012) & games["stadium_id"].isin(STADIUMS) & ~games["roof"].isin(["dome", "closed", "open"])].copy()
    games["kick"] = kickoffUTC(games)
    return games
def updateWeather(forecastOnly=False):
    games = outdoorGames()
    cache = pd.read_csv(CACHE) if os.path.exists(CACHE) else pd.DataFrame(columns=COLUMNS)
    now = pd.Timestamp.utcnow().tz_localize(None)
    # forecasts for games still to come are refreshed every run; archive values for played games are kept
    final = cache[cache["source"] == "archive"]
    todo = games[~games["game_id"].isin(final["game_id"])]
    archiveReady = todo[todo["kick"] < now - pd.Timedelta(days=6)]
    recentOrUpcoming = todo[(todo["kick"] >= now - pd.Timedelta(days=6)) & (todo["kick"] <= now + pd.Timedelta(days=15))]
    if forecastOnly:
        archiveReady = archiveReady.iloc[0:0]
    rows = []
    for sid, g in archiveReady.groupby("stadium_id"):
        lat, lon = STADIUMS[sid]
        start, end = g["kick"].min().date(), (g["kick"].max() + pd.Timedelta(days=1)).date()
        data = get(ARCHIVE, {"latitude": lat, "longitude": lon, "start_date": str(start), "end_date": str(end), "hourly": HOURLY,
                             "timezone": "GMT", "wind_speed_unit": "mph", "temperature_unit": "fahrenheit", "precipitation_unit": "mm"})
        if data and "hourly" in data:
            rows += [r | {"source": "archive"} for r in summarize(data["hourly"], g)]
            print(f"  weather archive {sid}: {len(g)} games")
        time.sleep(1)
    for sid, g in recentOrUpcoming.groupby("stadium_id"):
        lat, lon = STADIUMS[sid]
        data = get(FORECAST, {"latitude": lat, "longitude": lon, "hourly": HOURLY, "past_days": 7, "forecast_days": 16,
                              "timezone": "GMT", "wind_speed_unit": "mph", "temperature_unit": "fahrenheit", "precipitation_unit": "mm"})
        if data and "hourly" in data:
            rows += [r | {"source": "forecast"} for r in summarize(data["hourly"], g)]
        time.sleep(0.5)
    if rows:
        new = pd.DataFrame(rows)
        cache = pd.concat([cache[~cache["game_id"].isin(new["game_id"])], new], ignore_index=True)
        cache[COLUMNS].round(2).sort_values("game_id").to_csv(CACHE, index=False)
    print(f"Weather: {len(rows)} games updated, {len(cache)} cached")
    return cache
def loadWeather():
    return pd.read_csv(CACHE) if os.path.exists(CACHE) else pd.DataFrame(columns=COLUMNS)
if __name__ == "__main__":
    updateWeather()
