"""Place names for the 3D explorer: peaks, passes, towns, lakes, glaciers, ski areas, lifts, runs.

From OpenStreetMap through the Overpass API (one query per region, ODbL: "© OpenStreetMap
contributors"). Written as ``labels.geojson``: points carry ``kind``, ``name``, ``rank`` (lower =
more important, drives which labels show first) and ``ele`` where known; lifts and runs are lines.
"""

from __future__ import annotations

import http.client
import itertools
import json
import urllib.parse
from typing import Any

from terrain_pipeline.sources import _get_bytes

# The main public instance first, then mirrors of the same data for when it is down or busy.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
ATTRIBUTION = "Place names © OpenStreetMap contributors (ODbL)."

POINT_KINDS = {"peak", "pass", "town", "village", "hamlet", "lake", "glacier", "ski_area", "hut"}


def query(bbox: tuple[float, float, float, float]) -> str:
    w, s, e, n = bbox
    b = f"({s},{w},{n},{e})"
    return f"""[out:json][timeout:120];
(
  node["natural"="peak"]["name"]{b};
  node["natural"="volcano"]["name"]{b};
  node["mountain_pass"="yes"]["name"]{b};
  node["natural"="saddle"]["name"]{b};
  node["place"~"^(town|village|hamlet)$"]["name"]{b};
  nwr["natural"="water"]["name"]{b};
  nwr["natural"="glacier"]["name"]{b};
  nwr["landuse"="winter_sports"]["name"]{b};
  nwr["site"="piste"]["name"]{b};
  node["tourism"="alpine_hut"]["name"]{b};
  way["aerialway"]["name"]{b};
  way["piste:type"="downhill"]["name"]{b};
);
out tags center geom;"""


def _ele(tags: dict[str, str]) -> float | None:
    try:
        return float(tags.get("ele", "").replace("m", "").replace(",", ".").split(";")[0])
    except ValueError:
        return None


def _kind(tags: dict[str, str]) -> str | None:
    if tags.get("natural") in ("peak", "volcano"):
        return "peak"
    if tags.get("mountain_pass") == "yes" or tags.get("natural") == "saddle":
        return "pass"
    if tags.get("place") in ("town", "village", "hamlet"):
        return str(tags["place"])
    if tags.get("aerialway"):
        return "lift" if tags["aerialway"] not in ("station", "pylon", "goods") else None
    if tags.get("piste:type") == "downhill" or tags.get("site") == "piste":
        return "run"  # site=piste relations carry the run name when the ways do not
    if tags.get("landuse") == "winter_sports":
        return "ski_area"
    if tags.get("natural") == "glacier":
        return "glacier"
    if tags.get("natural") == "water":
        return "lake"
    if tags.get("tourism") == "alpine_hut":
        return "hut"
    return None


BASE_RANK = {"town": 0, "ski_area": 0, "peak": 1, "village": 1, "glacier": 2, "lake": 2, "pass": 2,
             "hut": 3, "hamlet": 3, "lift": 3, "run": 4}  # fmt: skip


Pt = list[float]


def clip_line(pts: list[Pt], bbox: tuple[float, float, float, float]) -> list[list[Pt]]:
    """Pieces of a polyline inside ``bbox`` (Liang-Barsky per segment), so lifts and runs stop at
    the region edge with the terrain instead of hanging past it."""
    w, s, e, n = bbox
    pieces: list[list[Pt]] = []
    cur: list[Pt] = []
    for (x0, y0), (x1, y1) in itertools.pairwise(pts):
        dx, dy = x1 - x0, y1 - y0
        t0, t1 = 0.0, 1.0
        for p, q in ((-dx, x0 - w), (dx, e - x0), (-dy, y0 - s), (dy, n - y0)):
            if p == 0:
                if q < 0:
                    t0, t1 = 1.0, 0.0
                continue
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if t0 > t1:
            if len(cur) > 1:
                pieces.append(cur)
            cur = []
            continue
        a = [round(x0 + t0 * dx, 5), round(y0 + t0 * dy, 5)]
        b = [round(x0 + t1 * dx, 5), round(y0 + t1 * dy, 5)]
        if not cur or cur[-1] != a:
            if len(cur) > 1:
                pieces.append(cur)
            cur = [a]
        cur.append(b)
        if t1 < 1.0:
            pieces.append(cur)
            cur = []
    if len(cur) > 1:
        pieces.append(cur)
    return pieces


def features(
    osm: dict[str, Any], bbox: tuple[float, float, float, float] | None = None
) -> list[dict[str, Any]]:
    """GeoJSON features from an Overpass JSON answer (deduplicated by kind and name), clipped to
    ``bbox`` when given."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for el in osm.get("elements", []):
        tags = el.get("tags", {})
        name, kind = tags.get("name"), _kind(tags)
        if not name or not kind:
            continue
        props: dict[str, Any] = {"kind": kind, "name": name, "rank": BASE_RANK[kind]}
        ele = _ele(tags)
        if ele is not None:
            props["ele"] = round(ele)
        if kind in ("lift", "run"):
            pts = [[round(p["lon"], 5), round(p["lat"], 5)] for p in el.get("geometry", []) if p]
            if kind == "run" and tags.get("piste:difficulty"):
                props["difficulty"] = tags["piste:difficulty"]
            if len(pts) >= 2:
                for piece in clip_line(pts, bbox) if bbox else [pts]:
                    line = {"type": "LineString", "coordinates": piece}
                    out.append({"type": "Feature", "properties": dict(props), "geometry": line})
                continue
            if kind == "lift":
                continue
        if (kind, name) in seen:
            continue
        seen.add((kind, name))
        c = el.get("center") or (el if "lat" in el else None)
        if not c:
            continue
        if bbox and not (bbox[0] <= c["lon"] <= bbox[2] and bbox[1] <= c["lat"] <= bbox[3]):
            continue
        out.append(
            {
                "type": "Feature",
                "properties": props,
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(c["lon"], 5), round(c["lat"], 5)],
                },
            }
        )
    # the highest peaks first: peaks ranked by elevation among themselves
    peaks = sorted((f for f in out if f["properties"]["kind"] == "peak"),
                   key=lambda f: -f["properties"].get("ele", 0))  # fmt: skip
    for i, f in enumerate(peaks):
        f["properties"]["rank"] = 0 if i < 8 else 1 if i < 30 else 2
    return out


def fetch(bbox: tuple[float, float, float, float]) -> dict[str, Any]:
    body = urllib.parse.urlencode({"data": query(bbox)}).encode()
    for i, url in enumerate(OVERPASS_URLS):
        try:
            data = _get_bytes(url + "?" + body.decode(), attempts=2)
            break
        except (OSError, http.client.HTTPException):
            if i == len(OVERPASS_URLS) - 1:
                raise
    return {"type": "FeatureCollection", "attribution": ATTRIBUTION,
            "features": features(json.loads(data), bbox)}  # fmt: skip
