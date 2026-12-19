"""Release areas, runout, exposure classes and traps on synthetic terrain with known behaviour."""

import numpy as np
import pytest
from affine import Affine
from rasterio.crs import CRS
from terrain_pipeline import exposure, model, release, runout, terrain, traps
from terrain_pipeline.grid import Grid

DX = 10.0


def slope_then_flat(
    angle: float = 38.0, slope_cells: int = 40, flat_cells: int = 160, width: int = 21
):
    """A planar slope facing south (top = row 0) that runs out onto flat ground."""
    slope_cells + flat_cells
    drop = DX * np.tan(np.radians(angle))
    height = np.concatenate([drop * np.arange(slope_cells, 0, -1), np.zeros(flat_cells)])
    return np.repeat(height[:, None], width, axis=1)


# --- release ---------------------------------------------------------------------------------


def test_bell_membership():
    assert release.bell(43, 11, 4, 43) == 1
    assert release.bell(43 + 11, 11, 4, 43) == pytest.approx(0.5)
    assert release.bell(10, 11, 4, 43) < 0.01


def test_wind_shelter_sign():
    yy, xx = np.mgrid[0:41, 0:41]
    r = np.hypot(yy - 20, xx - 20) * DX
    bowl = r * 0.3
    knob = -r * 0.3
    assert release.wind_shelter(bowl, DX, DX)[20, 20] > 0.2
    assert release.wind_shelter(knob, DX, DX)[20, 20] < -0.2


def test_release_score_prefers_steep_open_sheltered():
    slope = np.array([[20.0, 40.0, 40.0, 40.0]])
    shelter = np.array([[0.0, 0.2, -0.3, 0.2]])
    canopy = np.array([[0.0, 0.0, 0.0, 80.0]])
    s = release.release_score(slope, shelter, canopy)
    assert s[0, 1] > s[0, 0]  # steeper
    assert s[0, 1] > s[0, 2]  # sheltered vs exposed
    assert s[0, 1] > s[0, 3]  # open vs dense forest


def test_release_mask_drops_specks():
    score = np.zeros((10, 10))
    score[2, 2] = 0.9  # single cell: removed
    score[5:8, 5:8] = 0.9
    m = release.release_mask(score, release.ReleaseParams(min_cells=3))
    assert not m[2, 2]
    assert m[6, 6]


# --- runout -------------------------------------------------------------------------------------


@pytest.mark.parametrize("alpha", [20.0, 26.0])
def test_runout_stops_where_energy_line_meets_ground(alpha):
    angle, n_slope = 38.0, 40
    dem = slope_then_flat(angle, n_slope)
    rel = np.zeros_like(dem, dtype=bool)
    rel[1, 10] = True  # one release cell at the top, centre column
    p = runout.RunoutParams(
        alpha_deg=alpha,
        inertia=50.0,
        exponent=20,
        walkers=4,
        max_z_delta=1e6,
        forest_friction_deg=0,
    )
    r = runout.simulate(dem, rel, DX, DX, p=p)
    reached_rows = np.nonzero(r.sources[:, 10] > 0)[0]
    # alpha-angle reach on a straight path: H / tan(alpha) measured from the release cell
    h0 = dem[1, 10]
    expected_far_row = 1 + h0 / np.tan(np.radians(alpha)) / DX
    assert reached_rows.max() == pytest.approx(expected_far_row, abs=2)
    # with the default inertia, paths wander a little, so reach is shorter but of the same order
    d = runout.simulate(
        dem,
        rel,
        DX,
        DX,
        p=runout.RunoutParams(alpha_deg=alpha, max_z_delta=1e6, forest_friction_deg=0),
    )
    far = np.nonzero(d.sources.sum(axis=1))[0].max()
    assert 0.75 * expected_far_row < far <= expected_far_row + 2
    # just below the release cell the travel angle is close to the slope angle
    assert r.travel_angle[5, 10] == pytest.approx(angle, abs=1.5)
    # travel angle decreases down the runout and never drops below alpha (within one cell)
    ta = r.travel_angle[n_slope : reached_rows.max(), 10]
    assert np.all(np.diff(ta) < 0)
    assert ta.min() > alpha - 1


def test_runout_counts_distinct_sources_and_is_deterministic():
    dem = slope_then_flat()
    rel = np.zeros_like(dem, dtype=bool)
    rel[1:4, 8:13] = True  # 15 release cells
    a = runout.simulate(dem, rel, DX, DX, p=runout.RunoutParams(seed=3))
    b = runout.simulate(dem, rel, DX, DX, p=runout.RunoutParams(seed=3))
    np.testing.assert_array_equal(a.sources, b.sources)
    assert a.sources.max() <= 15
    assert a.sources[30, 10] >= 5  # paths converge below the release area
    assert np.isnan(a.travel_angle[0, 0])  # never reached


def test_forest_shortens_runout():
    dem = slope_then_flat(30.0)
    rel = np.zeros_like(dem, dtype=bool)
    rel[1, 10] = True
    p = runout.RunoutParams(alpha_deg=20, walkers=4, inertia=50.0, exponent=20)
    open_ = runout.simulate(dem, rel, DX, DX, np.zeros_like(dem), p)
    forest = runout.simulate(dem, rel, DX, DX, np.full_like(dem, 90.0), p)
    assert np.nonzero(forest.sources[:, 10])[0].max() < np.nonzero(open_.sources[:, 10])[0].max()


