"""tdmcalib.releases.compare(): a release tag's GeneralParameters.block and
MC_Constants files vs a calibration run's overrides and final constants."""

import csv
import subprocess

import pytest

from report import _validation_scripts as vs
from tdmcalib import mc_constants as mcc
from tdmcalib import releases

GP = "1_Inputs/0_GlobalData/GeneralParameters.block"


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


@pytest.fixture
def tdm(tmp_path):
    """A tiny TDM repo tagged v1.0.0-beta.1 shipping calibFac_X = 1.5 and
    HBW Pk constants asc_transit = -0.4, asc_bike = -2."""
    repo = tmp_path / "tdm"
    (repo / GP).parent.mkdir(parents=True)
    (repo / GP).write_text("calibFac_X = 1.5  ; tuned\nCALIB_MC = 0\n")
    coeffs = repo / mcc.COEFFS_REL
    coeffs.mkdir(parents=True)
    (coeffs / "MC_Constants_HBW_Pk.txt").write_text("asc_transit = -0.4\nasc_bike = -2\n")
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "release")
    _git(repo, "tag", "v1.0.0-beta.1")
    return repo


def _run_dir(tmp_path, rows):
    run_dir = tmp_path / "runs" / "C99"
    run_dir.mkdir(parents=True)
    with (run_dir / mcc.OUT_CONSTANTS).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["source", "purpose", "period", "iteration", "asc_name", "asc_value"])
        w.writeheader()
        for source, it, name, value in rows:
            w.writerow({"source": source, "purpose": "HBW", "period": "Pk", "iteration": it,
                        "asc_name": name, "asc_value": value})
    return run_dir


def test_match_uses_last_calibration_iteration(tdm, tmp_path):
    run_dir = _run_dir(tmp_path, [
        ("coeffs", "", "asc_transit", -9), ("coeffs", "", "asc_bike", -9),
        ("calib_const", 0, "asc_transit", -1), ("calib_const", 0, "asc_bike", -1),
        ("calib_const", 3, "asc_transit", -0.4), ("calib_const", 3, "asc_bike", -2),
    ])
    r = releases.compare(tdm, GP, "v1.0.0-beta.1", {"calibFac_X": 1.5, "CALIB_MC": 1}, run_dir)
    assert r["ok"]
    assert r["parameters"] == {"status": "match", "checked": 1, "differences": []}
    assert r["mc_constants"]["checked"] == 2


def test_mismatch_reported(tdm, tmp_path):
    run_dir = _run_dir(tmp_path, [("coeffs", "", "asc_transit", -0.5), ("coeffs", "", "asc_bike", -2)])
    r = releases.compare(tdm, GP, "v1.0.0-beta.1", {"calibFac_X": 1.4, "calibFac_Y": 2}, run_dir)
    assert not r["ok"]
    assert r["parameters"]["differences"] == [
        "calibFac_X: run 1.4, release 1.5", "calibFac_Y: run 2, release has no such parameter"]
    assert r["mc_constants"]["differences"] == ["HBW Pk asc_transit: run -0.5, release -0.4"]


def test_missing_constants_skipped_not_failed(tdm, tmp_path):
    run_dir = tmp_path / "runs" / "C99"
    run_dir.mkdir(parents=True)
    r = releases.compare(tdm, GP, "v1.0.0-beta.1", {"calibFac_X": 1.5}, run_dir)
    assert r["ok"] and r["mc_constants"]["status"] == "skipped"


def test_run_releases_read_from_yaml(tmp_path):
    cfg_dir = tmp_path / "calib-set-configs"
    cfg_dir.mkdir()
    (cfg_dir / "C70.yaml").write_text('calib_run_id: C70\nrelease: "v10.0.0-beta.2"  # verified\n')
    (cfg_dir / "C71.yaml").write_text("calib_run_id: C71\n")
    assert vs.run_releases(tmp_path, ["C70", "C71", "C72"]) == {"C70": "v10.0.0-beta.2"}
    assert vs.release_label("v10.0.0-beta.2") == "beta.2"
    assert vs.release_label("v11.0.0") == "v11.0.0"
