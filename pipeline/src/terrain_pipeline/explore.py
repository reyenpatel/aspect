"""Products for the 3D explorer: elevation tiles, click-to-inspect value tiles and exposure zones.

- **Terrain tiles** (``terrain/{z}/{x}/{y}.png``): the region's own DEM in Terrarium encoding
  (``elev = R * 256 + G + B / 256 - 32768``), so the 3D surface is the same elevation the classes
  were computed from. Outside the DEM (and in a margin around the region, for the horizon) pixels
  come from open global elevation tiles; the overlays stay transparent there.
- **Inspect tiles** (``inspect/{z}/{x}/{y}.png``, one zoom): per-pixel values the viewer reads on
  click. See :data:`INSPECT_ENCODING`; alpha is always 255 so browsers do not alter the colour
  values.
- **Zones** (``zones.geojson``): connected patches of ATES complex or extreme terrain, with per-zone
  statistics, so the viewer can list, rank and fly to them.
"""

from __future__ import annotations

import http.client
import json
import math
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning
from rasterio.features import rasterize, shapes, sieve
from rasterio.fill import fillnodata
from rasterio.io import MemoryFile
from rasterio.warp import reproject, transform, transform_bounds, transform_geom

from terrain_pipeline import render
from terrain_pipeline.grid import Grid
from terrain_pipeline.sources import _get_bytes
from terrain_pipeline.tiles import TILE, WEB_MERCATOR, tile_transform, tiles_for

TERRARIUM_OFFSET = 32768.0
ATES_NODATA = 7  # 3-bit field value for "no data / outside"
ASPECT_FLAT = 31
ASPECT_BIN_DEG = 15.0  # 24 bins

INSPECT_ENCODING = {
    "r": "bits 0-2 ATES class (0-4; 7 = no data), bit 3 potential release area, "
    "bit 4 gully trap, bit 5 cliff, bit 6 abrupt transition",
    "g": "bits 0-6 slope in whole degrees (0-90; 127 = no data), bit 7 reached by modelled "
    "avalanche runout",
    "b": "bits 0-4 aspect bin (0-23, 15 degrees each, centred on 0 = N; 31 = flat/no data), "
    "bits 5-6 forest category (0 open, 1 sparse, 2 mixed, 3 dense)",
}


