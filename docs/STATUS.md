# Status and handoff

Last updated 2026-12-24. Read this first, then SPEC.md, docs/REGIONS.md, docs/DATA_SOURCES.md and docs/decisions/.

## Where things are

- Milestone 1 (setup): done. Milestone 2 (region research): done, see docs/REGIONS.md.
- Milestone 3 (terrain pipeline): done. 3DEP + Meta canopy ingestion, slope/aspect/curvature with tiled
  processing, slope-angle and exposure tiles, manifest, MapLibre viewer (`web/terrain-viewer/`).
  Working region: Central Wasatch (owner decision 4 still to confirm; change `pipeline/regions/*.toml`).
- Milestone 4 (exposure classification): done. Own model (decision 0004), parameters in
  `pipeline/params/ates_v1.json`. Agreement with the OSF expert maps: 81.9% Bow Summit, 69-70% Connaught
  (in-sample), 62-68% on a held-out site (docs/RESULTS.md).
- Ski-resort regions (2026-12-19, owner request): Vail, Whistler and Zermatt build tiles alongside the
  Central Wasatch; the viewer has a region picker and a per-region forecast link. Data and gaps per
  region in docs/REGIONS.md ("Ski-resort regions").
- 3D explorer (2026-12-19, owner request): the viewer shows the terrain in 3D, outlines and lists
  complex/extreme slope faces (ATES 3-4) with fly-to, and inspects any clicked spot. New pipeline
  products per region: `terrain/`, `inspect/`, `zones.geojson` (docs/DESIGN.md). Regions built before
  this change need a re-run to get them; the viewer falls back to 2D without them.
- Launchable prototype (2026-12-19, owner request): `tools/build_prototype.py` packs built regions and the
  viewer into `dist/prototype/` (README). A hosted copy with all four regions exists as a private Claude
  artifact.
- Look (owner, 2026-12-19): black background, ATES as a thermal ramp (blue, yellow, orange, red), no blank
  areas (DEM gaps filled from Tilezen tiles, flagged), Times New Roman editorial home page.
- Look (owner, 2026-12-20): the 3D terrain stops where each region's data ends (no surrounding
  context terrain); class edges drawn as smooth curves, not pixel steps; OpenStreetMap place names,
  ski lifts and runs on the map, and the click popup names the nearest landmark and lift. Runs are
  dotted white, not piste colours, because blue/red/orange already mean ATES classes.
- Milestone 5 (conditions hub, 2026-12-23): built, except observations. `conditions_ingest` refreshes official
  forecasts, snow stations and weather for all four regions into `conditions/`; `web/conditions/` shows them, and
  the home page and explorer show the official rating. See docs/DESIGN.md and decision 0005.
  Observations are links to the publishers only: no source found so far clearly allows collection.
- Milestone 6 (tour planner, 2026-12-24): built, in the 3D explorer for all four regions. Draw or import a line; see
  its profile, climb, steep parts, ATES classes and a Munter time estimate; save it in the browser; export GPX.
  See docs/DESIGN.md and decision 0006.
- Milestone 7 (wind loading, 2026-12-24): built, in the 3D explorer for all four regions. Shades sheltered slopes for a
  forecast, measured or chosen wind, hour by hour. Not validated. See docs/DESIGN.md and decision 0007.
- Milestone 12 (polish, 2026-12-24): README with demo, diagram and results; empty `api/` package removed; package
  renamed from the old working name to `aspect`.
- **The build is concluded** (owner, 2026-12-24). Not built: 8 (trip report search), 10 (observation reporting) and
  11 (deployment and monitoring); 9 (offline app) was removed earlier.

## Owner decisions (override SPEC.md where they conflict)

1. **Name:** Aspect (decision 0002). Known overlap with the "Aspect Avy" app.
2. **Repos:** new public repo reyenpatel/aspect. reyenpatel/Prediction-Desk is a separate project; leave it untouched.
3. **No outreach to organizations.** Use only publicly available online data. No partner center, no emailed
   permission requests. (Affects Safety principle 6 expert review and Feature 7; see open items.)
4. **Regions** (2026-12-23): there is no main region. Central Wasatch, Vail, Whistler and Zermatt are equally
   important; features should cover all four, or say plainly what a region lacks.
5. **Validation (decision 0003):** validate against the published expert consensus maps for Bow Summit and
   Connaught Creek, Canada (OSF zxjw5). If our model agrees well there, **for project purposes we assume the
   same accuracy holds in our US region**, stated as an assumption wherever the numbers appear.
6. **Network:** the "Fall Line (backcountry data)" cloud environment has unrestricted network access. Don't ask
   the owner for per-host approvals.
7. **Official forecast text** that contains "safe" (e.g. avalanche.org's Low-danger advice) is shown verbatim;
   the safety lint applies only to text we write. Pending the owner's confirmation (docs/SAFETY.md).
8. **Private use, not production** (2026-12-19). Build for the owner's own use; production-only concerns
   (e.g. a commercial base-map provider for heavy traffic) are out of scope. openstreetmap.org tiles stay.
9. **Show avalanche.org forecasts** (2026-12-23), although the site publishes no terms of use.
10. **No offline app** (2026-12-23): SPEC.md milestone 9 and Feature 6 are dropped, and with them the offline
    parts of other features. Later milestones keep their numbers.

## How to resume in a new session

```bash
uv sync
uv run pytest
uv run python -m terrain_pipeline.osf_validation   # re-downloads the OSF validation data into data/ (~210 MB)
uv run python -m terrain_pipeline.osf_experiment --canopy meta --params pipeline/params/ates_v1.json
uv run python -m terrain_pipeline.run              # Central Wasatch rasters + tiles (~2 min)
uv run python -m terrain_pipeline.run --region pipeline/regions/vail.toml   # also whistler, zermatt
uv run python -m terrain_pipeline.wind --region pipeline/regions/vail.toml  # wind layer only, on a built region
uv run python -m conditions_ingest.run --serve     # refresh conditions on schedule and serve the repo;
                                                   # open /web/conditions/ or /web/terrain-viewer/?tiles=/tiles/vail#plan (or #wind)
```

## Open items

- Exposure thresholds were fitted on the only two expert-mapped sites; held-out agreement is 62-68%. More
  expert maps (or the owner's own field checks in the Wasatch) would be the next accuracy step.
- Terrain-trap flags are computed but not displayed or validated.

- Observations: CAIC and Avalanche Canada forbid collection; the Utah Avalanche Center's terms are unclear
  (docs/DATA_SOURCES.md). Owner to decide whether to list Utah's.
- Wind loading is unchecked against real snow; the owner's own observations after windy days would be a start.
- Tour time estimates are unchecked: recorded tours (GPX with times) would allow a comparison.
- No wind readings in the Wasatch, Vail or Whistler: the open station networks there have no working wind sensor.
- Avalanche Canada's terms forbid reproduction without written consent, so its forecasts are not used.
- Safety principle 6 (expert review before launch) conflicts with "no outreach": the product must not be
  promoted publicly until the owner resolves this.
- Feature 7 (observation reporting) stays behind a feature flag with test data only.
- GitHub CLI token in the cloud container was invalid; the owner creates repos manually.
