"""Reproducible regional run: fetch data, compute terrain layers and ATES classes, write rasters,
map tiles and a manifest that records data versions, parameters, timings and layer metadata.

    uv run python -m terrain_pipeline.run --region pipeline/regions/central_wasatch.toml \
        [--params pipeline/params/ates_v1.json] [--zooms 10-15]

Outputs (git-ignored): ``data/regions/<name>/*.tif`` (rasters) and ``tiles/<name>/`` (tiles +
manifest).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from terrain_pipeline import explore, grid, labels, model, render, sources, terrain, tiling, wind
from terrain_pipeline.grid import Grid

LIMITATIONS_COMMON = [
    "Describes terrain only. It says nothing about today's avalanche danger: read the official "
    "forecast.",
    "Grey cells are 'no data': the layer could not be computed there. Nothing is guessed.",
]

LAYERS: dict[str, dict[str, Any]] = {
    "slope": {
        "title": "Slope angle",
        "legend": [["< 30°", None], ["30-35°", 1], ["35-40°", 2], ["40-45°", 3], ["≥ 45°", 4]],
        "method": "Horn (1981) 3x3 finite differences on the DEM; bands at 30/35/40/45 degrees.",
        "limitations": [
            "Slope is averaged over a 30 m window; short steep pitches can be steeper."
        ],
    },
    "ates": {
        "title": "Avalanche terrain exposure (ATES, automated)",
        "legend": [
            ["0 non-avalanche", None],
            ["1 simple", 1],
            ["2 challenging", 2],
            ["3 complex", 3],
            ["4 extreme", 4],
        ],
        "method": "Automated ATES v2 classification (release areas, energy-line runout, forest, "
        "slope) "
        "re-implemented after Toft et al. (2024); see docs/DESIGN.md.",
        "limitations": [
            "Automated, not expert-made. Agreement with expert maps was measured only in two "
            "Canadian "
            "areas (docs/RESULTS.md); the same accuracy in this region is an assumption.",
            "Runout is a terrain-based approximation; real avalanches can run farther.",
            "Forest cover comes from satellite imagery several years old; burns, logging and "
            "avalanche damage since then are missing.",
            "Class edges are smoothed for display (about 40 m); click a spot for the exact value.",
        ],
    },
}


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def fetch_inputs(region: sources.Region, out: Path, log: dict[str, Any]) -> tuple[Grid, Grid]:
    target = region.empty_grid()
    dem_path, can_path = out / "dem.tif", out / "canopy_cover.tif"
    lonlat = sources.grid_lonlat_bounds(target)
    dem_src = sources.DEM_SOURCES[region.dem]
    log["inputs"] = {
        "dem": {"source": dem_src.title, "key": region.dem, "files": dem_src.files(lonlat)},
        "canopy": {
            "source": "Meta & WRI High Resolution Canopy Height Maps (2024), cover = share of 1 "
            "m cells "
            f">= {sources.CANOPY_HEIGHT_M} m",
            "files": [
                sources.META_CHM_URL.format(qk=q)
                for q in sources.quadkeys_covering(lonlat, sources.META_CHM_ZOOM)
            ],
        },
    }
    if not dem_path.exists():
        t = time.perf_counter()
        grid.write(dem_path, dem_src.fetch(target))
        log["timings_s"]["fetch_dem"] = round(time.perf_counter() - t, 1)
    if not can_path.exists():
        t = time.perf_counter()
        grid.write(can_path, sources.fetch_canopy_cover_meta(target))
        log["timings_s"]["fetch_canopy"] = round(time.perf_counter() - t, 1)
    log["inputs"]["dem"]["sha256_16"] = _sha(dem_path)
    log["inputs"]["canopy"]["sha256_16"] = _sha(can_path)
    log["inputs"]["fetched_at"] = datetime.fromtimestamp(dem_path.stat().st_mtime, UTC).isoformat(
        timespec="seconds"
    )
    return grid.read(dem_path), grid.read(can_path)


def run(
    region_path: Path, params: model.ModelParams, zooms: range, data_root: Path, tile_root: Path
) -> dict[str, Any]:
    region = sources.Region.load(region_path)
    if region.dem not in sources.DEM_SOURCES:
        raise ValueError(f"unknown dem {region.dem!r}; known: {sorted(sources.DEM_SOURCES)}")
    dem_src = sources.DEM_SOURCES[region.dem]
    out = data_root / region.name
    tdir = tile_root / region.name
    out.mkdir(parents=True, exist_ok=True)
    log: dict[str, Any] = {
        "region": region.name,
        "title": region.title,
        "bbox_lonlat": region.bbox,
        "crs": region.crs.to_string(),
        "resolution_m": region.resolution_m,
        "git_commit": _git_commit(),
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "params": params.to_dict(),
        "timings_s": {},
    }
    dem, canopy = fetch_inputs(region, out, log)
    # Gaps in the region DEM (e.g. across a border) are filled from coarser open elevation tiles,
    # so the whole region is rated rather than left blank; the share is recorded as a limitation.
    fetch_context = explore.context_fetcher(out / "context_terrain")
    dem, gap_share = explore.fill_dem_gaps(dem, fetch_context)
    log["dem_gap_filled_share"] = round(gap_share, 4)
    valid = ~np.isnan(dem.data)
    log["area_km2"] = round(float(valid.sum()) * dem.cell_area / 1e6, 1)
    log["cells"] = int(valid.sum())

    t = time.perf_counter()
    tiling.apply_file(out / "dem.tif", out / "slope.tif", terrain.slope_deg, size=1024, halo=1)
    tiling.apply_file(out / "dem.tif", out / "aspect.tif", terrain.aspect_deg, size=1024, halo=1)
    log["timings_s"]["slope_aspect_tiled"] = round(time.perf_counter() - t, 1)

    t = time.perf_counter()
    res = model.classify_dem(dem, canopy, params)
    layers, ates = res.layers, res.ates
    trap = model.trap_flags(layers, params)
    log["timings_s"]["release_runout_classify"] = round(time.perf_counter() - t, 1)
    log["analysis_cell_m"] = round(res.analysis.dx, 2)

    slope_band = terrain.slope_bands(terrain.slope_deg(dem.data, dem.dx, dem.dy))
    grid.write(out / "slope_bands.tif", dem.with_data(slope_band), dtype="int16", nodata=-1)
    grid.write(out / "ates.tif", dem.with_data(ates), dtype="int16", nodata=-1)
    a = res.analysis  # release, runout and traps live on the analysis grid
    grid.write(out / "traps.tif", a.with_data(trap), dtype="uint8", nodata=255)
    grid.write(out / "release.tif", a.with_data(layers.release), dtype="uint8", nodata=255)
    grid.write(out / "travel_angle.tif", a.with_data(layers.runout.travel_angle))
    log["release_share"] = round(float(layers.release[~np.isnan(a.data)].mean()), 4)
    log["ates_share"] = {int(c): round(float((ates[valid] == c).mean()), 4) for c in range(5)}

    t = time.perf_counter()
    tile_stats: dict[str, Any] = {}
    # Display tiles with smooth class boundaries (the 25 m analysis cells would show as stair
    # steps); exact values stay available through the inspect tiles.
    for name, cls, colors, smooth_m in (
        ("slope", slope_band, render.SLOPE_COLORS, 20.0),
        ("ates", ates, render.ATES_COLORS, 40.0),
    ):
        data = np.where(valid, cls, np.nan).astype(np.float64)
        shutil.rmtree(tdir / name, ignore_errors=True)
        tile_stats[name] = explore.smooth_class_tiles(
            dem.with_data(data), colors, tdir / name, zooms, smooth_m=smooth_m
        )
    log["timings_s"]["tiles"] = round(time.perf_counter() - t, 1)

    t = time.perf_counter()
    tile_stats.update(explore_products(dem, res, trap, params, out, tdir, zooms, region.bbox))
    log["timings_s"]["explore"] = round(time.perf_counter() - t, 1)

    t = time.perf_counter()
    wind_info, wind_cell = wind.products(dem, canopy, fetch_context, params.exposure, tdir)
    log["timings_s"]["wind"] = round(time.perf_counter() - t, 1)
    tile_stats["wind"] = {k: wind_info[k] for k in ("bytes", "no_data_share")}
    log["tiles"] = tile_stats
    log["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")

    date = log["finished_at"][:10]
    manifest = build_manifest(
        region, dem_src, zooms, date, log["git_commit"], gap_share, tile_stats.pop("terrain_edge")
    )
    manifest["explore"]["relief"] = explore.relief_stops(dem)
    manifest["explore"]["wind"] = wind.manifest_entry(
        wind_info, dem_src.title, date, region_limitations(region, dem_src, gap_share), wind_cell
    )
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    (out / "run.json").write_text(json.dumps(log, indent=2))
    update_index(tile_root, region)
    return log


def explore_products(
    dem: Grid,
    res: model.Classified,
    trap: np.ndarray,
    params: model.ModelParams,
    out: Path,
    tdir: Path,
    zooms: range,
    region_bbox: tuple[float, float, float, float],
) -> dict[str, Any]:
    """3D terrain tiles, click-to-inspect tiles, exposure zones and place names (explore.py)."""
    # elevation tiles stop one zoom early: a 10 m DEM has no detail at z15 (~4 m pixels) and
    # MapLibre overzooms the surface smoothly
    tz = range(zooms.start, max(zooms.start + 1, zooms.stop - 1))
    # The region stands as a cut-out block: outside its data the surface drops to a flat base.
    base = float(np.nanmin(dem.data)) - 60.0
    shutil.rmtree(tdir / "terrain", ignore_errors=True)
    stats: dict[str, Any] = {
        "terrain": explore.write_terrain_tiles(dem, tdir / "terrain", tz, outside=base)
    }
    # for the manifest (popped before the run log): the viewer clears the base and darkens the walls
    stats["terrain_edge"] = {"base_m": round(base, 2), "outline": explore.outline(dem)}
    a, layers = res.analysis, res.layers

    def on_dem(arr: np.ndarray) -> np.ndarray:  # analysis grid -> DEM grid (nearest)
        return a.with_data(np.asarray(arr, dtype=np.float64)).resample_onto(dem).data

    slope = grid.read(out / "slope.tif").data
    aspect = grid.read(out / "aspect.tif").data
    forest = model.exposure.forest_category(layers.canopy, params.exposure)
    rgb = explore.pack_inspect(
        ates=np.where(res.ates < 0, np.nan, res.ates),
        slope=slope,
        aspect=aspect,
        release=on_dem(layers.release),
        reached=on_dem(layers.runout.sources > 0),
        traps=on_dem(trap),
        forest=on_dem(forest),
    )
    stats["inspect"] = explore.write_inspect_tiles(dem, rgb, tdir / "inspect", zooms.stop - 1)
    zones = explore.exposure_zones(
        a.with_data(model.ates(layers, params).astype(np.float64)),
        a,
        layers.slope,
        layers.aspect,
        layers.release,
        trap,
    )
    try:
        lab = labels.fetch(region_bbox)
        stats["labels"] = {"labels": len(lab["features"]),
                           "bytes": explore.write_json(tdir / "labels.geojson", lab)}  # fmt: skip
    except (OSError, ValueError) as err:  # names are a convenience: never fail the run for them
        print(f"labels not refreshed, keeping any earlier ones: {err}")
    stats["zones"] = {
        "zones": len(zones["features"]),
        "bytes": explore.write_json(tdir / "zones.geojson", zones),
    }
    return stats


def dem_limitation(dem_src: sources.DemSource, resolution_m: float) -> str:
    if dem_src.native_res_m > resolution_m:
        return (
            f"The elevation data is {dem_src.native_res_m:g} m, coarser than the "
            f"{resolution_m:g} m map cells, so it is interpolated: small gullies, cliff bands, "
            "creek beds and rollovers are missing and slope angles are smoothed."
        )
    return (
        f"A {resolution_m:g} m elevation grid smooths out small features: small gullies, cliff "
        "bands, creek beds and rollovers can be missing."
    )


def gap_limitation(share: float) -> str:
    return (
        f"{share:.0%} of the cells had no data in the main elevation source and use coarser open "
        "elevation data (Tilezen Terrain Tiles, about 15-30 m) instead: ratings there are less "
        "detailed."
    )


def region_limitations(
    region: sources.Region, dem_src: sources.DemSource, gap_share: float
) -> list[str]:
    """What the elevation data and the place itself limit, whatever the layer."""
    gaps = [gap_limitation(gap_share)] if gap_share >= 0.005 else []
    return [dem_limitation(dem_src, region.resolution_m), *gaps, *region.limitations]


def build_manifest(
    region: sources.Region,
    dem_src: sources.DemSource,
    zooms: range,
    date: str,
    commit: str,
    gap_share: float = 0.0,
    terrain_edge: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "region": region.name,
        "title": region.title,
        "bbox": region.bbox,
        "minzoom": zooms.start,
        "maxzoom": zooms.stop - 1,
        "generated": date,
        "git_commit": commit,
        "attribution": f"{dem_src.attribution} Forest: Meta and World Resources Institute (WRI), "
        "High Resolution Canopy Height Maps, CC BY 4.0 (imagery © 2016 Maxar). "
        + explore.CONTEXT_TERRAIN_ATTRIBUTION
        + " "
        + labels.ATTRIBUTION,
        "forecast": {"name": region.forecast_name, "url": region.forecast_url},
        "layers": [],
    }
    common = [*LIMITATIONS_COMMON, *region_limitations(region, dem_src, gap_share)]
    for name, meta in LAYERS.items():
        manifest["layers"].append(
            {
                "id": name,
                "tiles": f"{name}/{{z}}/{{x}}/{{y}}.png",
                **meta,
                "colors": (render.SLOPE_COLORS if name == "slope" else render.ATES_COLORS).tolist(),
                "nodata_color": render.NODATA_COLOR.tolist(),
                "source": dem_src.title + (" + Meta/WRI canopy height" if name == "ates" else ""),
                "resolution_m": region.resolution_m,
                "date": date,
                "limitations": common + meta["limitations"],
            }
        )
    manifest["explore"] = {
        "terrain": {
            "tiles": "terrain/{z}/{x}/{y}.png",
            "encoding": "terrarium",
            "minzoom": zooms.start,
            "maxzoom": max(zooms.start, zooms.stop - 2),
            **(terrain_edge or {}),
            "source": dem_src.title,
            "note": "The 3D surface is the same DEM the layers were computed from, cut off where "
            "the region's data ends.",
        },
        "inspect": {
            "tiles": "inspect/{z}/{x}/{y}.png",
            "zoom": zooms.stop - 1,
            "encoding": explore.INSPECT_ENCODING,
            "aspect_bin_deg": explore.ASPECT_BIN_DEG,
        },
        "labels": {"file": "labels.geojson", "attribution": labels.ATTRIBUTION},
        "zones": {
            "file": "zones.geojson",
            "title": "Complex and extreme terrain, by slope face",
            "method": "Connected patches of automated ATES class 3-4 on the analysis grid, split "
            "by aspect quadrant; patches under 3 ha are left out of the list (still shown on "
            "the ATES layer).",
            "source": dem_src.title + " + Meta/WRI canopy height",
            "date": date,
            "limitations": [
                "A zone is where the automated map rates terrain complex or extreme. Terrain "
                "outside the zones can still produce or be hit by avalanches.",
                "Zone outlines are smoothed from 25 m analysis cells; edges are approximate.",
                "Ranking is by area only. It is not a ranking of danger on any day.",
            ],
        },
    }
    return manifest


def update_index(tile_root: Path, region: sources.Region) -> None:
    """Keep ``tiles/index.json`` listing every built region, for the viewer's region picker."""
    path = tile_root / "index.json"
    regions = json.loads(path.read_text())["regions"] if path.exists() else []
    regions = [r for r in regions if r["name"] != region.name]
    regions.append({"name": region.name, "title": region.title})
    regions.sort(key=lambda r: r["title"])
    path.write_text(json.dumps({"regions": regions}, indent=2, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", type=Path, default=Path("pipeline/regions/central_wasatch.toml"))
    ap.add_argument("--params", type=Path, default=Path("pipeline/params/ates_v1.json"))
    ap.add_argument("--zooms", default="10-15")
    ap.add_argument("--data", type=Path, default=Path("data/regions"))
    ap.add_argument("--tiles", type=Path, default=Path("tiles"))
    a = ap.parse_args()
    z0, z1 = (int(v) for v in a.zooms.split("-"))
    params = model.ModelParams.load(a.params) if a.params.exists() else model.ModelParams()
    log = run(a.region, params, range(z0, z1 + 1), a.data, a.tiles)
    print(
        json.dumps({k: log[k] for k in ("area_km2", "timings_s", "tiles", "ates_share")}, indent=2)
    )


if __name__ == "__main__":
    main()
