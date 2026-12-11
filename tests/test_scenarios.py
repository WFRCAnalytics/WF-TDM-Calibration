"""Scenario sets (src/tdmcalib/scenarios.py): schema validation, inheritance
from the base calibration run, path resolution, and the `tdmcalib scenario`
CLI's validate/status (run/import need a real tdm/ and git, so they're
covered through the shared execution target only)."""
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from tdmcalib import cli
from tdmcalib import execution as ex
from tdmcalib import scenarios as scen
from tdmcalib.exceptions import ConfigValidationError


def _dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        yaml.safe_dump(data, f, sort_keys=False)
    return path


def _base_run(repo_root, calib_run_id="C94", **extra):
    return _dump(repo_root / "calib-set-configs" / f"{calib_run_id}.yaml", {
        "calib_run_id": calib_run_id,
        "tdm_ref": "calib/C94",
        "baseline_control_center": "TestBaseline.block",
        "driver_script": "TestDriverScript.s",
        "start_at_label": "STEP4_05",
        "control_center_overrides": {"CalibrationCode": "C94", "HOT_Toll_Min": 30},
        "general_parameter_overrides": {"calibFac_LT_BE": 1.1, "calibFac_MD_BE": 0.9},
        "input_files": {"WFRC_SEFile": "../custom-tdm-inputs/SE_2023.csv"},
        **extra,
    })


def _set(repo_root, set_id="C94-validation", **extra):
    return _dump(scen.set_dir(repo_root, set_id) / scen.SET_FILE,
                 {"scenario_set_id": set_id, "base_run": "C94", **extra})


def _scenario(repo_root, scenario_id, set_id="C94-validation", **extra):
    return _dump(scen.set_dir(repo_root, set_id) / f"{scenario_id}.yaml",
                 {"scenario_id": scenario_id, "kind": "forecast", **extra})


@pytest.fixture
def scenario_repo(repo_root):
    _base_run(repo_root)
    _set(repo_root, control_center_overrides={"HOT_Toll_Min": 40})
    _scenario(repo_root, "F2050", year=2050,
              control_center_overrides={"RunYear": 2050},
              general_parameter_overrides={"calibFac_MD_BE": 1.0},
              input_files={"WFRC_SEFile": "inputs/SE_2050.csv"})
    return repo_root


def test_merge_order_base_set_scenario(scenario_repo):
    r = scen.resolve(scenario_repo, "C94-validation", "F2050")
    conf = r["config"]
    assert conf["tdm_ref"] == "calib/C94"
    assert conf["control_center_overrides"] == {
        "CalibrationCode": "C94", "HOT_Toll_Min": 40, "RunYear": 2050,
    }
    assert conf["general_parameter_overrides"] == {"calibFac_LT_BE": 1.1, "calibFac_MD_BE": 1.0}
    # scenario never inherits the base run's own resume point
    assert conf["start_at_label"] == "STEP0"
    assert r["folder_name"] == "C94-validation__F2050"
    assert r["unit_id"] == "C94-validation/F2050"
    assert r["run_dir"] == scenario_repo / "scenarios" / "C94-validation" / "F2050"


def test_input_files_resolve_where_declared(scenario_repo, repo_root):
    _scenario(repo_root, "S-toll")  # no input_files of its own
    se_2050 = scen.resolve(repo_root, "C94-validation", "F2050")["config"]["input_files"]["WFRC_SEFile"]
    se_base = scen.resolve(repo_root, "C94-validation", "S-toll")["config"]["input_files"]["WFRC_SEFile"]
    assert Path(se_2050) == (scen.set_dir(repo_root, "C94-validation") / "inputs" / "SE_2050.csv").resolve()
    assert Path(se_base) == (repo_root / "custom-tdm-inputs" / "SE_2023.csv").resolve()


def test_release_drops_base_overrides(repo_root):
    _base_run(repo_root)
    _set(repo_root, release="v10.0.0")
    _scenario(repo_root, "B2023", kind="base")
    conf = scen.resolve(repo_root, "C94-validation", "B2023")["config"]
    assert conf["tdm_ref"] == "v10.0.0"
    assert "control_center_overrides" not in conf
    assert "general_parameter_overrides" not in conf
    assert "input_files" not in conf
    assert conf["baseline_control_center"] == "TestBaseline.block"


def test_set_id_must_match_folder(repo_root):
    _base_run(repo_root)
    _dump(scen.set_dir(repo_root, "C94-validation") / scen.SET_FILE,
          {"scenario_set_id": "other", "base_run": "C94"})
    with pytest.raises(ConfigValidationError, match="other"):
        scen.load_set(repo_root, "C94-validation")


