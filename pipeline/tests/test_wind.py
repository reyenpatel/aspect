"""Drift potential on synthetic ground with known sheltered sides."""

import numpy as np
from affine import Affine
from rasterio.crs import CRS
from terrain_pipeline import exposure, wind
from terrain_pipeline.grid import Grid

CELL = 20.0
N = 161  # 3.2 km, ridge in the middle


def ridge(angle_deg: float = 32.0) -> np.ndarray:
    """A north-south ridge with even sides."""
    x = (np.arange(N) - N // 2) * CELL
    return np.tile(3000 - np.abs(x) * np.tan(np.radians(angle_deg)), (N, 1))


def middle(p: np.ndarray) -> np.ndarray:
    return p[N // 2]


def test_loads_only_the_lee_side_just_below_the_ridge():
    west = middle(wind.drift_potential(ridge(), CELL, 270))
    c = N // 2
    assert west[c + 3] > 0.8  # 60 m past the crest, east side
    assert np.nanmax(west[: c + 1]) == 0  # crest and windward side
    assert west[c + 25] == 0  # 500 m down the same even slope
    near, far = west[c + 3], west[c + 12]
    assert near > far > 0  # fades with distance


def test_opposite_wind_mirrors_the_pattern():
    west = middle(wind.drift_potential(ridge(), CELL, 270))
    east = middle(wind.drift_potential(ridge(), CELL, 90))
    np.testing.assert_allclose(west, east[::-1], atol=1e-5)


def test_directions_match_the_compass():
    z = ridge().T  # an east-west ridge: row 0 is the north edge
    north = wind.drift_potential(z, CELL, 0)[:, N // 2]
    c = N // 2
    assert north[c + 3] > 0.8  # south side is sheltered from a north wind
    assert np.nanmax(north[: c + 1]) == 0


def test_wind_along_a_ridge_and_flat_ground_load_nothing():
    assert np.nanmax(wind.drift_potential(ridge(), CELL, 0)) < 0.1  # wind wanders a few degrees
    assert np.nanmax(wind.drift_potential(np.full((N, N), 2000.0), CELL, 45)) == 0


def test_unknown_upwind_ground_is_no_data():
    p = middle(wind.drift_potential(ridge(), CELL, 270))
    assert np.isnan(p[:40]).all()  # the search runs off the west edge
    assert not np.isnan(p[60:]).any()


def test_dense_forest_takes_the_loading_away():
    t = Affine(CELL, 0, 380000, 0, -CELL, 4390000)
    dem = Grid(ridge(), t, CRS.from_epsg(32613))
    bare = dem.with_data(np.zeros((N, N)))
    dense = dem.with_data(np.full((N, N), 90.0))
    p = exposure.ExposureParams()
    _, open_ground = wind.potentials(dem, bare, None, p)
    _, forest = wind.potentials(dem, dense, None, p)
    assert np.nanmax(open_ground[12]) > 0.8
    covered = ~np.isnan(dense.resample_onto(wind.padded_dem(dem, None)).data)
    assert np.nanmax(forest[12][covered]) < 0.2  # only smoothing from the bare margin remains


def test_pack_round_trip_and_images(tmp_path):
    rng = np.random.default_rng(0)
    levels = rng.integers(0, 16, (wind.DIRECTIONS, 5, 7)).astype(np.uint8)
    images = wind.pack(levels)
    assert len(images) == 3
    assert all((i[..., 3] == 255).all() for i in images)
    assert np.array_equal(wind.unpack(images), levels)


def test_written_images_line_up_with_the_ground(tmp_path):
    from terrain_pipeline import explore

    t = Affine(CELL, 0, 380000, 0, -CELL, 4390000)
    dem = Grid(ridge(), t, CRS.from_epsg(32613))
    calc, pot = wind.potentials(
        dem, dem.with_data(np.zeros((N, N))), None, exposure.ExposureParams()
    )
    info = wind.write_images(calc, pot, dem, tmp_path / "wind")
    levels = wind.unpack([explore.read_png((tmp_path / f).read_bytes()) for f in info["files"]])
    assert levels.shape == (16, info["height"], info["width"])
    (w, n), (e, _), (_, s), _ = info["corners"]
    lon, lat = _lonlat(380000 + (N // 2 + 4) * CELL, 4390000 - N / 2 * CELL)
    col = int((lon - w) / (e - w) * info["width"])
    row = int((n - lat) / (n - s) * info["height"])  # close enough to mercator over 3 km
    assert levels[12, row, col] > 8  # lee of a west wind
    assert levels[4, row, col] in (0, wind.NODATA)
    assert info["no_data_share"] > 0  # no margin data was given, and that is recorded


def _lonlat(x: float, y: float) -> tuple[float, float]:
    from rasterio.warp import transform

    lon, lat = transform(CRS.from_epsg(32613), "EPSG:4326", [x], [y])
    return lon[0], lat[0]
