# 0001: Monorepo with a uv Python workspace

Date: 2026-12-18. Status: accepted. Update 2026-12-24: `api/` was never needed (decision 0006) and is removed;
`web/` is plain HTML and JavaScript, and there is no `mobile/`.

- One repository with `pipeline/`, `ingestion/`, `api/` as members of a **uv workspace** (one lockfile,
  shared dev tools). `web/` (Next.js) and `mobile/` (Expo) join as a pnpm workspace when they are created.
- Import names are distinct from folder names (`terrain_pipeline`, `conditions_ingest`, `planner_api`),
  because with the repo root on the test path, a bare `import api` resolved to the `api/` folder.
- Tooling: ruff (lint and format), strict mypy, pytest. CI runs the same steps plus the safety wording lint.
- Ignore rules for data directories are anchored to the repo root (`/data/`), so source packages named
  `data/` can never be silently ignored.
- Large geodata (GeoTIFF, LAZ, PMTiles) is never committed; download scripts and object storage instead.
