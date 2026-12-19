"""Terrain traps: terrain features that make the consequences of an avalanche worse.

Flags (bit mask, combinable):

- ``GULLY`` (1): convergent terrain (plan curvature) inside the runout zone that collects debris
  from
  a large release area, so even a small avalanche can bury deeply.
- ``CLIFF`` (2): slopes of ``cliff_deg`` or more; being carried over them causes trauma.
- ``TRANSITION`` (4): abrupt flattening (strongly concave profile) inside the runout zone, where
  debris stops and piles up (gully bottoms, slope-to-flat transitions, creek beds).

Elevation models smooth out small features: a 10 m DEM misses most creek beds and small gullies, so
an empty trap layer never means there are no traps.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from terrain_pipeline.terrain import Curvature

GULLY, CLIFF, TRANSITION = 1, 2, 4


@dataclass(frozen=True)
class TrapParams:
    gully_plan_curv: float = 0.002  # 1/m (0.2 per 100 m)
    gully_release_area_m2: float = 20000.0
    cliff_deg: float = 50.0
    transition_profile_curv: float = 0.004  # 1/m
    transition_max_slope_deg: float = 30.0


def terrain_traps(
    slope: npt.NDArray[np.float64],
    curv: Curvature,
    sources: npt.NDArray[np.int64],
    cell_area: float,
    p: TrapParams = TrapParams(),
) -> npt.NDArray[np.uint8]:
    reached = sources > 0
    flags = np.zeros(slope.shape, dtype=np.uint8)
    with np.errstate(invalid="ignore"):
        gully = (
            reached
            & (curv.plan > p.gully_plan_curv)
            & (sources * cell_area >= p.gully_release_area_m2)
        )
        cliff = slope >= p.cliff_deg
        transition = (
            reached
            & (curv.profile > p.transition_profile_curv)
            & (slope < p.transition_max_slope_deg)
        )
    flags[gully] |= GULLY
    flags[cliff] |= CLIFF
    flags[transition] |= TRANSITION
    return flags
