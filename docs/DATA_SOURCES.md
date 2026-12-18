# Data sources

Rule: **no source is used until its access method, license, attribution and refresh schedule are recorded
here and verified at the source.** Unclear terms → ask the owner before use. Prefer official APIs and
feeds; respect robots.txt and rate limits; show required attributions in the app.

Status values: `candidate` (not yet verified) · `verified` (terms read at the source, date noted) ·
`in use` · `rejected` (reason given).

| Data | Source | Access | License / terms | Attribution | Refresh | Status |
|---|---|---|---|---|---|---|
| Elevation | USGS 3D Elevation Program (3DEP) | TNM Access API; S3 bucket `prd-tnm` | to verify | to verify | static per acquisition | candidate |
| Forest cover | NLCD / USFS tree canopy cover (MRLC) | MRLC downloads | to verify | to verify | per release | candidate |
| Avalanche forecasts | Regional centers via avalanche.org public API | `api.avalanche.org` | to verify (no public terms found yet) | link back to the center | daily (season) | candidate |
| Snow stations | NRCS SNOTEL (AWDB REST API) | `wcc.sc.egov.usda.gov/awdbRestApi` | to verify | to verify | hourly | candidate |
| Weather / wind | National Weather Service API | `api.weather.gov` (requires User-Agent) | to verify | to verify | hourly | candidate |
| Observations / trip reports | Avalanche center public observations; trip-report sites | per site | per site; skip without permission | per site | per source | candidate |
| Base map | OpenStreetMap-derived tiles | to choose | ODbL for OSM data (to verify per tile provider) | "© OpenStreetMap contributors" | per provider | candidate |
| Validation (expert exposure maps) | Region-specific (see docs/REGIONS.md) | per publisher | to verify | per publisher | static | candidate |

## Verification log

Each verification records date, the exact page or document read, and anything restrictive.

_None yet._
