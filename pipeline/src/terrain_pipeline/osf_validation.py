"""Download the expert ATES validation data (Sykes et al. 2023) into /data/validation/osf.

Source: OSF project zxjw5, "Automated ATES mapping - Local validation and optimization in Western
Canada", license GPL-3.0 (code and data). Files are downloaded, never committed.

    uv run python -m terrain_pipeline.osf_validation [--dest data/validation/osf]
"""

from __future__ import annotations

import argparse
import json
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

PROJECT = "zxjw5"
API = f"https://api.osf.io/v2/nodes/{PROJECT}/files/osfstorage"
WANTED = {
    "ablation_study_data.zip",  # expert consensus maps + published AutoATES v1/v2 outputs
    "BowSummit_ALOS30m_final.zip",
    "Connaught_ALOS30m_final.zip",
    "Connaught_CDEM_final.zip",
    "Connaught_Stereo10m_final.zip",
    "Connaught_LiDAR5m_final.zip",
    "BowSummit_ALOS30m_autoATES_validation.RData",
    "Connaught_ALOS30m_autoATES_validation.RData",
}
USER_AGENT = "aspect-terrain-pipeline/0.1"


def _get(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=600)


def _walk(path: str = "/") -> list[dict[str, Any]]:
    with _get(f"{API}{path}?page[size]=100") as r:
        page = json.load(r)
    files: list[dict[str, Any]] = []
    for f in page["data"]:
        if f["attributes"]["kind"] == "folder":
            files += _walk(f["attributes"]["path"])
        else:
            files.append(f)
    return files


def download(dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    for f in _walk():
        name, size = f["attributes"]["name"], f["attributes"]["size"]
        if name not in WANTED:
            continue
        target = dest / name
        if not (target.exists() and target.stat().st_size == size):
            with _get(f["links"]["download"]) as r, target.open("wb") as fh:
                while chunk := r.read(1 << 20):
                    fh.write(chunk)
        if target.stat().st_size != size:
            raise RuntimeError(f"{name}: size {target.stat().st_size} != {size}")
        if target.suffix == ".zip":
            with zipfile.ZipFile(target) as z:
                z.extractall(dest / target.stem)
        out.append(target)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", type=Path, default=Path("data/validation/osf"))
    for p in download(ap.parse_args().dest):
        print(p)


if __name__ == "__main__":
    main()
