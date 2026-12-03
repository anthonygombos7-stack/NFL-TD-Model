import io
import os
import re
import time
import datetime
import requests
import numpy as np
import pandas as pd
from zoneinfo import ZoneInfo
from src.tdmodel.download import RAW, SEASONS, RELEASE, fetch, loadGames, currentSeason
# game-time weather for every open-air game: rain, snow, wind and temperature
# played games: the conditions written into the NFL's play-by-play ("Rain Temp: 45° F, Humidity: 90%, Wind: NW 14 mph")
# upcoming games: the Open-Meteo forecast for the three hours from kickoff, refreshed every run (16 days ahead)
# domes and retractable roofs count as dry, calm and 70 degrees
FORECAST = "https://api.open-meteo.com/v1/forecast"
FORECAST_CACHE = RAW + "forecast.csv"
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
RAIN_WORDS = re.compile(r"rain|shower|drizzle|storm|wet|thunder", re.I)
SNOW_WORDS = re.compile(r"snow|flurr|sleet|blizzard|wintry", re.I)
DRY_WORDS = re.compile(r"no rain|chance of rain|rain later|rain expected|0% chance", re.I)
def downloadConditions(season):
    # just the weather line for each game, kept in the repo so history is only downloaded once
    pbp = pd.read_parquet(io.BytesIO(fetch(f"{RELEASE}pbp/play_by_play_{season}.parquet")), columns=["game_id", "weather"])
    pbp.groupby("game_id")["weather"].first().reset_index().to_csv(f"{SEASONS}conditions_{season}.csv", index=False)
def parseConditions(text):
    if not isinstance(text, str):
        return np.nan, np.nan, np.nan, np.nan
    temp = re.search(r"Temp:\s*(-?\d+)", text)
    wind = re.search(r"(\d+)\s*mph", text)
    calm = re.search(r"Wind:\s*(calm|none)", text, re.I)
    rain = float(bool(RAIN_WORDS.search(text)) and not DRY_WORDS.search(text))
    snow = float(bool(SNOW_WORDS.search(text)))
    return rain, snow, float(temp.group(1)) if temp else np.nan, (0.0 if calm else float(wind.group(1)) if wind else np.nan)
def history():
    files = [f for f in os.listdir(SEASONS) if f.startswith("conditions_")]
    if not files:
        return pd.DataFrame(columns=["game_id", "rain", "snow", "temp", "wind"])
    cond = pd.concat([pd.read_csv(SEASONS + f) for f in files], ignore_index=True)
    parsed = pd.DataFrame([parseConditions(t) for t in cond["weather"]], columns=["rain", "snow", "temp", "wind"])
    return pd.concat([cond[["game_id"]], parsed], axis=1)
def kickoffUTC(day, t):
    local = datetime.datetime.fromisoformat(f"{day}T{t if isinstance(t, str) else '13:00'}").replace(tzinfo=ZoneInfo("America/New_York"))
    return pd.Timestamp(local.astimezone(datetime.timezone.utc).replace(tzinfo=None))
NWS_HEADERS = {"User-Agent": "NFL-TD-PowerScore (github.com/anthonygombos7-stack/NFL-TD-Model)", "Accept": "application/geo+json"}
INTERNATIONAL = {"FRA00", "GER00", "LON00", "LON01", "LON02", "MEX00", "SAO00"}
def nwsHourly(lat, lon):
    # National Weather Service hourly forecast (US stadiums, about 7 days ahead)
    point = requests.get(f"https://api.weather.gov/points/{lat},{lon}", headers=NWS_HEADERS, timeout=60)
    point.raise_for_status()
    hourly = requests.get(point.json()["properties"]["forecastHourly"], headers=NWS_HEADERS, timeout=60)
    hourly.raise_for_status()
    rows = []
    for p in hourly.json()["properties"]["periods"]:
        speeds = [int(x) for x in re.findall(r"\d+", p.get("windSpeed") or "0")] or [0]
        temp = p["temperature"] if p.get("temperatureUnit") == "F" else p["temperature"] * 9 / 5 + 32
        rows.append({"time": pd.Timestamp(p["startTime"]).tz_convert("UTC").tz_localize(None), "text": p.get("shortForecast", ""),
                     "pop": ((p.get("probabilityOfPrecipitation") or {}).get("value") or 0) / 100, "wind": float(np.mean(speeds)), "temp": float(temp)})
    return pd.DataFrame(rows).set_index("time")
