"""Calibration runs (C##) vs investigations (I##.##, in topic folders named
I##-<topic> for their series): where each one's config and results live."""

import pytest

from tdmcalib import config as cfg
from tdmcalib import paths
from tdmcalib.exceptions import tdmcalibError
from report import _validation_scripts as vs


def _investigation(repo, topic, run_id, topic_file=True):
    d = repo / "investigation-configs" / topic
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{run_id}.yaml").write_text(f"calib_run_id: {run_id}\n")
    if topic_file:
        (d / "topic.yaml").write_text(f"topic_id: {topic}\n")


def test_calibration_run_paths(tmp_path):
    assert paths.calibration_run_file(tmp_path, "C96") == tmp_path / "calib-set-configs" / "C96.yaml"
    assert paths.runs_dir(tmp_path, "C96") == tmp_path / "runs" / "C96"
    assert paths.runs_dir(tmp_path) == tmp_path / "runs"
    assert not paths.is_investigation("C96") and not paths.is_investigation("CAA")


def test_investigation_id_format():
    assert paths.is_investigation("I01.03") and vs.is_investigation("I01.03")
    for bad in ("I01", "I01.3", "I1.03", "I01.003", "C01.03"):
        assert not paths.is_investigation(bad) and not vs.is_investigation(bad), bad
    assert paths.investigation_series("I02.10") == "I02"
    assert paths.topic_series("I01-final-assignment") == "I01"
    assert paths.topic_series("final-assignment") is None


def test_investigation_paths_find_topic(tmp_path):
    _investigation(tmp_path, "I01-final-assignment", "I01.01")
    _investigation(tmp_path, "I02-other-topic", "I02.01")
    assert paths.calibration_run_file(tmp_path, "I01.01") == (
        tmp_path / "investigation-configs" / "I01-final-assignment" / "I01.01.yaml")
    assert paths.runs_dir(tmp_path, "I02.01") == tmp_path / "investigations" / "I02-other-topic" / "I02.01"
    # a run with no config yet still finds its topic by series
    assert paths.calibration_run_file(tmp_path, "I02.02") == (
        tmp_path / "investigation-configs" / "I02-other-topic" / "I02.02.yaml")
    assert vs.run_config_file(tmp_path, "I01.01") == paths.calibration_run_file(tmp_path, "I01.01")
    assert vs.run_results_dir(tmp_path, "I02.01") == paths.runs_dir(tmp_path, "I02.01")
    assert vs.run_results_dir(tmp_path, "C95") == tmp_path / "runs" / "C95"


def test_investigation_found_from_results_without_config(tmp_path):
    (tmp_path / "investigations" / "I01-final-assignment" / "I01.02").mkdir(parents=True)
    assert paths.runs_dir(tmp_path, "I01.02") == tmp_path / "investigations" / "I01-final-assignment" / "I01.02"


def test_unknown_or_duplicate_series_raises(tmp_path):
    with pytest.raises(tdmcalibError):
        paths.runs_dir(tmp_path, "I09.01")
    _investigation(tmp_path, "I01-a", "I01.03")
    _investigation(tmp_path, "I01-b", "I01.04")
    with pytest.raises(tdmcalibError):
        paths.runs_dir(tmp_path, "I01.03")


def test_topic_folder_check(tmp_path):
    _investigation(tmp_path, "I01-final-assignment", "I01.01")
    _investigation(tmp_path, "I02-crt", "I02.01")
    assert cfg.check_investigation_topics(tmp_path) == []
    _investigation(tmp_path, "I02-crt", "I01.05")                   # wrong series for its folder
    _investigation(tmp_path, "I02-dup", "I02.07")                   # series already taken
    _investigation(tmp_path, "unprefixed", "I03.01")                # no I##- prefix
    _investigation(tmp_path, "I04-bare", "I04.01", topic_file=False)  # no topic.yaml
    problems = cfg.check_investigation_topics(tmp_path)
    assert any("I01.05" in p and "I02" in p for p in problems)
    assert any(p.startswith("I02-dup:") and "already used" in p for p in problems)
    assert any(p.startswith("unprefixed:") for p in problems)
    assert any(p.startswith("I04-bare:") and "topic.yaml" in p for p in problems)
