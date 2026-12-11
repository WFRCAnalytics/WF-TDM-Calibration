"""Scenario sets: forecast and sensitivity runs of a calibrated model.

A scenario set (scenario-set-configs/<set>/set.yaml) names one base
calibration run -- or, once tagged, a TDM release -- and every scenario in
it (scenario-set-configs/<set>/<scenario>.yaml) runs that model with only
the changes the scenario declares. resolve() turns a scenario into the same
config shape a calibration run has, so execution.py runs and curates it the
same way; results land in scenarios/<set>/<scenario>/ instead of runs/.

What a scenario inherits from its base run: tdm_ref, baseline Control
Center, driver script, and (unless the set declares `release:`) the base
run's Control Center overrides, General Parameter overrides, and input
files. Overrides merge base -> set -> scenario, later winning. Not
inherited: identity and description fields, start_from_copy /
lock_down_copy / start_at_label (a scenario always runs its own folder from
the start unless it says otherwise), manual_scenario_folder, prep_script,
outputs.

A set or scenario may say otherwise: start_from_copy: <base_run> with
start_at_label: STEPn copies the base run's raw folder into the scenario's
and resumes there, so a test whose change acts only from that step on (e.g.
operating cost, read from trip distribution) differs from the base run by
its own input alone, and needs no re-run of the base. The copy must be the
set's own base run; scenario-level values win over the set's.

Relative file paths are made absolute where they're declared (base run:
calib-set-configs/; set and scenario: the set's folder), so the merged
config doesn't depend on which folder it's read from. Control Center path
values (e.g. MasterPrefix = '../../../custom-tdm-inputs/...') are relative
to the model's scenario folder and are left alone: a scenario's folder,
Scenarios/<set>__<scenario>/, sits at the same depth as a calibration run's.
"""

from pathlib import Path

from tdmcalib import config as cfg
from tdmcalib import paths
from tdmcalib.exceptions import ConfigValidationError

CONFIG_DIR = "scenario-set-configs"
RESULTS_DIR = "scenarios"
SET_FILE = "set.yaml"
FOLDER_SEP = "__"

# base run fields a scenario takes as-is (overrides are merged separately)
_INHERITED = ("tdm_ref", "baseline_control_center", "driver_script", "variables")
_MERGED = ("control_center_overrides", "general_parameter_overrides", "input_files")


def sets_dir(repo_root: Path) -> Path:
    return Path(repo_root) / CONFIG_DIR


def set_dir(repo_root: Path, set_id: str) -> Path:
    return sets_dir(repo_root) / set_id


def results_dir(repo_root: Path, set_id: str, scenario_id: str = None) -> Path:
    p = Path(repo_root) / RESULTS_DIR / set_id
    return p / scenario_id if scenario_id else p


def folder_name(set_id: str, scenario_id: str) -> str:
    """Model working folder name under the TDM's Scenarios/ (one level deep,
    like a calibration run's, so relative Control Center paths still work)."""
    return f"{set_id}{FOLDER_SEP}{scenario_id}"


def unit_id(set_id: str, scenario_id: str) -> str:
    return f"{set_id}/{scenario_id}"


def list_set_ids(repo_root: Path) -> list:
    d = sets_dir(repo_root)
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.iterdir() if (p / SET_FILE).is_file())


def list_scenario_ids(repo_root: Path, set_id: str) -> list:
    d = set_dir(repo_root, set_id)
    return sorted(p.stem for p in d.glob("*.yaml") if p.name != SET_FILE)


def load_set(repo_root: Path, set_id: str) -> dict:
    path = set_dir(repo_root, set_id) / SET_FILE
    if not path.is_file():
        raise ConfigValidationError(f"No such scenario set '{set_id}' (expected {path}).")
    data = cfg.load_yaml(path)
    cfg._validate(data, cfg._load_schema(repo_root, "scenario_set.schema.json"), f"scenario set '{set_id}'")
    if data["scenario_set_id"] != set_id:
        raise ConfigValidationError(
            f"{path} declares scenario_set_id '{data['scenario_set_id']}' but its folder is {set_id}/."
        )
    return data