# --- exposure ---------------------------------------------------------------------------------


def inputs(slope, canopy=0.0, travel=np.nan, sources=0, release_=False):
    shape = np.shape(slope)
    return exposure.ExposureInputs(
        slope=np.asarray(slope, float),
        canopy=np.full(shape, canopy),
        release=np.full(shape, release_),
        travel_angle=np.full(shape, travel),
        sources=np.full(shape, sources, dtype=np.int64),
        dx=DX,
        dy=DX,
    )


@pytest.mark.parametrize(("slope", "expected"), [(5, 0), (16, 1), (25, 2), (32, 3)])
def test_slope_drives_class_in_open_terrain(slope, expected):
    p = exposure.ExposureParams(min_patch_m2=0, smooth_m=0)
    assert (exposure.classify(inputs(np.full((5, 5), slope)), p) == expected).all()


def test_sustained_extreme_slope_is_class_4():
    p = exposure.ExposureParams(min_patch_m2=0, smooth_m=30)
    assert (exposure.classify(inputs(np.full((9, 9), 50.0)), p)[4, 4]) == 4


def test_flat_runout_below_steep_terrain_is_exposed():
    p = exposure.ExposureParams(min_patch_m2=0)
    assert exposure.classify(inputs(np.full((3, 3), 5.0), travel=35.0), p)[1, 1] == 3
    assert exposure.classify(inputs(np.full((3, 3), 5.0), travel=26.0), p)[1, 1] == 2
    # large upslope release area funneling in
    assert exposure.classify(inputs(np.full((3, 3), 5.0), travel=19.0, sources=400), p)[1, 1] == 3


def test_dense_forest_lowers_class_but_not_below_simple():
    p = exposure.ExposureParams(min_patch_m2=0, smooth_m=0)
    assert exposure.classify(inputs(np.full((3, 3), 32.0), canopy=80), p)[1, 1] == 1
    assert exposure.classify(inputs(np.full((3, 3), 32.0), canopy=80, release_=True), p)[1, 1] == 2


def test_generalisation_absorbs_small_patches_and_keeps_nodata():
    slope = np.full((30, 30), 25.0)
    slope[10:12, 10:12] = 32.0  # 4-cell speck of class 3
    slope[0, :] = np.nan
    p = exposure.ExposureParams(min_patch_m2=10 * DX * DX, smooth_m=0)
    c = exposure.classify(inputs(slope), p)
    assert c[10, 10] == 2
    assert (c[0] == exposure.NODATA).all()


# --- traps and end-to-end --------------------------------------------------------------------


def test_cliff_and_gully_flags():
    yy, xx = np.mgrid[0:60, 0:41]
    dem = (60 - yy) * DX * 0.6 + 0.02 * ((xx - 20) * DX) ** 2 / DX  # gully down the middle
    slope = terrain.slope_deg(dem, DX, DX)
    curv = terrain.curvature(dem, DX, DX)
    src = np.full(dem.shape, 500, dtype=np.int64)
    f = traps.terrain_traps(slope, curv, src, DX * DX)
    assert f[30, 20] & traps.GULLY
    assert not f[30, 5] & traps.GULLY
    steep = np.full((5, 5), 55.0)
    assert (
        traps.terrain_traps(
            steep,
            terrain.curvature(np.zeros((5, 5)), DX, DX),
            np.zeros((5, 5), dtype=np.int64),
            DX * DX,
        )[1:-1, 1:-1]
        & traps.CLIFF
    ).all()


def test_model_end_to_end_on_synthetic_mountain():
    yy, xx = np.mgrid[0:200, 0:100]
    dem = 3000 - np.hypot(yy - 30, xx - 50) * DX * 0.75  # cone peak near the top edge
    dem = np.maximum(dem, 3000 - 60 * DX * 0.75)  # flat valley floor
    g = Grid(dem, Affine(DX, 0, 500000, 0, -DX, 4500000), CRS.from_epsg(32612))
    layers = model.terrain_layers(g, g.with_data(np.zeros_like(dem)))
    cls = model.ates(layers)
    assert layers.release.any()
    assert cls[30, 85] >= 3  # steep flank
    assert cls[198, 2] in (0, 1)  # far valley corner, beyond the runout angle
    assert set(np.unique(cls)) <= {-1, 0, 1, 2, 3, 4}


def test_analysis_grid_and_classify_on_fine_dem():
    yy, xx = np.mgrid[0:150, 0:120]
    dem = 3000 - np.hypot(yy - 40, xx - 60) * 5.0 * 0.75
    g = Grid(dem, Affine(5.0, 0, 500000, 0, -5.0, 4500000), CRS.from_epsg(32612))
    a = model.analysis_grid(g, 25.0)
    assert (a.dx, a.shape) == (25.0, (30, 24))
    assert model.analysis_grid(g.with_data(dem), 6.0).dx == 5.0  # already fine enough
    ten = Grid(dem, Affine(10.0, 0, 500000, 0, -10.0, 4500000), CRS.from_epsg(32612))
    assert model.analysis_grid(ten, 25.0).dx == 30.0  # 2.5 rounds up to a 3 x 3 block
    res = model.classify_dem(g, g.with_data(np.zeros_like(dem)))
    assert res.ates.shape == dem.shape
    assert res.layers.slope.shape == (30, 24)
