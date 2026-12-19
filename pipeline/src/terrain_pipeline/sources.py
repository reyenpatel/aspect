"""Download elevation and forest data onto a region's analysis grid.

Both sources are read straight from public cloud-optimised files over HTTP range requests, so only
the cells of the region are transferred. Licenses and terms are recorded in docs/DATA_SOURCES.md.

- **Elevation:** USGS 3DEP 1/3 arc-second (~10 m) seamless DEM, 1x1 degree tiles on AWS
  (``prd-tnm``), U.S. public domain. Resampled bilinearly onto the region grid.
- **Forest:** Meta & WRI High Resolution Canopy Height Maps (2024), 1 m canopy height, global,
  CC BY 4.0. Converted to **percent canopy cover**: the share of 1 m cells with canopy height
  >= ``CANOPY_HEIGHT_M``, averaged onto the region grid. Global coverage lets the same forest
  input be used in the US region and at the Canadian validation sites (decision 0003).
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import rasterio
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds

from terrain_pipeline.grid import Grid

DEM_3DEP_13_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/"
    "n{lat:02d}w{lon:03d}/USGS_13_n{lat:02d}w{lon:03d}.tif"
)
META_CHM_URL = (
    "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{qk}.tif"
)
META_CHM_ZOOM = 9
CANOPY_HEIGHT_M = 5.0  # FAO forest definition: trees able to reach 5 m


@dataclass(frozen=True)
class Region:
    name: str
    title: str
    bbox: tuple[float, float, float, float]  # lon/lat: west, south, east, north
    crs: CRS
    resolution_m: float
    dem: str
    canopy: str

    @classmethod
    def load(cls, path: str | Path) -> Region:
        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
        w, s, e, n = (float(v) for v in cfg["bbox"])
        return cls(
            name=cfg["name"],
            title=cfg["title"],
            bbox=(w, s, e, n),
            crs=CRS.from_string(cfg["crs"]),
            resolution_m=float(cfg["resolution_m"]),
            dem=cfg["dem"],
            canopy=cfg["canopy"],
        )

    def empty_grid(self) -> Grid:
        """The region's analysis grid: its bbox in the projected CRS, snapped to the resolution."""
        left, bottom, right, top = transform_bounds(
            "EPSG:4326", self.crs, *self.bbox, densify_pts=21
        )
        r = self.resolution_m
        left, bottom = math.floor(left / r) * r, math.floor(bottom / r) * r
        right, top = math.ceil(right / r) * r, math.ceil(top / r) * r
        w, h = round((right - left) / r), round((top - bottom) / r)
        return Grid(np.full((h, w), np.nan), Affine(r, 0, left, 0, -r, top), self.crs)


def grid_lonlat_bounds(target: Grid) -> tuple[float, float, float, float]:
    w, s, e, n = transform_bounds(target.crs, "EPSG:4326", *target.bounds, densify_pts=21)
    return (float(w), float(s), float(e), float(n))


def tiles_3dep_13(lonlat: tuple[float, float, float, float]) -> list[str]:
    """URLs of the 1x1 degree tiles covering a lon/lat box (western hemisphere, northern
    latitudes)."""
    w, s, e, n = lonlat
    urls = []
    for lat_top in range(math.floor(s) + 1, math.ceil(n) + 1):
        # tile nXXwYYY spans latitudes XX-1..XX and longitudes -YYY..-YYY+1
        for lon_west in range(math.floor(-e) + 1, math.ceil(1 - w)):
            urls.append(DEM_3DEP_13_URL.format(lat=lat_top, lon=lon_west))
    return urls


def fetch_dem_3dep(target: Grid) -> Grid:
    """3DEP 1/3 arc-second elevation (metres) on ``target``'s grid; NaN where no tile covers."""
    out = np.full(target.shape, np.nan)
    for url in tiles_3dep_13(grid_lonlat_bounds(target)):
        part = np.full(target.shape, np.nan)
        with rasterio.open(f"/vsicurl/{url}") as src:
            reproject(
                source=rasterio.band(src, 1),
                destination=part,
                dst_transform=target.transform,
                dst_crs=target.crs,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
        out = np.where(np.isnan(out), part, out)
    return target.with_data(out)


def quadkey(lon: float, lat: float, zoom: int) -> str:
    n = 2**zoom
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    digits = []
    for i in range(zoom, 0, -1):
        mask = 1 << (i - 1)
        digits.append(str((1 if x & mask else 0) + (2 if y & mask else 0)))
    return "".join(digits)


def quadkeys_covering(lonlat: tuple[float, float, float, float], zoom: int) -> list[str]:
    w, s, e, n = lonlat
    keys = {quadkey(lon, lat, zoom) for lon in np.linspace(w, e, 9) for lat in np.linspace(s, n, 9)}
    return sorted(keys)


def _block_mean(a: npt.NDArray[np.float32], k: int) -> npt.NDArray[np.float32]:
    h, w = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    out: npt.NDArray[np.float32] = a[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))
    return out


def fetch_canopy_cover_meta(
    target: Grid, height_m: float = CANOPY_HEIGHT_M, block: int = 4, strip_rows: int = 2048
) -> Grid:
    """Percent canopy cover (0-100) on ``target``'s grid from Meta/WRI 1 m canopy height.

    The 1 m height map is thresholded at ``height_m``, averaged over ``block`` x ``block`` cells in
    the source projection (a ~4 m cover fraction), then area-averaged onto the target grid.
    Rows are streamed in strips so memory stays bounded for whole ranges.
    """
    total = np.zeros(target.shape)
    weight = np.zeros(target.shape)
    for qk in quadkeys_covering(grid_lonlat_bounds(target), META_CHM_ZOOM):
        url = f"/vsicurl/{META_CHM_URL.format(qk=qk)}"
        try:
            src = rasterio.open(url)
        except RasterioIOError:
            continue  # tile absent (e.g. open water): leaves "no data"
        with src:
            bounds = transform_bounds(target.crs, src.crs, *target.bounds, densify_pts=21)
            win = from_bounds(*bounds, transform=src.transform).round_offsets().round_lengths()
            win = win.intersection(Window(0, 0, src.width, src.height))
            r0, r1 = int(win.row_off), int(win.row_off + win.height)
            step = strip_rows - strip_rows % block
            for rs in range(r0, r1, step):
                h = min(step, r1 - rs)
                h -= h % block
                if h <= 0:
                    break
                w_ = int(win.width) - int(win.width) % block
                strip_win = Window(win.col_off, rs, w_, h)
                chm = src.read(1, window=strip_win)
                frac = _block_mean((chm >= height_m).astype(np.float32), block)
                tr = src.window_transform(strip_win) @ Affine.scale(block)
                part = np.full(target.shape, np.nan)
                reproject(
                    source=frac.astype(np.float64),
                    destination=part,
                    src_transform=tr,
                    src_crs=src.crs,
                    src_nodata=np.nan,
                    dst_transform=target.transform,
                    dst_crs=target.crs,
                    dst_nodata=np.nan,
                    resampling=Resampling.average,
                )
                ok = ~np.isnan(part)
                total[ok] += part[ok]
                weight[ok] += 1
    with np.errstate(invalid="ignore", divide="ignore"):
        cover = np.where(weight > 0, 100.0 * total / weight, np.nan)
    return target.with_data(cover)
