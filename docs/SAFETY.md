# Safety

People make life-or-death decisions in avalanche terrain. This product supports planning. It never tells
anyone that terrain or conditions are safe. **These principles override every other requirement**; if a
feature conflicts with them, work stops until the owner decides.

| # | Principle | How it is enforced | Status |
|---|---|---|---|
| 1 | Official forecasts are the authority: shown exactly as published, with source link and timestamp, prominently on every planning screen. Never rephrased, summarized by an LLM, recomputed or overridden. | The rating, advice text, validity and source link are copied unchanged by `conditions_ingest` and shown on the home page, the 3D explorer, its tour planner and wind view, and the conditions page (`tests/test_conditions_ui.py`). Several zones are listed, never merged. Expired forecasts are struck through. | **enforced** (milestone 5) |
| 2 | No "safe" or "go" outputs: no green-light scores, no go/no-go, no "safe route". Terrain layers describe terrain, not daily risk. | `tools/safety_lint.py` fails CI on forbidden wording in `web/` (tested in `tests/test_safety_lint.py`). | **enforced from milestone 1** |
| 3 | Every derived layer shows its source, resolution, date and known limitations; coverage gaps render as "no data", never guessed. | The pipeline writes source, resolution, date, method and limitations for every layer into the tile manifest; the viewer refuses layers without them and renders in-area gaps as grey "no data" (milestone 3). | **enforced in the terrain viewer** and the wind view, which is not offered without them |
| 4 | Stale data is labeled: every forecast, observation and station reading shows its timestamp; anything older than its threshold is flagged. | Every reading and forecast keeps its own time. The page judges age when viewed: stations 6 h (manual readings 30 h), weather 18 h, forecasts by their published expiry. A failed refresh keeps the old data and says so. | **enforced** (milestone 5) |
| 5 | Education links; the tool is not a substitute for training, a partner, rescue gear or professional judgment. | Shown on every page: the notice on the home page, the panel in the explorer, the footer of the conditions page (`tests/test_conditions_ui.py`). | **enforced** |
| 6 | Expert review before public launch; feedback channel for map errors. | Launch checklist in this file; a "report a map error" link would come with public hosting (milestone 11, not built). | not started; the project is private |
| 7 | Privacy: routes, locations and observations are private by default; sharing is opt-in. | Tours are stored only in the browser and never uploaded; sharing means exporting a GPX file (`tests/test_tour.py` checks the planner sends nothing). | **enforced** (milestone 6) |

## Forbidden wording (principle 2)

The lint rejects, case-insensitively: *safe / safer / safest / safely / unsafe / safety score*, *go/no-go*,
*no-go*, *green light*, *good/OK/clear to go/ski*, *all clear*, *risk-free / no avalanche risk*,
*go … route/slope/terrain/line*, and *recommended route/line*. "Unsafe" is included because labeling some
terrain unsafe implies the rest is safe.

A line that *negates* the claim (a disclaimer) can carry `safety-lint: allow` with a reason; CI prints
every allowed line so reviewers see each exception.

## Official text that contains forbidden words

Official forecasts can themselves use words the lint forbids. For example, avalanche.org's Low-danger travel
advice reads "Generally safe avalanche conditions." Principle 1 (show exactly as published) takes precedence
for official text: it is displayed **verbatim, attributed and linked**, never edited. The lint covers text
*we* write, not fetched official content. **Owner review requested** on this interpretation.

## Expert review

Status: **not started.** An avalanche educator or forecaster reviews the terrain layers and all wording
before the product is promoted. Record reviewer, date, scope and findings here.

## Not a substitute

The product is not a substitute for avalanche education, a partner, rescue gear (transceiver, probe,
shovel) or professional judgment. Education: [avalanche.org education](https://avalanche.org/avalanche-education/).
