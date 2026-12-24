"""Refresh the conditions hub.

    uv run python -m conditions_ingest.run                 # refresh every region once
    uv run python -m conditions_ingest.run --serve         # keep refreshing, and serve the pages

Writes ``conditions/<region>.json`` and ``conditions/index.json``. Each source is refreshed on its
own schedule and fails on its own: when one is down, its last good data stays, with the time it was
fetched and the error, so the page can say how old it is. Exit code 1 if any source failed.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from conditions_ingest import forecasts, stations, weather
from conditions_ingest.config import RegionConfig
from conditions_ingest.fetch import Fetcher, SourceError
from conditions_ingest.timeutil import iso, parse

ROOT = Path(__file__).resolve().parents[3]
REGIONS = ROOT / "pipeline" / "regions"
TICK_S = 60
RETRY_MINUTES = 10  # a failed source is tried again sooner than its normal schedule

# ``stale_hours``: older than this and the page flags it (docs/SAFETY.md, principle 4).
SOURCES: dict[str, dict[str, Any]] = {
    "forecast": {"refresh_minutes": 60, "stale_hours": 24},
    "stations": {"refresh_minutes": 60, "stale_hours": 6},
    "weather": {"refresh_minutes": 120, "stale_hours": 18},
}
ATTRIBUTION = {
    "avalanche_org": {"name": "avalanche.org", "url": "https://avalanche.org/"},
    "slf": {
        "name": "WSL Institute for Snow and Avalanche Research SLF (CC BY 4.0)",
        "url": "https://www.slf.ch",
    },
    "snotel": {
        "name": "USDA Natural Resources Conservation Service, SNOTEL",
        "url": "https://www.nrcs.usda.gov/wps/portal/wcc/home/",
    },
    "imis": {
        "name": "WSL Institute for Snow and Avalanche Research SLF (CC BY 4.0)",
        "url": "https://www.slf.ch",
    },
    "bc_asws": {
        "name": "Province of British Columbia (Open Government Licence - British Columbia)",
        "url": "https://www2.gov.bc.ca/gov/content/data/open-data/open-government-licence-bc",
    },
    "nws": {"name": "NOAA National Weather Service", "url": "https://www.weather.gov/"},
    "metno": {"name": "MET Norway (CC BY 4.0)", "url": "https://api.met.no/"},
}


def _collect(source: str, region: RegionConfig, fetcher: Fetcher) -> dict[str, Any]:
    if source == "forecast":
        return forecasts.FORECASTS[region.forecast["source"]](region, fetcher)
    if source == "stations":
        return stations.collect(region.stations, region.bbox, fetcher)
    return weather.collect(region.weather, fetcher)


def _attribution(source: str, region: RegionConfig) -> list[dict[str, str]]:
    keys = {
        "forecast": [region.forecast["source"]],
        "stations": [s["network"] for s in region.stations],
        "weather": [region.weather["provider"]],
    }[source]
    return [ATTRIBUTION[k] for k in keys if k in ATTRIBUTION]


def is_due(entry: dict[str, Any] | None, minutes: int, now: datetime) -> bool:
    if not entry or not entry.get("attempted_at"):
        return True
    wait = min(minutes, RETRY_MINUTES) if entry.get("error") else minutes
    return now - parse(entry["attempted_at"]) >= timedelta(minutes=wait)


def refresh_region(
    region: RegionConfig,
    previous: dict[str, Any],
    fetcher: Fetcher,
    now: datetime,
    force: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """New document for one region, plus the errors met. Never raises for a source problem."""
    old = previous.get("sources", {})
    out: dict[str, Any] = {}
    errors = []
    for name, rule in SOURCES.items():
        before = old.get(name)
        if not force and not is_due(before, rule["refresh_minutes"], now):
            out[name] = before
            continue
        entry = {**rule, "attribution": _attribution(name, region), "attempted_at": iso(now)}
        try:
            entry |= {
                "data": _collect(name, region, fetcher),
                "fetched_at": iso(now),
                "error": None,
            }
        except SourceError as e:
            errors.append(f"{region.name}/{name}: {e}")
            kept = before or {}
            entry |= {
                "data": kept.get("data"),
                "fetched_at": kept.get("fetched_at"),
                "error": str(e),
            }
        out[name] = entry
    doc = {
        "region": region.name,
        "title": region.title,
        "timezone": region.timezone,
        "units": region.units,
        "official": {"name": region.forecast_name, "url": region.forecast_url},
        "observations": list(region.observations),
        "generated": iso(now),
        "sources": out,
    }
    return doc, errors


def _read(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _write(path: Path, doc: dict[str, Any]) -> None:
    """Replace in one step, so the page never reads a half-written file."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def refresh(
    out: Path,
    regions: list[RegionConfig],
    force: bool = False,
    make_fetcher: Callable[[], Fetcher] = Fetcher,
) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    fetcher = make_fetcher()
    errors = []
    for region in regions:
        path = out / f"{region.name}.json"
        doc, errs = refresh_region(region, _read(path), fetcher, datetime.now(UTC), force)
        _write(path, doc)
        errors += errs
    listed = [
        {"region": p.stem, "title": _read(p).get("title")}
        for p in sorted(out.glob("*.json"))
        if p.stem != "index"
    ]
    _write(out / "index.json", {"regions": listed})
    for e in errors:
        print(f"{iso(datetime.now(UTC))} FAILED {e}", file=sys.stderr)
    return errors


def load_regions(names: list[str] | None = None) -> list[RegionConfig]:
    every = [RegionConfig.load(p) for p in sorted(REGIONS.glob("*.toml"))]
    unknown = set(names or []) - {r.name for r in every}
    if unknown:
        raise SystemExit(f"unknown region: {', '.join(sorted(unknown))}")
    return [r for r in every if not names or r.name in names]


def watch(out: Path, regions: list[RegionConfig]) -> None:
    """Refresh whatever is due, forever. A bug in one round must not end the schedule."""
    while True:
        try:
            refresh(out, regions)
        except Exception as e:
            print(f"{iso(datetime.now(UTC))} refresh crashed: {e!r}", file=sys.stderr)
        time.sleep(TICK_S)


def serve(directory: Path, port: int, out: Path, regions: list[RegionConfig], page: str) -> None:
    """Serve ``directory`` on localhost while a background thread keeps ``out`` fresh."""
    threading.Thread(target=watch, args=(out, regions), daemon=True).start()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    print(f"open http://localhost:{port}/{page}  (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Refresh the conditions hub")
    ap.add_argument("--region", action="append", help="region name (repeatable; default: all)")
    ap.add_argument("--out", type=Path, default=ROOT / "conditions")
    ap.add_argument("--serve", action="store_true", help="refresh on schedule and serve the pages")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)
    regions = load_regions(a.region)
    if a.serve:
        serve(ROOT, a.port, a.out, regions, "web/conditions/")
        return 0
    errors = refresh(a.out, regions, force=True)
    print(f"{a.out}: {len(regions)} regions, {len(errors)} failed sources")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
