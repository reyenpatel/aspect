"""Colour ramps for terrain layers and PNG encoding (via GDAL, no extra imaging dependency)."""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import numpy.typing as npt
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile

RGBA = npt.NDArray[np.uint8]

# Slope bands <30, 30-35, 35-40, 40-45, >=45 (conventional avalanche slope-angle shading).
SLOPE_COLORS = np.array(
    [
        [0, 0, 0, 0],  # < 30: transparent
        [248, 230, 30, 170],  # 30-35 yellow
        [245, 140, 20, 180],  # 35-40 orange
        [220, 30, 30, 190],  # 40-45 red
        [130, 40, 160, 200],  # >= 45 purple
    ],
    dtype=np.uint8,
)
# ATES classes 0-4 as a thermal ramp, owner's choice (2026-12-19): blue, yellow, orange, red from
# least to most exposed. (Parks Canada maps use green/blue/black; the legend always says which.)
# Opaque: the viewer sets the overlay opacity.
ATES_COLORS = np.array(
    [
        [0, 0, 0, 0],  # 0 non-avalanche: transparent
        [40, 120, 235, 255],  # 1 simple: blue
        [255, 212, 0, 255],  # 2 challenging: yellow
        [255, 122, 0, 255],  # 3 complex: orange
        [222, 18, 30, 255],  # 4 extreme: red
    ],
    dtype=np.uint8,
)
NODATA_COLOR = np.array([150, 150, 150, 90], dtype=np.uint8)  # hatched-grey stand-in for "no data"


def classes_to_rgba(cls: npt.ArrayLike, colors: npt.NDArray[np.uint8], nodata: int = -1) -> RGBA:
    c = np.asarray(cls)
    out = np.zeros((*c.shape, 4), dtype=np.uint8)
    ok = (c >= 0) & (c < len(colors))
    out[ok] = colors[c[ok].astype(int)]
    out[c == nodata] = NODATA_COLOR
    return out


def error_rgba(pred: npt.ArrayLike, ref: npt.ArrayLike) -> RGBA:
    """Agreement map: white = agree, blue shades = model lower than experts, red = higher."""
    p = np.asarray(pred, dtype=float)
    r = np.asarray(ref, dtype=float)
    d = p - r
    out = np.zeros((*p.shape, 4), dtype=np.uint8)
    valid = ~np.isnan(d)
    out[valid] = [245, 245, 245, 255]
    palette = {
        -3: [8, 48, 107],
        -2: [33, 113, 181],
        -1: [158, 202, 225],
        1: [252, 174, 145],
        2: [222, 45, 38],
        3: [103, 0, 13],
    }
    for k, rgb in palette.items():
        sel = valid & (np.clip(d, -3, 3) == k)
        out[sel] = [*rgb, 255]
    return out


def png_bytes(rgba: RGBA) -> bytes:
    h, w, _ = rgba.shape
    with warnings.catch_warnings():
        warnings.simplefilter(
            "ignore", NotGeoreferencedWarning
        )  # a PNG tile carries no georeference
        with MemoryFile() as mem:
            with mem.open(driver="PNG", width=w, height=h, count=4, dtype="uint8") as dst:
                dst.write(np.moveaxis(rgba, -1, 0))
            return bytes(mem.read())


def write_png(path: str | Path, rgba: RGBA, scale: int = 1) -> Path:
    if scale > 1:
        rgba = np.repeat(np.repeat(rgba, scale, axis=0), scale, axis=1)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes(rgba))
    return path