def encode_terrarium(elev: npt.ArrayLike) -> npt.NDArray[np.uint8]:
    """RGBA Terrarium pixels for elevations in metres (NaN -> 0 m)."""
    z = np.nan_to_num(np.asarray(elev, dtype=np.float64), nan=0.0)
    # quarter-metre steps: far below DEM accuracy, and the PNGs compress ~3x better
    v = np.clip(np.round((z + TERRARIUM_OFFSET) * 4) / 4, 0, 65535.75)
    whole = np.floor(v)
    out = np.empty((*z.shape, 4), dtype=np.uint8)
    out[..., 0] = (whole // 256).astype(np.uint8)
    out[..., 1] = (whole % 256).astype(np.uint8)
    out[..., 2] = np.floor((v - whole) * 256).astype(np.uint8)
    out[..., 3] = 255
    return out


def decode_terrarium(rgba: npt.NDArray[np.uint8]) -> npt.NDArray[np.float64]:
    r, g, b = (rgba[..., i].astype(np.float64) for i in range(3))
    return r * 256 + g + b / 256 - TERRARIUM_OFFSET


def _lonlat(g: Grid) -> tuple[float, float, float, float]:
    w, s, e, n = transform_bounds(g.crs, "EPSG:4326", *g.bounds, densify_pts=21)
    return (w, s, e, n)


def outline(g: Grid, per_side: int = 40) -> list[list[float]]:
    """The grid's edge as a closed lon/lat ring (densified, so it follows the projection)."""
    w, s, e, n = g.bounds
    t = np.linspace(0.0, 1.0, per_side, endpoint=False)
    xs = np.concatenate([w + (e - w) * t, np.full_like(t, e), e - (e - w) * t, np.full_like(t, w)])
    ys = np.concatenate([np.full_like(t, s), s + (n - s) * t, np.full_like(t, n), n - (n - s) * t])
    lon, lat = transform(g.crs, "EPSG:4326", xs.tolist(), ys.tolist())
    ring = [[round(a, 6), round(b, 6)] for a, b in zip(lon, lat, strict=True)]
    return [*ring, ring[0]]


# Open global elevation tiles (Tilezen/Mapzen "Terrain Tiles" on AWS Open Data, Terrarium PNG):
# used only *outside* the region DEM, so the 3D surface continues past the region edge.
CONTEXT_TERRAIN_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
# Attribution per https://github.com/tilezen/joerd/blob/master/docs/attribution.md, for the data
# sources that cover our regions (US, Canada, Switzerland).
CONTEXT_TERRAIN_ATTRIBUTION = (
    "Surrounding 3D terrain: Tilezen Terrain Tiles (AWS Open Data). United States 3DEP and global "
    "GMTED2010 and SRTM terrain data courtesy of the U.S. Geological Survey; Canada terrain data "
    "contains information licensed under the Open Government Licence - Canada; Europe terrain "
    "data produced using Copernicus data and information funded by the European Union - EU-DEM "
    "layers; global ETOPO1 terrain data U.S. NOAA."
)
# zoom -> margin around the region (share of its size) filled with context terrain
CONTEXT_PAD = {8: 3.0, 9: 3.0, 10: 2.0, 11: 1.5, 12: 0.8, 13: 0.3}
ContextFetch = Callable[[int, int, int], "npt.NDArray[np.float64] | None"]


def read_png(data: bytes) -> npt.NDArray[np.uint8]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with MemoryFile(data) as mem, mem.open() as src:
            out: npt.NDArray[np.uint8] = np.moveaxis(src.read(), 0, -1)
            return out


def context_fetcher(cache_dir: Path) -> ContextFetch:
    """Fetch (and cache) a global Terrarium tile as elevations; None when unavailable."""

    def fetch(z: int, x: int, y: int) -> npt.NDArray[np.float64] | None:
        path = cache_dir / str(z) / str(x) / f"{y}.png"
        if not path.exists():
            try:
                data = _get_bytes(CONTEXT_TERRAIN_URL.format(z=z, x=x, y=y))
            except (OSError, http.client.HTTPException):
                return None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        rgba = read_png(path.read_bytes())
        return decode_terrarium(rgba) if rgba.shape[:2] == (TILE, TILE) else None

    return fetch


def context_dem(target: Grid, fetch: ContextFetch, z: int = 13) -> Grid:
    """Context elevation (``fetch`` tiles at zoom ``z``) resampled onto ``target`` (bilinear).

    Used to fill gaps in a region DEM (e.g. across a national border). NaN where no tile came back.
    """
    tiles = list(tiles_for(_lonlat(target), z))
    xs, ys = [t[0] for t in tiles], [t[1] for t in tiles]
    x0, y0 = min(xs), min(ys)
    mosaic = np.full(((max(ys) - y0 + 1) * TILE, (max(xs) - x0 + 1) * TILE), np.nan)
    for x, y in tiles:
        elev = fetch(z, x, y)
        if elev is not None:
            r, c = (y - y0) * TILE, (x - x0) * TILE
            mosaic[r : r + TILE, c : c + TILE] = elev
    out = np.full(target.shape, np.nan)
    reproject(
        source=mosaic,
        destination=out,
        src_transform=tile_transform(z, x0, y0),
        src_crs=WEB_MERCATOR,
        src_nodata=np.nan,
        dst_transform=target.transform,
        dst_crs=target.crs,
        dst_nodata=np.nan,
        resampling=Resampling.bilinear,
    )
    return target.with_data(out)


def fill_dem_gaps(dem: Grid, fetch: ContextFetch, z: int = 13) -> tuple[Grid, float]:
    """``dem`` with NaN cells filled from context elevation; returns the filled share of cells."""
    gaps = np.isnan(dem.data)
    if not gaps.any():
        return dem, 0.0
    ctx = context_dem(dem, fetch, z).data
    filled = np.where(gaps, ctx, dem.data)
    share = float((gaps & ~np.isnan(ctx)).mean())
    return dem.with_data(filled), share


def relief_stops(dem: Grid) -> list[int]:
    """Elevation percentiles (2, 35, 70, 90, 99) for the viewer's natural colour ramp."""
    z = dem.data[~np.isnan(dem.data)]
    return [int(v) for v in np.percentile(z, [2, 35, 70, 90, 99])] if z.size else []


def _pad(
    lonlat: tuple[float, float, float, float], frac: float
) -> tuple[float, float, float, float]:
    w, s, e, n = lonlat
    dx, dy = (e - w) * frac, (n - s) * frac
    return (w - dx, max(-85.0, s - dy), e + dx, min(85.0, n + dy))


def write_terrain_tiles(
    dem: Grid,
    out_dir: Path,
    zooms: range,
    context: ContextFetch | None = None,
    context_pad: dict[int, float] | None = None,
    outside: float | None = None,
) -> dict[str, int]:
    """Terrarium tiles of ``dem`` (bilinear).

    Pixels outside the DEM come from ``context`` (global elevation tiles) when given, else they are
    extended from the nearest DEM cells. With context, the tile set also covers a margin around the
    region (``context_pad``: zoom -> margin as a share of the region size; coarse zooms reach far,
    for the horizon of a tilted view), so the 3D surface never ends in a flat edge nearby. With
    ``outside`` (metres), pixels outside the DEM get that flat base instead and no context is used:
    the region stands as a cut-out block that ends where its data ends.
    """
    if context_pad is None:
        context_pad = CONTEXT_PAD
    if outside is not None:  # cut-out block: no surroundings, flat base around the region
        context, context_pad = None, {}
    count = size = 0
    src = np.where(np.isnan(dem.data), -99999.0, dem.data)
    region = _lonlat(dem)
    for z in zooms:
        pad = context_pad.get(z, 0.0) if context else 0.0
        cover = _pad(region, pad) if pad else region
        for x, y in tiles_for(cover, z):
            dst = np.full((TILE, TILE), np.nan)
            reproject(
                source=src,
                destination=dst,
                src_transform=dem.transform,
                src_crs=dem.crs,
                src_nodata=-99999.0,
                dst_transform=tile_transform(z, x, y),
                dst_crs=WEB_MERCATOR,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
            known = ~np.isnan(dst)
            if outside is not None:
                if not known.any():
                    continue
                dst = np.where(known, dst, outside)
            elif not known.all():
                ctx = context(z, x, y) if context else None
                if ctx is not None:
                    dst = np.where(known, dst, ctx)
                elif known.any():
                    filled = fillnodata(
                        np.where(known, dst, 0).astype(np.float32),
                        mask=known.astype(np.uint8),
                        max_search_distance=2 * TILE,
                        smoothing_iterations=0,
                    )
                    dst = np.where(known, dst, filled)
                    dst[np.isnan(dst)] = np.nanmean(dst[known])
                else:
                    continue
            data = render.png_bytes(encode_terrarium(dst))
            path = out_dir / str(z) / str(x) / f"{y}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            count += 1
            size += len(data)
    return {"tiles": count, "bytes": size}


def smooth_class_tiles(
    classes: Grid,
    colors: npt.NDArray[np.uint8],
    out_dir: Path,
    zooms: range,
    smooth_m: float = 40.0,
) -> dict[str, int]:
    """Colour tiles of a class grid with smooth class boundaries instead of stair-stepped cells.

    Each class's presence (0/1) is blurred over about ``smooth_m`` (two box filters, close to a
    Gaussian), resampled bilinearly into each tile pixel, and the pixel takes the class with the
    most weight: boundaries become curves at every zoom. Display only; values for inspection stay
    exact (inspect tiles). ``classes.data``: class index, -1 no data, NaN outside.
    """
    from terrain_pipeline.terrain import uniform_mean

    c = classes.data
    inside = ~np.isnan(c)
    win = max(1, round(smooth_m / classes.dx / 2)) * 2 + 1
    ids = list(range(-1, len(colors)))
    weights = []
    for k in ids:
        w = np.where(inside, (c == k).astype(np.float64), np.nan)
        w = uniform_mean(uniform_mean(w, win), win) if win > 1 else w
        weights.append(np.nan_to_num(w, nan=0.0).astype(np.float32))
    inside_w = inside.astype(np.float32)
    count = size = 0
    for z in zooms:
        for x, y in tiles_for(_lonlat(classes), z):
            tr = tile_transform(z, x, y)

            def warp(a: npt.NDArray[np.float32], tr: Any = tr) -> npt.NDArray[np.float32]:
                dst = np.zeros((TILE, TILE), dtype=np.float32)
                reproject(source=a, destination=dst, src_transform=classes.transform,
                          src_crs=classes.crs, dst_transform=tr, dst_crs=WEB_MERCATOR,
                          resampling=Resampling.bilinear)  # fmt: skip
                return dst

            cover = warp(inside_w)
            if (cover < 0.5).all():
                continue
            stack = np.stack([warp(w) for w in weights])
            best = np.array(ids)[np.argmax(stack, axis=0)]
            cls = np.where(cover >= 0.5, best, -2)
            rgba = render.classes_to_rgba(cls, colors, nodata=-1)
            data = render.png_bytes(rgba)
            path = out_dir / str(z) / str(x) / f"{y}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            count += 1
            size += len(data)
    return {"tiles": count, "bytes": size}


def simplify(ring: list[list[float]], tol: float) -> list[list[float]]:
    """Douglas-Peucker simplification of a closed ring (removes the 25 m stair steps of a traced
    raster outline before smoothing). Returns the ring closed; tiny rings may collapse to < 4."""
    pts = np.asarray(ring[:-1] if ring and ring[0] == ring[-1] else ring, dtype=np.float64)
    if len(pts) < 4:
        return ring
    # split the ring at its first point and the point farthest from it, simplify both halves
    far = int(np.argmax(((pts - pts[0]) ** 2).sum(axis=1)))
    keep = np.zeros(len(pts) + 1, dtype=bool)
    loop = np.vstack([pts, pts[:1]])
    keep[[0, far, len(pts)]] = True
    stack = [(0, far), (far, len(pts))]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = loop[b] - loop[a]
        rel = loop[a + 1 : b] - loop[a]
        norm = math.hypot(seg[0], seg[1])
        d = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / norm if norm else np.hypot(*rel.T)
        i = int(np.argmax(d))
        if d[i] > tol:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    return [[float(x), float(y)] for x, y in loop[keep]]


def chaikin(ring: list[list[float]], rounds: int = 2) -> list[list[float]]:
    """Corner-cutting smoothing of a closed ring (keeps it closed)."""
    pts = ring[:-1] if ring and ring[0] == ring[-1] else ring
    for _ in range(rounds):
        if len(pts) < 3:
            break
        nxt = []
        for i, p in enumerate(pts):
            q = pts[(i + 1) % len(pts)]
            nxt.append([0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]])
            nxt.append([0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]])
        pts = nxt
    out = [[round(p[0], 5), round(p[1], 5)] for p in pts]
    return [*out, out[0]] if out else out


