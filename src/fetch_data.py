# fetch earthquake data from usgs api
# splits by year to stay under 20k result limit per call
import os
import json
import time
import requests

# make folders
os.makedirs(os.path.join(os.path.dirname(__file__), "..", "data", "raw"), exist_ok=True)
total = 0

# past 20ish years
for year in range(2005, 2026):
    path = os.path.join(os.path.dirname(__file__), "..", "data", "raw", f"earthquakes_{year}.json")
    if os.path.exists(path):
        with open(path) as f:
            cached = json.load(f)
        count = len(cached.get("features", []))
        total += count
        continue

    # usgs api, magnitude 4.0+ earthquakes (will try to reduce, todo))
    print(f"fetching {year} (M4.0+)...", end=" ", flush=True)
    resp = requests.get("https://earthquake.usgs.gov/fdsnws/event/1/query", params={
        "format": "geojson",
        "starttime": f"{year}-01-01",
        "endtime": f"{year}-12-31",
        "minmagnitude": 4.0,
        "orderby": "time",
        "limit": 20000,
    }, timeout=120)
    resp.raise_for_status()
    data = resp.json()
    count = len(data.get("features", []))

    with open(path, "w") as f:
        json.dump(data, f)
    total += count
    time.sleep(1)
print(f"\ndone. total earthquakes across all years: {total}")
