# Data sources

Rule: **no source is used until its access method, license, attribution and refresh schedule are recorded
here and verified at the source.** Unclear terms → ask the owner before use. Prefer official APIs and
feeds; respect robots.txt and rate limits; show required attributions in the app.

Status values: `candidate` (not yet verified) · `verified` (terms read at the source, date noted) ·
`in use` · `rejected` (reason given).

| Data | Source | Access | License / terms | Attribution | Refresh | Status |
|---|---|---|---|---|---|---|
| Elevation | USGS 3D Elevation Program (3DEP) | TNM Access API (`tnmaccess.nationalmap.gov/api/v1/products`); files on S3 `prd-tnm` | U.S. public domain | "acknowledge the USGS as the source" | static per acquisition | **in use** (1/3 arc-second seamless, `current/` tiles), verified 2026-12-18 |
| Elevation (Canada) | NRCan CanElevation MRDEM-30 (30 m national DTM, Copernicus DEM blended with lidar) | one COG on public S3 `canelevation-dem`, `mrdem-30/mrdem-30-dtm.tif` (EPSG:3979), HTTPS range requests, no account | **Open Government Licence - Canada** | "Contains information licensed under the Open Government Licence - Canada" | static (current version 2026-06) | **in use** (Whistler), verified 2026-12-19 |
| Elevation (Canada, high-res) | NRCan HRDEM mosaic 1 m / 2 m | STAC `datacube.services.geo.ca`, COGs on `canelevation-dem` | Open Government Licence - Canada | as above | per lidar project | candidate: **covers only ~11% of the Whistler box** (valley floor, 2019 floodplain lidar), so not used |
| Elevation (BC lidar) | LidarBC (province of BC) | portal `lidar.gov.bc.ca` (ArcGIS Hub), per-tile downloads | Open Government Licence - British Columbia (per third-party write-ups; not read at the source) | to verify | per project | candidate: alpine coverage around Whistler and a scriptable tile index not yet found |
| Elevation (Switzerland) | swisstopo swissALTI3D (0.5 m / 2 m, 1x1 km tiles, latest year per tile) | STAC API `data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissalti3d/items`, COG tiles on `data.geo.admin.ch`, no account | free swisstopo geodata (terms of 2022-08-26): use, redistribution and commercial use allowed, **source reference mandatory** | "© swisstopo" (swissALTI3D: exact wording per the product documentation) | per tile, 6-year cycle | **in use** (Zermatt, 2 m), verified 2026-12-19; Switzerland only |
| Elevation (3D context only) | Tilezen Terrain Tiles (Mapzen, Linux Foundation), AWS Open Data | Terrarium PNG tiles on public S3 `elevation-tiles-prod/terrarium/{z}/{x}/{y}.png`, no account | per-source attribution listed in `tilezen/joerd` `docs/attribution.md` (license field of the AWS Open Data registry entry) | USGS (3DEP, SRTM, GMTED2010), Open Government Licence - Canada, Copernicus EU-DEM, NOAA ETOPO1 (exact text in `explore.CONTEXT_TERRAIN_ATTRIBUTION`, shown in the viewer) | static | **in use**, verified 2026-12-19: to fill gaps inside a region DEM before analysis (Zermatt's Italian side, 6% of cells, flagged as a limitation) |
| Place names, ski lifts and runs | OpenStreetMap via the Overpass API (`overpass-api.de`) | one Overpass query per region run (peaks, passes, towns, lakes, glaciers, ski areas, huts, named lifts and downhill runs), no account | **ODbL** | "© OpenStreetMap contributors" (in `labels.ATTRIBUTION`, shown in the viewer) | each region run | **in use**, verified 2026-12-20: `labels.geojson` for the 3D explorer's names and the click popup's nearest landmark; display only, never an input to the ratings |
| Label fonts | Noto Sans Regular/Medium/Italic glyph ranges (protomaps `basemaps-assets`) | static PBF glyph files over HTTPS | SIL Open Font License | none required | static | **in use**: fetched by the explorer, bundled into `glyphs.json` by `tools/build_prototype.py` |
| Forest cover (in use) | Meta & WRI High Resolution Canopy Height Maps v1 (global, 1 m, Maxar imagery; acquisition dates vary by location) | public S3 bucket `dataforgood-fb-data`, `forests/v1/alsgedi_global_v6_float/chm/{quadkey}.tif` (zoom-9 quadkeys), read over HTTPS range requests, no account | **CC BY 4.0** | "Meta and World Resources Institute (WRI). 2024. High Resolution Canopy Height Maps. Accessed <date>." and source imagery "© 2016 Maxar" | static (update frequency "TBD" per registry) | **in use**, verified 2026-12-19 |
| Forest cover | USFS Tree Canopy Cover via MRLC | MRLC downloads | to verify on the dataset's metadata (USFS/USGS products are normally public domain) | to verify | annual (1985–2025 released Oct 2026) | candidate: **coverage verified** (CONUS, SE Alaska, HI, PR, USVI; not Southcentral Alaska) |
| Avalanche forecasts (Colorado) | CAIC (`avalanche.state.co.us`) | own website; zone text not in the avalanche.org feed (docs/REGIONS.md) | not checked | link only | daily (season) | **link only** (Vail viewer banner); no content reproduced |
| Avalanche forecasts (Canada) | Avalanche Canada (`avalanche.ca`) | website / API | "may not be reproduced or copied without prior written consent" | link only | daily (season) | **link only** (Whistler viewer banner); content rejected per terms (2026-12-19) |
| Avalanche forecasts (Switzerland) | WSL Institute for Snow and Avalanche Research SLF | website `slf.ch`; open-data bulletin feeds exist | not checked | link only | twice daily (season) | **link only** (Zermatt viewer banner); terms to check before any content is shown |
| Avalanche forecasts | Regional centers via avalanche.org public API | `api.avalanche.org/v2/public/products/map-layer` (93 zones, 29 centers) | **no terms page found** (`/terms-of-use/`, `/terms/`, `/privacy-policy/` all 404); robots.txt allows all with `Crawl-delay: 10` | link to each center's forecast (`link` field) | daily (season) | candidate: access verified, **terms unresolved; ask avalanche.org before production use** |
| Snow stations | NRCS SNOTEL (AWDB REST API) | `wcc.sc.egov.usda.gov/awdbRestApi/services/v1/stations` (works without a key) | to verify (USDA data, normally public domain) | to verify | hourly | candidate: access verified |
| Weather / wind | National Weather Service API | `api.weather.gov` (requires a User-Agent; contact string set by the owner in `.env`) | public domain; must not claim as own, imply NWS endorsement, or present modified content as NWS's | identify NWS material as not subject to copyright | hourly | verified 2026-12-18 |
| Observations / trip reports | Avalanche center public observations; trip-report sites | per site | per site; skip without permission | per site | per source | candidate |
| Base map | OpenStreetMap standard tiles (`tile.openstreetmap.org`) | direct tile URLs | ODbL data; OSMF tile usage policy allows light use with attribution, forbids heavy use | "© OpenStreetMap contributors" | per provider | **in use** (private, low-volume use; owner decision 8) |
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
- 2026-12-19 · Meta/WRI canopy height: AWS Open Data registry page `registry.opendata.aws/dataforgood-fb-forests`:
  license CC BY 4.0; credit Meta and WRI, 2024, with access date; source imagery © 2016 Maxar. Tiles are
  EPSG:3857, ~1.19 m, uint8 metres, 65,536-px strips with deflate compression. Used to derive % canopy cover.
- 2026-12-19 · USGS 3DEP 1/3 arc-second: TNM Access API lists `USGS_13_n41w112` (current) covering the
  Central Wasatch; files are cloud-optimised GeoTIFFs (512-px tiles, overviews) on `prd-tnm`.
- 2026-12-19 · NRCan CanElevation: AWS Open Data registry `registry.opendata.aws/canelevation-dem` and open.canada.ca
  record for MRDEM: Open Government Licence - Canada; MRDEM-30 is one national COG (EPSG:3979, 30 m, nodata
  -32767) and covers the whole Whistler box. HRDEM 2 m mosaic (STAC `hrdem-mosaic-2m`) covers ~11% of it.
- 2026-12-19 · swisstopo: "Terms of use for free geodata and geoservices" (swisstopo.admin.ch/en/conditions-geodata):
  use, distribution, processing and commercial use allowed; source reference mandatory, with swissALTI products'
  exact wording in their documentation. STAC lists tiles per acquisition year (2019, 2021, ...); the pipeline uses
  the latest year per tile.
- 2026-12-19 · Meta/WRI canopy: zoom-9 tiles exist for Vail, Whistler and Zermatt (HTTP 200).
- 2026-12-18 · CNFAIC mapping page: ATES web map "created using an automated computer based approach";
  site footer "All rights reserved".
