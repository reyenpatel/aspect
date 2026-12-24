# Design

Status: milestones 3 (terrain pipeline), 4 (exposure classification), 5 (conditions hub), 6 (tour planner) and
7 (wind loading) built. There is no server or database: the pages read finished files.

## Architecture

```
Offline pipeline (batch)      elevation + forest ──> slope, exposure classes, wind shelter ──> tiles/<region>/
Ingestion (scheduled)         forecasts, stations, weather ──> validate + timestamp ──> conditions/<region>.json
Serving                       any static file host ──> web pages; tours and wind are calculated in the browser
```

Terrain processing is separate from serving: apps read only finished tiles. Every pipeline run is
reproducible from a config and records its input data versions.

| Folder | Package | Milestone |
|---|---|---|
| `pipeline/` | `terrain_pipeline` | 3–4, 7 |
| `ingestion/` | `conditions_ingest` | 5 |
| `web/` | plain HTML and JavaScript + MapLibre | 3–7 |
| `tools/` | `safety_lint.py`, `build_prototype.py` | 1, 3 |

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

## Conditions hub (milestone 5)

`uv run python -m conditions_ingest.run` refreshes all regions once; `--serve` keeps refreshing and serves the
pages. Per-region settings are in the `[conditions]` table of `pipeline/regions/*.toml`. Decision 0005 explains
the storage choice.

| | Central Wasatch | Vail | Whistler | Zermatt |
|---|---|---|---|---|
| Forecast | avalanche.org (UAC) | avalanche.org (CAIC) | link only (terms) | SLF bulletin |
| Snow stations | 7 SNOTEL | 5 SNOTEL | 2 BC stations, both outside the map | 4 IMIS and 1 observer |
| Measured wind | none | none | none | yes |
| Weather | NWS, with snowfall | NWS, with snowfall | MET Norway, water only | MET Norway, water only |
| Observations | link | link | link | link |

- `fetch.py`: retries with backoff, `Retry-After`, spacing per host, one download per feed per cycle.
- `forecasts.py`: finds the zones under the map by sampling 24 x 24 points against the published polygons (CAIC
  redraws its zones daily, so ids can't be fixed). A map with no matching zone is an error, not a blank.
- `stations.py`: common metric/UTC shape; each value keeps its own time; depth change over 24/48/72 h.
- `weather.py`: 72 hourly rows per named place. NWS totals over an interval are spread evenly over its hours.
- `run.py`: schedule (forecast and stations hourly, weather every 2 h, failed sources after 10 min), atomic
  writes, last good data kept on failure.
- `web/conditions/conditions.js`: shared by all pages; draws ratings and judges age at viewing time.

avalanche.org gives one overall rating per zone. Ratings by elevation, avalanche problems and the discussion
are only on the center's page, which every rating links to.

## Tour planner (milestone 6)

Open it with "Plan a tour" in the 3D explorer, or directly with `#plan` (`explore.html#vail-plan` in the
packaged copy). Decision 0006 explains why it has no server.

| Step | Where | Notes |
|---|---|---|
| Draw | `planner.js` | click adds a point, drag moves one, dragging the line inserts one; undo/redo, reverse, return the same way |
| Sample | `Tour.sample` | every 10 m or closer (coarser past 80 km), always including the drawn points |
| Read | `readTerrain` | bilinear elevation from `terrain/` (z14); class, slope, aspect, start zone and runout from `inspect/`. Outside the mapped area both are "no data" and the totals leave that part out, with a notice |
| Climb and descent | `Tour.turns` | sums between turning points; ups and downs under 5 m are ignored |
| Steep parts | `Tour.analyze` | slope at or above the chosen angle (20-50°, default 30°); gaps up to 20 m are bridged |
| Time | `Tour.analyze` | Munter method over stretches of about 200 m |
| GPX | `Tour.parseGpx`, `toGpx` | reads the longest track (or route), drops points that change it by under 1 m; writes a track with a point at least every 50 m and this map's elevation |

Magenta marks steep parts because blue, yellow, orange and red already mean ATES classes.

## Wind loading (milestone 7)

Open it with "Wind loading" in the 3D explorer, or directly with `#wind` (`explore.html#vail-wind` in the packaged
copy). Decision 0007 explains the choices.

**Terrain half, computed once per region** (`terrain_pipeline.wind`, on 20 m cells, 30 m for Whistler):

1. For each of 16 wind directions, `Sx` = the steepest angle up to ground upwind (Winstral et al. 2002).
   Positive means sheltered.
2. `Sb` = `Sx` nearby minus `Sx` farther out (to 1,000 m). It is large just below a ridge, where wind drops its
   snow, and zero far down a slope that is merely steep.
3. Drift potential rises from 0 where the smaller of the two is 5° to 1 at 30°. Nearby means 100, 200 or 300 m;
   the longer searches count 75% and 50%, so the marking fades downhill.
4. Forest lowers it: sparse 70%, mixed 30%, dense 0.
5. A margin of open elevation data around the map lets ridges outside it shelter ground inside it.

Stored as three PNG images per region, 4 bits per direction (`wind/`, 1-4 MB together).

**Wind half, in the browser** (`web/wind/wind.js`, tested in Node by `tests/test_wind.py`):

1. Each hour of wind counts as (speed / 36 km/h)⁴, and nothing below 24 km/h, where loose snow hardly drifts.
2. The hours are added up per direction. A direction between two sectors is shared between them.
3. Strength = 1 − exp(−(sum of potential × transport) / 12), shown from aqua to white and as light, moderate or
   heavy (from 0.08, 0.35 and 0.7).

`web/wind/windview.js` is the panel: forecast points, stations that measure wind (past five days), or a wind the user
sets; play through time; the official forecast beside it, with its wind slab problem where the source publishes one
(SLF); measured wind now. Forecast wind is multiplied by 1.5 for the ridges, adjustable.

## Known limitations

- **Wind loading is unvalidated.** Its cut-offs, weights, forest factors, ridge factor and strength scale are our own
  choices. It uses one wind for the whole map, ignores how much loose snow there is, and marks only the lee side of
  ridges and edges; cross-loading along gullies shows only where the ground gives enough shelter.

- **The planner reads the line only.** Slopes beside or above it can be steeper; runout from above is shown where
  the model puts it. Time estimates have not been compared with recorded tours.

- **Exposure classes are automated.** Measured agreement with experts is 69-82% in-sample and 62-68% on a
  held-out site, in two Canadian areas only; accuracy in the Wasatch is assumed, not measured.
- The model over-calls challenging terrain as complex most often (see the confusion matrix in RESULTS).
- A 10 m DEM flattens terrain: about 5% of ≥ 30° terrain reads below 30° at 16-30 m resolution, and small
  gullies, cliffs and creek beds are missing.
- Runout is an alpha-angle approximation; it ignores snowpack, avalanche size and entrainment.
- Canopy comes from satellite imagery several years old (dates vary by location); later fires, logging and avalanche damage are missing.
- Terrain traps are a first heuristic with no ground truth.
