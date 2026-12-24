# Aspect

A backcountry ski planning platform: avalanche terrain mapping, tour planning, wind loading, conditions,
and trip report search, brought together in one place.

> **This tool supports planning. It never tells you terrain or conditions are safe.** The regional
> avalanche center's forecast is the authority. Nothing here replaces avalanche education, a partner,
> rescue gear or professional judgment.

**Status:** milestones 1-6 done: tour planner (profile, steep parts, exposure and time along a drawn or GPX route), conditions hub (official forecasts, snow stations, weather; observations are links only), terrain pipeline
(Central Wasatch, Vail, Whistler, Zermatt; 10 m) and an automated avalanche
terrain exposure (ATES) classifier. Agreement with published expert maps in Canada: 69-82% on the sites
it was fitted to, 62-68% on a held-out site ([results](docs/RESULTS.md)). Every number in this repo comes
from a real run.

## Development

```bash
uv sync
uv run pytest
python tools/safety_lint.py   # rejects "safe"/"go"-style wording in user-facing text
uv run python -m terrain_pipeline.run   # fetch data, build terrain + exposure layers and tiles
uv run python -m conditions_ingest.run --serve   # live forecasts, snow and weather: open /web/conditions/
python -m http.server                   # open /web/terrain-viewer/?tiles=/tiles/central_wasatch
                                        # add #plan to open the tour planner
```

### Launchable prototype

After building one or more regions, package them with the viewer into one folder and open it:

```bash
uv run python tools/build_prototype.py --serve   # writes dist/prototype/, open http://localhost:8000/
```

`dist/prototype/` is self-contained (a few dozen files: tiles are packed per layer), so it can also be
hosted on any static file host. It opens on a home page (`web/home/`) that leads into the explorer
(`explore.html#vail`, `#zermatt`, ...). With no
internet base map available, the hosted copy shows terrain shading and an elevation tint instead.
Place names, lifts and runs come from OpenStreetMap at build time (`labels.geojson`); the label fonts
are packed into `glyphs.json`, so the hosted copy needs no font server.

Docs: [Design](docs/DESIGN.md) · [Safety](docs/SAFETY.md) · [Data sources](docs/DATA_SOURCES.md) ·
[Results](docs/RESULTS.md) · [Decisions](docs/decisions/)