def pack_inspect(
    ates: npt.ArrayLike,
    slope: npt.ArrayLike,
    aspect: npt.ArrayLike,
    release: npt.ArrayLike,
    reached: npt.ArrayLike,
    traps: npt.ArrayLike,
    forest: npt.ArrayLike,
) -> npt.NDArray[np.uint8]:
    """Pack per-cell values into RGB bytes (shape ``(..., 3)``) per :data:`INSPECT_ENCODING`.

    Inputs share a shape; ``ates`` < 0 or NaN slope means no data.
    """
    a = np.asarray(ates, dtype=np.float64)
    s = np.asarray(slope, dtype=np.float64)
    asp = np.asarray(aspect, dtype=np.float64)
    a_ok = ~np.isnan(a) & (a >= 0) & (a <= 4)
    r = np.where(a_ok, np.nan_to_num(a), ATES_NODATA).astype(np.uint8)
    r |= (np.nan_to_num(np.asarray(release, dtype=np.float64)) > 0).astype(np.uint8) << 3
    t = np.nan_to_num(np.asarray(traps, dtype=np.float64)).astype(np.uint8) & 7
    r |= t << 4
    g = np.where(np.isnan(s), 127, np.clip(np.round(np.nan_to_num(s)), 0, 90)).astype(np.uint8)
    g |= (np.nan_to_num(np.asarray(reached, dtype=np.float64)) > 0).astype(np.uint8) << 7
    bins = np.floor(((np.nan_to_num(asp) + ASPECT_BIN_DEG / 2) % 360) / ASPECT_BIN_DEG)
    b = np.where(np.isnan(asp) | np.isnan(s), ASPECT_FLAT, bins).astype(np.uint8)
    f = np.clip(np.nan_to_num(np.asarray(forest, dtype=np.float64)), 0, 3).astype(np.uint8)
    b |= f << 5
    return np.stack([r, g, b], axis=-1)


