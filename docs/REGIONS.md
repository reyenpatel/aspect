# Region research (milestone 2)

Date: 2026-12-18. Goal: pick one launch region. Each criterion is either **measured** (with the query used) or
marked **judgment**.

## Candidates

Four areas, each about 25 km across around a popular backcountry corridor:

| | Turnagain Pass, AK | Central Wasatch, UT | Snoqualmie Pass, WA | Berthoud/Loveland Passes, CO |
|---|---|---|---|---|
| Center (lat, lon) | 60.79, −149.12 | 40.60, −111.65 | 47.42, −121.41 | 39.75, −105.83 |
| Avalanche center | CNFAIC | UAC | NWAC | CAIC |

## Criteria

| Criterion | Turnagain Pass | Central Wasatch | Snoqualmie Pass | Berthoud/Loveland |
|---|---|---|---|---|
| **Official forecast feed** (measured: `api.avalanche.org/v2/public/products/map-layer`, 2026-12-18) | 4 named CNFAIC zones with direct forecast links | 9 named UAC zones (Salt Lake zone covers the Cottonwoods), direct links | 10 named NWAC zones (Snoqualmie Pass zone), direct links | 10 CAIC zones, **all labeled "CAIC zone" and linked to CAIC's home page**: zone-level text would need CAIC's own system (terms not yet checked) |
| **SNOTEL density** (measured: NRCS AWDB stations, active, great-circle distance from center) | 3 within 25 km / 6 within 50 km | **9 / 20** | 6 / 17 | 8 / 18 |
| **Elevation data** (measured: USGS TNM Access API, bbox query) | No 3DEP 1 m; Alaska IfSAR **5 m** (2016–17); state DGGS lidar of Turnagain Pass (2018, snow-free; license not yet verified) | **3DEP 1 m lidar** (33 tiles in bbox, 2020–21 acquisitions) | 3DEP 1 m lidar (12 tiles, 2019 Eastern Cascades project) | 3DEP 1 m lidar (41 tiles, 2020 DRCOG project) |
| **Forest cover** (measured: MRLC tree canopy page) | **Not covered**: USFS Tree Canopy Cover includes Southeastern Alaska, not Southcentral | Covered (CONUS, annual 1985–2025) | Covered | Covered |
| **Popularity** (judgment) | Alaska's most-used road-accessible zone; small population | Among the busiest US backcountry areas, next to a metro of ~1.2M | Busiest Seattle-area corridor | Busy Front Range corridor, next to Denver |
| **Expert-made exposure (ATES) maps for validation** (searched 2026-12-18) | CNFAIC publishes an ATES web map, but its own page says it is **automated** ("created using an automated computer based approach"); site is "All rights reserved" | None public found | None public found (onX layer only, proprietary) | None public found (onX layer only, proprietary; a guidebook publisher's map exists) |

## Validation problem (affects every region)

The spec asks to validate terrain classification against **expert-made** exposure maps in the chosen
region. As of 2026-12-18 I found **none that is both expert-made and publicly licensed in the US**:

- onX Backcountry's ATES layer is reviewed with local avalanche centers (one was ground-truthed with
  Crested Butte Avalanche Center's lead forecaster), but it is proprietary.
- CNFAIC's map and Avalanche Canada's web map are automated (AutoATES-style), so agreement with them measures
  agreement with another model, not with experts. No license found for Avalanche Canada's KMZ downloads.
- Parks Canada publishes expert ATES ratings of popular *routes* (not cell-level maps) for the mountain
  national parks; license not yet checked.

Options for milestone 4:

1. **Partner-labeled sample (recommended).** Ask the chosen region's avalanche center or a certified avalanche
   educator to rate a stratified sample of cells or small polygons (for example 300–500 across a few
   drainages). This is the only true expert ground truth available, and it fits the spec's expert-review
   requirement (principle 6) and the partner needed for feature 7.
2. **Component validation** that needs no ATES map: computed slope angles against lidar at several
   resolutions (already in the spec), and runout approximation against mapped avalanche paths where
   highway agencies publish them (to be verified per region).
3. **Model agreement, clearly labeled**: compare to CNFAIC's automated map (Turnagain) or onX's layer, only
   with written permission, and never call it expert validation.
4. **Validate in Canada** against Parks Canada expert route ratings, if their license allows. The validation
   area would then differ from the product region.

## Ranking

1. **Central Wasatch, UT.** Best station density, 1 m lidar, forest data, named UAC zones in the
   aggregated feed, and a very large user base. Weakness: no public expert ATES map, so it needs option 1.
2. **Snoqualmie Pass, WA.** 1 m lidar, forest data, named NWAC zones, large user base. Fewer SNOTEL sites
   nearby. Same validation gap.
3. **Berthoud/Loveland, CO.** Strong data, but the aggregated feed has no zone-level CAIC forecast, so
   Colorado needs a second forecast integration before principle 1 can be met.
4. **Turnagain Pass, AK.** The only US area with a public ATES map, but that map is automated, forest
   canopy data is missing, and elevation is 5 m unless the state lidar's license allows use.

**Stop: waiting for Reyen's region choice and validation approach.**

## Ski-resort regions (added 2026-12-19)

The owner asked for regions around major ski resorts in addition to the backcountry pick. Each builds
slope-angle and exposure tiles with the same model and parameters (`pipeline/params/ates_v1.json`).
Configs: `pipeline/regions/{vail,whistler,zermatt}.toml`.

| | Vail, CO | Whistler, BC | Zermatt, CH |
|---|---|---|---|
| Area | Vail Mountain, East Vail, Vail Pass, Gore Range foothills | Whistler, Blackcomb, Spearhead Range, Fitzsimmons valley | Matterhorn ski paradise, Gornergrat, Rothorn, glaciers below Monte Rosa |
| Grid | UTM 13N, 10 m | UTM 10N, 10 m | LV95 (EPSG:2056), 10 m |
| Elevation | USGS 3DEP 1/3" (~10 m), same as the Wasatch | NRCan MRDEM-30 (**30 m**, interpolated to 10 m) | swisstopo swissALTI3D 2 m, averaged to 10 m (best of the four) |
| Forest | Meta/WRI canopy height | same | same |
| Forecast (link only) | CAIC | Avalanche Canada, Sea to Sky | SLF avalanche bulletin |

Gaps, per region:

- **All three:** inside ski-area boundaries, terrain is avalanche-controlled while the resort is open; the
  layer rates terrain as uncontrolled, and each region's limitations say so. Forecasts are links only;
  no forecast content is ingested (that is milestone 5, and CAIC/SLF terms are not yet checked;
  Avalanche Canada forbids reproduction).
- **Whistler:** the only complete open DEM found is 30 m. NRCan's 2 m HRDEM covers ~11% of the box (valley
  floor). LidarBC may have alpine lidar, but no scriptable tile index was found; that is the next step for
  sharper slopes. Whether an openly licensed expert ATES map covers Whistler (useful for validation) is
  not yet checked.
- **Zermatt:** swissALTI3D stops at the Swiss border, so the Italian side of the ridge (Cervinia) is no
  data. Glaciers (crevasses, seracs) are not modelled.
- **Vail:** same data quality as the Central Wasatch.
