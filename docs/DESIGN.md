# Design

Status: milestone 1 (setup). Sections fill in as milestones land.

## Architecture

```
Offline pipeline (batch)      elevation + forest ──> terrain analysis ──> exposure classes ──> tiles ──> object storage / CDN
Ingestion (scheduled)         forecasts, stations, weather, reports ──> validate + timestamp ──> PostGIS / search index
Serving                       web + mobile ──> API ──> PostGIS, search, route analysis;  tiles straight from the CDN
Mobile offline                downloaded regions + local DB ──> sync queue ──> API when back online
```

Terrain processing is separate from serving: apps read only finished tiles. Every pipeline run is
reproducible from a config and records its input data versions.

| Folder | Package | Milestone |
|---|---|---|
| `pipeline/` | `terrain_pipeline` | 3–4 |
| `ingestion/` | `conditions_ingest` | 5 |
| `api/` | `planner_api` | 5–6 |
| `web/` | Next.js + MapLibre | 3+ |
| `mobile/` | Expo | 9 |
| `tools/` | `safety_lint.py` | 1 |

## Known limitations

TBD as each layer is built.
