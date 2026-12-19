# 0003: Validate against published Canadian expert maps, then extrapolate

Date: 2026-12-19. Status: accepted (owner's choice).

**Context.** No public, licensed, expert-made ATES map exists in any US candidate region (docs/REGIONS.md).
The owner ruled out contacting organizations for expert labels.

**Decision.** Use the expert consensus maps published with Sykes et al. (2023) on OSF (project zxjw5,
GPL-3.0): Bow Summit (Banff NP, AB) and Connaught Creek (Glacier NP, BC). Three field experts mapped each
area independently; their maps were merged into a consensus. Score our classifier there with
`terrain_pipeline.validate`, which reproduces the published AutoATES v2 scores. **If our model agrees well,
we assume, for this project's purposes, that the same accuracy holds in our US region.**

**How the extrapolation is made more defensible.**
- Run our model at the Canadian sites with the same *kinds* of inputs we use in the US: the same DEM
  resolution, and a forest product available in both countries. Then the Canadian score measures the pipeline we ship.
- Report results per site and per DEM resolution (the OSF data covers Connaught at 30 m, CDEM, 10 m and 5 m),
  so resolution sensitivity is measured, not guessed.

**Known limits, stated wherever the numbers appear.**
- Two small areas in the Canadian Rockies and Selkirks; snow climate, forest type and terrain differ from the Wasatch.
- The consensus maps come from the same three experts, so expert-vs-consensus agreement is inflated.
- Agreement measures similarity to expert judgment at a 25–30 m grid, not safety, and not daily avalanche hazard.
