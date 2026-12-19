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
import functools
import http.server
import json
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MAX_BUNDLE = 28 * 1024 * 1024  # characters per part: under common 32 MiB per-file upload limits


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


def build(tiles: Path, out: Path, data_root: Path = ROOT / "data" / "regions") -> None:
    if out.exists():
        shutil.rmtree(out)
    (out / "tiles").mkdir(parents=True)
    # home page first, explorer beside it
    shutil.copy(ROOT / "web/home/index.html", out / "index.html")
    shutil.copytree(ROOT / "web/home/img", out / "img")
    shutil.copy(ROOT / "web/terrain-viewer/index.html", out / "explore.html")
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
    ap.add_argument("--serve", action="store_true", help="serve on http://localhost:8000/")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    build(a.tiles, a.out)
    if a.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(a.out))
        print(f"open http://localhost:{a.port}/  (Ctrl+C to stop)")
        http.server.ThreadingHTTPServer(("127.0.0.1", a.port), handler).serve_forever()


if __name__ == "__main__":
    main()
