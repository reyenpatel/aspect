"""Tiled processing must give the same values as whole-array processing (no seams at tile edges)."""

import numpy as np
import pytest
import rasterio
from affine import Affine
from rasterio.crs import CRS
from terrain_pipeline import grid
from terrain_pipeline.terrain import curvature, slope_deg, uniform_mean
from terrain_pipeline.tiling import apply_array, apply_file, tiles


def rough_dem(h: int = 97, w: int = 131, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    dem = 2000 + 3 * xx + 2 * yy + 40 * np.sin(xx / 7) * np.cos(yy / 5) + rng.normal(0, 2, (h, w))
    dem[40:44, 60:63] = np.nan  # a no-data hole that straddles a tile edge
    return dem


def test_tiles_cover_every_cell_once():
    seen = np.zeros((50, 70), dtype=int)
    for t in tiles(50, 70, 16, 3):
        seen[
            t.core.row_off : t.core.row_off + t.core.height,
            t.core.col_off : t.core.col_off + t.core.width,
        ] += 1
    assert (seen == 1).all()


@pytest.mark.parametrize("size", [8, 17, 32, 64])
def test_slope_identical_tiled_and_whole(size):
    dem = rough_dem()
    whole = slope_deg(dem, 10, 10)
    tiled = apply_array(dem, slope_deg, 10, 10, size=size, halo=1)
    np.testing.assert_array_equal(np.isnan(whole), np.isnan(tiled))
    np.testing.assert_allclose(tiled, whole, equal_nan=True, rtol=0, atol=1e-12)


def test_wider_operator_needs_wider_halo():
    dem = rough_dem()

    def smooth_slope(z, dx, dy):
        return uniform_mean(slope_deg(z, dx, dy), 5)  # reach = 1 + 2 cells

    whole = smooth_slope(dem, 10, 10)
    good = apply_array(dem, smooth_slope, 10, 10, size=20, halo=3)
    np.testing.assert_allclose(good, whole, equal_nan=True, atol=1e-12)
    bad = apply_array(dem, smooth_slope, 10, 10, size=20, halo=1)
    assert not np.allclose(bad, whole, equal_nan=True)


def test_curvature_tiled():
    dem = rough_dem()
    whole = curvature(dem, 10, 10).plan
    tiled = apply_array(dem, lambda z, dx, dy: curvature(z, dx, dy).plan, 10, 10, size=25, halo=1)
    np.testing.assert_allclose(tiled, whole, equal_nan=True, atol=1e-12)


def test_apply_file_round_trip(tmp_path):
    dem = rough_dem()
    g = grid.Grid(dem, Affine(10, 0, 500000, 0, -10, 5000000), CRS.from_epsg(32612))
    src = grid.write(tmp_path / "dem.tif", g)
    out = apply_file(src, tmp_path / "slope.tif", slope_deg, size=32, halo=1)
    with rasterio.open(out) as d:
        assert d.crs == g.crs
        assert d.transform == g.transform
    tiled = grid.read(out).data
    whole = slope_deg(grid.read(src).data, 10, 10)
    np.testing.assert_allclose(tiled, whole, equal_nan=True, atol=1e-4)  # float32 storage
