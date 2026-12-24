# 0006: Tour planner runs in the browser and keeps tours there

Date: 2026-12-24. Status: accepted.

## Context

SPEC.md suggests a FastAPI backend with PostGIS for saved routes, sharing links and route analysis. The project
is for the owner's private use (docs/STATUS.md, decision 8), routes must be private by default (safety
principle 7), and new major dependencies need the owner's approval. The map tiles already hold everything a
route needs: elevation (`terrain/`) and slope, aspect, class, start zone and runout (`inspect/`).

## Decision

- The planner is a panel in the 3D explorer. `web/tour/tour.js` holds the calculations (no page access, tested
  in Node by `tests/test_tour.py`); `web/tour/planner.js` holds the drawing and the panel.
- The browser reads the region's own tiles along the line. No server, database or account.
- Tours are saved in the browser's local storage. Nothing is uploaded.
- **Sharing is a GPX file** the owner exports and sends. There are no share links: without a server a link would
  have to carry the whole route, and the hosted prototype does not pass such links to the page.
- **Time uses the Munter method**: (km + height in m / 100) / rate, with 4 units an hour uphill, 6 on gentle
  ground and 10 skiing down. Pace, snow and breaks adjust it. The rates
  for up and down are published values, the one for gentle ground is less well sourced (docs/DATA_SOURCES.md); the
  3% limit for gentle ground, the 200 m stretches and the 30% slowdown for difficult snow are our own choices.
- Imported tracks use this map's elevation, not the file's, so every tour is measured the same way.

## Consequences

- Saved tours do not follow the owner to another browser or device, and are lost if browser data is cleared.
  Exported GPX files are the backup.
- Time estimates are unchecked until recorded tours exist to compare with (SPEC.md, Evaluation).
