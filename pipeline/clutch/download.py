"""Download Cricsheet archives and unpack the match JSON files.

Each source is extracted into a temporary directory and swapped into place only
once extraction succeeds, so an interrupted download never leaves a half-written
dataset behind.
"""

from __future__ import annotations

import io
import json
import logging
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import requests

log = logging.getLogger(__name__)

MANIFEST = "_manifest.json"


def _is_match_file(name: str) -> bool:
    """Accept only top-level files named like '1370353.json'."""
    path = PurePosixPath(name)
    return len(path.parts) == 1 and path.suffix == ".json" and path.stem.isdigit()


def extract_matches(archive: bytes, dest: Path) -> int:
    """Extract match JSON files from a Cricsheet zip into ``dest``. Returns the file count."""
    count = 0
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        for info in zf.infolist():
            if info.is_dir() or not _is_match_file(info.filename):
                continue
            (dest / info.filename).write_bytes(zf.read(info))
            count += 1
    return count


def download_source(key: str, url: str, raw_dir: Path) -> int:
    """Download one Cricsheet archive and replace ``raw_dir/key`` with its contents."""
    log.info("Downloading %s from %s", key, url)
    response = requests.get(url, headers={"User-Agent": "clutch-index-pipeline"}, timeout=120)
    response.raise_for_status()
    archive = response.content

    final_dir = raw_dir / key
    tmp_dir = raw_dir / f".{key}.tmp"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True)

    count = extract_matches(archive, tmp_dir)
    if count == 0:
        shutil.rmtree(tmp_dir)
        raise RuntimeError(f"No match files found in {url}")

    manifest = {
        "source": key,
        "url": url,
        "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "match_files": count,
    }
    (tmp_dir / MANIFEST).write_text(json.dumps(manifest, indent=2))

    shutil.rmtree(final_dir, ignore_errors=True)
    tmp_dir.rename(final_dir)
    log.info("  %s: %d match files", key, count)
    return count


def download_all(sources: dict[str, str], raw_dir: Path) -> dict[str, int]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    return {key: download_source(key, url, raw_dir) for key, url in sources.items()}
