"""Wind-loading view: transport by wind speed, adding up hours, reading the pipeline's images."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from terrain_pipeline import wind

ROOT = Path(__file__).resolve().parents[1]
HARNESS = """
const fs = require("fs");
const Wind = new Function(fs.readFileSync(process.argv[1], "utf8") + ";return Wind")();
const a = JSON.parse(fs.readFileSync(0, "utf8"));
console.log(JSON.stringify(new Function("Wind", "a", process.argv[2])(Wind, a)));
"""
COL = "{ at: 0, wind: 1, gust: 2, dir: 3 }"


def js(body, args=None):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    out = subprocess.run(
        ["node", "-e", HARNESS, str(ROOT / "web/wind/wind.js"), body],
        input=json.dumps(args), capture_output=True, text=True, check=True,
    )  # fmt: skip
    return json.loads(out.stdout)


def test_no_transport_in_light_wind_then_fourth_power():
    calm, ref, double = js("return [23.9, 36, 72].map(Wind.transport)")
    assert calm == 0
    assert ref == 1
    assert double == 16


def test_direction_is_shared_between_neighbouring_sectors():
    hour = {"kmh": 36, "hours": 2, "dir": 270}
    w = js("return [...Wind.rose([a])]", hour)
    assert w[12] == 2
    assert sum(w) == 2
    between = js("return [...Wind.rose([a])]", {**hour, "dir": 354.375})  # 3/4 of the way to N
    assert between[15] == pytest.approx(0.5)
    assert between[0] == pytest.approx(1.5)


def test_ridge_factor_scales_the_wind_before_the_threshold():
    hour = {"kmh": 20, "hours": 1, "dir": 0}
    assert sum(js("return [...Wind.rose([a])]", hour)) == 0
    assert sum(js("return [...Wind.rose([a], 1.8)]", hour)) == pytest.approx(1)


def test_missing_hours_are_held_briefly_not_forever():
    rows = [
        ["2026-01-01T00:00:00Z", 40, None, 270],
        ["2026-01-01T01:00:00Z", None, None, None],
        ["2026-01-01T03:00:00Z", 30, 50, -90],
        ["2026-01-02T00:00:00Z", 10, None, 90],
    ]
    out = js(f"return Wind.hours(a, {COL}, 1)", rows)
    assert [h["hours"] for h in out] == [3, 6, 1]  # 21 h gap counts for 6
    assert [h["dir"] for h in out] == [270, 270, 90]


def test_reads_the_pipelines_packing():
    rng = np.random.default_rng(1)
    levels = rng.integers(0, 16, (wind.DIRECTIONS, 3, 4)).astype(np.uint8)
    images = [img.ravel().tolist() for img in wind.pack(levels)]
    got = js(
        "return Array.from({ length: 16 }, (_, k) => "
        "Array.from({ length: 12 }, (_, i) => Wind.level(a, i, k)))",
        images,
    )
    assert np.array_equal(np.array(got).reshape(16, 3, 4), levels)


def test_no_data_is_never_painted_or_named():
    levels = np.zeros((wind.DIRECTIONS, 1, 3), dtype=np.uint8)
    levels[12] = [[wind.LEVELS, 0, wind.NODATA]]
    images = [img.ravel().tolist() for img in wind.pack(levels)]
    painted, values = js(
        """
        const w = Wind.rose([{ kmh: 60, hours: 12, dir: 270 }]);
        const table = new Uint8ClampedArray(1024).map((_, i) => i < 4 ? 0 : 255);
        const out = new Uint8ClampedArray(12);
        Wind.paint(a, w, table, out);
        return [[...out], [0, 1, 2].map(i => Wind.at(a, i, w))];
        """,
        images,
    )
    assert painted == [255] * 4 + [0] * 8
    assert values[0] > 0.9
    assert values[1] == 0
    assert values[2] is None


def test_strength_words_rise_and_never_promise_no_loading():
    words = js("return [0, 0.2, 0.5, 0.9].map(Wind.word)")
    assert words == ["none marked", "light", "moderate", "heavy"]


def test_main_direction():
    west = js("return Wind.mainDirection(Wind.rose([{ kmh: 50, hours: 5, dir: 281 }]))")
    assert west == pytest.approx(281, abs=1)
    assert js("return Wind.mainDirection(Wind.rose([]))") is None


def test_panel_says_approximation_and_shows_the_forecast():
    text = (ROOT / "web/wind/windview.js").read_text(encoding="utf-8")
    assert "An approximation." in text
    assert "Aspect.summary(doc)" in text
    assert "wind_slab" in text
    assert "limitations.length" in text  # Safety principle 3: no layer without them
