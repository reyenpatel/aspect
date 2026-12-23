"""Snow stations, normalised to metric and UTC.

Every network returns the same shape. Values keep their own timestamps: a station can report a
fresh temperature while its depth sensor has been silent for days, and the page must flag that.
"""

from __future__ import annotations

import csv
import io
import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any
from urllib.parse import urlencode

from conditions_ingest.fetch import Fetcher, SourceError
from conditions_ingest.timeutil import iso, parse

DAYS = 5  # history kept for charts: enough for a 72 h change plus context
FIELDS = ("depth_cm", "temp_c", "wind_kmh", "gust_kmh", "wind_dir")
AWDB = "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1"
SLF_API = "https://measurement-api.slf.ch/public/api"
BC_ASWS = "https://www.env.gov.bc.ca/wsd/data_searches/snow/asws/data"
MAX_JUMP_CM = 25.0
MATCH_TOLERANCE = timedelta(hours=1, minutes=30)

Series = dict[datetime, dict[str, float]]


def _number(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _put(
    series: Series, t: datetime, field: str, value: Any, scale: float = 1, add: float = 0
) -> None:
    v = _number(value)
    if v is not None:
        series[t][field] = round(v * scale + add, 1)


def depth_change(series: Series, hours: int) -> float | None:
    """Net change in snow depth over ``hours``, ending at the newest depth reading.

    None when no reading lies within 1.5 h of the start: a gap is a gap, never interpolated.
    """
    depth = {t: v["depth_cm"] for t, v in series.items() if "depth_cm" in v}
    if not depth:
        return None
    end = max(depth)
    start = end - timedelta(hours=hours)
    nearest = min(depth, key=lambda t: abs(t - start))
    if abs(nearest - start) > MATCH_TOLERANCE:
        return None
    return round(depth[end] - depth[nearest], 1)


def erratic(series: Series) -> bool:
    """True if depth jumps by more than snow can (25 cm between readings under 2 h apart).

    Such a sensor is misreading somewhere in the window, so differences between its readings mean
    nothing. The depth itself is still shown, flagged.
    """
    times = sorted(t for t in series if "depth_cm" in series[t])
    if not times:
        return False
    recent = [t for t in times if t >= times[-1] - timedelta(hours=72)]
    return any(
        b - a <= timedelta(hours=2)
        and abs(series[b]["depth_cm"] - series[a]["depth_cm"]) > MAX_JUMP_CM
        for a, b in pairwise(recent)
    )


def normalise(meta: dict[str, Any], series: Series, now: datetime) -> dict[str, Any]:
    # Clock errors happen; a reading stamped in the future would look fresh forever.
    times = sorted(t for t in series if now - timedelta(days=DAYS) <= t <= now + timedelta(hours=1))
    kept: Series = {t: series[t] for t in times}
    jumpy = erratic(kept)
    latest = {}
    for f in FIELDS:
        have = [t for t in times if f in kept[t]]
        latest[f] = {"value": kept[have[-1]][f], "at": iso(have[-1])} if have else None
    return {
        **meta,
        "latest": latest,
        "observed_at": iso(times[-1]) if times else None,
        "depth_change_cm": {str(h): None if jumpy else depth_change(kept, h) for h in (24, 48, 72)},
        "erratic_depth": jumpy,
        "series": [[iso(t), *(kept[t].get(f) for f in FIELDS)] for t in times],
    }


def snotel(cfg: dict[str, Any], fetcher: Fetcher, now: datetime) -> list[dict[str, Any]]:
    ids = ",".join(f"{s}:SNTL" for s in cfg["ids"])
    info = fetcher.json(f"{AWDB}/stations?{urlencode({'stationTriplets': ids})}")
    # Pad by a day on both sides: the API's dates are in station time.
    q = {
        "stationTriplets": ids,
        "elements": "SNWD,TOBS,WSPDV,WSPDX,WDIRV",
        "duration": "HOURLY",
        "beginDate": (now - timedelta(days=DAYS + 1)).strftime("%Y-%m-%d"),
        "endDate": (now + timedelta(days=1)).strftime("%Y-%m-%d"),
    }
    data = fetcher.json(f"{AWDB}/data?{urlencode(q)}")
    convert = {
        "SNWD": ("depth_cm", 2.54, 0.0),
        "TOBS": ("temp_c", 5 / 9, -32 * 5 / 9),
        "WSPDV": ("wind_kmh", 1.609344, 0.0),
        "WSPDX": ("gust_kmh", 1.609344, 0.0),
        "WDIRV": ("wind_dir", 1.0, 0.0),
    }
    try:
        by_id = {s["stationTriplet"]: s for s in data}
        out = []
        for s in info:
            offset = float(s["dataTimeZone"])  # hours from UTC; SNOTEL stays on standard time
            series: Series = defaultdict(dict)
            for block in by_id.get(s["stationTriplet"], {}).get("data", []):
                field, scale, add = convert[block["stationElement"]["elementCode"]]
                for v in block["values"]:
                    _put(series, parse(v["date"], offset), field, v.get("value"), scale, add)
            meta = {
                "id": s["stationTriplet"],
                "name": s["name"],
                "network": "NRCS SNOTEL",
                "elevation_m": round(float(s["elevation"]) * 0.3048),
                "lat": s["latitude"],
                "lon": s["longitude"],
                "url": f"https://wcc.sc.egov.usda.gov/nwcc/site?sitenum={s['stationId']}",
            }
            out.append(normalise(meta, series, now))
    except (KeyError, TypeError, ValueError) as e:
        raise SourceError(f"SNOTEL: unexpected response shape ({e!r})") from e
    return out


def imis(cfg: dict[str, Any], fetcher: Fetcher, now: datetime) -> list[dict[str, Any]]:
    """SLF's automatic IMIS stations, plus manual study plots read by an observer each morning."""
    try:
        known = {s["code"]: s for s in fetcher.json(f"{SLF_API}/imis/stations")}
        plots = {s["code"]: s for s in fetcher.json(f"{SLF_API}/study-plot/stations")}
        new_snow: dict[str, tuple[datetime, float]] = {}
        for row in fetcher.json(f"{SLF_API}/imis/daily-snow"):
            hn, t = _number(row.get("HN_1D")), parse(row["measure_date"])
            code = row["station_code"]
            if hn is not None and (code not in new_snow or t > new_snow[code][0]):
                new_snow[code] = (t, hn)
        out = []
        for code in cfg["ids"]:
            manual = code in plots
            s = plots[code] if manual else known[code]
            kind = "study-plot" if manual else "imis"
            rows = fetcher.json(
                f"{SLF_API}/{kind}/station/{code}/measurements?period_in_days=7"  # 1, 3 or 7
            )
            series: Series = defaultdict(dict)
            for r in rows:
                t = parse(r["measure_date"])
                _put(series, t, "depth_cm", r.get("HS"))
                _put(series, t, "temp_c", r.get("TA_30MIN_MEAN"))
                _put(series, t, "wind_kmh", r.get("VW_30MIN_MEAN"), 3.6)
                _put(series, t, "gust_kmh", r.get("VW_30MIN_MAX"), 3.6)
                _put(series, t, "wind_dir", r.get("DW_30MIN_MEAN"))
                hn = _number(r.get("HN_1D"))
                if hn is not None and (code not in new_snow or t > new_snow[code][0]):
                    new_snow[code] = (t, hn)
            meta: dict[str, Any] = {
                "id": code,
                "name": s["label"],
                "network": "SLF observer, manual reading" if manual else "SLF IMIS",
                "elevation_m": round(s["elevation"]),
                "lat": s["lat"],
                "lon": s["lon"],
                "url": "https://www.slf.ch/en/avalanche-bulletin-and-snow-situation/measured-values/",
                "manual": manual,
            }
            if code in new_snow:
                t, hn = new_snow[code]
                meta["new_snow_24h"] = {"value": hn, "at": iso(t)}
            out.append(normalise(meta, series, now))
    except (KeyError, TypeError, ValueError) as e:
        raise SourceError(f"SLF stations: unexpected response shape ({e!r})") from e
    return out


def bc_asws(cfg: dict[str, Any], fetcher: Fetcher, now: datetime) -> list[dict[str, Any]]:
    """BC automated snow weather stations: one CSV per variable, one column per station (UTC)."""
    out = []
    tables = {
        "depth_cm": list(csv.reader(io.StringIO(fetcher.text(f"{BC_ASWS}/SD.csv")))),
        "temp_c": list(csv.reader(io.StringIO(fetcher.text(f"{BC_ASWS}/TA.csv")))),
    }
    for st in cfg["sites"]:
        series: Series = defaultdict(dict)
        for field, rows in tables.items():
            cols = [i for i, h in enumerate(rows[0]) if h.split(" ")[0] == st["id"]] if rows else []
            if not cols:
                raise SourceError(f"BC snow stations: {st['id']} is not in the {field} file")
            try:
                for row in rows[1:]:
                    if len(row) > cols[0]:
                        _put(series, parse(row[0]), field, row[cols[0]])
            except ValueError as e:
                raise SourceError(f"BC snow stations: unreadable timestamp ({e})") from e
        meta = {
            "id": st["id"],
            "name": st["name"],
            "network": "BC automated snow weather station",
            "elevation_m": st["elevation_m"],
            "lat": st["lat"],
            "lon": st["lon"],
            "url": "https://catalogue.data.gov.bc.ca/dataset/current-season-automated-snow-weather-station-data",
        }
        out.append(normalise(meta, series, now))
    return out


NETWORKS = {"snotel": snotel, "imis": imis, "bc_asws": bc_asws}


def distance_km(bbox: tuple[float, float, float, float], lat: float, lon: float) -> float:
    """Distance from the map's edge; 0 for a station on the map."""
    w, s, e, n = bbox
    dx = max(w - lon, 0, lon - e) * 111.2 * math.cos(math.radians(lat))
    dy = max(s - lat, 0, lat - n) * 111.2
    return round(math.hypot(dx, dy), 1)


def collect(
    configs: tuple[dict[str, Any], ...],
    bbox: tuple[float, float, float, float],
    fetcher: Fetcher,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    found: list[dict[str, Any]] = []
    for cfg in configs:
        found += NETWORKS[cfg["network"]](cfg, fetcher, now)
    for s in found:
        s["distance_km"] = distance_km(bbox, s["lat"], s["lon"])
    if not found:
        raise SourceError("no snow stations returned")
    found.sort(key=lambda s: (s["distance_km"] > 0, -s["elevation_m"]))
    return {"fields": ["at", *FIELDS], "stations": found}
