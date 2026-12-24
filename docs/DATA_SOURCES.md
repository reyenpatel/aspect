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
| Avalanche forecasts and field reports (Colorado) | CAIC (`avalanche.state.co.us`) | own website | terms of use: "Use of computerized \"robots\" or \"data mining\" ... is prohibited"; no reproduction without written permission | link only | daily (season) | **link only**; its danger rating is shown from the avalanche.org feed, never fetched from CAIC |
| Avalanche forecasts (Canada) | Avalanche Canada (`avalanche.ca`) | website / API | "may not be reproduced or copied without prior written consent" | link only | daily (season) | **link only** (Whistler viewer banner); content rejected per terms (2026-12-19) |
| Avalanche forecasts (Switzerland) | WSL Institute for Snow and Avalanche Research SLF | CAAML JSON `aws.slf.ch/api/bulletin/caaml/en/json`, no account | **CC BY 4.0**; must not overload the service | "WSL Institute for Snow and Avalanche Research SLF", linked to www.slf.ch | hourly check; published once or twice daily | **in use** (Zermatt, warning region CH-4222), verified 2026-12-23 |
| Avalanche forecasts (US) | Regional centers via avalanche.org public API | `api.avalanche.org/v2/public/products/map-layer` (one download per refresh, 10 s spacing) | **no terms page found**; robots.txt allows all with `Crawl-delay: 10` | link to each center's forecast (`link` field) | hourly check | **in use** (Wasatch, Vail), on the owner's decision of 2026-12-23 |
| Snow stations (US) | NRCS SNOTEL (AWDB REST API) | `wcc.sc.egov.usda.gov/awdbRestApi/services/v1`, no key | USDA data, normally public domain (statement not found at the source) | "USDA Natural Resources Conservation Service, SNOTEL" | hourly | **in use** (Wasatch, Vail), 2026-12-23; no wind sensors at these stations |
| Snow stations (Switzerland) | SLF IMIS stations and observer study plots | `measurement-api.slf.ch/public/api`, no account | **CC BY 4.0** | as SLF above | hourly (stations every 30 min, observers daily) | **in use** (Zermatt), verified 2026-12-23; raw, uncorrected |
| Snow stations (BC) | Province of BC automated snow weather stations | CSV per variable, `env.gov.bc.ca/wsd/data_searches/snow/asws/data/{SD,TA}.csv` | **Open Government Licence - British Columbia** (BC Data Catalogue) | "Contains information licensed under the Open Government Licence - British Columbia" | hourly | **in use** (Whistler), verified 2026-12-23; nearest stations are 4 and 28 km outside the map, below the alpine |
| Weather / wind (US) | National Weather Service API | `api.weather.gov` points, grid data and text forecast (User-Agent from `.env`) | public domain; must not claim as own, imply NWS endorsement, or present modified content as NWS's | "NOAA National Weather Service" | every 2 h | **in use** (Wasatch, Vail) |
| Weather / wind (elsewhere) | MET Norway Locationforecast 2.0 | `api.met.no`, exact elevation as a parameter, no account | **CC BY 4.0** (and NLOD 2.0); asks clients to identify themselves (`CONTACT_USER_AGENT`) | "MET Norway" | every 2 h | **in use** (Whistler, Zermatt), 2026-12-23. Open-Meteo was tried first: shared cloud addresses hit its daily limit |
| Observations (Utah) | Utah Avalanche Center observations page | website; its forecast API needs a token | **no terms found**; robots.txt allows the page (`Crawl-delay: 10`); reports carry observers' names | link | — | **link only** until the owner decides |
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
- 2026-12-23 · SLF data service page (slf.ch/en/services-and-products/slf-data-service): "The data is subject to the
  licence CC BY 4.0"; visible reference to the source required, as a link in digital products; covers live
  bulletin, IMIS and observer data. DOI 10.16904/envidat.406 (IMIS) and .408 (observers) for publications.
- 2026-12-23 · CAIC terms of use (avalanche.state.co.us/terms-use): robots and data mining prohibited; reproduction
  needs written permission. CAIC's public API is therefore not used.
- 2026-12-23 · Avalanche Canada terms re-read, unchanged: no reproduction without written consent.
- 2026-12-23 · BC Data Catalogue, "Current Season Automated Snow Weather Station Data": Open Government Licence -
  British Columbia.

## Methods

- **Terrain shelter from wind** (`Sx`, `Sb`): Winstral, Elder & Davis (2002), *Spatial Snow Modeling of
  Wind-Redistributed Snow Using Terrain-Based Parameters*, Journal of Hydrometeorology; Winstral & Marks (2002),
  Hydrological Processes. Local and outlying distances of 100 and 1,000 m, and their finding that the parameters work
  on 10-30 m grids, were read in search excerpts of later papers citing them (2026-12-24), not in the originals.
- **Snow transport by wind**: growth with about the fourth power of the 10 m wind speed (Pomeroy's blowing-snow model)
  and a stop below about 15 mph / 24 km/h (Tabler 2003, *Controlling Blowing and Drifting Snow with Snow Fences and Road
  Design*); Li & Pomeroy (1997) give about 7.5 m/s (27 km/h) for fresh snow. Also from search excerpts, 2026-12-24.

- **Munter method** (tour planner time estimate): a published rule of thumb, not a dataset. Formula, the uphill
  rate (4) and the ski descent rate (10) are from [Backcountry Access](https://backcountryaccess.com/en-cz/blog/p/how-to-calculate-backcountry-touring-time-based-distance-elevation-gain)
  (read 2026-12-24). The rate for gentle ground (6) is the one commonly quoted for flat travel on foot; it was
  seen only in search excerpts, not read at a source.
