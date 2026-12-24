# Aspect

Backcountry ski planning on a 3D map: avalanche terrain, official conditions, tours and wind loading in one place, for
Central Wasatch, Vail, Whistler and Zermatt.

![Zermatt in 3D: first coloured by avalanche terrain exposure, then with the slopes a south-west wind could load](docs/img/demo.gif)

> **This tool supports planning. It never tells you terrain or conditions are safe.** The regional
> avalanche center's forecast is the authority. Nothing here replaces avalanche education, a partner,
> rescue gear or professional judgment.

## What it does

- **Avalanche terrain exposure.** Rates every 10 m cell from simple to extreme (ATES) from elevation and forest data
  alone. Lists the complex and extreme faces, flies to them, and explains any spot you click.
- **Conditions.** Official avalanche forecasts as published, snow stations and weather, refreshed on a schedule, with
  old data marked as old.
- **Tour planner.** Draw a line or import GPX: profile, climb, steep parts, exposure classes and a time estimate.
- **Wind loading.** Shades the sheltered slopes where a forecast, measured or chosen wind could have piled up snow.

## Results

| What | Result |
|---|---|
| Agreement with expert exposure maps, sites used for tuning | 82% (Bow Summit), 69-70% (Connaught Creek) |
| Agreement on a site held out from tuning | 62-68% |
| Published AutoATES v2 on the same sites, for comparison | 84%, 73-75% |
| Slope angle from 10 m elevation data, against 5 m lidar | 2.1° mean error |
| Area processed | 1,614 km² in four regions, 16 million cells |
| Time for start zones, runout and classes | 8-23 s per region on 4 vCPU |

The expert maps are in Canada; the same accuracy in the four regions is an assumption. Wind loading and tour times have
not been checked against the real world. Methods and full tables: [docs/RESULTS.md](docs/RESULTS.md).

## How it works

```mermaid
flowchart LR
  E[Elevation: USGS, NRCan, swisstopo] --> P
  F[Forest: Meta/WRI canopy height] --> P
  O[Names, lifts, runs: OpenStreetMap] --> P
  subgraph P[Terrain pipeline, Python]
    S[Slope and aspect] --> R[Start zones] --> U[Runout] --> A[Exposure classes]
    W[Shelter for 16 wind directions]
  end
  C[Forecasts, snow stations, weather] --> I[Scheduled ingestion, Python]
  P --> T[(Map tiles)]
  I --> J[(Conditions as JSON)]
  T --> B[Web pages, MapLibre]
  J --> B
```

There is no server or database. The pages are static files, and tours and wind loading are calculated in the browser, so
planned routes never leave it.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Data is downloaded, not stored in this repository.

```bash
uv sync
uv run python -m terrain_pipeline.run --region pipeline/regions/zermatt.toml   # also central_wasatch, vail, whistler
uv run python -m conditions_ingest.run                                         # forecasts, snow and weather
uv run python tools/build_prototype.py --serve                                 # open http://localhost:8000/
```

The last command packs the built regions into `dist/prototype/`, which any static file host can serve, and keeps
conditions fresh while it runs. A region takes a few minutes to build.

## Development

```bash
uv run pytest                          # terrain maths, classifier, ingestion, planner, wind
uv run ruff check . && uv run mypy
uv run python tools/safety_lint.py     # rejects "safe" or "go" wording in anything the pages say
python -m http.server                  # unpackaged pages: /web/terrain-viewer/?tiles=/tiles/zermatt (#plan, #wind)
```

Docs: [Design](docs/DESIGN.md) · [Safety](docs/SAFETY.md) · [Data sources](docs/DATA_SOURCES.md) ·
[Results](docs/RESULTS.md) · [Decisions](docs/decisions/) · [Status](docs/STATUS.md)
