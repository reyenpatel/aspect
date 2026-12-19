"""Download elevation and forest data onto a region's analysis grid.

All sources are read straight from public files over HTTP (range requests where the files are
cloud-optimised), so only the cells of the region are transferred. Licenses and terms are recorded
in docs/DATA_SOURCES.md. A region picks its elevation source with ``dem = "<key>"``
(``DEM_SOURCES``).

- **Elevation, US (``3dep_13``):** USGS 3DEP 1/3 arc-second (~10 m) seamless DEM, 1x1 degree tiles
  on AWS (``prd-tnm``), U.S. public domain. Resampled bilinearly onto the region grid.
- **Elevation, Canada (``mrdem_30``):** NRCan CanElevation MRDEM-30, a 30 m national DTM (one COG on
  AWS, ``canelevation-dem``), Open Government Licence - Canada. Resampled bilinearly.
- **Elevation, Switzerland (``swissalti3d_2m``):** swisstopo swissALTI3D, 2 m, 1x1 km COG tiles
  listed by swisstopo's STAC API (latest year per tile), free swisstopo geodata with mandatory
  source reference. Block-averaged to the region resolution; covers Switzerland only.
- **Forest:** Meta & WRI High Resolution Canopy Height Maps (2024), 1 m canopy height, global,
  CC BY 4.0. Converted to **percent canopy cover**: the share of 1 m cells with canopy height
  >= ``CANOPY_HEIGHT_M``, averaged onto the region grid. Global coverage lets the same forest
  input be used in the US region and at the Canadian validation sites (decision 0003).
"""

from __future__ import annotations

import functools
import http.client
import json
import math
import time
import tomllib
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import rasterio
from affine import Affine
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.io import MemoryFile
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds

from terrain_pipeline.grid import Grid

DEM_3DEP_13_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/current/"
    "n{lat:02d}w{lon:03d}/USGS_13_n{lat:02d}w{lon:03d}.tif"
)
MRDEM_30_URL = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif"
SWISSALTI3D_STAC = (
    "https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissalti3d/items"
)
SWISSALTI3D_TILE_M = 1000  # tiles are 1x1 km in LV95 (EPSG:2056)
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
    forecast_name: str = ""
    forecast_url: str = ""
    limitations: tuple[str, ...] = field(default_factory=tuple)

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
            forecast_name=cfg.get("forecast", {}).get("name", ""),
            forecast_url=cfg.get("forecast", {}).get("url", ""),
            limitations=tuple(cfg.get("limitations", [])),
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


def fetch_dem_mrdem30(target: Grid) -> Grid:
    """NRCan MRDEM-30 elevation (metres) on ``target``'s grid; NaN outside Canada."""
    out = np.full(target.shape, np.nan)
    with rasterio.open(f"/vsicurl/{MRDEM_30_URL}") as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=out,
            src_nodata=src.nodata,
            dst_transform=target.transform,
            dst_crs=target.crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
    return target.with_data(out)


def _get_bytes(url: str, attempts: int = 4) -> bytes:
    """GET with a timeout and retries (swisstopo's servers occasionally stall a request)."""
    req = urllib.request.Request(url, headers={"User-Agent": "aspect-terrain-pipeline"})
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body: bytes = resp.read()
            return body
        except (OSError, http.client.HTTPException):
            if i == attempts - 1:
                raise
            time.sleep(2 * 2**i)
    raise AssertionError("unreachable")


def _get_json(url: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_get_bytes(url))
    return data


@functools.lru_cache(maxsize=8)
def tiles_swissalti3d(lonlat: tuple[float, float, float, float], gsd: float = 2.0) -> list[str]:
    """URLs of the swissALTI3D tiles (``gsd`` 0.5 or 2 m) covering a lon/lat box, latest
    acquisition year per 1x1 km tile. Empty outside Switzerland."""
    query = urllib.parse.urlencode({"bbox": ",".join(f"{v:.5f}" for v in lonlat), "limit": 100})
    url: str | None = f"{SWISSALTI3D_STAC}?{query}"
    latest: dict[str, tuple[str, str]] = {}  # "E-N" -> (year, asset href)
    while url:
        page = _get_json(url)
        for item in page["features"]:
            _, year, key = item["id"].rsplit("_", 2)  # swissalti3d_<year>_<E>-<N>
            for asset in item["assets"].values():
                href = asset["href"]
                is_tif = href.endswith(".tif") and float(asset.get("eo:gsd", -1)) == gsd
                if is_tif and (key not in latest or year > latest[key][0]):
                    latest[key] = (year, href)
        url = next((ln["href"] for ln in page.get("links", []) if ln["rel"] == "next"), None)
    return [latest[k][1] for k in sorted(latest)]