def unpack_inspect(rgb: npt.NDArray[np.uint8]) -> dict[str, npt.NDArray[np.int64]]:
    """Inverse of :func:`pack_inspect` (aspect returned as bin centre in degrees, -1 = flat)."""
    r, g, b = (rgb[..., i].astype(np.int64) for i in range(3))
    asp_bin = b & 31
    return {
        "ates": np.where((r & 7) == ATES_NODATA, -1, r & 7),
        "release": (r >> 3) & 1,
        "traps": (r >> 4) & 7,
        "slope": np.where((g & 127) == 127, -1, g & 127),
        "reached": (g >> 7) & 1,
        "aspect": np.where(asp_bin == ASPECT_FLAT, -1, asp_bin * int(ASPECT_BIN_DEG)),
        "forest": (b >> 5) & 3,
    }


def write_inspect_tiles(
    packed: Grid, rgb: npt.NDArray[np.uint8], out_dir: Path, z: int
) -> dict[str, int]:
    """Tiles of packed RGB values on ``packed``'s grid (nearest), at a single zoom ``z``.

    ``packed.data`` marks cells inside the region (NaN = outside); ``rgb`` holds the bytes.
    """
    inside = ~np.isnan(packed.data)
    # carry the three bytes plus an "inside" flag through one int32 reprojection (nearest)
    word = (
        rgb[..., 0].astype(np.int32) << 16 | rgb[..., 1].astype(np.int32) << 8 | rgb[..., 2]
    ).astype(np.int32)
    word = np.where(inside, word, -1).astype(np.int32)
    count = size = 0
    for x, y in tiles_for(_lonlat(packed), z):
        dst = np.full((TILE, TILE), -1, dtype=np.int32)
        reproject(
            source=word,
            destination=dst,
            src_transform=packed.transform,
            src_crs=packed.crs,
            src_nodata=-1,
            dst_transform=tile_transform(z, x, y),
            dst_crs=WEB_MERCATOR,
            dst_nodata=-1,
            resampling=Resampling.nearest,
        )
        if (dst == -1).all():
            continue
        out = np.full((TILE, TILE, 4), 255, dtype=np.uint8)
        ok = dst >= 0
        out[ok, 0] = (dst[ok] >> 16) & 255
        out[ok, 1] = (dst[ok] >> 8) & 255
        out[ok, 2] = dst[ok] & 255
        data = render.png_bytes(out)
        path = out_dir / str(z) / str(x) / f"{y}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        count += 1
        size += len(data)
    return {"tiles": count, "bytes": size}


_COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def compass(deg: float) -> str:
    return _COMPASS[int(((deg % 360) + 22.5) // 45) % 8]


def exposure_zones(
    ates: Grid,
    elev: Grid,
    slope: npt.NDArray[np.float64],
    aspect: npt.NDArray[np.float64],
    release: npt.NDArray[np.bool_],
    traps: npt.NDArray[np.uint8],
    min_class: int = 3,
    min_area_ha: float = 3.0,
    max_zones: int = 600,
    aspect_sectors: int = 4,
    sieve_ha: float = 1.25,
) -> dict[str, Any]:
    """GeoJSON FeatureCollection (EPSG:4326) of slope faces with ATES >= ``min_class``.

    A zone is a connected patch of complex/extreme cells facing one aspect quadrant. All inputs live
    on ``ates``'s grid. Zones are ranked by area; ids are 1-based ranks.
    """
    cls = ates.data
    mask = (~np.isnan(cls)) & (cls >= min_class)
    cell_ha = ates.cell_area / 1e4
    # Split by aspect quadrant so a whole connected range becomes separate slope faces; sieve
    # first so aspect noise does not shred a face into slivers.
    w = 360.0 / aspect_sectors
    sector = np.floor(((np.nan_to_num(aspect) + w / 2) % 360) / w).astype(np.int16) + 1
    sector = np.where(mask, sector, 0).astype(np.int16)
    min_cells = max(1, round(sieve_ha / cell_ha))
    if min_cells > 1:
        sector = np.where(mask, sieve(sector, size=min_cells, connectivity=8, mask=mask), 0)
    sector = sector.astype(np.int16)
    polys = [
        geom
        for geom, v in shapes(sector, mask=sector > 0, connectivity=8, transform=ates.transform)
        if v > 0
    ]
    if not polys:
        return {"type": "FeatureCollection", "features": []}
    labels = rasterize(
        ((g, i + 1) for i, g in enumerate(polys)),
        out_shape=cls.shape,
        transform=ates.transform,
        fill=0,
        dtype="int32",
        all_touched=False,
    )
    labels = np.where(sector > 0, labels, 0)
    n = len(polys)
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    order = [i for i in np.argsort(-counts[1:]) + 1 if counts[i] * cell_ha >= min_area_ha][
        :max_zones
    ]

    rows, cols = np.indices(cls.shape)
    feats = []
    for rank, lab in enumerate(order, 1):
        sel = labels == lab
        z = elev.data[sel]
        sl = slope[sel]
        asp = aspect[sel]
        asp = asp[~np.isnan(asp)]
        if asp.size:
            mean_asp = (
                math.degrees(
                    math.atan2(np.sin(np.radians(asp)).mean(), np.cos(np.radians(asp)).mean())
                )
                % 360
            )
        else:
            mean_asp = float("nan")
        r, c = rows[sel].mean() + 0.5, cols[sel].mean() + 0.5
        cx, cy = ates.transform @ (c, r)
        (lon,), (lat,) = transform(ates.crs, "EPSG:4326", [cx], [cy])
        # outline drawn as a smooth curve: stair steps removed, then corners rounded (in metres)
        raw = [[list(p) for p in r] for r in polys[lab - 1]["coordinates"]]
        rings = [simplify(r, 0.8 * ates.dx) for r in raw]
        if len(rings[0]) < 4:
            rings[0] = raw[0]
        smooth = [chaikin(r, rounds=3) for i, r in enumerate(rings) if i == 0 or len(r) >= 4]
        geom = transform_geom(ates.crs, "EPSG:4326", {"type": "Polygon", "coordinates": smooth},
                              precision=6)  # fmt: skip
        t = traps[sel]
        feats.append(
            {
                "type": "Feature",
                "id": rank,
                "geometry": geom,
                "properties": {
                    "id": rank,
                    "area_ha": round(float(sel.sum() * cell_ha), 1),
                    "extreme_share": round(float((cls[sel] >= 4).mean()), 3),
                    "elev_min_m": int(np.nanmin(z)) if np.isfinite(z).any() else None,
                    "elev_max_m": int(np.nanmax(z)) if np.isfinite(z).any() else None,
                    "slope_mean_deg": round(float(np.nanmean(sl)), 1)
                    if np.isfinite(sl).any()
                    else None,
                    "slope_max_deg": round(float(np.nanmax(sl)), 1)
                    if np.isfinite(sl).any()
                    else None,
                    "aspect": compass(mean_asp) if np.isfinite(mean_asp) else "mixed/flat",
                    "aspect_deg": round(mean_asp) if np.isfinite(mean_asp) else None,
                    "bbox": [round(float(v), 5) for v in _geom_bbox(geom)],
                    "release_share": round(float(release[sel].mean()), 3),
                    "gully_cells": int((t & 1 > 0).sum()),
                    "cliff_cells": int((t & 2 > 0).sum()),
                    "transition_cells": int((t & 4 > 0).sum()),
                    "center": [round(float(lon), 5), round(float(lat), 5)],
                },
            }
        )
    return {"type": "FeatureCollection", "features": feats}


def _geom_bbox(geom: dict[str, Any]) -> tuple[float, float, float, float]:
    xs = [p[0] for ring in geom["coordinates"] for p in ring]
    ys = [p[1] for ring in geom["coordinates"] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def write_json(path: Path, obj: Any) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    path.write_text(data)
    return len(data)
