"""Calibration runs (C##) vs investigations (I##, grouped by topic): where
each one's config and results live."""

import pytest

from tdmcalib import paths
from tdmcalib.exceptions import tdmcalibError
from report import _validation_scripts as vs


def _investigation(repo, topic, run_id):
    d = repo / "investigation-configs" / topic
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{run_id}.yaml").write_text(f"calib_run_id: {run_id}\n")


def test_calibration_run_paths(tmp_path):
    assert paths.calibration_run_file(tmp_path, "C96") == tmp_path / "calib-set-configs" / "C96.yaml"
    assert paths.runs_dir(tmp_path, "C96") == tmp_path / "runs" / "C96"
    assert paths.runs_dir(tmp_path) == tmp_path / "runs"
    assert not paths.is_investigation("C96") and not paths.is_investigation("CAA")


def test_investigation_paths_find_topic(tmp_path):
    _investigation(tmp_path, "final-assignment", "I01")
    _investigation(tmp_path, "other-topic", "I05")
    assert paths.calibration_run_file(tmp_path, "I01") == (
        tmp_path / "investigation-configs" / "final-assignment" / "I01.yaml")
    assert paths.runs_dir(tmp_path, "I05") == tmp_path / "investigations" / "other-topic" / "I05"
    assert vs.run_config_file(tmp_path, "I01") == paths.calibration_run_file(tmp_path, "I01")
    assert vs.run_results_dir(tmp_path, "I05") == paths.runs_dir(tmp_path, "I05")
    assert vs.run_results_dir(tmp_path, "C95") == tmp_path / "runs" / "C95"


def test_investigation_found_from_results_without_config(tmp_path):
    (tmp_path / "investigations" / "final-assignment" / "I02").mkdir(parents=True)
    assert paths.runs_dir(tmp_path, "I02") == tmp_path / "investigations" / "final-assignment" / "I02"


def test_unknown_or_duplicate_investigation_raises(tmp_path):
    with pytest.raises(tdmcalibError):
        paths.runs_dir(tmp_path, "I09")
    _investigation(tmp_path, "a", "I03")
    _investigation(tmp_path, "b", "I03")
    with pytest.raises(tdmcalibError):
        paths.runs_dir(tmp_path, "I03")
