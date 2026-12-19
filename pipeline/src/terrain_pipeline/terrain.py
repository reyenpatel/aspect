"""Terrain derivatives from an elevation grid: slope, aspect, curvature, bands.

Conventions (all functions):

- ``dem`` is a 2-D float array, row 0 at the **north** edge (GeoTIFF "north-up"), NaN = no data.
- ``dx``/``dy`` are the cell width and height in metres (both positive). Grids in a projected CRS
  (UTM) are expected; reproject geographic DEMs first.
- Any cell whose 3x3 neighbourhood touches NaN gets NaN: derived layers show "no data" rather than a
  guessed value (Safety principle 3). Edge cells of the array are NaN for the same reason; tiled
  processing adds a halo so tile edges are computed from real neighbours (see ``tiling``).

Slope and aspect use Horn's (1981) 3x3 finite differences, the method GDAL, ArcGIS and QGIS use.
Curvature uses Zevenbergen & Thorne (1987) second derivatives.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

# Standard avalanche slope-angle bands (degrees); lower bound inclusive.
SLOPE_BANDS = (0.0, 30.0, 35.0, 40.0, 45.0)


def _neighbours(z: FloatArray) -> tuple[FloatArray, ...]:
    """The 3x3 neighbours of every interior cell, as ``a b c / d e f / g h i`` (a = north-west).

    Output arrays have the input's shape; the outer ring is NaN.
    """
    p = np.pad(np.asarray(z, dtype=np.float64), 1, constant_values=np.nan)
    h, w = z.shape
    return tuple(p[r : r + h, c : c + w] for r in range(3) for c in range(3))


def gradient(dem: npt.ArrayLike, dx: float, dy: float) -> tuple[FloatArray, FloatArray]:
    """Horn gradient: (dz/d_east, dz/d_north), in metres per metre."""
    z = np.asarray(dem, dtype=np.float64)
    a, b, c, d, e, f, g, h, i = _neighbours(z)
    dz_east = ((c + 2 * f + i) - (a + 2 * d + g)) / (8.0 * dx)
    dz_north = ((a + 2 * b + c) - (g + 2 * h + i)) / (8.0 * dy)
    centre_missing = np.isnan(e)  # Horn ignores the centre value, but a no-data cell stays no data
    dz_east[centre_missing] = np.nan
    dz_north[centre_missing] = np.nan
    return dz_east, dz_north


def slope_deg(dem: npt.ArrayLike, dx: float, dy: float) -> FloatArray:
    """Slope angle in degrees (0 = flat, 90 = vertical)."""
    ge, gn = gradient(dem, dx, dy)
    out: FloatArray = np.degrees(np.arctan(np.hypot(ge, gn)))
    return out


def aspect_deg(dem: npt.ArrayLike, dx: float, dy: float, flat_tol: float = 1e-8) -> FloatArray:
    """Direction the slope faces, degrees clockwise from north in [0, 360). Flat cells are NaN."""
    ge, gn = gradient(dem, dx, dy)
    # Downslope direction is the negative gradient; azimuth = atan2(east, north).
    asp: FloatArray = np.degrees(np.arctan2(-ge, -gn)) % 360.0
    asp[np.hypot(ge, gn) <= flat_tol] = np.nan
    return asp


@dataclass(frozen=True)
class Curvature:
    """Curvatures in 1/m (multiply by 100 for the "1/100 m" units GIS tools show).

    - ``profile``: along the fall line. **Negative = convex** (slope steepens downhill, e.g. a
      rollover), positive = concave (slope eases, e.g. the bottom of a run-out).
    - ``plan``: across the fall line. **Positive = convergent** (gully, flow concentrates),
      negative = divergent (spur, ridge).
    - ``total``: Laplacian; positive = concave (bowl/gully), negative = convex (ridge/knob).
    """

    profile: FloatArray
    plan: FloatArray
    total: FloatArray


def curvature(dem: npt.ArrayLike, dx: float, dy: float) -> Curvature:
    z = np.asarray(dem, dtype=np.float64)
    a, b, c, d, e, f, g, h, i = _neighbours(z)
    zxx = (d + f - 2 * e) / dx**2
    zyy = (b + h - 2 * e) / dy**2
    zxy = (c + g - a - i) / (4 * dx * dy)  # y = north
    zx = (f - d) / (2 * dx)
    zy = (b - h) / (2 * dy)
    p = zx**2 + zy**2
    with np.errstate(divide="ignore", invalid="ignore"):
        # Second derivative along the gradient direction (profile) and across it (plan), divided by
        # the squared gradient. Signs chosen so the docstring conventions hold.
        along = (zxx * zx**2 + 2 * zxy * zx * zy + zyy * zy**2) / p
        across = (zxx * zy**2 - 2 * zxy * zx * zy + zyy * zx**2) / p
    flat = p < 1e-12
    along[flat] = 0.0
    across[flat] = 0.0
    # Along the fall line: z'' > 0 means the surface curves up = concave.
    profile = along
    # Across: contour curvature; z'' > 0 across the fall line = a trough (gully) = convergent.
    plan = across
    total = zxx + zyy
    nan = np.isnan(e)
    for arr in (profile, plan):
        arr[nan | np.isnan(zxx)] = np.nan
    return Curvature(profile=profile, plan=plan, total=total)


def band(values: npt.ArrayLike, edges: tuple[float, ...]) -> npt.NDArray[np.int16]:
    """Index of the band each value falls in (``edges[k] <= v < edges[k+1]`` -> k); NaN -> -1."""
    v = np.asarray(values, dtype=np.float64)
    out = (np.searchsorted(np.asarray(edges), v, side="right") - 1).astype(np.int16)
    out[np.isnan(v)] = -1
    return out


def slope_bands(slope: npt.ArrayLike) -> npt.NDArray[np.int16]:
    """0: <30, 1: 30-35, 2: 35-40, 3: 40-45, 4: >=45 degrees; -1 = no data."""
    return band(slope, SLOPE_BANDS)


def elevation_bands(dem: npt.ArrayLike, step: float = 300.0) -> npt.NDArray[np.int32]:
    """Lower bound of each cell's elevation band in metres (e.g. 2700 for 2700-3000); NaN -> -1."""
    z = np.asarray(dem, dtype=np.float64)
    out = (np.floor(z / step) * step).astype(np.float64)
    out[np.isnan(z)] = -1
    return out.astype(np.int32)


def uniform_mean(a: npt.ArrayLike, size: int) -> FloatArray:
    """Mean over a ``size`` x ``size`` window (odd size), ignoring NaN; NaN where the centre is
    NaN."""
    if size % 2 != 1:
        raise ValueError("size must be odd")
    x = np.asarray(a, dtype=np.float64)
    if size == 1:
        return x.copy()
    r = size // 2
    valid = ~np.isnan(x)
    v = np.where(valid, x, 0.0)
    s = _box_sum(v, r)
    n = _box_sum(valid.astype(np.float64), r)
    with np.errstate(invalid="ignore", divide="ignore"):
        out: FloatArray = s / n
    out[~valid] = np.nan
    return out


def _box_sum(x: FloatArray, r: int) -> FloatArray:
    p = np.pad(x, r, constant_values=0.0)
    c = np.cumsum(np.cumsum(p, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0)), constant_values=0.0)
    k = 2 * r + 1
    h, w = x.shape
    out: FloatArray = c[k : k + h, k : k + w] - c[0:h, k : k + w] - c[k : k + h, 0:w] + c[0:h, 0:w]
    return out
