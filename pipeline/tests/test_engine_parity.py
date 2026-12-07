"""The site recomputes the Clutch Index in the browser (site/js/engine.js) when the filters
change. With every competition and season selected it must match the pipeline's numbers."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from clutch import config

SCRIPT = Path(__file__).with_name("engine_parity.mjs")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.skipif(
    not (config.SITE_DATA_DIR / "cells.json").exists(), reason="run `make export` first"
)
def test_site_engine_matches_the_pipeline():
    run = subprocess.run(
        ["node", str(SCRIPT), str(config.SITE_DATA_DIR)], capture_output=True, text=True
    )
    result = json.loads(run.stdout)
    assert result["compared"] > 1000
    assert result["problems"] == 0, result["examples"]
