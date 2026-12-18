# Fall Line (working name)

A backcountry ski planning platform: avalanche terrain mapping, tour planning, wind loading, conditions,
trip report search and an offline mobile app, brought together in one place.

> **This tool supports planning. It never tells you terrain or conditions are safe.** The regional
> avalanche center's forecast is the authority. Nothing here replaces avalanche education, a partner,
> rescue gear or professional judgment.

**Status:** milestone 1 (setup). Results: TBD. Every number in this repo will come from a real run.

## Development

```bash
uv sync
uv run pytest
python tools/safety_lint.py   # rejects "safe"/"go"-style wording in user-facing text
```

Docs: [Design](docs/DESIGN.md) · [Safety](docs/SAFETY.md) · [Data sources](docs/DATA_SOURCES.md) ·
[Results](docs/RESULTS.md) · [Decisions](docs/decisions/)
