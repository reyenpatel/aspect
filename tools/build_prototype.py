"""Package built regions and the viewer into one self-contained folder (``dist/prototype/``).

Thousands of small tile files are packed into a few text files per layer plus a JSON index
(``<layer>.N.tiles.txt`` holding each tile's PNG as base64, one after another, and
``<layer>.tiles.json``: ``{"z/x/y": [part, offset, length]}`` in characters), so the prototype can
be hosted as a handful of files on hosts that only serve text and image types, or opened with any
static file server. The viewer
reads a bundled layer when the region's manifest says ``"bundled": true``.

    uv run python tools/build_prototype.py [--tiles tiles] [--out dist/prototype] [--serve]

Then open http://localhost:8000/ (with ``--serve``) or host ``dist/prototype/`` anywhere. The
home page (``web/home/``) is ``index.html``; the 3D explorer is ``explore.html#<region>``.
"""

from __future__ import annotations

import argparse
import base64
import json
import shutil
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from conditions_ingest.run import load_regions, serve

ROOT = Path(__file__).resolve().parents[1]
MAX_BUNDLE = 28 * 1024 * 1024  # characters per part: under common 32 MiB per-file upload limits

# Label fonts for the explorer (Noto Sans, SIL Open Font License), as MapLibre glyph ranges:
# Latin, Latin Extended A/B, combining marks, Latin Extended Additional, punctuation.
GLYPHS_URL = "https://protomaps.github.io/basemaps-assets/fonts/"
GLYPH_FONTS = ("Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic")
GLYPH_RANGES = ("0-255", "256-511", "512-767", "768-1023", "7680-7935", "8192-8447")


