import json
from datetime import UTC, datetime, timedelta

import pytest
from conditions_ingest import run
from conditions_ingest.fetch import SourceError
from conditions_ingest.timeutil import iso

NOW = datetime(2026, 1, 15, 18, 0, tzinfo=UTC)
VAIL = run.load_regions(["vail"])[0]


def test_every_region_is_configured():
    regions = run.load_regions()
    assert [r.name for r in regions] == ["central_wasatch", "vail", "whistler", "zermatt"]
    for r in regions:
        assert r.forecast_url.startswith("https://")
        assert r.stations
        assert len(r.weather["points"]) >= 2
        assert r.observations


def test_outage_keeps_the_last_good_data_and_its_age(monkeypatch):
    monkeypatch.setattr(run, "_collect", lambda s, r, f: {"from": s})
    good, errors = run.refresh_region(VAIL, {}, None, NOW)
    assert not errors

    def broken(source, region, fetcher):
        if source == "forecast":
            raise SourceError("avalanche.org: HTTP 503")
        return {"from": source, "new": True}

    monkeypatch.setattr(run, "_collect", broken)
    later = NOW + timedelta(hours=3)
    doc, errors = run.refresh_region(VAIL, good, None, later)
    fc = doc["sources"]["forecast"]
    assert fc["data"] == {"from": "forecast"}
    assert fc["fetched_at"] == iso(NOW)  # age is the data's, not the failed attempt's
    assert fc["attempted_at"] == iso(later)
    assert "503" in fc["error"]
    assert doc["sources"]["stations"]["data"]["new"]  # one failure does not block the rest
    assert len(errors) == 1


def test_sources_run_on_their_own_schedule():
    entry = {"attempted_at": iso(NOW), "error": None}
    assert not run.is_due(entry, 60, NOW + timedelta(minutes=30))
    assert run.is_due(entry, 60, NOW + timedelta(minutes=60))
    assert run.is_due({**entry, "error": "x"}, 60, NOW + timedelta(minutes=10))
    assert run.is_due(None, 60, NOW)


def test_refresh_survives_a_corrupt_file_and_lists_regions(tmp_path, monkeypatch):
    (tmp_path / "vail.json").write_text("{half")
    monkeypatch.setattr(run, "_collect", lambda s, r, f: {})
    assert run.refresh(tmp_path, [VAIL]) == []
    assert json.loads((tmp_path / "vail.json").read_text())["region"] == "vail"
    assert json.loads((tmp_path / "index.json").read_text())["regions"][0]["region"] == "vail"
    assert not list(tmp_path.glob("*.tmp"))


def test_unknown_region_is_refused():
    with pytest.raises(SystemExit, match="narnia"):
        run.load_regions(["narnia"])
