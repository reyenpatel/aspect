"""Run our exposure model at the OSF validation sites and score it against the expert maps.

    uv run python -m terrain_pipeline.osf_experiment [--canopy meta|osf] [--tune] [--out runs/osf]

Sites and DEMs come from Sykes et al. (2023), OSF zxjw5 (download first with
``python -m terrain_pipeline.osf_validation``). The expert consensus maps are on a ~25.7 m grid; for
finer DEMs they are resampled to the model grid by nearest neighbour, as the published comparison
does.

Canopy input:

- ``meta`` (default): percent canopy cover from Meta/WRI 1 m canopy height, the same product the US
  pipeline uses, so the score measures the pipeline we ship (decision 0003).
- ``osf``: the forest rasters the original authors used (site-specific forest products).

Tuning protocol (``--tune``): thresholds are fitted by random search plus coordinate refinement on
one site at 30 m and scored on the other ("held out"), then fitted on both for the shipped
parameters. The objective is the mean of overall accuracy and macro F1.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from terrain_pipeline import grid, model, render, sources, validate
from terrain_pipeline.exposure import ExposureParams
from terrain_pipeline.runout import RunoutParams

OSF = Path("data/validation/osf")


@dataclass(frozen=True)
class Site:
    key: str
    site: str
    dem_label: str
    dem: str
    forest: str
    reference: str
    autoates: str  # published AutoATES v2 output for this DEM


def _s(site: str, folder: str, sub: str, label: str, ref: str) -> Site:
    base = f"{folder}/{sub}"
    return Site(
        key=f"{site}_{label}",
        site=site,
        dem_label=label,
        dem=f"{base}/inputdata/DEM_ATES.tif",
        forest=f"{base}/inputdata/FOREST_ATES.tif",
        reference=f"ablation_study_data/{ref}",
        autoates=f"{base}/ates_gen.tif",
    )


SITES = {
    s.key: s
    for s in [
        _s(
            "bow_summit",
            "BowSummit_ALOS30m_final",
            "ALOS30m_final",
            "alos30m",
            "BS_consensus_map.tif",
        ),
        _s(
            "connaught",
            "Connaught_ALOS30m_final",
            "ALOS30m_final",
            "alos30m",
            "CC_consensus_map.tif",
        ),
        _s("connaught", "Connaught_CDEM_final", "CDEM_final", "cdem16m", "CC_consensus_map.tif"),
        _s(
            "connaught",
            "Connaught_Stereo10m_final",
            "Stereo10m_final",
            "stereo10m",
            "CC_consensus_map.tif",
        ),
        _s(
            "connaught",
            "Connaught_LiDAR5m_final",
            "LiDAR5m_final",
            "lidar5m",
            "CC_consensus_map.tif",
        ),
    ]
}
TUNING_SITES = ("bow_summit_alos30m", "connaught_alos30m")


@dataclass
class Prepared:
    site: Site
    dem: grid.Grid
    reference: npt.NDArray[np.float64]  # on the DEM grid, NaN outside the mapped area
    layers: model.TerrainLayers
    seconds: float


def load_canopy(site: Site, dem: grid.Grid, kind: str, root: Path, cache: Path) -> grid.Grid:
    if kind == "osf":
        return grid.read(root / site.forest).resample_onto(dem)
    path = cache / f"canopy_meta_{site.key}.tif"
    if not path.exists():
        grid.write(path, sources.fetch_canopy_cover_meta(dem))
    return grid.read(path)


def prepare(
    site: Site,
    params: model.ModelParams,
    canopy: str,
    root: Path = OSF,
    cache: Path = Path("data/validation/cache"),
) -> Prepared:
    dem = grid.read(root / site.dem)
    ref = grid.read(root / site.reference).resample_onto(dem).data
    cover = load_canopy(site, dem, canopy, root, cache)
    t = time.perf_counter()
    layers = model.terrain_layers(dem, cover, params)
    return Prepared(site, dem, ref, layers, time.perf_counter() - t)


def score(pred: npt.NDArray[np.int16], ref: npt.NDArray[np.float64]) -> validate.Score:
    return validate.score(np.where(pred < 0, -9999, pred), ref)


def objective(s: validate.Score) -> float:
    return 0.5 * (s.overall_accuracy + s.f1_macro)


def score_dict(s: validate.Score) -> dict[str, Any]:
    return {
        "cells": s.n_cells,
        "overall_accuracy": round(s.overall_accuracy, 4),
        "balanced_accuracy": round(s.balanced_accuracy, 4),
        "f1_macro": round(s.f1_macro, 4),
        "precision_macro": round(s.precision_macro, 4),
        "recall_by_class": {k: round(v, 4) for k, v in s.class_accuracy.items()},
        "confusion_rows_pred_cols_ref": s.confusion.tolist(),
    }


# --- tuning -----------------------------------------------------------------------------------

SEARCH: dict[str, tuple[float, float]] = {
    "s01": (8, 22),
    "s12": (14, 27),
    "s23": (22, 34),
    "s34": (32, 48),
    "a2": (16, 32),
    "a3": (24, 44),
    "c1_m2": (500, 30000),
    "c2_m2": (5000, 300000),
    "tree1": (2, 40),
    "tree2": (5, 70),
    "tree3": (10, 90),
    "min_patch_m2": (0, 80000),
}
LOG_KEYS = {"c1_m2", "c2_m2"}
SMOOTH_CHOICES = (0.0, 75.0, 125.0)


def _valid(p: ExposureParams) -> bool:
    return (
        p.s01 < p.s12 < p.s23 < p.s34
        and p.a2 < p.a3
        and p.c1_m2 < p.c2_m2
        and p.tree1 < p.tree2 < p.tree3
    )


def _sample(rng: np.random.Generator) -> ExposureParams:
    while True:
        kw: dict[str, Any] = {}
        for k, (lo, hi) in SEARCH.items():
            kw[k] = (
                float(np.exp(rng.uniform(np.log(lo), np.log(hi))))
                if k in LOG_KEYS
                else float(rng.uniform(lo, hi))
            )
        kw["smooth_m"] = float(rng.choice(SMOOTH_CHOICES))
        p = ExposureParams(**kw)
        if _valid(p):
            return p


def _eval(p: ExposureParams, preps: Sequence[Prepared]) -> float:
    vals = []
    for pr in preps:
        pred = model.exposure.classify(pr.layers.exposure_inputs(), p)
        vals.append(objective(score(pred, pr.reference)))
    return float(np.mean(vals))


def tune_exposure(
    preps: Sequence[Prepared], n_random: int = 1500, rounds: int = 3, seed: int = 0
) -> tuple[ExposureParams, float]:
    rng = np.random.default_rng(seed)
    best, best_v = ExposureParams(), _eval(ExposureParams(), preps)
    for _ in range(n_random):
        p = _sample(rng)
        v = _eval(p, preps)
        if v > best_v:
            best, best_v = p, v
    for _ in range(rounds):  # coordinate refinement on a grid around the incumbent
        for k, (lo, hi) in SEARCH.items():
            for frac in np.linspace(0, 1, 15):
                val = (
                    float(np.exp(np.log(lo) + frac * (np.log(hi) - np.log(lo))))
                    if k in LOG_KEYS
                    else lo + frac * (hi - lo)
                )
                p = replace(best, **{k: val})
                if _valid(p):
                    v = _eval(p, preps)
                    if v > best_v:
                        best, best_v = p, v
        for sm in SMOOTH_CHOICES:
            p = replace(best, smooth_m=sm)
            v = _eval(p, preps)
            if v > best_v:
                best, best_v = p, v
    return best, best_v


def tune(
    base: model.ModelParams, canopy: str, alphas: Sequence[float], log: list[str]
) -> dict[str, Any]:
    """Leave-one-site-out and pooled fits at 30 m. Returns the fitted params and held-out scores."""
    preps: dict[float, dict[str, Prepared]] = {}
    for a in alphas:
        pa = replace(base, runout=replace(base.runout, alpha_deg=a))
        preps[a] = {k: prepare(SITES[k], pa, canopy) for k in TUNING_SITES}
    out: dict[str, Any] = {}
    for train in (*TUNING_SITES, "both"):
        train_keys = TUNING_SITES if train == "both" else (train,)
        best: tuple[float, float, ExposureParams] | None = None
        for a in alphas:
            p, v = tune_exposure([preps[a][k] for k in train_keys])
            log.append(f"tune train={train} alpha={a}: objective {v:.4f}")
            if best is None or v > best[0]:
                best = (v, a, p)
        assert best is not None
        v, a, p = best
        entry: dict[str, Any] = {
            "alpha_deg": a,
            "exposure": asdict(p),
            "train_objective": round(v, 4),
        }
        for k in TUNING_SITES:
            pred = model.exposure.classify(preps[a][k].layers.exposure_inputs(), p)
            entry[f"score_{k}"] = score_dict(score(pred, preps[a][k].reference))
        out[train] = entry
    return out


# --- main ------------------------------------------------------------------------------------


def evaluate_all(params: model.ModelParams, canopy: str, out: Path, label: str) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for key, site in SITES.items():
        dem = grid.read(OSF / site.dem)
        ref_g = grid.read(OSF / site.reference)
        cover = load_canopy(site, dem, canopy, OSF, Path("data/validation/cache"))
        t = time.perf_counter()
        res = model.classify_dem(dem, cover, params)
        secs = time.perf_counter() - t
        pred = res.ates
        pr = Prepared(site, dem, ref_g.resample_onto(dem).data, res.layers, secs)
        s = score(pred, pr.reference)
        pub = grid.read(OSF / site.autoates).resample_onto(pr.dem).data
        results[key] = {
            "dem": site.dem_label,
            "cell_m": round(pr.dem.dx, 2),
            "analysis_cell_m": round(res.analysis.dx, 2),
            "model_seconds": round(secs, 1),
            "release_cells": int(pr.layers.release.sum()),
            "ours": score_dict(s),
            "autoates_v2_published": score_dict(validate.score(pub, pr.reference)),
        }
        ref = validate.merge_non_avalanche(pr.reference)
        p1 = np.where(pred < 0, np.nan, validate.merge_non_avalanche(pred))
        scale = max(1, round(8 / max(1.0, 26 / pr.dem.dx)))
        render.write_png(out / label / f"error_{key}.png", render.error_rgba(p1, ref), scale=scale)
        render.write_png(
            out / label / f"ates_{key}.png",
            render.classes_to_rgba(np.where(np.isnan(ref), -2, pred), render.ATES_COLORS),
            scale=scale,
        )
        print(
            key,
            json.dumps({k: results[key]["ours"][k] for k in ("overall_accuracy", "f1_macro")}),
            f"{secs:.1f}s",
            flush=True,
        )
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--canopy", choices=["meta", "osf"], default="meta")
    ap.add_argument("--params", type=Path, help="model params JSON (default: literature defaults)")
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--alphas", default="18,20,22,24,26")
    ap.add_argument("--out", type=Path, default=Path("runs/osf"))
    args = ap.parse_args()
    params = model.ModelParams.load(args.params) if args.params else model.ModelParams()
    args.out.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"canopy": args.canopy, "params": params.to_dict()}
    if args.tune:
        log: list[str] = []
        fits = tune(params, args.canopy, [float(a) for a in args.alphas.split(",")], log)
        report["tuning"] = fits
        report["tuning_log"] = log
        both = fits["both"]
        params = replace(
            params,
            runout=RunoutParams(**{**asdict(params.runout), "alpha_deg": both["alpha_deg"]}),
            exposure=ExposureParams(**both["exposure"]),
        )
        (args.out / f"params_tuned_{args.canopy}.json").write_text(
            json.dumps(params.to_dict(), indent=2)
        )
        report["params_final"] = params.to_dict()
    variant = "tuned" if args.tune else (args.params.stem if args.params else "default")
    label = f"{args.canopy}_{variant}"
    report["results"] = evaluate_all(params, args.canopy, args.out, label)
    (args.out / f"report_{label}.json").write_text(json.dumps(report, indent=2))
    print("wrote", args.out / f"report_{label}.json")


if __name__ == "__main__":
    main()
