# Aspect

A backcountry ski planning platform: avalanche terrain mapping, tour planning, wind loading, conditions,
trip report search and an offline mobile app, brought together in one place.

> **This tool supports planning. It never tells you terrain or conditions are safe.** The regional
> avalanche center's forecast is the authority. Nothing here replaces avalanche education, a partner,
> rescue gear or professional judgment.

**Status:** milestones 1-4 done: terrain pipeline (Central Wasatch, 10 m) and an automated avalanche
terrain exposure (ATES) classifier. Agreement with published expert maps in Canada: 69-82% on the sites
it was fitted to, 62-68% on a held-out site ([results](docs/RESULTS.md)). Every number in this repo comes
from a real run.

## Development

```bash
uv sync
uv run pytest
python tools/safety_lint.py   # rejects "safe"/"go"-style wording in user-facing text
uv run python -m terrain_pipeline.run   # fetch data, build terrain + exposure layers and tiles
python -m http.server                   # open /web/terrain-viewer/?tiles=/tiles/central_wasatch
```

Docs: [Design](docs/DESIGN.md) · [Safety](docs/SAFETY.md) · [Data sources](docs/DATA_SOURCES.md) ·
[Results](docs/RESULTS.md) · [Decisions](docs/decisions/)
