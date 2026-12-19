"""Terrain math on synthetic surfaces with known answers."""

import numpy as np
import pytest
from terrain_pipeline.terrain import (
    aspect_deg,
    curvature,
    elevation_bands,
    slope_bands,
    slope_deg,
    uniform_mean,
)

N = 21


def grid(dx: float = 10.0, dy: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    """East (x) and north (y) coordinates in metres; row 0 is the north edge."""
    cols, rows = np.meshgrid(np.arange(N), np.arange(N))
    return cols * dx, (N - 1 - rows) * dy


def interior(a: np.ndarray) -> np.ndarray:
    return a[1:-1, 1:-1]


@pytest.mark.parametrize("angle", [0.0, 10.0, 30.0, 38.0, 45.0, 60.0])
def test_plane_slope_matches_known_angle(angle):
    x, _ = grid()
    dem = x * np.tan(np.radians(angle))  # rises to the east -> faces west
    s = slope_deg(dem, 10, 10)
    np.testing.assert_allclose(interior(s), angle, atol=1e-9)


@pytest.mark.parametrize(
    ("ex", "ny", "expected"),
    [
        (0, 1, 180.0),  # rises to the north -> faces south
        (0, -1, 0.0),  # rises to the south -> faces north
        (1, 0, 270.0),  # rises east -> faces west
        (-1, 0, 90.0),  # faces east
        (-1, -1, 45.0),  # faces north-east
        (1, 1, 225.0),  # faces south-west
    ],
)
def test_plane_aspect_compass_directions(ex, ny, expected):
    x, y = grid()
    dem = 0.5 * (ex * x + ny * y)
    a = interior(aspect_deg(dem, 10, 10))
    # 0 and 360 are the same direction
    diff = (a - expected + 180) % 360 - 180
    np.testing.assert_allclose(diff, 0, atol=1e-9)


def test_flat_has_zero_slope_and_no_aspect():
    dem = np.full((N, N), 1500.0)
    assert np.all(interior(slope_deg(dem, 5, 5)) == 0)
    assert np.all(np.isnan(interior(aspect_deg(dem, 5, 5))))


def test_non_square_cells():
    x, y = grid(dx=5.0, dy=10.0)
    dem = 0.3 * x + 0.4 * y
    s = interior(slope_deg(dem, 5.0, 10.0))
    np.testing.assert_allclose(s, np.degrees(np.arctan(0.5)), atol=1e-9)


def test_cone_slope_and_aspect_point_away_from_peak():
    x, y = grid()
    cx = cy = 100.0
    r = np.hypot(x - cx, y - cy)
    dem = 2000 - r * np.tan(np.radians(35))
    s = slope_deg(dem, 10, 10)
    a = aspect_deg(dem, 10, 10)
    far = (r > 25) & (r < 85)
    np.testing.assert_allclose(s[far], 35, atol=1.0)
    expected = np.degrees(np.arctan2(x - cx, y - cy)) % 360
    diff = (a[far] - expected[far] + 180) % 360 - 180
    assert np.abs(diff).max() < 3


def test_ridge_sides_face_opposite_ways():
    x, _ = grid()
    dem = 3000 - np.abs(x - 100) * 0.7  # north-south ridge at x = 100
    a = aspect_deg(dem, 10, 10)
    assert np.allclose(a[5, 2:8], 270)  # west side faces west
    assert np.allclose(a[5, 13:19], 90)


def test_edges_and_nodata_are_nan_not_guessed():
    dem = np.arange(N * N, dtype=float).reshape(N, N)
    dem[10, 10] = np.nan
    s = slope_deg(dem, 10, 10)
    assert np.isnan(s[0]).all()
    assert np.isnan(s[:, -1]).all()
    assert np.isnan(s[9:12, 9:12]).all()
    assert not np.isnan(s[5, 5])


def test_curvature_signs():
    x, y = grid()
    # gully draining south: trough along x = 100
    gully = 0.5 * y + 0.002 * (x - 100) ** 2
    c = curvature(gully, 10, 10)
    assert interior(c.plan)[:, 9].min() > 0  # convergent
    # spur: ridge along x = 100
    spur = 0.5 * y - 0.002 * (x - 100) ** 2
    assert interior(curvature(spur, 10, 10).plan)[:, 9].max() < 0
    # run-out that eases downhill (concave profile)
    easing = 0.5 * y + 0.001 * y**2
    assert interior(curvature(easing, 10, 10).profile).min() > 0
    # rollover (convex profile)
    roll = 0.5 * y - 0.001 * y**2
    assert interior(curvature(roll, 10, 10).profile).max() < 0
    # plane: zero curvature
    plane = 0.3 * x + 0.2 * y
    np.testing.assert_allclose(interior(curvature(plane, 10, 10).total), 0, atol=1e-12)


def test_curvature_magnitude_on_parabola():
    x, y = grid()
    k = 0.004
    dem = 0.5 * y + k * (x - 100) ** 2  # second derivative across = 2k
    c = curvature(dem, 10, 10)
    np.testing.assert_allclose(interior(c.plan)[:, 9], 2 * k, rtol=1e-9)


def test_slope_bands_edges():
    b = slope_bands(np.array([0, 29.99, 30, 34.9, 35, 40, 44.9, 45, 70, np.nan]))
    assert b.tolist() == [0, 0, 1, 1, 2, 3, 3, 4, 4, -1]


def test_elevation_bands():
    assert elevation_bands(np.array([2699.9, 2700, 3001, np.nan])).tolist() == [
        2400,
        2700,
        3000,
        -1,
    ]


def test_uniform_mean_ignores_nan():
    a = np.ones((5, 5))
    a[2, 2] = np.nan
    a[0, 0] = 10
    m = uniform_mean(a, 3)
    assert np.isnan(m[2, 2])
    assert m[1, 1] == pytest.approx((10 + 7) / 8)
    assert m[4, 4] == 1
    with pytest.raises(ValueError, match="odd"):
        uniform_mean(a, 2)
