"""Process a raster in tiles with a halo, so a whole range never has to fit in memory.

A local operator (slope, curvature, wind shelter, ...) that reads ``halo`` cells around each output
cell gives exactly the same answer tiled as on the whole array, because each tile is read with
``halo`` extra cells on every side and only its core is written. ``tests/test_tiling.py`` checks
this.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import rasterio
from rasterio.windows import Window

FloatArray = npt.NDArray[np.float64]
# (dem block in metres with halo, dx, dy) -> result block of the same shape
LocalOp = Callable[[FloatArray, float, float], FloatArray]


@dataclass(frozen=True)
class Tile:
    core: Window  # cells this tile is responsible for
    read: Window  # core plus halo, clipped to the raster
    core_in_read: tuple[slice, slice]  # where the core sits inside the read block


def tiles(height: int, width: int, size: int, halo: int) -> Iterator[Tile]:
    if size <= 0 or halo < 0:
        raise ValueError("size must be > 0 and halo >= 0")
    for r0 in range(0, height, size):
        for c0 in range(0, width, size):
            h = min(size, height - r0)
            w = min(size, width - c0)
            rr0, cc0 = max(0, r0 - halo), max(0, c0 - halo)
            rr1, cc1 = min(height, r0 + h + halo), min(width, c0 + w + halo)
            yield Tile(
                core=Window(c0, r0, w, h),
                read=Window(cc0, rr0, cc1 - cc0, rr1 - rr0),
                core_in_read=(slice(r0 - rr0, r0 - rr0 + h), slice(c0 - cc0, c0 - cc0 + w)),
            )


def apply_array(
    dem: FloatArray, op: LocalOp, dx: float, dy: float, size: int, halo: int
) -> FloatArray:
    """Run ``op`` tile by tile over an in-memory array (used by tests and small areas)."""
    out = np.full(dem.shape, np.nan)
    for t in tiles(dem.shape[0], dem.shape[1], size, halo):
        r, c = t.read.row_off, t.read.col_off
        block = dem[r : r + t.read.height, c : c + t.read.width]
        res = op(block, dx, dy)[t.core_in_read]
        out[
            t.core.row_off : t.core.row_off + t.core.height,
            t.core.col_off : t.core.col_off + t.core.width,
        ] = res
    return out


def apply_file(
    src_path: str | Path,
    dst_path: str | Path,
    op: LocalOp,
    size: int = 1024,
    halo: int = 1,
    dtype: str = "float32",
    nodata: float = -9999.0,
) -> Path:
    """Run ``op`` over a GeoTIFF tile by tile, writing a GeoTIFF on the same grid."""
    dst_path = Path(dst_path)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(src_path) as src:
        dx, dy = abs(src.transform.a), abs(src.transform.e)
        profile = src.profile.copy()
        profile.update(
            driver="GTiff",
            dtype=dtype,
            nodata=nodata,
            count=1,
            compress="deflate",
            tiled=True,
            blockxsize=256,
            blockysize=256,
        )
        with rasterio.open(dst_path, "w", **profile) as dst:
            for t in tiles(src.height, src.width, size, halo):
                block = np.ma.filled(
                    src.read(1, window=t.read, masked=True).astype(np.float64), np.nan
                )
                res = op(block, dx, dy)[t.core_in_read]
                dst.write(np.where(np.isnan(res), nodata, res).astype(dtype), 1, window=t.core)
    return dst_path
