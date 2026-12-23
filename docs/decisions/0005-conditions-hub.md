# 0005: Conditions hub stores JSON files, not a database

Date: 2026-12-23. Status: accepted.

## Context

Milestone 5 needs forecasts, snow stations, weather and observations, refreshed on a schedule, with retries
and staleness flags. SPEC.md suggests PostGIS and a separate ingestion service. The project is for the
owner's private use (docs/STATUS.md, decision 8), and new major dependencies need the owner's approval.

## Decision

- One Python process (`conditions_ingest`, standard library only) writes one JSON file per region. The pages
  read those files directly. No database, no API server.
- Each source (forecast, stations, weather) has its own schedule, retries and error. A failure keeps the last
  good data with the time it was fetched.
- **Age is judged when the page is viewed**, from the timestamps in the file, never by the ingestion job. A job
  that stopped running can't label its own output as old.
- Official ratings are copied, never computed. If a map spans several forecast zones, every zone is shown with
  its share of the map; ratings are not merged into one.
- Depth change is null when no reading lies within 1.5 h of the start of the window, or when the sensor jumps by
  more than 25 cm between consecutive readings. Nothing is interpolated.

## Consequences

- Only five days of station history are kept. Longer history, saved routes (milestone 6) or search (milestone 8)
  will need a real store; the per-source documents can be loaded into it unchanged.
- Weather is available at three named places per region, not at any clicked point.
