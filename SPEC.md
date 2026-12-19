# Backcountry Ski Platform Spec for Claude Code

Dec 18, 2026 · @reyen

> Saved verbatim from the owner's message on 2026-12-18. The product has since been renamed **Aspect**
> (docs/decisions/0002-name.md). Later owner decisions that change this spec are listed in
> docs/STATUS.md under "Owner decisions"; where they conflict, the owner's later decision wins.

To use: export this doc as Markdown, save it as SPEC.md in an empty repo, open Claude Code there, and type
"Read SPEC.md and follow the Start now section."

## Project summary

You are building a portfolio project for me, a first-year CS + Math student at UIUC, aimed at big tech and
startup SWE internships. It is a backcountry ski planning platform that brings together what backcountry
skiers currently check across many sites:

1. Avalanche terrain mapping from elevation and forest data
2. A tour planner with route profiles, slope angles, exposure, and time estimates
3. A wind-loading visualizer
4. A conditions hub for official forecasts, snow-station data, weather, and observations
5. Trip report search across public reports and observations
6. An offline-first mobile app for areas without cell service
7. An observation reporting tool for avalanche centers (built with a partner center)

The engineering goals are large-scale geospatial data processing, reliable real-time data ingestion, search,
a fast map interface, and offline sync, with measured accuracy and real users. Working name: Fall Line.
Suggest a better one, and check it isn't an existing product's name.

## My background

- Strong: Python, TypeScript/React, full-stack apps, ML and computer vision research, a C++ systems project.
- New to me: geospatial data (rasters, projections, tiling), map rendering, search engines, mobile development.
- I'm a backcountry skier, so I can judge whether the product is actually useful.
- Machine: MacBook Pro (M5 Pro).

## How we work

1. Build mode. You may implement the project; I'll learn it afterward through the walkthrough in Start now.
2. Plan before each milestone, then proceed unless I object.
3. Safety principles override everything else (see next section). If a feature conflicts with them, stop and ask me.
4. Small, working steps; every step builds and passes tests.
5. Never fabricate numbers. Metrics come from real runs; otherwise "TBD."
6. Respect data terms. Before using any data source, record its license and terms in docs/DATA_SOURCES.md, and
   ask me if they're unclear.
7. No surprise dependencies; ask before adding anything major.
8. Keep docs current, with a decision record for each major choice.

## Git and GitHub

1. Before the first commit, check that git config user.name and user.email are set and the email is verified
   on my GitHub account. If not, stop and ask.
2. Create a new public repo on my own GitHub account with main as the default branch.
3. Small Conventional Commits; push to origin main after every session and milestone.
4. Never force-push or rewrite pushed history unless I ask.
5. Run tests before every push.
6. No AI attribution: no Co-Authored-By: Claude trailer, "Generated with Claude Code" line, or any other AI
   co-authorship marker in commits, pull requests, code comments, or docs.
7. Never commit secrets (API keys go in a git-ignored .env with a .env.example), and never commit large data
   files; use download scripts and object storage instead.

## Safety principles

People make life-or-death decisions in avalanche terrain. The product supports planning; it never tells anyone
that terrain or conditions are safe.

1. Official forecasts are the authority. Show the regional avalanche center's forecast exactly as published,
   with a link to the source, prominently on every planning screen. Never rephrase, summarize with an LLM,
   recompute, or override a danger rating.
2. No "safe" or "go" outputs. No green-light scores, go/no-go recommendations, or wording like "safe route."
   Terrain maps describe terrain characteristics (slope angle, exposure class), not risk on a given day.
3. Clear limits on every derived layer. Each terrain or wind layer shows its data source, resolution, date, and
   known limitations (e.g., elevation data misses small terrain features; wind loading is an approximation).
   Coverage gaps are shown as "no data," never guessed.
4. Stale data is labeled. Every forecast, observation, and snow-station reading shows its timestamp; anything
   older than a set threshold is visibly flagged.
