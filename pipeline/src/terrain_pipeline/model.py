"""The full terrain model: DEM + canopy cover -> slope, release areas, runout, traps, ATES
classes."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from affine import Affine
from rasterio.enums import Resampling

from terrain_pipeline import exposure, release, runout, terrain, traps

__all__ = ["ModelParams", "TerrainLayers", "ates", "classify_dem", "exposure", "terrain_layers"]
from terrain_pipeline.grid import Grid

FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True)
class ModelParams:
    release: release.ReleaseParams = field(default_factory=release.ReleaseParams)
    runout: runout.RunoutParams = field(default_factory=runout.RunoutParams)
    exposure: exposure.ExposureParams = field(default_factory=exposure.ExposureParams)
    traps: traps.TrapParams = field(default_factory=traps.TrapParams)
    # ATES classes are computed on a grid this coarse (the scale of expert maps, ~25 m); finer DEMs
    # are area-averaged to it first. Measured: at 5-16 m without this, agreement drops by 4-7
    # points.
    analysis_cell_m: float = 25.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ModelParams:
        return cls(
            release=release.ReleaseParams(**d.get("release", {})),
            runout=runout.RunoutParams(**d.get("runout", {})),
            exposure=exposure.ExposureParams(**d.get("exposure", {})),
            traps=traps.TrapParams(**d.get("traps", {})),
            analysis_cell_m=float(d.get("analysis_cell_m", 25.0)),
        )

    @classmethod
    def load(cls, path: str | Path) -> ModelParams:
        return cls.from_dict(json.loads(Path(path).read_text()))


@dataclass(frozen=True)
class TerrainLayers:
    """Everything up to (not including) the ATES classification; reusable while tuning
    thresholds."""

    slope: FloatArray
    aspect: FloatArray
    curvature: terrain.Curvature
    shelter: FloatArray
    release_score: FloatArray
    release: npt.NDArray[np.bool_]
    runout: runout.Runout
    canopy: FloatArray
    dx: float
    dy: float

    def exposure_inputs(self) -> exposure.ExposureInputs:
        return exposure.ExposureInputs(
            slope=self.slope,
            canopy=self.canopy,
            release=self.release,
            travel_angle=self.runout.travel_angle,
            sources=self.runout.sources,
            dx=self.dx,
            dy=self.dy,
        )


def terrain_layers(dem: Grid, canopy: Grid, p: ModelParams = ModelParams()) -> TerrainLayers:
    z, dx, dy = dem.data, dem.dx, dem.dy
    cover = canopy.data
    slope = terrain.slope_deg(z, dx, dy)
    shelter = release.wind_shelter(z, dx, dy, radius_m=p.release.shelter_radius_m)
    score = release.release_score(slope, shelter, cover, p.release)
    rel = release.release_mask(score, p.release)
    ro = runout.simulate(z, rel, dx, dy, cover, p.runout)
    return TerrainLayers(
        slope=slope,
        aspect=terrain.aspect_deg(z, dx, dy),
        curvature=terrain.curvature(z, dx, dy),
        shelter=shelter,
        release_score=score,
        release=rel,
        runout=ro,
        canopy=cover,
        dx=dx,
        dy=dy,
    )


def ates(layers: TerrainLayers, p: ModelParams = ModelParams()) -> npt.NDArray[np.int16]:
    return exposure.classify(layers.exposure_inputs(), p.exposure)


def trap_flags(layers: TerrainLayers, p: ModelParams = ModelParams()) -> npt.NDArray[np.uint8]:
    return traps.terrain_traps(
        layers.slope, layers.curvature, layers.runout.sources, layers.dx * layers.dy, p.traps
    )


def analysis_grid(dem: Grid, cell_m: float) -> Grid:
    """``dem``'s extent on cells of about ``cell_m`` (unchanged if the DEM is already that
    coarse)."""
    if dem.dx >= 0.75 * cell_m:
        return dem
    # integer block factors, rounding halves up (10 m -> 3 x 3 = 30 m, matching the validation runs)
    fx = max(1, math.floor(cell_m / dem.dx + 0.5))
    fy = max(1, math.floor(cell_m / dem.dy + 0.5))
    h, w = -(-dem.shape[0] // fy), -(-dem.shape[1] // fx)
    t = dem.transform @ Affine.scale(fx, fy)
    return Grid(np.full((h, w), np.nan), t, dem.crs)


@dataclass(frozen=True)
class Classified:
    ates: npt.NDArray[np.int16]  # on the input DEM grid
    layers: TerrainLayers  # on the analysis grid
    analysis: Grid  # the analysis grid (elevation)
    canopy: Grid  # canopy cover on the analysis grid


def classify_dem(dem: Grid, canopy: Grid, p: ModelParams = ModelParams()) -> Classified:
    """ATES classes for ``dem``'s cells, computed on the analysis grid and mapped back (nearest)."""
    target = analysis_grid(dem, p.analysis_cell_m)
    if target is dem:
        z, cov = dem, canopy
    else:
        z = dem.resample_onto(target, Resampling.average)
        cov = canopy.resample_onto(target, Resampling.average)
    layers = terrain_layers(z, cov, p)
    cls = ates(layers, p)
    if target is not dem:
        back = z.with_data(np.where(cls < 0, np.nan, cls)).resample_onto(dem)
        out = np.where(np.isnan(back.data) | np.isnan(dem.data), exposure.NODATA, back.data).astype(
            np.int16
        )
    else:
        out = cls
    return Classified(ates=out, layers=layers, analysis=z, canopy=cov)
