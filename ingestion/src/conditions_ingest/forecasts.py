"""Official avalanche forecasts, carried through exactly as published.

Nothing here computes, merges or rewords a danger rating (docs/SAFETY.md, principle 1). Text fields
are copied verbatim; the only change is that HTML line breaks become newlines, because the page
shows text and never injects a source's HTML.
"""

from __future__ import annotations

import html
import re
from typing import Any

from conditions_ingest.config import BBox, RegionConfig
from conditions_ingest.fetch import Fetcher, SourceError
from conditions_ingest.timeutil import iso, parse

AVALANCHE_ORG = "https://api.avalanche.org/v2/public/products/map-layer"
SLF = "https://aws.slf.ch/api/bulletin/caaml/en/json"
SAMPLES = 24  # grid points per side when measuring which forecast zones a map covers


def plain(text: str | None) -> str:
    """Source HTML to plain text: breaks become newlines, tags drop, entities decode."""
    s = re.sub(r"(?i)<br\s*/?>|</(p|li|h\d|div|ul)>", "\n", text or "")
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in s.splitlines())
    return "\n".join(line for line in lines if line)


def _in_ring(x: float, y: float, ring: list[list[float]]) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        (xi, yi), (xj, yj) = ring[i][:2], ring[j][:2]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def contains(geometry: dict[str, Any], x: float, y: float) -> bool:
    polys = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polys = [polys]
    return any(_in_ring(x, y, p[0]) and not any(_in_ring(x, y, h) for h in p[1:]) for p in polys)


def zone_shares(features: list[dict[str, Any]], bbox: BBox) -> list[tuple[float, dict[str, Any]]]:
    """Forecast zones under the map, largest share of the map first."""
    w, s, e, n = bbox
    pts = [
        (w + (e - w) * (i + 0.5) / SAMPLES, s + (n - s) * (j + 0.5) / SAMPLES)
        for i in range(SAMPLES)
        for j in range(SAMPLES)
    ]
    out = []
    for f in features:
        hits = sum(contains(f["geometry"], x, y) for x, y in pts)
        if hits:
            out.append((hits / len(pts), f))
    return sorted(out, key=lambda t: -t[0])


def avalanche_org(region: RegionConfig, fetcher: Fetcher) -> dict[str, Any]:
    feed = fetcher.json(AVALANCHE_ORG)
    center = region.forecast["center_id"]
    try:
        features = [f for f in feed["features"] if f["properties"]["center_id"] == center]
        zones = []
        for share, f in zone_shares(features, region.bbox):
            p = f["properties"]
            link = p["link"] or region.forecast_url
            # The generic "CAIC zone" links to CAIC's home page, which is the right page for it.
            zones.append(
                {
                    "name": p["name"],
                    "center": p["center"],
                    "url": link if link.startswith("https://") else region.forecast_url,
                    "map_share": round(share, 3),
                    "danger": p["danger"],
                    "danger_level": p["danger_level"],
                    "color": p["color"],
                    "off_season": bool(p["off_season"]),
                    "travel_advice": plain(p["travel_advice"]),
                    # The feed writes UTC times without a zone marker.
                    "valid_from": iso(parse(p["start_date"])) if p["start_date"] else None,
                    "valid_until": iso(parse(p["end_date"])) if p["end_date"] else None,
                    "warning": bool((p.get("warning") or {}).get("product")),
                }
            )
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise SourceError(f"avalanche.org: unexpected response shape ({e!r})") from e
    if not zones:
        raise SourceError(f"avalanche.org: no {center} forecast zone covers this map")
    return {"kind": "avalanche_org", "zones": zones}


def _problem(p: dict[str, Any]) -> dict[str, Any]:
    core = p.get("customData", {}).get("CH", {}).get("coreZoneText")
    return {
        "type": p.get("problemType"),
        "danger": p.get("dangerRatingValue"),
        "period": p.get("validTimePeriod"),
        "aspects": p.get("aspects") or [],
        "elevation": p.get("elevation") or {},
        "core_zone": plain(core),
        "comment": plain(p.get("comment")),
    }


def slf(region: RegionConfig, fetcher: Fetcher) -> dict[str, Any]:
    feed = fetcher.json(SLF)
    wanted = region.forecast["region_id"]
    try:
        match = [
            (b, r["name"])
            for b in feed["bulletins"]
            for r in b["regions"]
            if r["regionID"] == wanted
        ]
        if not match:
            raise SourceError(f"SLF: no bulletin covers warning region {wanted}")
        # Around an update both the old and the new bulletin can be listed: take the newest.
        b, name = max(match, key=lambda m: parse(m[0]["validTime"]["startTime"]))
        return {
            "kind": "slf",
            "zone": name,
            "center": "WSL Institute for Snow and Avalanche Research SLF",
            "url": region.forecast_url,
            "published": iso(parse(b["publicationTime"])) if b.get("publicationTime") else None,
            "valid_from": iso(parse(b["validTime"]["startTime"])),
            "valid_until": iso(parse(b["validTime"]["endTime"])),
            "next_update": iso(parse(b["nextUpdate"])) if b.get("nextUpdate") else None,
            "ratings": [
                {
                    "danger": r["mainValue"],
                    "period": r.get("validTimePeriod"),
                    "elevation": r.get("elevation") or {},
                }
                for r in b["dangerRatings"]
            ],
            "problems": [_problem(p) for p in b.get("avalancheProblems") or []],
            "snowpack": plain((b.get("snowpackStructure") or {}).get("comment")),
            "weather_forecast": plain((b.get("weatherForecast") or {}).get("comment")),
            "tendency": [plain(t.get("comment")) for t in b.get("tendency") or []],
        }
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise SourceError(f"SLF: unexpected response shape ({e!r})") from e


def link_only(region: RegionConfig, fetcher: Fetcher) -> dict[str, Any]:
    """The publisher does not allow copying: carry the link and the reason, nothing else."""
    return {
        "kind": "link",
        "center": region.forecast_name,
        "url": region.forecast_url,
        "reason": region.forecast["reason"],
    }


FORECASTS = {"avalanche_org": avalanche_org, "slf": slf, "link": link_only}