5. Education links. Point users to avalanche education courses and the avalanche center's resources; state
   that the tool is not a substitute for training, a partner, rescue gear, or professional judgment.
6. Expert review before public launch. I will ask an avalanche educator or forecaster to review the terrain
   layers and wording before promoting the product. Build a feedback channel for reporting map errors.
7. Privacy. User routes, locations, and observations are private by default; public sharing is opt-in.

## Data sources and region scope

Start with one region, then expand. Before building, research and propose 2–3 candidate US regions (e.g., in
Colorado, Utah, or Washington) and rank them by: availability of an official avalanche forecast feed,
snow-station density, high-resolution elevation data, popularity with backcountry skiers, and whether
expert-made avalanche terrain exposure maps exist there for validating Feature 1. Stop for my choice.

Candidate sources (verify each one's current access method, license, and terms before use):

| Data | Candidate source |
|---|---|
| Elevation | USGS 3D Elevation Program (3DEP) digital elevation models |
| Forest cover | National land cover / tree canopy datasets |
| Avalanche forecasts | Regional avalanche centers and any official aggregated feed they publish; link back to the source |
| Snow stations | NRCS SNOTEL network |
| Weather and wind forecasts | National Weather Service API and gridded forecast data |
| Trip reports and observations | Avalanche center public observations and trip-report sites, only where terms or permission allow; plus reports submitted by my own users |
| Base maps | Open map data and tile styles with compatible licenses |

Rules:

- Record every source, license, attribution requirement, and refresh schedule in docs/DATA_SOURCES.md.
- Respect robots.txt, rate limits, and terms; prefer official APIs and feeds. If a site's terms don't allow
  collection, skip it or ask for permission.
- Show required attributions in the app.

## Core features

### 1. Avalanche terrain mapping

- Compute slope angle, aspect, curvature, and elevation bands from elevation data, processed in tiles so whole
  mountain ranges fit in memory.
- Slope-angle shading with standard bands (e.g., under 30°, 30–35°, 35–40°, 40–45°, over 45°).
- Detect terrain traps (gullies, cliffs, terrain that funnels debris) and approximate runout zones below steep slopes.
- Classify terrain into avalanche terrain exposure classes (simple / challenging / complex), following
  published automated-classification research, with forest density as an input.
- Validate against expert-made exposure maps in the chosen region and report agreement (see Evaluation).
- Output map tiles at multiple zoom levels, generated by a reproducible pipeline.

### 2. Tour planner

- Draw a route on the map, or import a GPX file.
- Show an elevation profile, distance, total climb and descent, and the slope angles and exposure classes the
  route crosses, highlighting segments steeper than a user-chosen threshold.
- Estimate travel time with a standard ski-touring time formula, adjustable for fitness and conditions.
- Export GPX for GPS watches and phones; save and share routes (private by default).

### 3. Wind-loading visualizer

- Combine forecast wind direction and speed with slope aspect and terrain shape to highlight lee slopes that
  are likely receiving wind-transported snow.
- Animate over the forecast period, alongside recent observed wind from snow stations.
- Label it clearly as an approximation, and show the official forecast's wind-related avalanche problems alongside it.

### 4. Conditions hub

- Official avalanche forecast for the zone, displayed as published, with source link and timestamp.
- Snow-station data with charts: snow depth, 24/48/72-hour new snow, temperature, wind.
- Weather forecast for the selected point and elevation.
- Recent observations on the map, filterable by date, aspect, and elevation.
- Ingestion jobs that refresh on schedule, retry on failure, and flag stale data.

## Extended features

### 5. Trip report search

- Ingest public trip reports and observations only from sources whose terms allow it (or with permission),
  plus reports my users submit.
- Extract structured fields with NLP: location (matched to named peaks and zones), date, aspect, elevation,
  snow conditions, and avalanche activity. Keep the original text and a link to the source.
- Hybrid search: keyword relevance (BM25) plus semantic embeddings, filterable by map area, date range, aspect,
  and elevation. Results appear on the map.
- Freshness ranking, so recent reports appear first by default.
- Measure extraction accuracy and search quality (see Evaluation).

### 6. Offline-first mobile app

- Download a map region (base map, slope shading, exposure classes), saved routes, and the latest forecast for offline use.
- GPS position on the map with no cell service; record tracks.
- Queue observations and edits offline and sync when back online, with conflict handling.
- Battery-conscious location tracking; clear display of when offline data was last updated.

### 7. Observation reporting for avalanche centers

- Built only with a partner avalanche center's input; until then, build it behind a feature flag and demo it with test data.
- Fast structured reports (avalanche activity, cracking, collapsing, snowpack test results, photos, location),
  designed with the center's existing observation format in mind.
- Works offline (shares Feature 6's sync).
- Review queue and export for forecasters; user reports only appear publicly if the partner wants that.

## Tech stack

Suggested; propose alternatives with reasons.

| Layer | Choice |
|---|---|
| Terrain processing | Python with GDAL, rasterio, NumPy; heavy kernels vectorized or in compiled code where profiling shows it matters |
| Tiles | Raster and vector tiles generated by the pipeline, served as static files (e.g., PMTiles) from object storage behind a CDN |
| Database | PostgreSQL with PostGIS (routes, observations, zones) and pgvector (search embeddings) |
| Search | Postgres full-text search plus pgvector to start; move to a dedicated search engine only if benchmarks show the need |
| Backend | FastAPI (Python) or Go; a separate scheduled ingestion service with retries |
| Web frontend | Next.js (TypeScript) with MapLibre GL |
| Mobile | React Native (Expo) with offline map tiles and a local database for sync |
| Infra | Docker, a managed cloud host, object storage, CI/CD with GitHub Actions, basic monitoring and alerting on ingestion jobs |

## Architecture

```
Offline pipeline (batch)
  elevation + forest data ──> terrain analysis ──> exposure classes ──> map tiles ──> object storage / CDN

Ingestion (scheduled)
  forecasts, snow stations, weather, trip reports ──> validate + timestamp ──> PostGIS / search index

Serving
  web app + mobile app ──> API ──> PostGIS, search, route analysis (profile, slope, exposure, time)
                                 └──> static tiles from the CDN

Mobile offline
  downloaded regions + local database ──> sync queue ──> API when back online
```

Keep terrain processing separate from serving: the app only reads finished tiles. Every pipeline run is
reproducible from config and records its data versions.

## Evaluation and metrics

Record every result in docs/RESULTS.md with method, data, and sample size.

| Area | Metric | How it's measured |
|---|---|---|
| Terrain classification | Agreement with expert exposure maps | Per-cell accuracy, per-class precision and recall, and a confusion matrix in the validation area; error maps showing where they disagree |
| Slope angles | Accuracy vs. resolution | Compare computed slopes at different elevation resolutions; document how resolution changes results |
| Pipeline | Scale and speed | Area processed (km²), processing time, tile count and storage size |
| Map performance | Speed | Tile load time and frame rate on mid-range phones and laptops |
| Tour planner | Time estimates | Compare estimated vs. actual times on recorded tours (my own and opted-in users') |
| Ingestion | Reliability | Uptime, data freshness, failed runs caught by alerts |
| Trip report extraction | Accuracy | Precision and recall of extracted fields on a hand-labeled sample |
| Search | Relevance | Hand-judged relevance of the top 10 results for 50 realistic queries (e.g., NDCG), keyword vs. hybrid |
| Offline sync | Correctness | Conflict and data-loss tests; time to sync after reconnecting |
| Adoption | Users | Active users, routes planned, regions downloaded, reports submitted, feedback ratings |

## Testing requirements

- Terrain math: slope and aspect on synthetic surfaces with known answers (planes, cones, ridges); tile-boundary
  tests so values don't break at tile edges; projection and units tests.
- Classification: regression tests on fixed sample areas so pipeline changes can't silently alter results.
- Tour planner: profiles, distances, and time estimates on hand-checked routes; GPX import/export round-trips.
- Ingestion: parsers tested against recorded responses, including malformed data, outages, and timezone edge
  cases; staleness flags.
- Safety checks: automated tests that every planning screen shows the official forecast link and timestamp,
  and that no UI text includes forbidden words like "safe" or "go" for routes.
- Search: a fixed evaluation set run in CI to catch relevance regressions.
- Offline sync: tests for conflicts, interrupted syncs, and long offline periods.
- End-to-end: browser tests (Playwright) for planning a route and viewing conditions; mobile tests for offline download and sync.

## Milestones

Each ends with passing tests, a commit, and a push. Milestones 1–7 form a complete, demo-ready web product.

- [ ] 1. Setup: repo, packaging, CI, lint, type checks, docs/DATA_SOURCES.md.
- [ ] 2. Region research: candidate regions ranked; stop for my choice.
- [ ] 3. Terrain pipeline: elevation and forest ingestion, slope/aspect/curvature, slope-angle tiles, map viewer.
- [ ] 4. Exposure classification: terrain traps, runout approximation, exposure classes, validation against expert maps.
- [ ] 5. Conditions hub: forecast, snow-station, weather, and observation ingestion with scheduling, retries, and staleness flags.
- [ ] 6. Tour planner: route drawing, GPX, profiles, slope and exposure along the route, time estimates, saving and sharing.
- [ ] 7. Wind-loading visualizer with clear labeling.
- [ ] 8. Trip report search: permitted ingestion, NLP extraction, hybrid search, map results, evaluation set.
- [ ] 9. Offline-first mobile app: region downloads, GPS, track recording, offline queue and sync.
- [ ] 10. Observation reporting: feature-flagged, offline-capable, forecaster review and export.
- [ ] 11. Deployment and monitoring: production hosting, CDN tiles, ingestion alerts, analytics (privacy-respecting), feedback channel.
- [ ] 12. Polish: README with demo GIF, architecture diagram, results tables, and final review.

## Repository layout

Suggested; adjust if you have a better structure.

```
fall-line/
  pipeline/        # terrain processing, classification, tile generation
  ingestion/       # forecasts, snow stations, weather, trip reports
  api/             # backend service
  web/             # Next.js + MapLibre app
  mobile/          # React Native (Expo) app
  search/          # extraction, indexing, evaluation set
  infra/           # Docker, deployment, monitoring
  tests/           # cross-cutting and end-to-end tests
  docs/
    DESIGN.md
    DATA_SOURCES.md
    RESULTS.md
    SAFETY.md
    decisions/
  .env.example
  .github/workflows/ci.yml
```

## Documentation deliverables

- README.md: summary, demo GIF, architecture diagram, headline results (real numbers only), and how to run the
  pipeline, web app, and mobile app.
- docs/DESIGN.md: terrain algorithms, classification method, tiling, ingestion, search, offline sync, and known limitations.
- docs/SAFETY.md: the safety principles, how the product enforces them, and the expert review status.
- docs/DATA_SOURCES.md and docs/RESULTS.md as described above.

## Definition of done

- All tests pass locally and in CI.
- Milestones 1–7 are deployed and usable on the web for the chosen region.
- Terrain classification is validated against expert maps, with results published in RESULTS.md.
- Every data source is documented with its license, and every number came from a real run.
- Safety principles are enforced by tests and reviewed by me before launch.

## Start now

1. Summarize this spec back to me in 5–10 bullet points.
2. List questions or suggested changes.
3. Build milestones 1–2, then stop for my region choice.
4. Continue through the milestones in order, pushing after each.
5. When the build is done, run a concept walkthrough with me, one milestone at a time, with 3–5
   interview-style questions each. Cover at least: computing slope and aspect from elevation grids, map
   projections and tiling, how the exposure classification works and its limits, ingestion reliability, BM25
   vs. embedding search, offline sync and conflicts, and how I'd scale the system to all of North America.
