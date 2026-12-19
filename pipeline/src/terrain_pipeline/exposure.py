"""Avalanche Terrain Exposure Scale (ATES) classes from terrain, forest and runout.

Classes follow ATES v2 (Statham & Campbell 2023): 1 simple, 2 challenging, 3 complex, 4 extreme, and
0 for non-avalanche terrain. The rules follow the published automated approach (AutoATES v2.0,
Toft et al. 2024), re-implemented here:

1. **Slope class** from slope angle: < s01 -> 0, < s12 -> 1, < s23 -> 2, otherwise 3; and 4 where
   the *smoothed* slope exceeds s34 (sustained extreme steepness, not a single steep cell).
2. **Runout class** from the runout model's travel angle: any reach -> 1, >= a2 -> 2, >= a3 -> 3.
   (Below steep release terrain, a cell is exposed to avalanches from above even if it is flat.)
3. **Convergence class** from the release area (m^2) whose avalanches reach a cell: any -> 1,
   > c1_m2 -> 2, > c2_m2 -> 3. (Much terrain funneling into a cell = terrain trap / large path.)
   Areas rather than cell counts keep the thresholds independent of DEM resolution.
4. Base class = max of the three.
5. **Forest** lowers the class where canopy is mixed or dense, less so in release areas; extreme
   terrain stays at least complex unless the forest is dense.
6. **Generalisation**: patches smaller than ``min_patch_m2`` are absorbed by their largest
   neighbour, as hand-drawn maps do not resolve single cells.

The output describes terrain characteristics. It says nothing about avalanche danger on a given day.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Any

import numpy as np
import numpy.typing as npt
from rasterio.features import sieve

from terrain_pipeline.terrain import uniform_mean

FloatArray = npt.NDArray[np.float64]
NODATA = -1

# FOREST_TABLE[forest category][base class] -> class.  Categories: 0 open, 1 sparse, 2 mixed, 3
# dense.
FOREST_TABLE = np.array(
    [
        [0, 1, 2, 3, 4],  # open: no change
        [0, 1, 1, 2, 3],  # sparse
        [0, 1, 1, 1, 3],  # mixed
        [0, 1, 1, 1, 2],  # dense
    ],
    dtype=np.int16,
)
# Same, for release cells (trees thin enough to let a slab release do less to stop it).
FOREST_TABLE_RELEASE = np.array(
    [
        [0, 1, 2, 3, 4],
        [0, 1, 1, 2, 3],
        [0, 1, 1, 2, 3],
        [0, 1, 1, 2, 2],
    ],
    dtype=np.int16,
)


@dataclass(frozen=True)
class ExposureParams:
    s01: float = 15.0
    s12: float = 18.0
    s23: float = 28.0
    s34: float = 39.0
    smooth_m: float = 30.0  # window (metres) for the class-4 smoothed slope
    a2: float = 24.0
    a3: float = 33.0
    c1_m2: float = 3300.0  # ~5 cells of 25.7 m, the published default
    c2_m2: float = 26500.0  # ~40 cells
    tree1: float = 10.0  # canopy % upper bound of "open"
    tree2: float = 20.0  # "sparse"
    tree3: float = 25.0  # "mixed"; above = dense
    min_patch_m2: float = 30000.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def with_(self, **kw: Any) -> ExposureParams:
        return replace(self, **kw)


@dataclass(frozen=True)
class ExposureInputs:
    slope: FloatArray  # degrees
    canopy: FloatArray  # percent cover 0-100 (NaN treated as 0)
    release: npt.NDArray[np.bool_]
    travel_angle: FloatArray  # degrees, NaN where not reached
    sources: npt.NDArray[np.int64]
    dx: float
    dy: float


def slope_class(slope: FloatArray, dx: float, p: ExposureParams) -> npt.NDArray[np.int16]:
    cls = np.zeros(slope.shape, dtype=np.int16)
    cls[slope >= p.s01] = 1
    cls[slope >= p.s12] = 2
    cls[slope >= p.s23] = 3
    win = max(1, round(p.smooth_m / dx))
    win += 1 - win % 2  # odd
    smooth = uniform_mean(slope, win)
    cls[smooth >= p.s34] = 4
    return cls


def runout_class(travel_angle: FloatArray, p: ExposureParams) -> npt.NDArray[np.int16]:
    ta = np.nan_to_num(travel_angle, nan=-1.0)
    cls = np.zeros(ta.shape, dtype=np.int16)
    cls[ta >= 0] = 1
    cls[ta >= p.a2] = 2
    cls[ta >= p.a3] = 3
    return cls


def convergence_class(
    sources: npt.NDArray[np.int64], cell_area: float, p: ExposureParams
) -> npt.NDArray[np.int16]:
    area = sources * cell_area
    cls = np.zeros(sources.shape, dtype=np.int16)
    cls[sources > 0] = 1
    cls[area > p.c1_m2] = 2
    cls[area > p.c2_m2] = 3
    return cls


def forest_category(canopy: FloatArray, p: ExposureParams) -> npt.NDArray[np.int16]:
    c = np.nan_to_num(canopy, nan=0.0)
    cat = np.zeros(c.shape, dtype=np.int16)
    cat[c > p.tree1] = 1
    cat[c > p.tree2] = 2
    cat[c > p.tree3] = 3
    return cat


def classify(
    x: ExposureInputs, p: ExposureParams = ExposureParams(), generalise: bool = True
) -> npt.NDArray[np.int16]:
    """ATES class per cell (0-4); ``NODATA`` (-1) where the slope is unknown."""
    base = np.maximum(slope_class(x.slope, x.dx, p), runout_class(x.travel_angle, p))
    base = np.maximum(base, convergence_class(x.sources, x.dx * x.dy, p))
    cat = forest_category(x.canopy, p)
    cls = np.where(x.release, FOREST_TABLE_RELEASE[cat, base], FOREST_TABLE[cat, base]).astype(
        np.int16
    )
    nodata = np.isnan(x.slope)
    if generalise and p.min_patch_m2 > 0:
        cells = round(p.min_patch_m2 / (x.dx * x.dy))
        if cells > 1:
            shifted = np.where(nodata, 0, cls + 1).astype(np.int16)  # 0 is reserved for no data
            sieved = np.asarray(
                sieve(shifted, size=cells, connectivity=8, mask=~nodata),
                dtype=np.int16,
            )
            cls = np.where(sieved > 0, sieved - 1, cls).astype(np.int16)
    cls[nodata] = NODATA
    return cls
