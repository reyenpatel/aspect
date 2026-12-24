# Results

Every number here comes from a real run, with method, data and sample size. Anything not yet measured is **TBD**.

| Area | Metric | Result |
|---|---|---|
| Terrain classification | Agreement with expert exposure maps | Our model (v1, 30 m): 81.9% / F1 75.4% Bow Summit, 70.2% / 69.1% Connaught (in-sample); 61.7-67.7% on the held-out site. Details below. |
| Slope angles | Accuracy vs. resolution | 10 m DEM vs 5 m lidar: MAE 2.1°, 82% same slope band; 26 m: MAE 3.6°, 70%. Below. |
| Wind loading | Agreement with real snow | **Not validated**: no snow-depth map to compare with. Size and speed below. |
| Pipeline | Area, time, tiles, storage | Central Wasatch 515 km², 10 m: 42 s compute + 27 s download; 918 tiles/layer (z10-15), 11 MB. Below. |
| Map performance | Tile load time, frame rate on phones and laptops | TBD (needs real devices) |
| Tour planner | Estimated vs. actual times | TBD (needs recorded tours) |
| Ingestion | Uptime, freshness | TBD (needs continuous running) |

Trip report search, offline sync and public adoption were not built or not pursued, so they have no results.

## Terrain classification baseline (run 2026-12-19)

**Method.** `terrain_pipeline.validate.score` against the expert consensus maps from Sykes et al. (2023), OSF
zxjw5. Classes 1–4; class 0 (non-avalanche) merged into class 1 as in the authors' code; nodata excluded.
The harness was checked against the paper: on the authors' own comparison tables it gives 84.64% / F1 77.46%
(Bow Summit) and 75.10% / 71.55% (Connaught Creek), against 84.40% / 77.30% and 74.90% / 71.38% in Toft
et al. (2024), Table 5.

**Published AutoATES v2 output vs. expert consensus** (rasters from OSF):

| Site | DEM | Cells | Overall accuracy | Macro F1 |
|---|---|---|---|---|
| Bow Summit | ALOS 30 m | 12,462 | 84.4% | 77.3% |
| Connaught Creek | ALOS 30 m | 19,649 | 75.1% | 71.6% |
| Connaught Creek | lidar 5 m | 520,473 | 74.1% | 71.8% |

