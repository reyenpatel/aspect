"""Region configs, elevation-source selection and the viewer manifest (offline)."""

import json
from pathlib import Path

import pytest
from terrain_pipeline import run, sources

REGIONS = sorted(Path("pipeline/regions").glob("*.toml"))


@pytest.mark.parametrize("path", REGIONS, ids=lambda p: p.stem)
def test_region_config_is_complete(path):
    r = sources.Region.load(path)
    assert r.name == path.stem
    assert r.dem in sources.DEM_SOURCES
    w, s, e, n = r.bbox
    assert -180 <= w < e <= 180
    assert -90 <= s < n <= 90
    assert r.crs.is_projected
    assert r.forecast_name
    assert r.forecast_url.startswith("https://")
    g = r.empty_grid()
    assert g.dx == g.dy == r.resolution_m


def test_new_regions_present():
    names = {p.stem for p in REGIONS}
    assert {"central_wasatch", "vail", "whistler", "zermatt"} <= names


def test_manifest_carries_region_forecast_and_dem_specific_limits():
    r = sources.Region.load("pipeline/regions/whistler.toml")
    m = run.build_manifest(r, sources.DEM_SOURCES[r.dem], range(10, 16), "2026-12-19", "abc")
    assert m["forecast"]["url"] == r.forecast_url
    assert "Open Government Licence" in m["attribution"]
    for layer in m["layers"]:
        assert layer["source"].startswith("NRCan")
        assert any("30 m, coarser" in t for t in layer["limitations"])
        assert any("ski patrol" in t for t in layer["limitations"])


def test_swissalti3d_picks_latest_year_per_tile(monkeypatch):
    def item(year, key):
        base = f"https://x/swissalti3d_{year}_{key}/swissalti3d_{year}_{key}"
        return {
            "id": f"swissalti3d_{year}_{key}",
            "assets": {
                "a": {"href": f"{base}_2_2056_5728.tif", "eo:gsd": 2.0},
                "b": {"href": f"{base}_0.5_2056_5728.tif", "eo:gsd": 0.5},
                "c": {"href": f"{base}_2_2056_5728.xyz.zip", "eo:gsd": 2.0},
            },
        }

    pages = {
        "first": {
            "features": [item("2019", "2620-1095"), item("2023", "2620-1095")],
            "links": [{"rel": "next", "href": "second"}],
        },
        "second": {"features": [item("2021", "2621-1095")], "links": []},
    }
    monkeypatch.setattr(
        sources, "_get_json", lambda url: pages["second" if url == "second" else "first"]
    )
    urls = sources.tiles_swissalti3d((7.6, 45.9, 7.9, 46.1))
    assert urls == [
        "https://x/swissalti3d_2023_2620-1095/swissalti3d_2023_2620-1095_2_2056_5728.tif",
        "https://x/swissalti3d_2021_2621-1095/swissalti3d_2021_2621-1095_2_2056_5728.tif",
    ]


def test_index_lists_each_region_once(tmp_path):
    r = sources.Region.load("pipeline/regions/vail.toml")
    run.update_index(tmp_path, r)
    run.update_index(tmp_path, r)

    idx = json.loads((tmp_path / "index.json").read_text())
    assert idx["regions"] == [{"name": "vail", "title": r.title}]
