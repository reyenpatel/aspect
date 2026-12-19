"""Potential release areas (PRA): where a slab avalanche could start.

Fuzzy-logic model after Veitinger et al. (2016), as used for automated ATES mapping by Sharp (2018)
and Toft et al. (2024). Three inputs are scored 0-1 with bell-shaped (generalised Cauchy)
membership functions and combined with a fuzzy "AND" that is softened toward the mean:

- **slope**: most slab avalanches release on 30-50 degree slopes; membership peaks near 43 degrees;
- **wind shelter**: lee and sheltered terrain (bowls, gullies, below ridgelines) accumulates
  wind-drifted snow; measured as the median upward angle to the surrounding terrain (Plattner 2004);
- **forest**: dense forest anchors the snowpack; membership falls as canopy cover rises.

This is a terrain-only, condition-free description of where release is *possible*, not a forecast.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from rasterio.features import sieve

FloatArray = npt.NDArray[np.float64]


def bell(x: npt.ArrayLike, a: float, b: float, c: float) -> FloatArray:
    """Generalised Cauchy membership: 1 at ``c``, 0.5 at ``c +/- a``; ``b`` sets the steepness."""
    v = np.asarray(x, dtype=np.float64)
    out: FloatArray = 1.0 / (1.0 + np.abs((v - c) / a) ** (2.0 * b))
    return out


def wind_shelter(
    dem: npt.ArrayLike,
    dx: float,
    dy: float,
    radius_m: float = 60.0,
    q: float = 0.5,
    max_chunk_values: int = 20_000_000,
) -> FloatArray:
    """Quantile ``q`` of the angles (radians) from each cell up to every cell within ``radius_m``.

    Positive = the cell sits lower than its surroundings (sheltered); negative = exposed (ridge).
    Omnidirectional (no prevailing wind assumed). Cells within ``radius_m`` of a no-data cell or the
    array edge use only the neighbours that exist; a no-data centre stays NaN.
    """
    z = np.asarray(dem, dtype=np.float64)
    rr = int(np.ceil(radius_m / dy))
    rc = int(np.ceil(radius_m / dx))
    offsets = []
    for i in range(-rr, rr + 1):
        for j in range(-rc, rc + 1):
            d = float(np.hypot(i * dy, j * dx))
            if 0 < d <= radius_m:
                offsets.append((i, j, d))
    h, w = z.shape
    p = np.pad(z, ((rr, rr), (rc, rc)), constant_values=np.nan)
    out = np.full((h, w), np.nan)
    rows_per_chunk = max(1, max_chunk_values // (len(offsets) * w))  # bounds memory (~160 MB)
    for r0 in range(0, h, rows_per_chunk):
        r1 = min(h, r0 + rows_per_chunk)
        centre = z[r0:r1]
        stack = np.empty((len(offsets), r1 - r0, w))
        for k, (i, j, d) in enumerate(offsets):
            nb = p[rr + r0 + i : rr + r1 + i, rc + j : rc + j + w]
            stack[k] = np.arctan((nb - centre) / d)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN cells -> NaN
            out[r0:r1] = np.nanquantile(stack, q, axis=0)
    out[np.isnan(z)] = np.nan
    return out


@dataclass(frozen=True)
class ReleaseParams:
    # slope membership (degrees): peak at c, half-membership at c +/- a
    slope_a: float = 11.0
    slope_b: float = 4.0
    slope_c: float = 43.0
    # wind-shelter membership on the shelter angle in radians: ~0.5 at 0 (level with the
    # surroundings), -> 1 in sheltered hollows, -> 0 on exposed ridges
    shelter_a: float = 3.0
    shelter_b: float = 10.0
    shelter_c: float = 3.0
    # forest membership on percent canopy cover; c < 0 so open terrain scores ~1
    forest_a: float = 40.0
    forest_b: float = 3.5
    forest_c: float = -15.0
    shelter_radius_m: float = 60.0
    threshold: float = 0.15  # fuzzy score above which a cell is a release cell
    min_cells: int = 3  # smaller release patches are dropped (noise)


def release_score(
    slope: FloatArray, shelter: FloatArray, canopy: FloatArray, p: ReleaseParams = ReleaseParams()
) -> FloatArray:
    """Fuzzy release score 0-1 (higher = more release-prone terrain shape)."""
    s = bell(slope, p.slope_a, p.slope_b, p.slope_c)
    w = bell(shelter, p.shelter_a, p.shelter_b, p.shelter_c)
    f = bell(np.nan_to_num(canopy, nan=0.0), p.forest_a, p.forest_b, p.forest_c)
    m = np.minimum(np.minimum(s, w), f)
    score: FloatArray = (1 - m) * m + m * (s + w + f) / 3.0
    score[np.isnan(slope) | np.isnan(shelter)] = np.nan
    return score


def release_mask(score: FloatArray, p: ReleaseParams = ReleaseParams()) -> npt.NDArray[np.bool_]:
    raw = np.nan_to_num(score, nan=0.0) > p.threshold
    if p.min_cells > 1 and raw.any():
        sieved = sieve(raw.astype(np.uint8), size=p.min_cells, connectivity=8)
        return np.asarray(sieved, dtype=bool) & raw
    return raw