**Ceiling: each expert vs. the consensus** (authors' tables; inflated, since the consensus comes from these experts):

| Site | Expert 1 | Expert 2 | Expert 3 | AutoATES v2 |
|---|---|---|---|---|
| Bow Summit, overall accuracy | 80.7% | 76.6% | 97.2% | 84.6% |
| Connaught Creek, overall accuracy | 67.9% | 74.3% | 86.0% | 75.1% |

Extrapolation to the US region is an assumption (decision 0003), not a measurement.

## Our exposure model, v1 (run 2026-12-19)

**Method.** `uv run python -m terrain_pipeline.osf_experiment --canopy meta --params
pipeline/params/ates_v1.json`. Model: `terrain_pipeline.model` (decision 0004). Inputs: the OSF DEMs, and
canopy cover from Meta/WRI 1 m canopy height (the product the US pipeline uses; not the authors' forest
data). ATES classes computed on a ~30 m analysis grid (DEMs finer than that are block-averaged), mapped
back to the DEM grid, scored with `terrain_pipeline.validate` (class 0 merged into 1, as before). Expert
maps resampled to the DEM grid by nearest neighbour.

**Fitting.** Exposure thresholds and the runout angle were fitted by random search (1,500 samples) plus
coordinate refinement at 30 m, objective = mean of overall accuracy and macro F1. Release-area and other
runout parameters are literature defaults, not fitted. Two sites only, so three fits are reported:

| Fitted on | Runout angle | Bow Summit (acc / F1) | Connaught (acc / F1) |
|---|---|---|---|
| Bow Summit only | 28° | 78.7% / 80.6% (in-sample) | **61.7% / 52.0% (held out)** |
| Connaught only | 20° | **67.7% / 64.3% (held out)** | 72.3% / 70.7% (in-sample) |
| Both (shipped as `ates_v1.json`) | 24° | 81.9% / 75.4% (in-sample) | 70.2% / 69.1% (in-sample) |

**Shipped parameters at every resolution** (in-sample for both sites):

| Site | DEM | Analysis grid | Cells scored | Overall acc. | Macro F1 | Balanced acc. | Published AutoATES v2 (acc / F1) | Model time |
|---|---|---|---|---|---|---|---|---|
| Bow Summit | ALOS 30 m | 25.7 m | 12,462 | 81.9% | 75.4% | 74.3% | 84.4% / 77.3% | 2.1 s |
| Connaught Creek | ALOS 30 m | 25.7 m | 19,890 | 70.2% | 69.1% | 67.1% | 74.9% / 71.4% | 2.1 s |
| Connaught Creek | CDEM 16.6 m | 33.1 m | 48,048 | 69.3% | 67.1% | 64.3% | 74.6% / 71.8% | 1.0 s |
| Connaught Creek | stereo 10 m | 30.0 m | 132,004 | 69.3% | 67.6% | 65.3% | 73.7% / 71.7% | 1.3 s |
| Connaught Creek | lidar 5 m | 25.0 m | 519,357 | 69.0% | 67.1% | 64.8% | 73.0% / 70.1% | 2.0 s |

Recall by expert class, Connaught stereo 10 m (closest to the US 10 m pipeline): simple 66%, challenging
55%, complex 80%, extreme 61%. Confusion matrix (rows = ours, columns = experts, classes 1-4):
`[[11079, 2230, 150, 0], [3224, 17807, 7967, 74], [2458, 12452, 51642, 7069], [0, 96, 4783, 10973]]`.
The main error is over-calling challenging terrain as complex.

**Literature defaults, no fitting** (same inputs): 65.5% / 61.9% Bow Summit, 65.6% / 63.7% Connaught
30 m, 64.0-67.0% at the finer DEMs.

**Without the 30 m analysis grid** (thresholds fitted at 30 m applied directly): Connaught 64.8% at 10 m,
62.9% at 5 m. This is why classes are computed at ~30 m (decision 0004).

**Reading these numbers.**
- The published AutoATES v2 rows used the authors' site-specific forest data and parameters tuned per site
  and per DEM on these same expert maps, so they are in-sample too.
- The held-out rows (62-68%) are the best estimate of agreement on terrain the model was not fitted to.
  Applying any of these numbers to the Wasatch is an assumption (decision 0003).
- Error maps and class maps: `runs/osf_v1/meta_ates_v1/*.png` (regenerated by the command above).

## Slope angle vs. DEM resolution (run 2026-12-19)

**Method.** Connaught Creek DEMs from OSF. Reference: slope from the 5 m lidar DEM (Horn), area-averaged
onto each coarser grid. Compared with slope computed directly from each coarser DEM.

| DEM | Cells | Bias | MAE | RMSE | Same slope band (<30, 30-35, 35-40, 40-45, ≥45) | Share ≥ 30°: lidar / DEM |
|---|---|---|---|---|---|---|
| stereo 10 m | 159,664 | −0.2° | 2.1° | 3.6° | 82% | 53.9% / 53.5% |
| CDEM 16.6 m | 57,795 | −1.5° | 4.2° | 5.8° | 65% | 53.9% / 49.3% |
| ALOS 30 m | 23,704 | −1.7° | 3.6° | 5.5° | 70% | 54.0% / 49.0% |

Coarser DEMs flatten terrain: about 5% of the area that lidar shows at 30° or steeper drops below 30° at
16-30 m. The steepest cells lose 8-10° (max 81° lidar vs 71-73°).

## Pipeline scale (run 2026-12-19)

**Method.** `uv run python -m terrain_pipeline.run` (Central Wasatch, `pipeline/regions/central_wasatch.toml`,
params `ates_v1.json`), cloud container with 4 vCPU and 16 GB RAM, single process.

| Measure | Value |
|---|---|
| Area | 515 km² (2,018 × 2,554 cells at 10 m; analysis grid 30 m) |
| Input download (3DEP DEM + Meta canopy, range requests) | 3.9 s + 22.6 s |
| Slope and aspect, tiled (1,024-cell tiles, 1-cell halo) | 1.2 s |
| Release areas, runout, classes | 22.8 s |
| Tiles (z10-15, PNG) | 17.7 s; 918 tiles per layer; slope 6.9 MB, ATES 4.2 MB |
| Class shares | 0: 13.9%, 1: 46.4%, 2: 16.1%, 3: 20.9%, 4: 2.4% |

## All four regions (run 2026-12-24)

**Method.** `terrain_pipeline.run` per region with `ates_v1.json`, same kind of container (4 vCPU, 16 GB), other work
running at the same time, so times are upper bounds. Download times vary with the source.

| Region | Area | 10 m cells | Release areas, runout, classes | Class 0 / 1 / 2 / 3 / 4 |
|---|---|---|---|---|
| Central Wasatch | 515 km² | 5.15 million | 21.3 s | 13.9 / 46.4 / 16.1 / 20.9 / 2.4% |
| Vail | 566 km² | 5.66 million | 17.6 s | 19.8 / 55.3 / 11.5 / 12.3 / 0.8% |
| Whistler | 239 km² | 2.39 million | 8.1 s | 16.7 / 55.0 / 16.2 / 11.1 / 0.3% |
| Zermatt | 294 km² | 2.94 million | 18.4 s | 9.0 / 5.9 / 27.1 / 44.1 / 13.3% |

## Wind layer (run 2026-12-24)

**Method.** `uv run python -m terrain_pipeline.wind --region pipeline/regions/<region>.toml`.

| Region | Image size | Stored | Cells without data |
|---|---|---|---|
| Central Wasatch | 1,771 × 1,410 | 3.8 MB | 0% |
| Vail | 1,905 × 1,416 | 2.7 MB | 0% |
| Whistler | 1,345 × 1,185 | 1.1 MB | 0% |
| Zermatt | 1,525 × 1,104 | 2.9 MB | 0% |

Vail takes 14.6 s from start to finish. These numbers say nothing about whether the marked slopes really hold more
snow; tests only show that the calculation behaves as intended on ridges with known sheltered sides.
