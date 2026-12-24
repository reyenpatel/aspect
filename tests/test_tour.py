"""Tour planner: GPX, distances, climb, time and steep parts, checked against hand-worked routes."""

import itertools
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = """
const fs = require("fs");
const Tour = new Function(fs.readFileSync(process.argv[1], "utf8") + ";return Tour")();
const args = JSON.parse(fs.readFileSync(0, "utf8"));
let out;
try { out = { ok: new Function("Tour", "a", process.argv[2])(Tour, args) }; }
catch (e) { out = { error: e.message }; }
console.log(JSON.stringify(out));
"""
M_PER_DEG = 6371008.8 * math.pi / 180  # along a meridian


def js(body, args=None):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    out = subprocess.run(
        ["node", "-e", HARNESS, str(ROOT / "web/tour/tour.js"), body],
        input=json.dumps(args), capture_output=True, text=True, check=True,
    )  # fmt: skip
    return json.loads(out.stdout)


def analyze(samples, **opts):
    return js("return Tour.analyze(a.samples, a.opts)", {"samples": samples, "opts": opts})["ok"]


def line(profile, step=10, **fixed):
    """Samples every ``step`` m through ``[(distance, elevation), ...]``, linear in between."""
    out = []
    for (d0, e0), (d1, e1) in itertools.pairwise(profile):
        n = round((d1 - d0) / step)
        out += [(d0 + (d1 - d0) * k / n, e0 + (e1 - e0) * k / n) for k in range(n)]
    out.append(profile[-1])
    base = {"p": [0, 0], "ates": 1, "slope": 10, "aspect": 0, "release": False, "reached": False}
    return [{**base, "d": d, "ele": e, **fixed} for d, e in out]


def test_distance_and_sampling():
    pts = [[-111.6, 40.0], [-111.6, 40.01], [-111.6, 40.03]]
    r = js("return { l: Tour.length(a), s: Tour.sample(a, 10) }", pts)["ok"]
    assert r["l"] == pytest.approx(0.03 * M_PER_DEG, rel=1e-6)
    s = r["s"]
    assert s[-1]["d"] == pytest.approx(r["l"])
    assert max(b["d"] - a["d"] for a, b in itertools.pairwise(s)) <= 10.0001
    assert [x["p"] for x in s if "vertex" in x] == pts


def test_time_by_hand_up_flat_down():
    # up: 12 units / 4 = 3 h; flat: 3 units / 6 = 0.5 h; down: 12 units / 10 = 1.2 h
    r = analyze(line([(0, 2000), (4000, 2800), (7000, 2800), (11000, 2000)]))
    assert r["distance"] == pytest.approx(11000)
    assert r["climb"] == pytest.approx(800)
    assert r["descent"] == pytest.approx(800)
    assert r["moving"] == pytest.approx(4.7, rel=0.02)
    assert (r["low"], r["high"]) == (2000, 2800)


def test_pace_and_breaks():
    # 1 km and 200 m up = 3 units / 4 = 45 min; half pace: 90; with breaks: 120
    s = line([(0, 2000), (1000, 2200)])
    assert analyze(s)["time"] == pytest.approx(0.75)
    assert analyze(s, pace=0.5)["time"] == pytest.approx(1.5)
    assert analyze(s, pace=0.5, breaks=15)["time"] == pytest.approx(2.0)


def test_small_wiggles_are_not_climbing():
    s = line([(0, 2000), (1000, 2000)])
    for i, x in enumerate(s):
        x["ele"] += 2 * (-1) ** i
    r = analyze(s)
    assert r["climb"] <= 4
    assert r["descent"] <= 4


def test_every_real_turn_counts():
    r = analyze(line([(0, 2000), (500, 2100), (700, 2090), (1500, 2300), (2000, 2150)]))
    assert r["climb"] == pytest.approx(310)
    assert r["descent"] == pytest.approx(160)


def test_steep_sections_and_threshold():
    s = line([(0, 2000), (1000, 2300)])
    for x in s:
        if 300 <= x["d"] <= 400:
            x.update(slope=34, aspect=90, ates=3)
        if 700 <= x["d"] <= 740:
            x.update(slope=41, ates=4)
    r = analyze(s, steep=30)
    assert [round(x["length"]) for x in r["sections"]] == [110, 50]
    assert [x["maxSlope"] for x in r["sections"]] == [34, 41]
    assert r["sections"][0]["aspect"] == 90
    assert r["maxSlope"] == 41
    assert r["byClass"][3] == pytest.approx(110)
    assert sum(r["byClass"]) == pytest.approx(1000)
    assert len(analyze(s, steep=40)["sections"]) == 1
    # a slope exactly at the threshold is highlighted
    assert len(analyze(s, steep=41)["sections"]) == 1


