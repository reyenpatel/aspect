# Design

Status: milestones 3 (terrain pipeline) and 4 (exposure classification) built. Sections fill in as milestones land.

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

## Terrain pipeline (milestone 3)

`pipeline/src/terrain_pipeline/`. One command reproduces a region from config:
`uv run python -m terrain_pipeline.run --region pipeline/regions/central_wasatch.toml`.

| Step | Module | Notes |
|---|---|---|
| Region grid | `sources.Region` | bbox in lon/lat, projected to the region's CRS (UTM, or LV95 for Switzerland), snapped to 10 m |
| Elevation | `sources.DEM_SOURCES` | chosen per region (`dem = ...`): `3dep_13` (US, 3DEP 1/3" COG tiles, bilinear), `mrdem_30` (Canada, NRCan MRDEM-30 COG, bilinear from 30 m), `swissalti3d_2m` (Switzerland, swissALTI3D 2 m tiles from swisstopo's STAC API, 5x5 block mean in LV95) |
| Forest | `sources.fetch_canopy_cover_meta` | Meta/WRI 1 m canopy height → % cover (≥ 5 m), streamed in strips, block-averaged, area-averaged onto the grid |
| Slope, aspect | `terrain` | Horn 3x3; aspect = downslope azimuth clockwise from north; flat = no aspect |
| Curvature | `terrain.curvature` | Zevenbergen-Thorne; profile (+ concave), plan (+ convergent), total |
| Bands | `terrain.slope_bands`, `elevation_bands` | <30, 30-35, 35-40, 40-45, ≥45°; 300 m elevation bands |
| Tiling | `tiling` | Tiles with a halo; tests prove tiled output equals whole-array output |
| Map tiles | `tiles`, `render` | XYZ PNG (EPSG:3857, 256 px), nearest resampling of class rasters; outside = transparent, in-area no data = grey |
| Manifest | `run` | `tiles/<region>/manifest.json`: per layer source, resolution, date, method, limitations, legend; `data/regions/<region>/run.json`: input URLs, hashes, params, git commit, timings |
| 3D explorer products | `explore` | `terrain/` Terrarium elevation tiles from the region DEM (z10-14), cut off where the DEM ends: beyond it the surface drops to a flat base (`base_m` in the manifest, 60 m under the region's lowest point) that the viewer paints clear, so each region stands as a block on black; gaps *inside* the region DEM (Zermatt's Italian side, 6%) are filled from the same tiles before analysis (`fill_dem_gaps`) and the share is listed as a limitation; `inspect/` value tiles at the top zoom (ATES class, slope, aspect bin, start zone, runout, traps, forest packed into RGB, see `INSPECT_ENCODING`); `zones.geojson`: ATES 3-4 patches split by aspect quadrant, ranked by area, with per-zone stats and corner-cut (Chaikin) outlines; `labels.geojson`: OpenStreetMap names (`labels.py`), ranked so the biggest show first. Display colour tiles are drawn by `smooth_class_tiles` (class presence blurred over 20-40 m, then the strongest class per pixel), so class edges are curves, not 25 m stair steps; inspect tiles stay exact |
| Viewer | `web/terrain-viewer/index.html` | MapLibre GL; refuses layers missing source/date/limitations (Safety 3); per-region forecast link (from the region config, via the manifest), education banner, region picker from `tiles/index.json`. Black night-sky theme; 3D terrain (tilt/rotate, height exaggeration) with a natural elevation tint stretched to each region's range (`relief` percentiles in the manifest) and multidirectional hillshade drawn over the class colours; ATES as a thermal ramp (blue simple, yellow challenging, orange complex, red extreme; owner's choice 2026-12-19) with complex/extreme faces outlined in white, complex/extreme zone list (sort, aspect filter, fly-to camera facing the slope), click-to-inspect popup (class, slope, aspect, elevation and what drives the rating), hover readout |

Projections: analysis in UTM metres (slope needs equal x/y units); display in web mercator. Rasters are
north-up; NaN means no data and propagates (a cell next to no data is itself no data).

To view: `python -m http.server` in the repo root, open `/web/terrain-viewer/?tiles=/tiles/central_wasatch`.

## Exposure classification (milestone 4)

`terrain_pipeline.model.classify_dem(dem, canopy, params)`; parameters in `pipeline/params/ates_v1.json`.
Decision 0004 explains the choices.

1. **Analysis grid.** DEM and canopy are area-averaged to ~30 m (the scale experts map at).
2. **Release areas** (`release.py`): fuzzy membership of slope (peak 43°), wind shelter (median angle up
   to terrain within 60 m) and forest cover, combined with a softened fuzzy AND; threshold 0.15; specks
   under 3 cells removed.
3. **Runout** (`runout.py`): 8 random walkers per release cell carry an energy-line height; each step adds
   the drop and subtracts `ds·tan(alpha)` (alpha 24°, plus up to 10° in forest at low speed); they stop
   when it reaches zero. Routing favours steep descent and the walker's smoothed heading. Outputs per cell:
   maximum travel angle, number of distinct release cells reaching it, maximum energy height.
4. **Classes** (`exposure.py`): max of slope class, runout class (travel angle thresholds) and convergence
   class (upslope release area thresholds); forest lowers the class by a lookup table (less so in release
   areas); patches under 40,000 m² are absorbed by their largest neighbour.
5. **Terrain traps** (`traps.py`): flags for gullies (convergent, in runout, large upslope release area),
   cliffs (≥ 50°) and abrupt transitions (strongly concave, in runout, < 30°). Computed, not yet shown in
   the viewer; no validation data exists for them.

Validation: `terrain_pipeline.osf_experiment` scores against the OSF expert maps (docs/RESULTS.md).

## Known limitations

- **Exposure classes are automated.** Measured agreement with experts is 69-82% in-sample and 62-68% on a
  held-out site, in two Canadian areas only; accuracy in the Wasatch is assumed, not measured.
- The model over-calls challenging terrain as complex most often (see the confusion matrix in RESULTS).
- A 10 m DEM flattens terrain: about 5% of ≥ 30° terrain reads below 30° at 16-30 m resolution, and small
  gullies, cliffs and creek beds are missing.
- Runout is an alpha-angle approximation; it ignores snowpack, avalanche size and entrainment.
- Canopy comes from satellite imagery several years old (dates vary by location); later fires, logging and avalanche damage are missing.
- Terrain traps are a first heuristic with no ground truth.