def test_scenario_id_must_match_file(scenario_repo):
    _dump(scen.set_dir(scenario_repo, "C94-validation") / "F2040.yaml",
          {"scenario_id": "F2050", "kind": "forecast"})
    with pytest.raises(ConfigValidationError, match="F2040"):
        scen.load_scenario(scenario_repo, "C94-validation", "F2040")


def test_schema_rejects_unknown_kind_and_keys(scenario_repo):
    _scenario(scenario_repo, "X", kind="whatif")
    with pytest.raises(ConfigValidationError):
        scen.load_scenario(scenario_repo, "C94-validation", "X")
    _scenario(scenario_repo, "Y", lock_down_copy=True)
    with pytest.raises(ConfigValidationError):
        scen.load_scenario(scenario_repo, "C94-validation", "Y")


def test_compare_to_must_be_in_set(scenario_repo):
    _scenario(scenario_repo, "S-toll", kind="sensitivity", compare_to="F2050",
              expected=[{"metric": "vmt_region", "direction": "down", "source": "test"}])
    assert scen.resolve(scenario_repo, "C94-validation", "S-toll")["scenario"]["compare_to"] == "F2050"
    _scenario(scenario_repo, "S-bad", kind="sensitivity", compare_to="nope")
    with pytest.raises(ConfigValidationError, match="nope"):
        scen.resolve(scenario_repo, "C94-validation", "S-bad")


def test_record_block(scenario_repo):
    block = scen.record_block(scen.resolve(scenario_repo, "C94-validation", "F2050"))
    assert block == {"set_id": "C94-validation", "scenario_id": "F2050", "kind": "forecast",
                     "base_run": "C94", "year": 2050}


def test_execution_target(scenario_repo):
    t = ex._scenario_target(scenario_repo, "C94-validation", "F2050")
    assert t.is_scenario
    assert t.record_id == "C94"
    assert t.folder_key == "C94-validation__F2050"
    assert t.archive_key == "scenarios/C94-validation/F2050"
    assert t.run_dir == scenario_repo / "scenarios" / "C94-validation" / "F2050"
    c = ex._calib_target(scenario_repo, "C94")
    assert not c.is_scenario and c.run_dir == scenario_repo / "runs" / "C94"


def _invoke(repo_root, monkeypatch, *args):
    monkeypatch.setattr(cli, "find_repo_root", lambda: repo_root)
    return CliRunner().invoke(cli.main, list(args))


def test_cli_validate_ok_and_bad_key(scenario_repo, monkeypatch):
    res = _invoke(scenario_repo, monkeypatch, "scenario", "validate")
    assert res.exit_code == 0, res.output
    assert "[OK]   C94-validation/F2050" in res.output

    _scenario(scenario_repo, "Bad", control_center_overrides={"NotAKey": 1})
    res = _invoke(scenario_repo, monkeypatch, "scenario", "validate", "--set", "C94-validation")
    assert res.exit_code == 1
    assert "C94-validation/Bad" in res.output and "NotAKey" in res.output


def test_cli_status_not_run(scenario_repo, monkeypatch):
    res = _invoke(scenario_repo, monkeypatch, "scenario", "status")
    assert res.exit_code == 0
    assert "C94-validation/F2050: not run" in res.output


def test_start_from_copy_from_set(scenario_repo):
    _set(scenario_repo, start_from_copy="C94", start_at_label="STEP3")
    conf = scen.resolve(scenario_repo, "C94-validation", "F2050")["config"]
    assert conf["start_from_copy"] == "C94"
    assert conf["start_at_label"] == "STEP3"
    _scenario(scenario_repo, "S-full", kind="sensitivity", start_at_label="STEP2")
    assert scen.resolve(scenario_repo, "C94-validation", "S-full")["config"]["start_at_label"] == "STEP2"


def test_no_copy_by_default(scenario_repo):
    conf = scen.resolve(scenario_repo, "C94-validation", "F2050")["config"]
    assert "start_from_copy" not in conf
    assert conf["start_at_label"] == "STEP0"


@pytest.mark.parametrize("extra, msg", [
    ({"start_from_copy": "C90", "start_at_label": "STEP3"}, "must be the set's base_run"),
    ({"start_from_copy": "C94"}, "needs a start_at_label after STEP0"),
    ({"start_from_copy": "C94", "start_at_label": "STEP3", "release": "v1"}, "release"),
])
def test_start_from_copy_rules(scenario_repo, extra, msg):
    _set(scenario_repo, **extra)
    with pytest.raises(ConfigValidationError, match=msg):
        scen.resolve(scenario_repo, "C94-validation", "F2050")