def test_no_data_is_reported_not_guessed():
    s = line([(0, 2000), (1000, 2200)])
    for x in s:
        if 400 < x["d"] < 600:
            x.update(ele=None, ates=None, slope=None, aspect=None)
    r = analyze(s)
    assert r["noElevation"] == pytest.approx(190)
    assert r["noClass"] == pytest.approx(190)
    assert r["climb"] == pytest.approx(160)  # the 40 m inside the gap is left out
    nothing = analyze([{**x, "ele": None, "ates": None, "slope": None} for x in s])
    assert nothing["maxSlope"] is None
    assert nothing["time"] == 0


def test_gpx_round_trip():
    pts = [[7.65861, 45.97645], [7.70001, 45.98002], [7.71234, 46.00123]]
    name = 'Col & <Glacier> "d\'Hérens"'
    r = js(
        "const s = Tour.sample(a.pts, 50).map(s => ({ ...s, ele: 3000.04 }));"
        "return Tour.parseGpx(Tour.toGpx(a.name, s))",
        {"name": name, "pts": pts},
    )["ok"]
    assert r["name"] == name
    assert r["notes"] == []
    assert len(r["points"]) == 3  # the in-between points on straight legs drop out again
    for got, want in zip(r["points"], pts, strict=True):
        assert got == pytest.approx(want, abs=2e-6)


def test_exported_gpx_is_valid_xml():
    import xml.etree.ElementTree as ET

    text = js(
        "return Tour.toGpx(a, [{ p: [7.1, 46], ele: 1200 }, { p: [7.2, 46], ele: null }])",
        "A & B \u0001<x>",
    )["ok"]
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    root = ET.fromstring(text)
    assert root.find("g:trk/g:name", ns).text == "A & B <x>"
    pts = root.findall("g:trk/g:trkseg/g:trkpt", ns)
    assert pts[0].attrib == {"lat": "46.000000", "lon": "7.100000"}
    assert pts[0].find("g:ele", ns).text == "1200.0"
    assert pts[1].find("g:ele", ns) is None


def gpx(body):
    return js("return Tour.parseGpx(a)", f'<?xml version="1.0"?><gpx version="1.1">{body}</gpx>')


def test_gpx_variants():
    def pts(tag, *lls):
        return "".join(f"<{tag} lon='{x}' lat = \"{y}\"/>" for x, y in lls)

    seg = pts("trkpt", (7, 46), (7.1, 46.1))
    route = gpx(f"<rte><name>R</name>{pts('rtept', (7, 46), (7.1, 46))}</rte>")["ok"]
    assert (route["name"], len(route["points"])) == ("R", 2)
    # longest track wins; pieces are joined and said so; commented-out points are ignored
    r = gpx(
        f"<trk><name>short</name><trkseg>{pts('trkpt', (7, 46), (7, 46.001))}</trkseg></trk>"
        f"<trk><name><![CDATA[Long & steep]]></name><trkseg>{seg}<!-- {seg} --></trkseg>"
        f"<trkseg>{pts('trkpt', (7.3, 46), (7.4, 46.2))}</trkseg></trk>"
    )["ok"]
    assert r["name"] == "Long & steep"
    assert len(r["points"]) == 4
    assert len(r["notes"]) == 2


@pytest.mark.parametrize(
    "body",
    [
        "",
        "<trk><trkseg><trkpt lat='46' lon='7'/></trkseg></trk>",
        "<trk><trkseg><trkpt lat='x' lon='7'/><trkpt lat='46' lon='7'/></trkseg></trk>",
        "<trk><trkseg><trkpt lat='' lon='7'/><trkpt lat='46' lon='7'/></trkseg></trk>",
        "<trk><trkseg><trkpt lat='96' lon='7'/><trkpt lat='46' lon='7'/></trkseg></trk>",
    ],
)
def test_bad_gpx_is_refused(body):
    assert "error" in gpx(body)


def test_not_gpx():
    assert "error" in js("return Tour.parseGpx(a)", "<kml></kml>")


def test_simplify_keeps_shape():
    pts = [[7 + i * 1e-4, 46 + (0.001 if i == 50 else 0)] for i in range(101)]
    out = js("return Tour.simplify(a, 1)", pts)["ok"]
    assert pts[50] in out
    assert len(out) <= 5


def test_planner_shows_the_forecast_and_keeps_tours_private():
    text = (ROOT / "web/tour/planner.js").read_text(encoding="utf-8")
    assert "Aspect.summary(doc)" in text
    assert "Aspect.link(official.url" in text  # when no rating could be loaded
    for upload in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket"):
        assert upload not in text
