"""Point weather forecasts at named spots per region, as hourly rows in metric and UTC.

US points use the National Weather Service; the others use MET Norway, which forecasts for the
exact elevation asked for. Wind is a model forecast at grid scale: ridges can be far windier.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from conditions_ingest.fetch import Fetcher, SourceError
from conditions_ingest.timeutil import iso, parse, parse_interval

HOURS = 72
NWS = "https://api.weather.gov"
METNO = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
FIELDS = ("temp_c", "wind_kmh", "gust_kmh", "wind_dir", "precip_mm", "snow_cm")
# field -> (NWS grid layer, scale, total over the interval?)
NWS_LAYERS = {
    "temp_c": ("temperature", 1.0, False),
    "wind_kmh": ("windSpeed", 1.0, False),
    "gust_kmh": ("windGust", 1.0, False),
    "wind_dir": ("windDirection", 1.0, False),
    "precip_mm": ("quantitativePrecipitation", 1.0, True),
    "snow_cm": ("snowfallAmount", 0.1, True),
}
Rows = dict[datetime, dict[str, float]]


def _finish(rows: Rows, start: datetime) -> list[list[Any]]:
    end = start + timedelta(hours=HOURS)
    return [[iso(t), *(rows[t].get(f) for f in FIELDS)] for t in sorted(rows) if start <= t < end]


def totals(hourly: list[list[Any]], column: str) -> dict[str, float | None]:
    """Forecast totals for the next 24/48/72 h; None unless every hour has a value."""
    i = 1 + FIELDS.index(column)
    out: dict[str, float | None] = {}
    for h in (24, 48, 72):
        vals = [row[i] for row in hourly[:h]]
        whole = len(vals) == h and all(v is not None for v in vals)
        out[str(h)] = round(sum(vals), 1) if whole else None
    return out


def nws_rows(grid: dict[str, Any]) -> Rows:
    """Expand the grid's "value over an interval" layers to hours.

    Snow and precipitation are totals over their interval, spread evenly across it.
    """
    rows: Rows = {}
    for field, (layer, scale, total) in NWS_LAYERS.items():
        for v in grid.get(layer, {}).get("values", []):
            if v["value"] is None:
                continue
            start, hours = parse_interval(v["validTime"])
            value = v["value"] * scale / (max(hours, 1) if total else 1)
            for h in range(hours):
                row = rows.setdefault(start + timedelta(hours=h), {})
                row[field] = round(value, 3 if total else 1)
    return rows


def nws(point: dict[str, Any], fetcher: Fetcher, start: datetime) -> dict[str, Any]:
    meta = fetcher.json(f"{NWS}/points/{point['lat']:.4f},{point['lon']:.4f}")["properties"]
    grid = fetcher.json(meta["forecastGridData"])["properties"]
    text = fetcher.json(meta["forecast"])["properties"]
    return {
        "issued": iso(parse(grid["updateTime"])),
        # The forecast is for the grid cell, whose mean elevation differs from the named spot.
        "elevation_m": round(grid["elevation"]["value"]),
        "url": f"https://forecast.weather.gov/MapClick.php?lat={point['lat']}&lon={point['lon']}",
        "hourly": _finish(nws_rows(grid), start),
        "periods": [
            {"name": p["name"], "text": p["detailedForecast"]} for p in text["periods"][:6]
        ],
    }


def metno_rows(series: list[dict[str, Any]]) -> Rows:
    rows: Rows = {}
    for e in series:
        d = e["data"]
        now = d["instant"]["details"]
        row = {
            "temp_c": now["air_temperature"],
            "wind_kmh": round(now["wind_speed"] * 3.6, 1),
            "wind_dir": now["wind_from_direction"],
        }
        if "wind_speed_of_gust" in now:
            row["gust_kmh"] = round(now["wind_speed_of_gust"] * 3.6, 1)
        t = parse(e["time"])
        if "next_1_hours" in d:
            row["precip_mm"] = d["next_1_hours"]["details"]["precipitation_amount"]
            rows[t] = {**rows.get(t, {}), **row}
        elif "next_6_hours" in d:  # later days come in 6-hour steps
            total = d["next_6_hours"]["details"]["precipitation_amount"]
            rows[t] = {**rows.get(t, {}), **row}
            for h in range(6):
                rows.setdefault(t + timedelta(hours=h), {})["precip_mm"] = round(total / 6, 3)
        else:
            rows[t] = {**rows.get(t, {}), **row}
    return rows


def metno(point: dict[str, Any], fetcher: Fetcher, start: datetime) -> dict[str, Any]:
    # Their terms ask for at most four decimals, so identical places share a cached answer.
    q = f"lat={point['lat']:.4f}&lon={point['lon']:.4f}&altitude={point['elevation_m']}"
    p = fetcher.json(f"{METNO}?{q}")["properties"]
    return {
        "issued": iso(parse(p["meta"]["updated_at"])),
        "elevation_m": point["elevation_m"],
        "url": f"https://www.yr.no/en/forecast/daily-table/{point['lat']},{point['lon']}",
        "hourly": _finish(metno_rows(p["timeseries"]), start),
        "periods": [],
    }


PROVIDERS = {"nws": nws, "metno": metno}


def collect(cfg: dict[str, Any], fetcher: Fetcher, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    start = now.replace(minute=0, second=0, microsecond=0)
    points = []
    for point in cfg["points"]:
        try:
            got = PROVIDERS[cfg["provider"]](point, fetcher, start)
        except (KeyError, TypeError, ValueError) as e:
            raise SourceError(f"{cfg['provider']}: unexpected response shape ({e!r})") from e
        if not got["hourly"]:
            raise SourceError(f"{cfg['provider']}: no forecast hours for {point['name']}")
        points.append(
            {
                "name": point["name"],
                "lat": point["lat"],
                "lon": point["lon"],
                **got,
                "precip_total_mm": totals(got["hourly"], "precip_mm"),
                "snow_total_cm": totals(got["hourly"], "snow_cm"),
            }
        )
    return {"provider": cfg["provider"], "fields": ["at", *FIELDS], "points": points}