def load_scenario(repo_root: Path, set_id: str, scenario_id: str) -> dict:
    path = set_dir(repo_root, set_id) / f"{scenario_id}.yaml"
    if not path.is_file():
        raise ConfigValidationError(f"No such scenario '{scenario_id}' in set '{set_id}' (expected {path}).")
    data = cfg.load_yaml(path)
    cfg._validate(data, cfg._load_schema(repo_root, "scenario.schema.json"),
                  f"scenario '{unit_id(set_id, scenario_id)}'")
    if data["scenario_id"] != scenario_id:
        raise ConfigValidationError(
            f"{path} declares scenario_id '{data['scenario_id']}' but is named {scenario_id}.yaml."
        )
    return data


def _absolute(paths: dict, anchor: Path) -> dict:
    return {k: str(v if Path(v).is_absolute() else (anchor / v).resolve()) for k, v in (paths or {}).items()}


def _absolute_script(script: str, anchor: Path) -> str:
    """A script path that exists relative to anchor becomes absolute; anything
    else is left as declared (a bare filename in the TDM's defaults folder)."""
    p = anchor / script
    return str(p.resolve()) if p.is_file() else script


def resolve(repo_root: Path, set_id: str, scenario_id: str) -> dict:
    """The scenario as a run config (calibration-run shape, paths made
    absolute), plus where it runs and records results:

      {"unit_id", "set_id", "scenario_id", "folder_name", "run_dir",
       "config", "set", "scenario", "base_run", "release"}
    """
    repo_root = Path(repo_root)
    s = load_set(repo_root, set_id)
    sc = load_scenario(repo_root, set_id, scenario_id)
    base = cfg.load_calibration_run(repo_root, s["base_run"])
    base_dir = paths.calibration_runs_dir(repo_root, s["base_run"])
    anchor = set_dir(repo_root, set_id)

    if sc.get("compare_to") and sc["compare_to"] not in list_scenario_ids(repo_root, set_id):
        raise ConfigValidationError(
            f"scenario '{unit_id(set_id, scenario_id)}': compare_to '{sc['compare_to']}' is not a scenario in this set."
        )

    release = s.get("release")
    conf = {k: base[k] for k in _INHERITED if k in base}
    conf["driver_script"] = _absolute_script(base["driver_script"], base_dir)
    if release:
        conf["tdm_ref"] = release
    for key in _MERGED:
        layers = [] if release else [_absolute(base.get(key), base_dir) if key == "input_files" else base.get(key)]
        layers += [_absolute(layer.get(key), anchor) if key == "input_files" else layer.get(key) for layer in (s, sc)]
        merged = {}
        for layer in layers:
            merged.update(layer or {})
        if merged:
            conf[key] = merged
    for layer in (s, sc):
        if layer.get("baseline_control_center"):
            conf["baseline_control_center"] = layer["baseline_control_center"]
        if layer.get("driver_script"):
            conf["driver_script"] = _absolute_script(layer["driver_script"], anchor)
    conf["start_at_label"] = sc.get("start_at_label") or s.get("start_at_label") or "STEP0"
    copy = sc.get("start_from_copy") or s.get("start_from_copy")
    if copy:
        where = f"scenario '{unit_id(set_id, scenario_id)}'"
        if copy != s["base_run"]:
            raise ConfigValidationError(
                f"{where}: start_from_copy '{copy}' must be the set's base_run '{s['base_run']}'."
            )
        if release:
            raise ConfigValidationError(f"{where}: start_from_copy can't be used with release: (the tag runs in full).")
        if conf["start_at_label"] == "STEP0":
            raise ConfigValidationError(
                f"{where}: start_from_copy needs a start_at_label after STEP0 (the step the change first acts in)."
            )
        conf["start_from_copy"] = copy
    outputs = sc.get("outputs") or s.get("outputs")
    if outputs:
        conf["outputs"] = outputs

    return {
        "unit_id": unit_id(set_id, scenario_id),
        "set_id": set_id,
        "scenario_id": scenario_id,
        "folder_name": folder_name(set_id, scenario_id),
        "run_dir": results_dir(repo_root, set_id, scenario_id),
        "config": conf,
        "set": s,
        "scenario": sc,
        "base_run": s["base_run"],
        "release": release,
    }


def record_block(resolved: dict) -> dict:
    """What a scenario attempt's run_info record says about the scenario."""
    sc = resolved["scenario"]
    out = {"set_id": resolved["set_id"], "scenario_id": resolved["scenario_id"], "kind": sc["kind"],
           "base_run": resolved["base_run"]}
    for k in ("year", "compare_to"):
        if sc.get(k) is not None:
            out[k] = sc[k]
    if resolved["release"]:
        out["release"] = resolved["release"]
    return out
