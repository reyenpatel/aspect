"""Parsers against made-up responses in each source's real shape (no copied forecast content)."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from conditions_ingest import forecasts, stations, weather
from conditions_ingest.fetch import SourceError
from conditions_ingest.run import load_regions
from conditions_ingest.timeutil import iso, parse, parse_interval

NOW = datetime(2026, 1, 15, 18, 0, tzinfo=UTC)
REGIONS = {r.name: r for r in load_regions()}


class Fake:
    """Answers by URL fragment."""

    def __init__(self, answers):
        self.answers = answers

    def json(self, url):
        for part, body in self.answers.items():
            if part in url:
                if isinstance(body, Exception):
                    raise body
                return json.loads(json.dumps(body))
        raise AssertionError(url)

    def text(self, url):
        return next(b for part, b in self.answers.items() if part in url)


def box(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def zone(name, geometry, center="UAC", **kw):
    p = {
        "name": name, "center": "Center", "center_id": center, "danger": "moderate",
        "danger_level": 2, "color": "#f4e500", "off_season": False, "travel_advice": "Text.",
        "link": "https://example.org/z", "start_date": "2026-01-15T13:30:00",
        "end_date": "2026-01-16T13:30:00", "warning": {"product": None},
    }  # fmt: skip
    return {"geometry": geometry, "properties": {**p, **kw}}


# ---- time ----
def test_naive_times_use_the_station_offset():
    assert iso(parse("2026-01-15 13:00", -8)) == "2026-01-15T21:00:00Z"
    assert iso(parse("2026-01-15T13:00:00+01:00", -8)) == "2026-01-15T12:00:00Z"


def test_intervals():
    assert parse_interval("2026-01-15T12:00:00+00:00/P1DT6H")[1] == 30
    with pytest.raises(ValueError, match="duration"):
        parse_interval("2026-01-15T12:00:00+00:00/soon")


# ---- forecasts ----
def test_avalanche_org_picks_zones_under_the_map_and_keeps_text_verbatim():
    w, s, e, n = REGIONS["central_wasatch"].bbox
    mid = w + (e - w) * 0.75
    advice = "Generally safe avalanche conditions. Watch for <b>isolated</b> features."
    feed = {
        "features": [
            zone("Small", box(mid, s - 1, e + 1, n + 1)),
            zone("Main", box(w - 1, s - 1, mid, n + 1), travel_advice=advice),
            zone("Elsewhere", box(0, 0, 1, 1)),
            zone("Other center", box(w, s, e, n), center="CAIC"),
        ]
    }
    d = forecasts.avalanche_org(REGIONS["central_wasatch"], Fake({"map-layer": feed}))
    assert [z["name"] for z in d["zones"]] == ["Main", "Small"]
    main = d["zones"][0]
    assert main["map_share"] == pytest.approx(0.75, abs=0.01)
    assert main["travel_advice"] == advice.replace("<b>", "").replace("</b>", "")
    assert main["danger"] == "moderate"
    assert main["danger_level"] == 2
    assert main["valid_until"] == "2026-01-16T13:30:00Z"


def test_zone_holes_are_outside():
    donut = {
        "type": "MultiPolygon",
        "coordinates": [
            [box(0, 0, 10, 10)["coordinates"][0], box(4, 4, 6, 6)["coordinates"][0]],
        ],
    }
    assert forecasts.contains(donut, 1, 1)
    assert not forecasts.contains(donut, 5, 5)


@pytest.mark.parametrize("feed", [{}, {"features": [{"properties": {}}]}, {"features": []}, []])
def test_avalanche_org_malformed_or_empty_is_an_error_not_a_guess(feed):
    with pytest.raises(SourceError):
        forecasts.avalanche_org(REGIONS["vail"], Fake({"map-layer": feed}))


def bulletin(start, danger="moderate", region="CH-4222"):
    return {
        "regions": [{"regionID": region, "name": "Zermatt"}],
        "validTime": {"startTime": start, "endTime": "2026-01-16T16:00:00Z"},
        "dangerRatings": [{"mainValue": danger, "validTimePeriod": "all_day"}],
        "avalancheProblems": [
            {"problemType": "wind_slab", "comment": "One.<br/>Two &amp; three.", "aspects": ["N"]}
        ],
    }


def test_slf_takes_the_newest_bulletin_for_our_region():
    feed = {
        "bulletins": [
            bulletin("2026-01-15T16:00:00Z", "considerable"),
            bulletin("2026-01-14T16:00:00Z", "low"),
            bulletin("2026-01-15T17:00:00Z", "high", region="CH-1111"),
        ]
    }
    d = forecasts.slf(REGIONS["zermatt"], Fake({"caaml": feed}))
    assert d["ratings"][0]["danger"] == "considerable"
    assert d["problems"][0]["comment"] == "One.\nTwo & three."
    with pytest.raises(SourceError, match="no bulletin"):
        forecasts.slf(REGIONS["zermatt"], Fake({"caaml": {"bulletins": []}}))


def test_whistler_never_carries_a_rating():
    d = forecasts.link_only(REGIONS["whistler"], Fake({}))
    assert set(d) == {"kind", "center", "url", "reason"}
    assert REGIONS["whistler"].forecast["source"] == "link"


# ---- stations ----
def hours(values, end=NOW, step=1):
    n = len(values)
    return {
        end - timedelta(hours=step * (n - 1 - i)): {"depth_cm": v}
        for i, v in enumerate(values)
        if v is not None
    }


def test_depth_change_needs_a_reading_near_the_start():
    s = hours([100.0 + i for i in range(73)])
    assert stations.depth_change(s, 24) == 24
    assert stations.depth_change(s, 72) == 72
    assert stations.depth_change(hours([100.0] * 10), 24) is None
    gap = {t: v for t, v in s.items() if not 20 <= (NOW - t) / timedelta(hours=1) <= 28}
    assert stations.depth_change(gap, 24) is None
    assert stations.depth_change({}, 24) is None


def test_jumping_sensor_gets_no_change():
    s = hours([100.0] * 40 + [30.0] + [101.0] * 40)
    out = stations.normalise({}, s, NOW)
    assert out["erratic_depth"]
    assert out["depth_change_cm"] == {"24": None, "48": None, "72": None}
    assert out["latest"]["depth_cm"]["value"] == 101.0
    assert not stations.erratic(hours([100.0 + 8 * i for i in range(10)]))  # a huge storm


def test_future_and_old_readings_are_dropped():
    s = {NOW + timedelta(days=2): {"temp_c": 1.0}, NOW - timedelta(days=30): {"temp_c": 2.0}}
    out = stations.normalise({}, s, NOW)
    assert out["latest"]["temp_c"] is None
    assert out["observed_at"] is None


def test_snotel_converts_units_and_station_time():
    info = [
        {"stationTriplet": "1:UT:SNTL", "stationId": "1", "name": "A", "elevation": 10000,
         "latitude": 40.6, "longitude": -111.6, "dataTimeZone": -8.0}
    ]  # fmt: skip
    data = [
        {"stationTriplet": "1:UT:SNTL", "data": [
            {"stationElement": {"elementCode": "SNWD"},
             "values": [{"date": "2026-01-15 09:00", "value": 40},
                        {"date": "2026-01-15 10:00", "value": None}]},
            {"stationElement": {"elementCode": "TOBS"},
             "values": [{"date": "2026-01-15 10:00", "value": 14}]}]}
    ]  # fmt: skip
    (st,) = stations.snotel({"ids": ["1:UT"]}, Fake({"/stations": info, "/data": data}), NOW)
    assert st["elevation_m"] == 3048
    assert st["latest"]["depth_cm"] == {"value": 101.6, "at": "2026-01-15T17:00:00Z"}
    assert st["latest"]["temp_c"] == {"value": -10.0, "at": "2026-01-15T18:00:00Z"}
    assert st["latest"]["wind_kmh"] is None


def test_bc_csv_blank_cells_and_missing_station():
    sd = "DATE(UTC),1A01P X,3A20P Y\n2026-01-15 16:00,1,50.0\n2026-01-15 17:00,1,\n"
    site = {"id": "3A20P", "name": "Y", "elevation_m": 1, "lat": 50, "lon": -123}
    f = Fake({"SD.csv": sd, "TA.csv": sd})
    (st,) = stations.bc_asws({"sites": [site]}, f, NOW)
    assert st["latest"]["depth_cm"]["at"] == "2026-01-15T16:00:00Z"
    with pytest.raises(SourceError, match="9Z99P"):
        stations.bc_asws({"sites": [{**site, "id": "9Z99P"}]}, f, NOW)


# ---- weather ----
def test_nws_totals_are_spread_and_add_up():
    grid = {
        "temperature": {"values": [{"validTime": "2026-01-15T18:00:00+00:00/PT72H", "value": -5}]},
        "snowfallAmount": {
            "values": [
                {"validTime": "2026-01-15T18:00:00+00:00/PT6H", "value": 60},
                {"validTime": "2026-01-16T00:00:00+00:00/PT66H", "value": 0},
            ]
        },
    }
    hourly = weather._finish(weather.nws_rows(grid), NOW)
    assert len(hourly) == 72
    assert weather.totals(hourly, "snow_cm") == {"24": 6.0, "48": 6.0, "72": 6.0}
    assert weather.totals(hourly, "precip_mm")["24"] is None  # layer missing: no total


def test_metno_converts_wind_and_handles_six_hour_steps():
    def entry(t, **data):
        inst = {"air_temperature": -3.0, "wind_speed": 10.0, "wind_from_direction": 270.0}
        return {"time": t, "data": {"instant": {"details": inst}, **data}}

    one = {"next_1_hours": {"details": {"precipitation_amount": 1.0}}}
    six = {"next_6_hours": {"details": {"precipitation_amount": 6.0}}}
    rows = weather.metno_rows(
        [entry("2026-01-15T18:00:00Z", **one), entry("2026-01-15T19:00:00Z", **six)]
    )
    assert rows[NOW]["wind_kmh"] == 36.0
    assert "gust_kmh" not in rows[NOW]
    assert rows[NOW + timedelta(hours=4)] == {"precip_mm": 1.0}


def test_weather_shape_change_is_a_source_error():
    r = replace(REGIONS["whistler"])
    with pytest.raises(SourceError):
        weather.collect(r.weather, Fake({"api.met.no": {"surprise": 1}}), NOW)