def fetch_dem_swissalti3d(target: Grid, gsd: float = 2.0) -> Grid:
    """swissALTI3D elevation (metres) on ``target``'s grid; NaN outside Switzerland.

    Tiles are mosaicked in LV95 at the target resolution by block-averaging the 2 m cells (tile
    edges fall on whole 10 m blocks, so there are no seams), then reprojected bilinearly. When the
    target grid is itself LV95 at a divisor of 1 km, the reprojection is an exact copy.
    """
    lv95 = CRS.from_epsg(2056)
    k = round(target.dx / gsd)
    res = k * gsd
    if abs(res - target.dx) > 1e-6 or SWISSALTI3D_TILE_M % res:
        raise ValueError(f"resolution {target.dx} m must be a multiple of {gsd} m dividing 1 km")
    left, bottom, right, top = transform_bounds(target.crs, lv95, *target.bounds, densify_pts=21)
    t = SWISSALTI3D_TILE_M
    left, bottom = math.floor(left / t) * t, math.floor(bottom / t) * t
    right, top = math.ceil(right / t) * t, math.ceil(top / t) * t
    w, h = round((right - left) / res), round((top - bottom) / res)
    mosaic = np.full((h, w), np.nan)
    n = t // round(res)  # cells per tile side at target resolution
    for url in tiles_swissalti3d(grid_lonlat_bounds(target), gsd):
        # small files (1-4 MB): fetched whole with timeouts and retries, since GDAL's /vsicurl/
        # could hang indefinitely on a stalled request here
        with MemoryFile(_get_bytes(url)) as mem, mem.open() as src:
            a = src.read(1, masked=True).astype(np.float64).filled(np.nan)
            tl_x, tl_y = src.transform.c, src.transform.f
        if a.shape[0] % k or a.shape[1] % k:
            continue  # not a standard 1x1 km tile
        block = a.reshape(a.shape[0] // k, k, a.shape[1] // k, k)
        # a 10 m cell with any missing 2 m cell is no data (border tiles are partly empty)
        cells = block.mean(axis=(1, 3))
        c0, r0 = round((tl_x - left) / res), round((top - tl_y) / res)
        if r0 < 0 or c0 < 0 or r0 + n > h or c0 + n > w:
            continue  # outside the mosaic (the STAC bbox query is slightly generous)
        mosaic[r0 : r0 + n, c0 : c0 + n] = cells
    out = np.full(target.shape, np.nan)
    reproject(
        source=mosaic,
        destination=out,
        src_transform=Affine(res, 0, left, 0, -res, top),
        src_crs=lv95,
        src_nodata=np.nan,
        dst_transform=target.transform,
        dst_crs=target.crs,
        dst_nodata=np.nan,
        resampling=Resampling.bilinear,
    )
    return target.with_data(out)


@dataclass(frozen=True)
class DemSource:
    """An elevation source a region can name with ``dem = "<key>"``."""

    title: str  # shown as the layer source in the viewer
    attribution: str  # required credit, shown on the map
    native_res_m: float
    files: Callable[[tuple[float, float, float, float]], list[str]]
    fetch: Callable[[Grid], Grid]


DEM_SOURCES: dict[str, DemSource] = {
    "3dep_13": DemSource(
        title="USGS 3DEP 1/3 arc-second DEM",
        attribution="Elevation: USGS 3DEP.",
        native_res_m=10.0,
        files=lambda lonlat: tiles_3dep_13(lonlat),
        fetch=lambda g: fetch_dem_3dep(g),
    ),
    "mrdem_30": DemSource(
        title="NRCan CanElevation MRDEM-30 (30 m)",
        attribution="Elevation: contains information licensed under the Open Government Licence "
        "- Canada (NRCan, CanElevation MRDEM-30).",
        native_res_m=30.0,
        files=lambda lonlat: [MRDEM_30_URL],
        fetch=lambda g: fetch_dem_mrdem30(g),
    ),
    "swissalti3d_2m": DemSource(
        title="swisstopo swissALTI3D (2 m, averaged to 10 m)",
        attribution="Elevation: © swisstopo (swissALTI3D).",
        native_res_m=2.0,
        files=lambda lonlat: tiles_swissalti3d(lonlat),
        fetch=lambda g: fetch_dem_swissalti3d(g),
    ),
}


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
