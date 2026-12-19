# 0004: Our own exposure model, one forest product for both countries, a 30 m analysis grid

Date: 2026-12-19. Status: accepted (implementation choice; owner may revisit).

**Context.** Milestone 4 needs an automated ATES classifier validated against the Canadian expert maps
(decision 0003), and the score should describe the pipeline we actually run in the Wasatch.

**Decisions.**

1. **Re-implement, don't vendor.** The published AutoATES v2.0 code (GPL-3.0) was read to understand the
   method; our code is written from the papers. Release areas follow the same fuzzy-logic model
   (Veitinger et al. 2016); on Bow Summit our release mask agrees with the published one on 99.8% of cells.
2. **Runout: our own energy-line random walk** (`runout.py`) instead of Flow-Py. Same physics idea
   (alpha-angle energy line, velocity cap, slope-weighted routing, forest friction), vectorised with NumPy
   across all walkers. Flow-Py took 4 h 28 min on 8 cores for Connaught at 5 m (its log in the OSF data);
   our full model takes seconds per site and 23 s for the 515 km² Wasatch run (docs/RESULTS.md).
3. **Forest input: Meta/WRI 1 m canopy height (CC BY 4.0)** converted to percent canopy cover
   (share of 1 m cells >= 5 m tall). It is global, so the same product feeds both the Canadian validation and
   the US region. USFS Tree Canopy Cover stays a candidate for later comparison.
4. **ATES classes are computed on a ~30 m analysis grid.** The expert maps are drawn at ~25 m. Run directly
   on 5-16 m DEMs, our model lost 4-7 points of agreement (thresholds fitted at 30 m do not transfer);
   area-averaging the DEM to 25-33 m first recovered it (69-70% at every Connaught resolution). The 10 m
   3DEP DEM is averaged in 3x3 blocks; the slope-angle layer stays at 10 m.
5. **Thresholds fitted on both Canadian sites**, with leave-one-site-out scores reported alongside, because
   with two sites the in-sample numbers overstate accuracy on unseen terrain.

**Consequences.** One parameter file (`pipeline/params/ates_v1.json`) drives validation and production.
Held-out agreement (62-68%) is the honest expectation for new terrain; see docs/RESULTS.md.
