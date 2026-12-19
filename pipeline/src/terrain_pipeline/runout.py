"""Approximate avalanche runout from release areas with an energy-line random walk.

Each release cell sends ``walkers`` random walkers downhill. A walker carries an energy-line height
``z_delta`` (metres of "kinetic energy head" above the terrain): moving one cell adds the elevation
drop and subtracts friction, ``ds * tan(alpha)``. The walker stops when ``z_delta`` would fall to 0,
i.e. where the line drawn down from the release point at the runout angle ``alpha`` meets the
ground (the alpha-angle model of Lied & Bakkehøi 1980; the energy-line form follows Flow-Py,
D'Amboise et al. 2022). ``z_delta`` is capped at ``max_z_delta`` (a velocity limit).

Routing among the 8 neighbours is random, weighted toward steeper descent
(``tan((beta+90)/2)**exp``,
Holmgren 1994) and toward the walker's smoothed heading (inertia: ``exp(inertia * (cos(turn) -
1))``,
so debris keeps its momentum across flat run-out ground instead of wandering), so debris spreads
and follows gullies. Forest adds friction at low speed. Results are deterministic for a given
``seed``.

Per-cell outputs:

- ``travel_angle``: largest angle, over all walkers reaching the cell, of the line from the release
  point down to the cell, ``atan((z_release - z) / path_length)`` in degrees. Steep travel angles
  mean
  the cell is close below steep release terrain; shallow ones mean a long, low-angle runout.
- ``sources``: number of distinct release cells whose avalanches reach the cell (how much terrain
  funnels into it: terrain traps and large paths score high).
- ``z_delta``: largest energy-line height reached (a rough intensity proxy).

This is a terrain-based approximation of where avalanche debris *could* travel. It ignores snow
conditions, entrainment, and avalanche size, and it is not a forecast.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

# 8 neighbours: N, NE, E, SE, S, SW, W, NW (row offset, col offset); index k+4 is the opposite.
DR = np.array([-1, -1, 0, 1, 1, 1, 0, -1])
DC = np.array([0, 1, 1, 1, 0, -1, -1, -1])
UE = DC / np.hypot(DR, DC)  # unit step vectors, east component
UN = -DR / np.hypot(DR, DC)  # north component
HEADING_MEMORY = 0.8  # heading = 0.8 * previous heading + 0.2 * last step (smoothed momentum)


@dataclass(frozen=True)
class RunoutParams:
    alpha_deg: float = 20.0  # runout (energy-line) angle
    max_z_delta: float = 270.0  # metres; caps speed at ~ sqrt(2 g z) = 73 m/s
    exponent: float = 8.0  # routing concentration (higher = follows the steepest descent)
    inertia: float = 3.0  # preference for keeping the heading (0 = none)
    walkers: int = 8  # walkers per release cell
    forest_friction_deg: float = 10.0  # extra friction angle in full canopy at low speed
    forest_no_effect_z_delta: float = 45.0  # above this energy head, forest no longer slows debris
    max_path_m: float = 6000.0
    seed: int = 0
    chunk_sources: int = 8000


@dataclass(frozen=True)
class Runout:
    travel_angle: FloatArray  # degrees; NaN where no walker arrived
    sources: npt.NDArray[
        np.int64
    ]  # distinct release cells reaching each cell (release cells: >= 1)
    z_delta: FloatArray  # metres; 0 where not reached


def simulate(
    dem: npt.ArrayLike,
    release: npt.ArrayLike,
    dx: float,
    dy: float,
    canopy: npt.ArrayLike | None = None,
    p: RunoutParams = RunoutParams(),
) -> Runout:
    z = np.asarray(dem, dtype=np.float64)
    _h, w = z.shape
    rel = np.asarray(release, dtype=bool) & ~np.isnan(z)
    cover = (
        np.zeros_like(z)
        if canopy is None
        else np.clip(np.nan_to_num(np.asarray(canopy, float)), 0, 100) / 100
    )

    # pad by one cell of NaN so neighbour lookups never leave the array
    zp = np.pad(z, 1, constant_values=np.nan)
    cp = np.pad(cover, 1, constant_values=0.0)
    wp = w + 2
    zf, cf = zp.ravel(), cp.ravel()
    nb_off = DR * wp + DC  # flat offsets in the padded array
    dist = np.hypot(DR * dy, DC * dx)
    tan_alpha = np.tan(np.radians(p.alpha_deg))
    max_steps = int(p.max_path_m / min(dx, dy)) + 1

    travel = np.full(zp.size, -np.inf)
    zdel = np.zeros(zp.size)
    sources = np.zeros(zp.size, dtype=np.int64)

    rr, cc = np.nonzero(rel)
    start_flat = (rr + 1) * wp + (cc + 1)
    rng = np.random.default_rng(p.seed)

    for k0 in range(0, start_flat.size, p.chunk_sources):
        starts = start_flat[k0 : k0 + p.chunk_sources]
        n_src = starts.size
        pos = np.repeat(starts, p.walkers)
        src = np.repeat(np.arange(n_src), p.walkers)
        z0 = zf[pos]
        path = np.zeros(pos.size)
        zd = np.zeros(pos.size)
        he = np.zeros(pos.size)  # smoothed heading (east, north); zero until the first step
        hn = np.zeros(pos.size)
        visits_cell = [starts]
        visits_src = [np.arange(n_src)]
        for _ in range(max_steps):
            if pos.size == 0:
                break
            here = zf[pos]
            nbr = pos[:, None] + nb_off[None, :]
            zn = zf[nbr]
            drop = here[:, None] - zn
            # forest friction fades out as the energy head grows (fast debris runs through trees)
            fade = np.clip(1.0 - zd / p.forest_no_effect_z_delta, 0.0, 1.0)
            extra = np.radians(p.forest_friction_deg) * cf[pos] * fade
            friction = dist[None, :] * np.tan(np.arctan(tan_alpha) + extra)[:, None]
            zd_new = np.minimum(zd[:, None] + drop - friction, p.max_z_delta)
            ok = (zd_new > 0) & ~np.isnan(zn)
            hlen = np.hypot(he, hn)
            has_heading = hlen > 0
            with np.errstate(invalid="ignore", divide="ignore"):
                turn = np.where(
                    has_heading[:, None],
                    (he[:, None] * UE[None, :] + hn[:, None] * UN[None, :]) / hlen[:, None],
                    1.0,
                )
            ok &= ~(has_heading[:, None] & (turn < -0.5))  # never reverse
            beta = np.arctan(np.nan_to_num(drop) / dist[None, :])
            wgt = np.tan((beta + np.pi / 2) / 2) ** p.exponent
            wgt = wgt * np.exp(p.inertia * (turn - 1.0)) * ok
            tot = wgt.sum(axis=1)
            alive = tot > 0
            if not alive.any():
                break
            pos, src, z0, path, zd, wgt, tot, zd_new, he, hn = (
                pos[alive],
                src[alive],
                z0[alive],
                path[alive],
                zd[alive],
                wgt[alive],
                tot[alive],
                zd_new[alive],
                he[alive],
                hn[alive],
            )
            u = rng.random(pos.size) * tot
            choice = (np.cumsum(wgt, axis=1) < u[:, None]).sum(axis=1)
            choice = np.minimum(choice, 7)
            idx = np.arange(pos.size)
            path = path + dist[choice]
            zd = zd_new[idx, choice]
            pos = pos + nb_off[choice]
            he = HEADING_MEMORY * he + (1 - HEADING_MEMORY) * UE[choice]
            hn = HEADING_MEMORY * hn + (1 - HEADING_MEMORY) * UN[choice]
            ta = np.degrees(np.arctan((z0 - zf[pos]) / path))
            np.maximum.at(travel, pos, ta)
            np.maximum.at(zdel, pos, zd)
            visits_cell.append(pos)
            visits_src.append(src)
        cells = np.concatenate(visits_cell).astype(np.int64)
        srcs = np.concatenate(visits_src).astype(np.int64)
        keys = np.sort(srcs * zp.size + cells)  # sorting beats np.unique's hashing here
        first = np.empty(keys.size, dtype=bool)
        first[:1] = True
        first[1:] = keys[1:] != keys[:-1]
        sources += np.bincount(keys[first] % zp.size, minlength=zp.size)

    def crop(a: npt.NDArray[np.generic]) -> npt.NDArray[np.generic]:
        return a.reshape(zp.shape)[1:-1, 1:-1]

    ta_out = crop(travel).astype(np.float64)
    ta_out[~np.isfinite(ta_out)] = np.nan
    return Runout(
        travel_angle=ta_out,
        sources=crop(sources).astype(np.int64),
        z_delta=crop(zdel).astype(np.float64),
    )
