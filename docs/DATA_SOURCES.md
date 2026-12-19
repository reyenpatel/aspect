# Data sources

Rule: **no source is used until its access method, license, attribution and refresh schedule are recorded
here and verified at the source.** Unclear terms → ask the owner before use. Prefer official APIs and
feeds; respect robots.txt and rate limits; show required attributions in the app.

Status values: `candidate` (not yet verified) · `verified` (terms read at the source, date noted) ·
`in use` · `rejected` (reason given).

| Data | Source | Access | License / terms | Attribution | Refresh | Status |
|---|---|---|---|---|---|---|
| Elevation | USGS 3D Elevation Program (3DEP) | TNM Access API (`tnmaccess.nationalmap.gov/api/v1/products`); files on S3 `prd-tnm` | U.S. public domain | "acknowledge the USGS as the source" | static per acquisition | verified 2026-12-18 |
| Forest cover | USFS Tree Canopy Cover via MRLC | MRLC downloads | to verify on the dataset's metadata (USFS/USGS products are normally public domain) | to verify | annual (1985–2025 released Oct 2026) | candidate: **coverage verified** (CONUS, SE Alaska, HI, PR, USVI; not Southcentral Alaska) |
| Avalanche forecasts | Regional centers via avalanche.org public API | `api.avalanche.org/v2/public/products/map-layer` (93 zones, 29 centers) | **no terms page found** (`/terms-of-use/`, `/terms/`, `/privacy-policy/` all 404); robots.txt allows all with `Crawl-delay: 10` | link to each center's forecast (`link` field) | daily (season) | candidate: access verified, **terms unresolved; ask avalanche.org before production use** |
| Snow stations | NRCS SNOTEL (AWDB REST API) | `wcc.sc.egov.usda.gov/awdbRestApi/services/v1/stations` (works without a key) | to verify (USDA data, normally public domain) | to verify | hourly | candidate: access verified |
| Weather / wind | National Weather Service API | `api.weather.gov` (requires a User-Agent; contact string set by the owner in `.env`) | public domain; must not claim as own, imply NWS endorsement, or present modified content as NWS's | identify NWS material as not subject to copyright | hourly | verified 2026-12-18 |
| Observations / trip reports | Avalanche center public observations; trip-report sites | per site | per site; skip without permission | per site | per source | candidate |
| Base map | OpenStreetMap-derived tiles | to choose | ODbL for OSM data (to verify per tile provider) | "© OpenStreetMap contributors" | per provider | candidate |
| Validation (US expert exposure maps) | See docs/REGIONS.md: no public, licensed, expert-made US map found | — | — | — | — | none available; see decision 0003 |
| Elevation (Alaska alt.) | Alaska DGGS RDF 2020-16, Turnagain Pass lidar (2018) | DGGS publication page | to verify | cite Wikstrom Jones et al., 2021 | static | candidate |
| Validation (expert ATES maps) | Sykes et al. (2023), OSF project zxjw5: expert consensus maps for Bow Summit and Connaught Creek, plus inputs and AutoATES outputs | OSF API (`api.osf.io`); files served from OSF's Canadian storage | **GPL-3.0** (code and data) | cite Sykes et al. 2023 and Toft et al. 2024 | static | verified 2026-12-19, in use for validation; downloaded by script, never committed |
| ATES (automated) | CNFAIC ATES web map (Turnagain) | web map | "All rights reserved"; automated, not expert-made | — | — | rejected as ground truth; usable for comparison only with permission |

## Verification log

Each verification records date, the exact page or document read, and anything restrictive.

- 2026-12-18 · USGS: "USGS-authored or produced data and information are considered to be in the U.S. public
  domain and can be freely used without permission. All we ask is that you acknowledge the USGS as the source."
  (usgs.gov FAQ "Are USGS reports/publications copyrighted?")
- 2026-12-18 · NWS: weather.gov/disclaimer: public domain unless noted; do not claim as own, imply endorsement,
  or modify content and present it as NWS's.
- 2026-12-18 · avalanche.org: robots.txt `User-agent: * / Disallow: (none) / Crawl-delay: 10`. No terms page
  at the usual paths. **Open item:** ask avalanche.org (and each center) for written terms before launch.
- 2026-12-18 · avalanche.org feed content: Low-danger `travel_advice` reads "Generally safe avalanche
  conditions." It is shown verbatim per Safety principle 1; see docs/SAFETY.md.
- 2026-12-18 · MRLC: tree canopy cover released for CONUS, Southeastern Alaska, HI, PR, USVI (1985–2025).
- 2026-12-19 · OSF zxjw5: project license GPL-3.0 (OSF API `node_license`). Avalanche Canada website
  terms: "may not be reproduced or copied without prior written consent", so not used.
- 2026-12-18 · CNFAIC mapping page: ATES web map "created using an automated computer based approach";
  site footer "All rights reserved".
