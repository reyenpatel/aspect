# Results

Every number here comes from a real run, with method, data and sample size. Anything not yet measured is **TBD**.

| Area | Metric | Result |
|---|---|---|
| Terrain classification | Agreement with expert exposure maps | Our model: TBD (milestone 4). Baseline below. |
| Slope angles | Accuracy vs. resolution | TBD (milestone 3) |
| Pipeline | Area, time, tiles, storage | TBD (milestone 3) |
| Map performance | Tile load time, frame rate | TBD |
| Tour planner | Estimated vs. actual times | TBD |
| Ingestion | Uptime, freshness, alerted failures | TBD |
| Trip report extraction | Field precision/recall | TBD |
| Search | NDCG@10, keyword vs. hybrid | TBD |
| Offline sync | Conflict/data-loss tests, sync time | TBD |
| Adoption | Users, routes, downloads, reports | TBD |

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
