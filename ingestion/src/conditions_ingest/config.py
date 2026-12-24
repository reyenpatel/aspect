"""The ``[conditions]`` table of each ``pipeline/regions/*.toml``."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class RegionConfig:
    name: str
    title: str
    bbox: BBox  # west, south, east, north
    timezone: str
    units: str  # default display units: "imperial" or "metric"
    forecast_name: str
    forecast_url: str
    forecast: dict[str, Any]
    stations: tuple[dict[str, Any], ...]
    weather: dict[str, Any]
    observations: tuple[dict[str, str], ...]

    @classmethod
    def load(cls, path: Path) -> RegionConfig:
        cfg = tomllib.loads(path.read_text(encoding="utf-8"))
        c = cfg["conditions"]
        w, s, e, n = (float(v) for v in cfg["bbox"])
        return cls(
            name=cfg["name"],
            title=cfg["title"],
            bbox=(w, s, e, n),
            timezone=c["timezone"],
            units=c["units"],
            forecast_name=cfg["forecast"]["name"],
            forecast_url=cfg["forecast"]["url"],
            forecast=c["forecast"],
            stations=tuple(c.get("stations", [])),
            weather=c["weather"],
            observations=tuple(c.get("observations", [])),
        )
