"""releases/<tag>/: every frozen release snapshot is complete (src/tdmcalib/validation.py)."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
TAGS = sorted(p.parent.name for p in (REPO_ROOT / "releases").glob("*/manifest.yaml"))


@pytest.mark.parametrize("tag", TAGS)
def test_snapshot_complete(tag):
    d = REPO_ROOT / "releases" / tag
    man = yaml.safe_load((d / "manifest.yaml").read_text(encoding="utf-8"))
    fz = yaml.safe_load((d / "freeze.yaml").read_text(encoding="utf-8"))
    assert man["release"] == tag == fz["release"]
    assert man["run"] == fz["run"]
    for key in ("as_of", "frozen", "calibration_repo_commit", "targets_in_force"):
        assert man.get(key), key
    if man["mode"] == "rescore":
        sc = pd.read_csv(d / "scorecard.csv")
        assert len(sc) and set(sc["calib_run"]) == {man["run"]}
        assert (d / "tolerances.yaml").exists()
        assert not man.get("scorecard_notes"), man.get("scorecard_notes")  # no check skipped
    else:
        assert man["reference"]["commit"] and man["reference"]["pages"]


def test_every_release_page_has_a_snapshot():
    pages = sorted(p.stem for p in (REPO_ROOT / "report/validation").glob("*.qmd"))
    assert pages == TAGS
