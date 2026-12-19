"""Render categorical layers to XYZ web-map tiles (EPSG:3857, 256 px PNG, ``{z}/{x}/{y}.png``)."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import numpy.typing as npt
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds

from terrain_pipeline import render
from terrain_pipeline.grid import Grid

TILE = 256
WEB_MERCATOR = CRS.from_epsg(3857)
HALF = 20037508.342789244  # half the web-mercator world width, metres
OUTSIDE = -2  # outside the processed area: transparent (distinct from in-area "no data")


def lonlat_to_tile(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def tile_transform(z: int, x: int, y: int) -> Affine:
    size = 2 * HALF / 2**z
    return Affine(size / TILE, 0, -HALF + x * size, 0, -size / TILE, HALF - y * size)


def tiles_for(lonlat: tuple[float, float, float, float], z: int) -> Iterator[tuple[int, int]]:
    w, s, e, n = lonlat
    x0, y0 = lonlat_to_tile(w, n, z)
    x1, y1 = lonlat_to_tile(e, s, z)
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            yield x, y


def write_tiles(
    classes: Grid, colors: npt.NDArray[np.uint8], out_dir: Path, zooms: range
) -> dict[str, int]:
    """Write tiles for a class grid (values = class index, -1 = no data, NaN = outside).

    Returns the tile count and total bytes.
    """
    src = np.where(np.isnan(classes.data), OUTSIDE, classes.data).astype(np.int16)
    lonlat = transform_bounds(classes.crs, "EPSG:4326", *classes.bounds, densify_pts=21)
    count = size = 0
    for z in zooms:
        for x, y in tiles_for(lonlat, z):
            dst = np.full((TILE, TILE), OUTSIDE, dtype=np.int16)
            reproject(
                source=src,
                destination=dst,
                src_transform=classes.transform,
                src_crs=classes.crs,
                src_nodata=OUTSIDE,
                dst_transform=tile_transform(z, x, y),
                dst_crs=WEB_MERCATOR,
                dst_nodata=OUTSIDE,
                resampling=Resampling.nearest,
            )
            if (dst == OUTSIDE).all():
                continue
            rgba = render.classes_to_rgba(dst, colors, nodata=-1)
            path = out_dir / str(z) / str(x) / f"{y}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            data = render.png_bytes(rgba)
            path.write_bytes(data)
            count += 1
            size += len(data)
    return {"tiles": count, "bytes": size}
