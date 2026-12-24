# 0007: Wind loading from terrain shelter, combined with the wind in the browser

Date: 2026-12-24. Status: accepted.

## Context

SPEC.md asks for a view that combines forecast wind with slope aspect and terrain shape, animated over the forecast,
and clearly labelled an approximation. Aspect alone marks whole mountainsides, although wind drops most of its snow in
a band just below ridges. Full snow-drift models need wind fields and snow data we do not have.

## Decision

- **Terrain parameters from Winstral et al. (2002)**, not aspect: shelter from upwind ground and the break in slope
  against ground farther out. They are published, need only elevation, and work at our grid size.
- **Split the work.** The pipeline stores, for 16 wind directions, how strongly each cell collects drifting snow. The
  browser multiplies that by the wind. Any wind can then be shown at once, without a server or a rebuild.
- **Transport grows with the fourth power of wind speed**, with nothing below 24 km/h.
- **Forecast wind is raised by 1.5 for the ridges** by default, because grid forecasts read low there. The factor is our
  assumption, is always visible, and can be changed. Station wind is used as measured.
- **Words, not centimetres**: light, moderate, heavy. The method cannot give depths.
- The exposure colours step aside while the view is open, and the loading is aqua to white, which means nothing else
  on this map.

## Consequences

- The result is unvalidated. The panel says so first, and says that unmarked slopes can hold wind slabs too.
- One wind applies to the whole map. A wind model such as WindNinja would be the next step up.
- avalanche.org's feed does not list avalanche problems, so for the US regions the panel links to the forecast instead
  of showing its wind slab problem.