def glyphs(cache: Path) -> dict[str, str]:
    """``{"<font>/<range>": base64 PBF}`` for the bundled explorer (cached under ``cache``)."""
    out = {}
    for font in GLYPH_FONTS:
        for rng in GLYPH_RANGES:
            path = cache / font / f"{rng}.pbf"
            if not path.exists():
                url = GLYPHS_URL + urllib.parse.quote(font) + f"/{rng}.pbf"
                req = urllib.request.Request(url, headers={"User-Agent": "aspect-prototype-build"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    body = resp.read()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            out[f"{font}/{rng}"] = base64.b64encode(path.read_bytes()).decode()
    return out


def bundle_layer(src: Path, out: Path, name: str) -> list[str]:
    """Pack ``src/{z}/{x}/{y}.png`` into ``out/name.N.tiles.txt`` (+ one JSON index).

    Returns the data file names (split when one would exceed ``MAX_BUNDLE``).
    """
    index: dict[str, list[int]] = {}
    parts: list[str] = []
    fh = None
    offset = 0
    for path in sorted(
        src.rglob("*.png"), key=lambda p: (int(p.parts[-3]), int(p.parts[-2]), p.name)
    ):
        data = base64.b64encode(path.read_bytes())
        if fh is None or offset + len(data) > MAX_BUNDLE:
            if fh:
                fh.close()
            parts.append(f"{name}.{len(parts)}.tiles.txt")
            fh = (out / parts[-1]).open("wb")
            offset = 0
        z, x, y = path.parts[-3], path.parts[-2], path.stem
        index[f"{z}/{x}/{y}"] = [len(parts) - 1, offset, len(data)]
        fh.write(data)
        offset += len(data)
    if fh:
        fh.close()
    (out / f"{name}.tiles.json").write_text(
        json.dumps({"parts": parts, "tiles": index}, separators=(",", ":"))
    )
    return parts


def region_summary(name: str, manifest: dict[str, Any], data_root: Path) -> dict[str, Any]:
    """Facts the home page shows per region (from the run log when it is there)."""
    info: dict[str, Any] = {
        "forecast": manifest.get("forecast"),
        "generated": manifest.get("generated"),
    }
    zones = manifest.get("explore", {}).get("zones")
    run = data_root / name / "run.json"
    if run.exists():
        log = json.loads(run.read_text())
        info["area_km2"] = log.get("area_km2")
        info["ates_share"] = log.get("ates_share")
        info["zones"] = log.get("tiles", {}).get("zones", {}).get("zones") if zones else None
    return info


# How pages find each other: (path in the repository, path in the packaged folder).
PAGE_LINKS = (
    ('src="../conditions/conditions.js"', 'src="conditions.js"'),
    ('src="../tour/tour.js"', 'src="tour.js"'),
    ('src="../tour/planner.js"', 'src="planner.js"'),
    ('src="../wind/wind.js"', 'src="wind.js"'),
    ('src="../wind/windview.js"', 'src="windview.js"'),
    ('data-data="../../conditions/"', 'data-data="conditions/"'),
    ('data-page="../conditions/#"', 'data-page="conditions.html#"'),
    ('data-explorer="../terrain-viewer/?tiles=/tiles/"', 'data-explorer="explore.html#"'),
    ('href="../conditions/"', 'href="conditions.html"'),
    ('href="../home/"', 'href="index.html"'),
)


def copy_page(src: Path, dst: Path) -> None:
    text = src.read_text(encoding="utf-8")
    for repo, packaged in PAGE_LINKS:
        text = text.replace(repo, packaged)
    dst.write_text(text, encoding="utf-8")


def copy_pages(out: Path) -> None:
    """Home page first, the explorer and the conditions page beside it."""
    copy_page(ROOT / "web/home/index.html", out / "index.html")
    copy_page(ROOT / "web/terrain-viewer/index.html", out / "explore.html")
    copy_page(ROOT / "web/conditions/index.html", out / "conditions.html")
    shutil.copy(ROOT / "web/conditions/conditions.js", out / "conditions.js")
    for name in ("tour.js", "planner.js"):
        shutil.copy(ROOT / "web/tour" / name, out / name)
    for name in ("wind.js", "windview.js"):
        shutil.copy(ROOT / "web/wind" / name, out / name)
    if (ROOT / "conditions").is_dir():
        shutil.copytree(ROOT / "conditions", out / "conditions", dirs_exist_ok=True)


def build(tiles: Path, out: Path, data_root: Path = ROOT / "data" / "regions") -> None:
    if out.exists():
        shutil.rmtree(out)
    (out / "tiles").mkdir(parents=True)
    copy_pages(out)
    shutil.copytree(ROOT / "web/home/img", out / "img")
    (out / "glyphs.json").write_text(json.dumps(glyphs(data_root.parent / "glyphs")))
    index = json.loads((tiles / "index.json").read_text())
    built = []
    for region in index["regions"]:
        src = tiles / region["name"]
        if not (src / "manifest.json").exists():
            continue
        dst = out / "tiles" / region["name"]
        dst.mkdir()
        manifest = json.loads((src / "manifest.json").read_text())
        layers = [layer["id"] for layer in manifest["layers"]]
        layers += [k for k in ("terrain", "inspect") if k in manifest.get("explore", {})]
        for layer in layers:
            if (src / layer).is_dir():
                bundle_layer(src / layer, dst, layer)
        if (src / "zones.geojson").exists():
            # plain .json: some static hosts do not serve .geojson
            shutil.copy(src / "zones.geojson", dst / "zones.json")
            manifest["explore"]["zones"]["file"] = "zones.json"
        if (src / "labels.geojson").exists() and "labels" in manifest.get("explore", {}):
            shutil.copy(src / "labels.geojson", dst / "labels.json")
            manifest["explore"]["labels"]["file"] = "labels.json"
        if (src / "wind").is_dir() and "wind" in manifest.get("explore", {}):
            shutil.copytree(src / "wind", dst / "wind")
        manifest["bundled"] = True
        (dst / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
        built.append({**region, **region_summary(region["name"], manifest, data_root)})
    (out / "tiles" / "index.json").write_text(json.dumps({"regions": built}, indent=1))
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    files = sum(1 for p in out.rglob("*") if p.is_file())
    print(f"{out}: {len(built)} regions, {files} files, {size / 1e6:.0f} MB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiles", type=Path, default=ROOT / "tiles")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "prototype")
    ap.add_argument(
        "--serve",
        action="store_true",
        help="serve on http://localhost:8000/ and keep conditions fresh",
    )
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    build(a.tiles, a.out)
    if a.serve:
        serve(a.out, a.port, a.out / "conditions", load_regions(), "")


if __name__ == "__main__":
    main()
