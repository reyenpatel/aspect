"""Where wind from each direction can pile up snow: the terrain half of the wind-loading view.

For 16 wind directions, every cell gets a drift potential from 0 to 1 that depends only on the shape
of the ground and the forest. The viewer combines it with a forecast, measured or chosen wind.

The method follows the terrain parameters of Winstral et al. (2002) and Winstral & Marks (2002):

- ``Sx``, the maximum upwind slope: the steepest angle from a cell up to any ground upwind of it
  within a search distance. Positive = sheltered, negative = exposed.
- ``Sb``, the upwind slope break: local ``Sx`` (100 m) minus the outlying ``Sx`` (out to 1,000 m)
  seen from the end of the local search. It is large just below a ridge or edge, where the wind lets
  go of its snow, and zero far down an even slope that is merely steep.

A cell can be loaded only where both are clearly positive. A 100 m search marks the lip of a ridge
only, while real slabs reach farther down, so 200 and 300 m searches count too, with less weight
(``LOCAL``). Those weights, the cut-offs (``START_DEG``, ``FULL_DEG``) and the forest factors are
this project's own choices and are not validated.

    uv run python -m terrain_pipeline.wind --region pipeline/regions/vail.toml   # built before
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from affine import Affine
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds

from terrain_pipeline import explore, exposure, grid, model, render, sources, terrain
from terrain_pipeline.grid import Grid
from terrain_pipeline.tiles import HALF as MERCATOR_HALF
from terrain_pipeline.tiles import WEB_MERCATOR, lonlat_to_tile, tile_transform

FloatArray = npt.NDArray[np.float64]
Float32 = npt.NDArray[np.float32]

DIRECTIONS = 16  # sector k: wind blowing FROM k * 22.5 degrees
CELL_M = 20.0
# local search distance in metres -> weight; the strongest result counts
LOCAL = {100.0: 1.0, 200.0: 0.75, 300.0: 0.5}
LOCAL_M = max(LOCAL)
OUTLYING_M = 1000.0
START_DEG = 5.0  # below this much shelter or slope break: no loading
FULL_DEG = 30.0  # from here on: full potential
FOREST_FACTOR = (1.0, 0.7, 0.3, 0.0)  # open, sparse, mixed, dense (exposure.forest_category)
SMOOTH_CELLS = 3  # evens out single-cell speckle
ZOOM = 13  # of the output images, about 12-15 m a pixel in these regions
LEVELS = 14  # potential is stored as 0..14
NODATA = 15
PER_IMAGE = 6  # 4-bit directions per RGB image

ENCODING = (
    f"{DIRECTIONS} wind directions, sector k = wind from k*{360 / DIRECTIONS:g} degrees; "
    f"{PER_IMAGE} sectors per image, two per channel (R, G, B), low 4 bits first; "
    f"0-{LEVELS} = drift potential 0-1, {NODATA} = no data"
)


def _shift(a: Float32, rows: int, cols: int) -> Float32:
    """``out[r, c] = a[r + rows, c + cols]``, NaN where that falls outside."""
    h, w = a.shape
    out = np.full_like(a, np.nan)
    if abs(rows) < h and abs(cols) < w:
        out[max(0, -rows) : h - max(0, rows), max(0, -cols) : w - max(0, cols)] = a[
            max(0, rows) : h + min(0, rows), max(0, cols) : w + min(0, cols)
        ]
    return out


def max_upwind_tan(
    z: Float32, cell: float, from_deg: float, start_m: float, stop_m: float, step_m: float
) -> Float32:
    """Tangent of the steepest upwind angle to ground ``start_m`` to ``stop_m`` away (``Sx``).

    NaN where the search leaves the grid or meets no data: the shelter there is unknown.
    """
    az = math.radians(from_deg)
    best = np.full_like(z, -np.inf)
    seen: set[tuple[int, int]] = set()
    for d in np.arange(start_m, stop_m + step_m / 2, step_m):
        off = (round(-d * math.cos(az) / cell), round(d * math.sin(az) / cell))
        if off == (0, 0) or off in seen:
            continue
        seen.add(off)
        dist = math.hypot(*off) * cell
        np.maximum(best, (_shift(z, *off) - z) / dist, out=best)  # maximum keeps NaN
    return best


def _angle(tan: Float32) -> Float32:
    return np.asarray(np.degrees(np.arctan(tan)), dtype=np.float32)


def drift_potential(
    dem: npt.ArrayLike, cell: float, from_deg: float, spread_deg: float = 7.5
) -> FloatArray:
    """0 (no loading) to 1 for wind from ``from_deg``, on open ground; NaN = unknown.

    Averaged over three rays (the direction and ``spread_deg`` to each side), because wind is never
    from exactly one direction.
    """
    z = np.asarray(dem, dtype=np.float32)
    total = np.zeros_like(z)
    for ray in (from_deg - spread_deg, from_deg, from_deg + spread_deg):
        az = math.radians(ray)
        outlying = _angle(max_upwind_tan(z, cell, ray, cell, OUTLYING_M - LOCAL_M, 2 * cell))
        best = np.zeros_like(z)
        for dist, weight in LOCAL.items():
            local = _angle(max_upwind_tan(z, cell, ray, cell, dist, cell))
            end = (round(-dist * math.cos(az) / cell), round(dist * math.sin(az) / cell))
            limiting = np.minimum(local, local - _shift(outlying, *end))
            share = np.clip((limiting - START_DEG) / (FULL_DEG - START_DEG), 0.0, 1.0)
            np.maximum(best, share * weight, out=best)
        total += best
    return np.asarray(total / 3, dtype=np.float64)


def padded_dem(dem: Grid, fetch: explore.ContextFetch | None, cell_m: float = CELL_M) -> Grid:
    """``dem`` averaged to about ``cell_m`` with a margin as wide as the upwind search.

    The margin comes from open global elevation tiles, so ridges just outside the map still shelter
    the ground inside it. Without them the margin is NaN and cells near the edge become no data.
    """
    f = max(1, math.floor(cell_m / dem.dx + 0.5))
    cell = dem.dx * f
    pad = math.ceil(OUTLYING_M / cell) + 1
    h, w = -(-dem.shape[0] // f), -(-dem.shape[1] // f)
    t = dem.transform @ Affine.translation(-pad * f, -pad * f) @ Affine.scale(f)
    target = Grid(np.full((h + 2 * pad, w + 2 * pad), np.nan), t, dem.crs)
    z = dem.resample_onto(target, Resampling.average if f > 1 else Resampling.nearest)
    if fetch is None:
        return z
    return explore.fill_dem_gaps(z, fetch)[0]


def potentials(
    dem: Grid, canopy: Grid, fetch: explore.ContextFetch | None, params: exposure.ExposureParams
) -> tuple[Grid, npt.NDArray[np.float32]]:
    """The calculation grid (elevation) and ``(DIRECTIONS, h, w)`` drift potentials on it."""
    z = padded_dem(dem, fetch)
    cover = canopy.resample_onto(z, Resampling.average).data
    factor = np.asarray(FOREST_FACTOR)[exposure.forest_category(cover, params)]
    out = np.stack(
        [
            terrain.uniform_mean(
                drift_potential(z.data, z.dx, k * 360 / DIRECTIONS) * factor, SMOOTH_CELLS
            ).astype(np.float32)
            for k in range(DIRECTIONS)
        ]
    )
    return z, out


def pack(levels: npt.NDArray[np.uint8]) -> list[npt.NDArray[np.uint8]]:
    """RGBA images holding ``(DIRECTIONS, h, w)`` 4-bit values (see ``ENCODING``)."""
    images = []
    for first in range(0, len(levels), PER_IMAGE):
        rgba = np.zeros((*levels.shape[1:], 4), dtype=np.uint8)
        rgba[..., 3] = 255  # opaque, so browsers do not alter the values
        for i, v in enumerate(levels[first : first + PER_IMAGE]):
            rgba[..., i // 2] |= v << (4 * (i % 2))
        images.append(rgba)
    return images


def unpack(images: list[npt.NDArray[np.uint8]]) -> npt.NDArray[np.uint8]:
    """Inverse of :func:`pack` (the viewer does the same in JavaScript)."""
    return np.stack(
        [
            (images[k // PER_IMAGE][..., k % PER_IMAGE // 2] >> (4 * (k % PER_IMAGE % 2))) & 15
            for k in range(DIRECTIONS)
        ]
    )


def _pixel_window(lonlat: tuple[float, float, float, float]) -> tuple[Affine, int, int]:
    """Web-mercator pixel grid at ``ZOOM`` just covering a lon/lat box: transform, height, width."""
    w, s, e, n = lonlat
    x0, y0 = lonlat_to_tile(w, n, ZOOM)
    full = tile_transform(ZOOM, x0, y0)

    def col_row(lon: float, lat: float) -> tuple[float, float]:
        x = lon / 180 * MERCATOR_HALF
        y = math.asinh(math.tan(math.radians(lat))) / math.pi * MERCATOR_HALF
        c, r = ~full @ (x, y)
        return float(c), float(r)

    c0, r0 = (math.floor(v) for v in col_row(w, n))
    c1, r1 = (math.ceil(v) for v in col_row(e, s))
    return full @ Affine.translation(c0, r0), r1 - r0, c1 - c0


def _corner(t: Affine, col: int, row: int) -> list[float]:
    x, y = t @ (col, row)
    lat = math.degrees(math.atan(math.sinh(y / MERCATOR_HALF * math.pi)))
    return [round(x / MERCATOR_HALF * 180, 7), round(lat, 7)]


def write_images(calc: Grid, pot: npt.NDArray[np.float32], dem: Grid, out: Path) -> dict[str, Any]:
    """Write ``out/N.png`` in web mercator; returns size, corners and byte count."""
    lonlat = transform_bounds(dem.crs, "EPSG:4326", *dem.bounds, densify_pts=21)
    t, h, w = _pixel_window(lonlat)

    def warp(a: npt.NDArray[Any], src: Grid, method: Resampling) -> FloatArray:
        dst = np.full((h, w), np.nan)
        reproject(a.astype(np.float64), dst, src_transform=src.transform, src_crs=src.crs,
                  src_nodata=np.nan, dst_transform=t, dst_crs=WEB_MERCATOR, dst_nodata=np.nan,
                  resampling=method)  # fmt: skip
        return dst

    inside = ~np.isnan(warp(dem.data, dem, Resampling.nearest))
    levels = np.full((DIRECTIONS, h, w), NODATA, dtype=np.uint8)
    for k in range(DIRECTIONS):
        v = warp(pot[k], calc, Resampling.bilinear)
        ok = inside & ~np.isnan(v)
        levels[k][ok] = np.round(v[ok] * LEVELS).astype(np.uint8)
    shutil.rmtree(out, ignore_errors=True)
    size = 0
    files = []
    for i, rgba in enumerate(pack(levels)):
        path = render.write_png(out / f"{i}.png", rgba)
        size += path.stat().st_size
        files.append(f"{out.name}/{path.name}")
    known = levels != NODATA
    return {
        "files": files,
        "width": w,
        "height": h,
        "corners": [_corner(t, 0, 0), _corner(t, w, 0), _corner(t, w, h), _corner(t, 0, h)],
        "bytes": size,
        "no_data_share": round(float((inside & ~known.all(axis=0)).sum() / inside.sum()), 4),
    }


def manifest_entry(
    info: dict[str, Any], dem_title: str, date: str, limitations: list[str], cell_m: float
) -> dict[str, Any]:
    return {
        "title": "Wind loading (approximation)",
        "files": info["files"],
        "width": info["width"],
        "height": info["height"],
        "corners": info["corners"],
        "directions": DIRECTIONS,
        "levels": LEVELS,
        "encoding": ENCODING,
        "source": dem_title + " + Meta/WRI canopy height + the wind you choose",
        "resolution_m": round(cell_m),
        "date": date,
        "method": f"Shelter from upwind ground within {LOCAL_M:.0f} m and the slope break against "
        f"the ground out to {OUTLYING_M:,.0f} m (after Winstral et al. 2002), reduced in "
        "forest; scaled by how much snow the wind can carry (none below 24 km/h, then with the "
        "fourth power of wind speed).",
        "limitations": [
            "An approximation from terrain and wind. It does not know how much loose snow there is "
            "to move, and nobody has checked it against real snow here.",
            "Unmarked slopes can hold wind slabs too. Wind curls around peaks, runs along slopes "
            "and changes over short distances; one wind for the whole map cannot show that.",
            "Slabs often extend farther down a slope than the band marked below a ridge.",
            "Old wind slabs from before the chosen period are not shown.",
            *limitations,
        ],
    }


def products(
    dem: Grid,
    canopy: Grid,
    fetch: explore.ContextFetch | None,
    params: exposure.ExposureParams,
    tdir: Path,
) -> tuple[dict[str, Any], float]:
    """Compute and write the wind images of a region; returns their description and cell size."""
    calc, pot = potentials(dem, canopy, fetch, params)
    return write_images(calc, pot, dem, tdir / "wind"), calc.dx


def main() -> None:
    ap = argparse.ArgumentParser(description="Add the wind layer to a region that is already built")
    ap.add_argument("--region", type=Path, required=True)
    ap.add_argument("--params", type=Path, default=Path("pipeline/params/ates_v1.json"))
    ap.add_argument("--data", type=Path, default=Path("data/regions"))
    ap.add_argument("--tiles", type=Path, default=Path("tiles"))
    a = ap.parse_args()
    from terrain_pipeline import run  # run imports this module

    region = sources.Region.load(a.region)
    src, tdir = a.data / region.name, a.tiles / region.name
    path = tdir / "manifest.json"
    manifest = json.loads(path.read_text())
    fetch = explore.context_fetcher(src / "context_terrain")
    dem, gap_share = explore.fill_dem_gaps(grid.read(src / "dem.tif"), fetch)
    exposure_params = model.ModelParams.load(a.params).exposure
    info, cell = products(dem, grid.read(src / "canopy_cover.tif"), fetch, exposure_params, tdir)
    dem_src = sources.DEM_SOURCES[region.dem]
    own = run.region_limitations(region, dem_src, gap_share)
    manifest["explore"]["wind"] = manifest_entry(
        info, dem_src.title, datetime.now(UTC).date().isoformat(), own, cell
    )
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(json.dumps({k: info[k] for k in ("width", "height", "bytes", "no_data_share")}))


if __name__ == "__main__":
    main()
