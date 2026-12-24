"""Safety principles 1 and 4 on every page: official rating, source link, timestamp, staleness."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.build_prototype import PAGE_LINKS, copy_pages

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["web/home/index.html", "web/terrain-viewer/index.html", "web/conditions/index.html"]
NOW = "2026-01-15T18:00:00Z"

HARNESS = """
const fs = require("fs");
const el = { dataset: { data: "", page: "", explorer: "" }, append() {} };
global.document = { currentScript: el, createElement: () => ({}), head: el };
const Aspect = new Function(fs.readFileSync(process.argv[1], "utf8") + ";return Aspect")();
const { doc, now } = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(Aspect.summary(doc, Date.parse(now)));
"""


def summary(data, now=NOW):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    doc = {
        "timezone": "America/Denver",
        "official": {"name": "Center", "url": "https://example.org/forecast"},
        "sources": {"forecast": {"data": data}},
    }
    out = subprocess.run(
        ["node", "-e", HARNESS, str(ROOT / "web/conditions/conditions.js")],
        input=json.dumps({"doc": doc, "now": now}),
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout


def zone(**kw):
    z = {
        "name": "Zone", "center": "Center", "url": "https://example.org/z", "danger": "moderate",
        "danger_level": 2, "color": "#f4e500", "map_share": 1, "off_season": False,
        "valid_from": "2026-01-15T14:00:00Z", "valid_until": "2026-01-16T14:00:00Z",
    }  # fmt: skip
    return {**z, **kw}


def test_rating_link_and_time_are_shown():
    html = summary({"kind": "avalanche_org", "zones": [zone()]})
    assert "2 · moderate" in html
    assert 'href="https://example.org/z"' in html
    assert "valid until Fri, Jan 16" in html
    assert "7:00" in html  # local time, not UTC


def test_expired_rating_is_marked():
    html = summary({"kind": "avalanche_org", "zones": [zone()]}, now="2026-01-17T00:00:00Z")
    assert "Expired" in html
    assert "<s>2 moderate</s>" in html


def test_differing_zones_are_all_shown():
    zones = [zone(name="West"), zone(name="East", danger="high", danger_level=4)]
    html = summary({"kind": "avalanche_org", "zones": zones})
    assert "West" in html
    assert "East" in html
    assert "4 · high" in html


@pytest.mark.parametrize("data", [None, {"kind": "link"}])
def test_without_a_rating_the_official_link_remains(data):
    html = summary(data)
    assert 'href="https://example.org/forecast"' in html
    assert 'class="danger"' not in html


def test_source_text_cannot_inject_html():
    html = summary({"kind": "avalanche_org", "zones": [zone(danger="<img src=x onerror=1>")]})
    assert "<img" not in html


@pytest.mark.parametrize("page", PAGES)
def test_every_page_shows_the_forecast(page):
    text = (ROOT / page).read_text(encoding="utf-8")
    assert "conditions.js" in text
    assert "Aspect.summary(" in text or "forecastHtml(doc)" in text


@pytest.mark.parametrize("page", PAGES)
def test_every_page_points_to_training(page):
    text = " ".join((ROOT / page).read_text(encoding="utf-8").split())
    assert "https://avalanche.org/avalanche-education/" in text
    assert re.search("not a substitute for avalanche training", text, re.I)


def test_packaged_pages_link_to_each_other(tmp_path):
    (tmp_path / "conditions").mkdir()
    copy_pages(tmp_path)
    for name in ("index.html", "explore.html", "conditions.html"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert 'src="conditions.js"' in text
        assert 'data-data="conditions/"' in text
        assert not [repo for repo, _ in PAGE_LINKS if repo in text]
    assert 'src="tour.js"' in (tmp_path / "explore.html").read_text(encoding="utf-8")
    assert (tmp_path / "tour.js").exists()
    assert (tmp_path / "planner.js").exists()
    assert (tmp_path / "wind.js").exists()
    assert (tmp_path / "windview.js").exists()
