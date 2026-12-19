# Status and handoff

Last updated 2026-12-19. Read this first, then SPEC.md, docs/REGIONS.md, docs/DATA_SOURCES.md and docs/decisions/.

## Where things are

- Milestone 1 (setup): done. Milestone 2 (region research): done, see docs/REGIONS.md.
- Milestone 4's validation harness was built early: `terrain_pipeline.validate` scores a map against expert
  maps and reproduces the published AutoATES v2 numbers (docs/RESULTS.md).
- Next: milestone 3 (terrain pipeline), then milestone 4 (our own exposure classifier), scored with the harness.

## Owner decisions (override SPEC.md where they conflict)

1. **Name:** Aspect (decision 0002). Known overlap with the "Aspect Avy" app.
2. **Repos:** new public repo reyenpatel/aspect. reyenpatel/Prediction-Desk is a separate project; leave it untouched.
3. **No outreach to organizations.** Use only publicly available online data. No partner center, no emailed
   permission requests. (Affects Safety principle 6 expert review and Feature 7; see open items.)
4. **Region:** any major region or resort area; the Cottonwood Canyons alone are too narrow. Final pick still
   to confirm. Recommendation from docs/REGIONS.md: the Central Wasatch (UAC Salt Lake zone).
5. **Validation (decision 0003):** validate against the published expert consensus maps for Bow Summit and
   Connaught Creek, Canada (OSF zxjw5). If our model agrees well there, **for project purposes we assume the
   same accuracy holds in our US region**, stated as an assumption wherever the numbers appear.
6. **Network:** the "Fall Line (backcountry data)" cloud environment has unrestricted network access. Don't ask
   the owner for per-host approvals.
7. **Official forecast text** that contains "safe" (e.g. avalanche.org's Low-danger advice) is shown verbatim;
   the safety lint applies only to text we write. Pending the owner's confirmation (docs/SAFETY.md).

## How to resume in a new session

```bash
uv sync
uv run pytest
uv run python -m terrain_pipeline.osf_validation   # re-downloads the OSF validation data into data/ (~210 MB)
```

## Open items

- avalanche.org publishes no terms of use; with no outreach, the owner decides whether to display its feed.
- Avalanche Canada's terms forbid reproduction without written consent, so its forecasts are not used.
- Safety principle 6 (expert review before launch) conflicts with "no outreach": the product must not be
  promoted publicly until the owner resolves this.
- Feature 7 (observation reporting) stays behind a feature flag with test data only.
- GitHub CLI token in the cloud container was invalid; the owner creates repos manually.