def updateForecast():
    # forecast for upcoming open-air games in the next 15 days: rain or snow if the forecast has it falling during the game
    games = loadGames()
    games = games[games["home_score"].isna() & games["stadium_id"].isin(STADIUMS) & (games["roof"] != "dome")].copy()
    games["kick"] = [kickoffUTC(d, t) for d, t in zip(games["gameday"], games["gametime"])]
    now = pd.Timestamp.utcnow().tz_localize(None)
    games = games[(games["kick"] > now - pd.Timedelta(hours=6)) & (games["kick"] < now + pd.Timedelta(days=15))]
    rows = []
    for sid, g in games.groupby("stadium_id"):
        lat, lon = STADIUMS[sid]
        if sid not in INTERNATIONAL:
            try:
                h = nwsHourly(lat, lon)
                for _, game in g.iterrows():
                    w = h.loc[game["kick"].floor("h"): game["kick"].floor("h") + pd.Timedelta(hours=2)]
                    if w.empty:
                        continue
                    text = " ".join(w["text"])
                    wet = w["pop"].max() >= 0.5
                    rows.append({"game_id": game["game_id"], "rain": float(wet and bool(RAIN_WORDS.search(text))), "snow": float(wet and bool(SNOW_WORDS.search(text))),
                                 "temp": w["temp"].mean(), "wind": w["wind"].mean(), "rainChance": w["pop"].max(), "forecast": w["text"].iloc[0]})
                time.sleep(0.3)
                g = g[~g["game_id"].isin({r["game_id"] for r in rows})]
                if g.empty:
                    continue
            except (requests.RequestException, KeyError, ValueError) as error:
                print("  NWS failed for", sid, error)
        try:
            r = requests.get(FORECAST, params={"latitude": lat, "longitude": lon, "hourly": "precipitation,snowfall,wind_speed_10m,temperature_2m,precipitation_probability",
                                               "forecast_days": 16, "timezone": "GMT", "wind_speed_unit": "mph", "temperature_unit": "fahrenheit"}, timeout=60)
            r.raise_for_status()
            h = pd.DataFrame(r.json()["hourly"])
        except (requests.RequestException, KeyError, ValueError) as error:
            print("  no forecast for", sid, error)
            continue
        h["time"] = pd.to_datetime(h["time"])
        h = h.set_index("time")
        for _, game in g.iterrows():
            w = h.loc[game["kick"].floor("h"): game["kick"].floor("h") + pd.Timedelta(hours=2)]
            if w.empty:
                continue
            rows.append({"game_id": game["game_id"], "rain": float(w["precipitation"].sum() >= 0.5 or w["precipitation_probability"].max() >= 70),
                         "snow": float(w["snowfall"].sum() >= 0.3), "temp": w["temperature_2m"].mean(), "wind": w["wind_speed_10m"].mean(),
                         "rainChance": w["precipitation_probability"].max() / 100, "rainMM": w["precipitation"].sum()})
        time.sleep(0.3)
    out = pd.DataFrame(rows).drop_duplicates("game_id", keep="first")
    out.round(2).to_csv(FORECAST_CACHE, index=False)
    print(f"Forecast: {len(out)} upcoming open-air games")
    return out
def updateWeather():
    season = currentSeason()
    for year in range(2012, season + 1):
        path = f"{SEASONS}conditions_{year}.csv"
        if year >= season or not os.path.exists(path):
            try:
                downloadConditions(year)
            except RuntimeError:
                print("  no conditions for", year)
    updateForecast()
def loadWeather():
    # forecast first for games not played yet, then what the play-by-play recorded
    hist = history()
    fc = pd.read_csv(FORECAST_CACHE) if os.path.exists(FORECAST_CACHE) and os.path.getsize(FORECAST_CACHE) > 5 else pd.DataFrame(columns=["game_id"])
    hist = hist[~hist["game_id"].isin(fc["game_id"])]
    return pd.concat([hist, fc], ignore_index=True)
if __name__ == "__main__":
    updateWeather()
