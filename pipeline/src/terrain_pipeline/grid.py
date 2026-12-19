"""A georeferenced 2-D array, and reading/writing it as GeoTIFF."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import rasterio
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.warp import reproject


@dataclass(frozen=True)
class Grid:
    """``data`` is float64 with NaN for no data; row 0 is the north edge."""

    data: npt.NDArray[np.float64]
    transform: Affine
    crs: CRS

    @property
    def shape(self) -> tuple[int, int]:
        return (int(self.data.shape[0]), int(self.data.shape[1]))

    @property
    def dx(self) -> float:
        return float(abs(self.transform.a))

    @property
    def dy(self) -> float:
        return float(abs(self.transform.e))

    @property
    def cell_area(self) -> float:
        return self.dx * self.dy

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        h, w = self.shape
        left, top = self.transform * (0, 0)
        right, bottom = self.transform * (w, h)
        return (min(left, right), min(top, bottom), max(left, right), max(top, bottom))

    def with_data(self, data: npt.ArrayLike) -> Grid:
        arr = np.asarray(data, dtype=np.float64)
        if arr.shape != self.data.shape:
            raise ValueError(f"shape {arr.shape} != {self.data.shape}")
        return replace(self, data=arr)

    def resample_onto(self, target: Grid, method: Resampling = Resampling.nearest) -> Grid:
        """This grid's values on ``target``'s cells (NaN outside this grid)."""
        out = np.full(target.shape, np.nan)
        reproject(
            source=self.data,
            destination=out,
            src_transform=self.transform,
            src_crs=self.crs,
            src_nodata=np.nan,
            dst_transform=target.transform,
            dst_crs=target.crs,
            dst_nodata=np.nan,
            resampling=method,
        )
        return target.with_data(out)


def read(path: str | Path, band: int = 1) -> Grid:
    with rasterio.open(path) as src:
        arr = src.read(band, masked=True).astype(np.float64)
        data = np.ma.filled(arr, np.nan)
        if src.crs is None:
            raise ValueError(f"{path}: no CRS")
        return Grid(data=data, transform=src.transform, crs=src.crs)


def write(
    path: str | Path,
    grid: Grid,
    dtype: str = "float32",
    nodata: float = -9999.0,
    tags: dict[str, Any] | None = None,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.where(np.isnan(grid.data), nodata, grid.data).astype(dtype)
    profile = {
        "driver": "GTiff",
        "height": grid.shape[0],
        "width": grid.shape[1],
        "count": 1,
        "dtype": dtype,
        "crs": grid.crs,
        "transform": grid.transform,
        "nodata": nodata,
        "compress": "deflate",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
        if tags:
            dst.update_tags(**{k: str(v) for k, v in tags.items()})
    return path
