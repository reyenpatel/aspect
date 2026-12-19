"""3D explorer products: elevation encoding, inspect packing, exposure zones, terrain tiles."""

from pathlib import Path

import numpy as np
from affine import Affine
from rasterio.crs import CRS
from terrain_pipeline import explore
from terrain_pipeline.grid import Grid
from terrain_pipeline.tiles import TILE, tiles_for

UTM13 = CRS.from_epsg(32613)


def utm_grid(data: np.ndarray, cell: float = 25.0) -> Grid:
    # near Vail, CO
    return Grid(data.astype(np.float64), Affine(cell, 0, 380000, 0, -cell, 4390000), UTM13)


def test_terrarium_round_trip_to_quarter_metre():
    z = np.array([[-50.3, 0.0, 1234.56], [3999.9, 8848.86, np.nan]])
    back = explore.decode_terrarium(explore.encode_terrarium(z))
    ok = ~np.isnan(z)
    assert np.abs(back[ok] - z[ok]).max() <= 0.125 + 1e-9
    assert back[1, 2] == 0.0  # NaN encodes as sea level, never as a wild value
    assert (explore.encode_terrarium(z)[..., 3] == 255).all()


def test_inspect_pack_round_trip():
    ates = np.array([0, 1, 2, 3, 4, np.nan])
    slope = np.array([0.4, 12.6, 33.0, 47.2, 90.0, np.nan])
    aspect = np.array([0.0, 359.0, 90.0, 181.0, np.nan, 10.0])
    release = np.array([0, 0, 1, 1, 1, 0])
    reached = np.array([0, 1, 1, 0, 1, 0])
    traps = np.array([0, 1, 2, 4, 7, 0])
    forest = np.array([0, 1, 2, 3, 0, 0])
    v = explore.unpack_inspect(
        explore.pack_inspect(ates, slope, aspect, release, reached, traps, forest)
    )
    assert v["ates"].tolist() == [0, 1, 2, 3, 4, -1]
    assert v["slope"].tolist() == [0, 13, 33, 47, 90, -1]
    assert v["aspect"].tolist() == [0, 0, 90, 180, -1, -1]  # 15 degree bins centred on north
    assert v["release"].tolist() == [0, 0, 1, 1, 1, 0]
    assert v["reached"].tolist() == [0, 1, 1, 0, 1, 0]
    assert v["traps"].tolist() == [0, 1, 2, 4, 7, 0]
    assert v["forest"].tolist() == [0, 1, 2, 3, 0, 0]


def test_zones_split_by_aspect_and_ranked_by_area():
    h, w = 60, 80
    ates = np.zeros((h, w))
    aspect = np.full((h, w), 0.0)  # north
    ates[5:25, 5:45] = 3  # 800 cells, north-facing
    aspect[5:25, 25:45] = 90.0  # ...but its east half faces east: two faces
    ates[35:50, 50:60] = 4  # 150 cells, extreme, north
    ates[55:57, 0:2] = 3  # 4 cells = 0.25 ha: below the listing threshold
    elev = utm_grid(np.add.outer(np.arange(h) * -5.0, np.zeros(w)) + 3500)
    slope = np.full((h, w), 35.0)
    release = np.zeros((h, w), dtype=bool)
    release[35:50, 50:60] = True
    traps = np.zeros((h, w), dtype=np.uint8)
    traps[40, 55] = 2
    fc = explore.exposure_zones(utm_grid(ates), elev, slope, aspect, release, traps)
    props = [f["properties"] for f in fc["features"]]
    assert [p["area_ha"] for p in props] == [25.0, 25.0, 9.4]
    assert sorted(p["aspect"] for p in props[:2]) == ["E", "N"]
    extreme = props[2]
    assert extreme["extreme_share"] == 1.0
    assert extreme["release_share"] == 1.0
    assert extreme["cliff_cells"] == 1
    assert [f["id"] for f in fc["features"]] == [1, 2, 3]
    lon, lat = extreme["center"]
    assert -106.5 < lon < -106.3
    assert 39.6 < lat < 39.7
    w_, s_, e_, n_ = extreme["bbox"]
    assert w_ < lon < e_
    assert s_ < lat < n_


def test_terrain_tiles_use_context_outside_the_dem(tmp_path: Path):
    data = np.full((40, 40), 3000.0)
    dem = utm_grid(data, cell=10.0)
    calls: list[tuple[int, int, int]] = []

    def context(z: int, x: int, y: int) -> np.ndarray:
        calls.append((z, x, y))
        return np.full((TILE, TILE), 1000.0)

    stats = explore.write_terrain_tiles(dem, tmp_path, range(12, 14), context=context)
    assert stats["tiles"] > 0
    assert calls
    lonlat = explore._lonlat(dem)
    for z in (12, 13):
        x, y = next(iter(tiles_for(lonlat, z)))
        rgba = explore.read_png((tmp_path / str(z) / str(x) / f"{y}.png").read_bytes())
        elev = explore.decode_terrarium(rgba)
        assert elev.min() >= 1000.0
        assert elev.max() <= 3000.0
        assert (elev == 1000.0).any()  # outside: context
        assert np.isclose(elev, 3000.0).any()  # inside: our DEM


def test_terrain_tiles_without_context_extend_the_edge(tmp_path: Path):
    dem = utm_grid(np.full((40, 40), 2500.0), cell=10.0)
    explore.write_terrain_tiles(dem, tmp_path, range(13, 14))
    pngs = list(tmp_path.rglob("*.png"))
    assert pngs
    elev = explore.decode_terrarium(explore.read_png(pngs[0].read_bytes()))
    assert np.allclose(elev, 2500.0)  # no wall down to sea level at the region edge


def test_dem_gaps_are_filled_from_context():
    data = np.full((40, 40), 3000.0)
    data[:, 30:] = np.nan  # e.g. across a border
    dem = utm_grid(data, cell=10.0)
    filled, share = explore.fill_dem_gaps(dem, lambda z, x, y: np.full((TILE, TILE), 2800.0))
    assert not np.isnan(filled.data).any()
    assert np.allclose(filled.data[:, 30:], 2800.0)
    assert np.allclose(filled.data[:, :30], 3000.0)  # real DEM cells untouched
    assert share == 0.25


def test_relief_stops_are_increasing_percentiles():
    dem = utm_grid(np.add.outer(np.arange(50.0), np.arange(50.0)) * 10 + 1000)
    stops = explore.relief_stops(dem)
    assert len(stops) == 5
    assert stops == sorted(stops)
    assert 1000 <= stops[0] < stops[-1] <= 1980
