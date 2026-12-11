"""
Execution orchestration: run-folder creation, command building, invoking
the TDM's fixed batch entry point, and the top-level run() that ties config,
version resolution, Control Center rendering, execution, output curation,
and metadata together into one auditable attempt.

Ported from WF-TDM-Runs' src/tdmruns/execution.py, flattened for the
run_set/scenario -> single calibration run collapse. One notable non-cosmetic
change: identity_fields forces `ParentDir`, not `ModelDir` -- this repo's
real baseline Control Center (Scenarios/_default/_ControlCenter-Calib -
BY_2023.block) uses `ParentDir` as its "where's the TDM root" variable (the
plain, non-calibration baseline WF-TDM-Runs was built against uses
`ModelDir` instead).
"""

import os
import platform
import secrets
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from tdmcalib import config as cfg
from tdmcalib import controlcenter as cc
from tdmcalib import driver_script as ds
from tdmcalib import general_parameters as gp
from tdmcalib import mc_constants as mcc
from tdmcalib import metadata as md
from tdmcalib import model_log as mlog
from tdmcalib import outputs as out
from tdmcalib import paths
from tdmcalib import postprocess as pp
from tdmcalib import prep
from tdmcalib import prn_log
from tdmcalib import run_seed as seed
from tdmcalib import scenarios as scen
from tdmcalib import submodule as sub
from tdmcalib.exceptions import ExecutionError


def generate_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = secrets.token_hex(2)
    return f"{ts}-{suffix}"


def _write_running_record(
    framework: dict, run_dir: Path, *, control_center_path: Path, driver_script_path: str,
    command: list, log_path: Path, scenario: dict = None, **build_kwargs,
) -> None:
    """
    Writes a "running" run_info/ record before the model is invoked.

    See the call site in run() for why this exists.
    """
    running_metadata = md.build(
        schema_version=framework["run_metadata_schema_version"],
        status="running",
        rendered_path=str(control_center_path),
        driver_script=driver_script_path,
        command=command,
        log_path=str(log_path),
        **build_kwargs,
    )
    if scenario is not None:
        running_metadata["scenario"] = scenario
    md.write(run_dir, running_metadata)


def _reset_run_outputs(run_dir: Path):
    """Clears everything under run_dir except run_info/ (see metadata.py) --
    curated outputs and the report cache are wiped and rebuilt fresh on
    every attempt (only the latest is ever kept, per CLAUDE.md's "never
    commit large binary outputs" rule), but run_info/'s per-attempt metadata
    history is permanent and must survive this reset."""
    if not run_dir.exists():
        return
    for child in run_dir.iterdir():
        if child.name == "run_info":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def collect_mc_constants(
    repo_root: Path, framework: dict, tdm_path: Path, general_parameter_overrides: dict,
    run_dir: Path, max_file_size_mb: float, commit: str = None,
) -> list:
    """Captures mode choice constants/coefficients/nesting (and, on a
    CALIB_MC=1 run, its iteration history + convergence logs) into run_dir
    as mc_*.csv -- see mc_constants.py. Reads tdm/ from disk, or at `commit`
    via git when backfilling. Returns manifest entries in the same shape as
    out.curate()'s, for the attempt's curated list."""
    baseline = gp.load_baseline(
        tdm_path, framework["general_parameters_path"],
        cfg.resolved_custom_general_parameters_path(repo_root, framework),
    )
    calib_mc = mcc.calib_mc_enabled(general_parameter_overrides, baseline)
    read = mcc.git_reader(tdm_path, commit) if commit else mcc.disk_reader(tdm_path)
    written = mcc.collect(read, calib_mc, run_dir)
    max_bytes = int(max_file_size_mb * 1024 * 1024)
    return [
        out._manifest_entry(
            {"relative_path": f"tdm:{mcc.COEFFS_REL}/{p.name}", "entry_type": "mc_constants"},
            p, repo_root, max_bytes,
        )
        for p in written
    ]


def _try_collect_mc_constants(repo_root, framework, tdm_path, general_parameter_overrides, run_dir, output_spec):
    """Non-fatal wrapper: the model outputs are already curated by now, and a
    missing report section shouldn't fail the run. Returns (entries, error)."""
    try:
        return collect_mc_constants(
            repo_root, framework, tdm_path, general_parameter_overrides, run_dir,
            output_spec["max_file_size_mb"],
        ), None
    except Exception as e:  # noqa: BLE001 -- recorded in metadata, not swallowed silently
        return [], f"Mode choice constant capture failed: {e}"


def _try_collect_hot_tolls(source_folder, staging, voyager_exe, repo_root, max_file_size_mb):
    """Non-fatal: exports the HOT tolls the final assignment applied (hot_tolls.py)
    into staging. Returns (entries, error)."""
    from tdmcalib import hot_tolls

    try:
        dest = hot_tolls.export(source_folder, staging, voyager_exe)
    except Exception as e:  # noqa: BLE001 -- recorded in metadata, not swallowed silently
        return [], f"HOT toll export failed: {e}"
    entry = {"relative_path": f"Temp/5_AssignHwy/tmp_<period>.net:{hot_tolls.OUT_NAME}", "entry_type": "hot_tolls"}
    return [out._manifest_entry(entry, dest, repo_root, int(max_file_size_mb * 1024 * 1024))], None


def _try_collect_ramp_penalties(source_folder, staging, voyager_exe, repo_root, max_file_size_mb):
    """Non-fatal: exports every ramp's penalty by period at each feedback loop and
    in the final assignment (ramp_penalties.py) into staging. Returns (entries, error)."""
    from tdmcalib import ramp_penalties

    try:
        dest = ramp_penalties.export(source_folder, staging, voyager_exe)
    except Exception as e:  # noqa: BLE001 -- recorded in metadata, not swallowed silently
        return [], f"Ramp penalty export failed: {e}"
    entry = {"relative_path": f"Temp/*_tmp.net:{ramp_penalties.OUT_NAME}", "entry_type": "ramp_penalties"}
    return [out._manifest_entry(entry, dest, repo_root, int(max_file_size_mb * 1024 * 1024))], None


def _try_collect_fb_tolls(source_folder, staging, voyager_exe, repo_root, max_file_size_mb):
    """Non-fatal: each HOT zone's speed-based toll after every distribution feedback loop
    (feedback_tolls.py), into staging. Returns (entries, error)."""
    from tdmcalib import feedback_tolls

    entries, errors = [], []
    max_bytes = int(max_file_size_mb * 1024 * 1024)
    try:
        dest = feedback_tolls.export(source_folder, staging, voyager_exe)
        entries.append(out._manifest_entry(
            {"relative_path": f"Temp/3_Distribute/<n>_tmp.net:{feedback_tolls.OUT_NAME}", "entry_type": "fb_tolls"},
            dest, repo_root, max_bytes))
    except Exception as e:  # noqa: BLE001 -- recorded in metadata, not swallowed silently
        errors.append(f"Feedback loop HOT toll export failed: {e}")
    try:
        dest = feedback_tolls.export_links(source_folder, staging)
        entries.append(out._manifest_entry(
            {"relative_path": f"0_InputProcessing/c_Hwy*.dbf:{feedback_tolls.LINKS_NAME}", "entry_type": "hot_links"},
            dest, repo_root, max_bytes))
    except Exception as e:  # noqa: BLE001
        errors.append(f"HOT link geometry export failed: {e}")
    return entries, " ".join(errors) or None


def _try_collect_true_gap(source_folder, staging, voyager_exe, repo_root, max_file_size_mb):
    """Non-fatal: the true relative gap of each period's final assignment (gap_check.py),
    into staging. Returns (entries, error)."""
    from tdmcalib import gap_check

    try:
        dest = gap_check.export(source_folder, staging, repo_root, voyager_exe)
    except Exception as e:  # noqa: BLE001 -- recorded in metadata, not swallowed silently
        return [], f"True gap check failed: {e}"
    entry = {"relative_path": f"Temp/5_AssignHwy/tmp_*.net:{gap_check.OUT_NAME}", "entry_type": "true_gap"}
    return [out._manifest_entry(entry, dest, repo_root, int(max_file_size_mb * 1024 * 1024))], None


def _curate_two_tier(
    repo_root, framework, tdm_path, calib_run_id, general_parameter_overrides,
    source_folder, full_inventory, output_spec, run_dir, status, error,
):
    """Curates into runs/{id}/{staging_dir}/ (gitignored -- the report
    cache's input), captures mode choice constants there too, then copies
    the small reference files matching outputs.commit up into runs/{id}/ to
    be committed with the cache (see outputs.py's promote()), and mirrors
    the staging dir to config/local.yaml's raw_archive_dir if set. Returns
    (status, error, curated, raw_archive)."""
    local_layer = framework.get("_local", {})
    staging = run_dir / output_spec["staging_dir"]
    status, error, curated = out.curate(
        source_folder, full_inventory, output_spec, staging, status, error, repo_root,
        voyager_exe=local_layer.get("Voyager_EXE"),
    )
    if status != "success":
        return status, error, curated, None
    mc_curated, mc_error = _try_collect_mc_constants(
        repo_root, framework, tdm_path, general_parameter_overrides, staging, output_spec
    )
    voyager, max_mb = local_layer.get("Voyager_EXE"), output_spec["max_file_size_mb"]
    if output_spec.get("final_assignment", True):
        hot_curated, hot_error = _try_collect_hot_tolls(source_folder, staging, voyager, repo_root, max_mb)
        ramp_curated, ramp_error = _try_collect_ramp_penalties(source_folder, staging, voyager, repo_root, max_mb)
        # The true gap is for investigations (I01) only: calibration is scored on Cube's gap
        if paths.is_investigation(calib_run_id):
            gap_curated, gap_error = _try_collect_true_gap(source_folder, staging, voyager, repo_root, max_mb)
        else:
            gap_curated, gap_error = [], None
    else:
        # outputs.final_assignment: false -- the run stopped before the final
        # assignment; its networks, if any, are a copied run's
        hot_curated = ramp_curated = gap_curated = []
        hot_error = ramp_error = gap_error = None
    fbt_curated, fbt_error = _try_collect_fb_tolls(source_folder, staging, voyager, repo_root, max_mb)
    curated = out.mark_staged(curated + mc_curated + hot_curated + ramp_curated + fbt_curated + gap_curated)
    for e in (mc_error, hot_error, ramp_error, fbt_error, gap_error):
        if e:
            error = (error + " " if error else "") + e
    curated += out.promote(
        staging, run_dir, output_spec["commit"], repo_root, output_spec["max_file_size_mb"]
    )
    raw_archive = out.archive_staging(staging, local_layer.get("raw_archive_dir", ""), calib_run_id)
    return status, error, curated, raw_archive


def run_folder_path(tdm_path: Path, framework: dict, calib_run_id: str) -> Path:
    rel = framework["scenario_folder_template"].format(calib_run_id=calib_run_id)
    return tdm_path / rel


def _windows_style(path_str: str, trailing_sep: bool = True) -> str:
    s = path_str.replace("/", "\\")
    if trailing_sep and not s.endswith("\\"):
        s += "\\"
    return s


def build_command(
    framework: dict, repo_root: Path, control_center_path: Path, scenario_folder: Path
) -> list:
    execution_cfg = framework["execution"]
    entry_point_abs = (repo_root / execution_cfg["entry_point"]).resolve()
    if not entry_point_abs.is_file():
        raise ExecutionError(
            f"Batch entry point not found at {entry_point_abs} "
            f"(config/framework.yaml execution.entry_point = '{execution_cfg['entry_point']}')."
        )
    args = [
        a.format(control_center_path=str(control_center_path), scenario_folder=str(scenario_folder))
        for a in execution_cfg["args"]
    ]
    if entry_point_abs.suffix.lower() in (".bat", ".cmd") and platform.system() == "Windows":
        return ["cmd.exe", "/c", str(entry_point_abs), *args]
    if entry_point_abs.suffix.lower() == ".py":
        return [sys.executable, str(entry_point_abs), *args]
    return [str(entry_point_abs), *args]


def invoke(command: list, cwd: Path, log_path: Path, timeout_seconds: int, env: dict = None) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    full_env = {**os.environ, **env} if env else None
    with open(log_path, "w") as log:
        log.write(f"command: {command}\ncwd: {cwd}\n\n")
        log.flush()
        try:
            result = subprocess.run(
                command,
                cwd=str(cwd),
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout_seconds,
                env=full_env,
            )
            return result.returncode
        except subprocess.TimeoutExpired:
            log.write(f"\n\nTIMED OUT after {timeout_seconds}s\n")
            return -1


def _append_prn_errors(error: str, scenario_folder: Path) -> str:
    """Folds Voyager's own F(NNN): fatal-error lines from the most recent
    *.PRN file into a failed run's error message, alongside decide_status's
    step-level summary -- see prn_log.py for why that PRN is the right one
    and how a real Voyager error line is told apart from an F(x) function
    reference inside PILOT script code. No-ops (returns error unchanged) if
    there's no PRN file or none of its lines match, e.g. a hang/timeout that
    never got as far as Voyager reporting anything."""
    prn_path, fatal_lines = prn_log.latest_fatal_errors(scenario_folder)
    if not fatal_lines:
        return error
    return f"{error}\n\nVoyager errors ({prn_path.name}):\n" + "\n".join(fatal_lines)


def decide_status(
    exit_code: int, model_log_result: dict | None, log_path: Path, scenario_folder: Path
) -> tuple:
    r"""Decides run status/error from the model's own _Log\_RunTime.txt
    completion report alone -- the only check trusted here, and the only one
    that gates whether run() extracts outputs. It applies uniformly across
    every Hail Mary driver variant (plain, resumable, 1-subfolder, ...),
    since they all funnel through the same _TimeStamp_ModelSuccess.block /
    _TimeStamp_ModelCrashed.block pair. Voyager's own process exit code is
    not reliable on its own -- WF-TDM-Runs recorded real runs completing
    cleanly (a "TOTAL MODEL RUN TIME" entry, no crash marker) while Voyager
    still returned a non-zero exit code, and the driver script never calls
    Exit after :ONERROR, so the reverse (a crash -- or an unresolved,
    superseded checkpoint, see model_log.py -- that still exits 0) is
    plausible too. No resolved model-log entry is therefore treated as
    failed rather than falling back to the exit code: a run is never called
    "success" without the model's own confirmation. exit_code is still
    folded into the error text for diagnostics.

    Returns (status, error, status_source, model_log_result) -- the last one
    is the input dict with exit_code_mismatch filled in (or None, unchanged).
    """
    if model_log_result is None:
        status = "failed"
        error = (
            f"No resolved model completion report in "
            f"{scenario_folder / '_Log' / '_RunTime.txt'} (see {log_path}). "
            f"Voyager exit code: {exit_code}."
        )
        return status, error, "exit_code", None

    if model_log_result["outcome"] == "crashed":
        status = "failed"
        step = model_log_result["crashed_step"] or "an unrecognized step"
        error = (
            f"Model crashed during {step} (see "
            f"{scenario_folder / '_Log' / '_RunTime.txt'}). Voyager exit code: {exit_code}."
        )
    else:
        status = "success"
        error = None
    model_log_result["exit_code_mismatch"] = (status == "success") != (exit_code == 0)
    return status, error, "model_log", model_log_result


def _validate_overrides(
    tdm_path: Path,
    framework: dict,
    calib_run_id: str,
    baseline: dict,
    overrides: dict,
    general_parameter_overrides: dict,
    local_layer: dict,
    repo_root: Path | None = None,
) -> dict:
    """Hard-fails before anything else in run() executes if any override key
    -- this calibration run's control_center_overrides/
    general_parameter_overrides, or config/local.yaml's machine-specific
    values -- doesn't actually exist in its respective baseline file.
    Returns cc_local_layer (local_layer minus Voyager_EXE, which is a
    framework-only value, not a real Control Center key) for render() to use."""
    cc.validate_overrides(
        baseline, overrides, f"calibration run '{calib_run_id}'.control_center_overrides"
    )
    cc_local_layer = {k: v for k, v in local_layer.items() if k != "Voyager_EXE"}
    cc.validate_overrides(baseline, cc_local_layer, "config/local.yaml")

    if general_parameter_overrides:
        gp_baseline = gp.load_baseline(
            tdm_path,
            framework["general_parameters_path"],
            cfg.resolved_custom_general_parameters_path(repo_root, framework),
        )
        cc.validate_overrides(
            gp_baseline,
            general_parameter_overrides,
            f"calibration run '{calib_run_id}'.general_parameter_overrides",
        )
    return cc_local_layer


class _Target:
    """What one attempt runs and where it records results: a calibration run
    (calib-set-configs/<id>.yaml -> runs/<id>/) or a scenario
    (scenario-set-configs/<set>/<scenario>.yaml -> scenarios/<set>/<scenario>/,
    see scenarios.py). Everything downstream -- render, stage, invoke,
    curate, record -- is the same for both."""

    def __init__(self, *, label, record_id, config, config_dir, run_dir, folder_key,
                 archive_key, scenario=None):
        self.label = label              # for messages: "C94" or "C94-validation/F2050"
        self.record_id = record_id      # run_info calib_run_id: the run, or a scenario's base run
        self.config = config            # calibration-run-shaped config
        self.config_dir = config_dir    # relative paths in config resolve here
        self.run_dir = run_dir          # results + run_info/
        self.folder_key = folder_key    # Scenarios/<folder_key>/ in the TDM
        self.archive_key = archive_key  # raw_archive_dir/<archive_key>/
        self.scenario = scenario        # run_info "scenario" block, scenarios only

    @property
    def is_scenario(self):
        return self.scenario is not None


def _calib_target(repo_root: Path, calib_run_id: str) -> _Target:
    return _Target(
        label=calib_run_id, record_id=calib_run_id,
        config=cfg.load_calibration_run(repo_root, calib_run_id),
        config_dir=paths.calibration_runs_dir(repo_root, calib_run_id),
        run_dir=paths.runs_dir(repo_root, calib_run_id),
        folder_key=calib_run_id, archive_key=calib_run_id,
    )


def _scenario_target(repo_root: Path, set_id: str, scenario_id: str) -> _Target:
    r = scen.resolve(repo_root, set_id, scenario_id)
    return _Target(
        label=r["unit_id"], record_id=r["base_run"],
        config=r["config"],
        config_dir=scen.set_dir(repo_root, set_id),
        run_dir=r["run_dir"],
        folder_key=r["folder_name"],
        archive_key=f"{scen.RESULTS_DIR}/{set_id}/{scenario_id}",
        scenario=scen.record_block(r),
    )


def _latest_record(run_dir: Path):
    run_id = md._latest_run_id(run_dir)
    return md.read(run_dir, run_id=run_id) if run_id else None


def _finish(repo_root, framework, target: _Target, run_metadata: dict) -> dict:
    """Writes the attempt's record; on success, for a calibration run, builds
    its report cache, re-renders the report, and publishes. Must run after
    the first md.write(): the report's list_available_runs() only sees a run
    once its record exists on disk, and caching must precede rendering.
    Scenarios have no report loaders yet, so they stop at the record."""
    if target.is_scenario:
        run_metadata["scenario"] = target.scenario
    md.write(target.run_dir, run_metadata)
    if run_metadata["status"] == "success" and not target.is_scenario:
        cid = target.record_id
        run_metadata["preprocess"] = pp.build_report_cache(repo_root, cid)
        run_metadata["postprocess"] = pp.render_validation(repo_root, framework)
        run_metadata["git_publish"] = pp.publish_to_git(
            repo_root, cid, framework,
            render_status=run_metadata["postprocess"].get("status"),
        )
        md.write(target.run_dir, run_metadata)
    return run_metadata


def run(
    repo_root: Path, calib_run_id: str, force: bool = False, start_at_label: str = None,
    driver_script: str = None, allow_dirty: bool = False,
) -> dict:
    """
    Executes one full attempt of a calibration run: resolve version, render
    Control Center, invoke the TDM, curate outputs, write metadata. Returns
    the run metadata dict. Raises on validation failures that should stop
    execution before anything happens (config errors, unknown override keys,
    unresolvable TDM ref); execution and output failures are instead
    recorded in a 'failed' run record.

    start_at_label, if given, overrides calib-set-configs/<id>.yaml's own
    declared start_at_label for this attempt only -- the CLI's `--start-at`
    (see cli.py). This is the sanctioned way to resume a crashed attempt
    from its driver script's RESUME POINT (see driver_script.py): the
    override is attempt-scoped and never written back to the committed
    YAML, unlike editing start_at_label there directly, which would silently
    carry over to the next run copied from that file (see calibration_run
    .schema.json's start_at_label description for when a YAML-level value
    is still the right call -- a deliberately partial run, e.g. paired with
    start_from_copy, not an ad hoc resume).

    driver_script, if given, likewise overrides calib-set-configs/<id>.yaml's own
    declared driver_script for this attempt only -- the CLI's
    `--driver-script`. Resuming through a custom driver script variant (as
    start_at_label resumes often need) no longer requires temporarily
    editing driver_script in the committed YAML and remembering to revert
    it afterward -- the override is attempt-scoped and recorded on this
    attempt's own run_info/{run_id}.json (driver_script_override) instead.
    """
    return _execute(repo_root, _calib_target(repo_root, calib_run_id), force, start_at_label, driver_script,
                    allow_dirty=allow_dirty)


def run_scenario(
    repo_root: Path, set_id: str, scenario_id: str, force: bool = False,
    start_at_label: str = None, driver_script: str = None,
) -> dict:
    """run() for one scenario of a scenario set (see scenarios.py): same
    attempt, recorded under scenarios/<set>/<scenario>/run_info/ with a
    "scenario" block. No report cache or publish yet."""
    result = _execute(
        repo_root, _scenario_target(repo_root, set_id, scenario_id), force, start_at_label, driver_script
    )
    if result.get("status") == "success":
        # sensitivity results (scenarios/<set>/sensitivity_*.csv); never fails the run
        try:
            from tdmcalib import sensitivity as sens
            sens.summarize(repo_root, set_id)
        except Exception:  # noqa: BLE001
            pass
    return result


def _execute(
    repo_root: Path, target: _Target, force: bool, start_at_label: str, driver_script: str,
    allow_dirty: bool = False,
) -> dict:
    framework = cfg.load_framework_config(repo_root)
    calib_run = target.config
    calib_run_id = target.record_id
    declared_start_at_label = calib_run["start_at_label"]
    start_at_override = start_at_label is not None
    effective_start_at_label = start_at_label if start_at_override else declared_start_at_label

    declared_driver_script = calib_run["driver_script"]
    driver_script_override = driver_script is not None
    effective_driver_script = driver_script if driver_script_override else declared_driver_script

    run_dir = target.run_dir
    if not force:
        existing = _latest_record(run_dir)
        if existing and existing["status"] == "success":
            return existing

    tdm_path = repo_root / framework["tdm_submodule_path"]
    requested_ref = calib_run["tdm_ref"]
    baseline_filename = calib_run["baseline_control_center"]
    cr_dir = target.config_dir
    overrides = cfg.resolved_control_center_overrides(calib_run, cr_dir)
    general_parameter_overrides = cfg.resolved_general_parameter_overrides(calib_run)
    output_spec = cfg.resolved_output_spec(framework, calib_run)

    run_id = generate_run_id()
    started_at = md.utc_now_iso()
    fw_commit = md.framework_commit(repo_root)

    # --- version resolution (hard failure stops everything before execution) ---
    version_state = sub.resolve_version(repo_root, tdm_path, requested_ref, allow_dirty=allow_dirty)

    # --- render Control Center (hard failure on unknown override keys) ---
    baseline = cc.load_baseline(
        tdm_path, framework["control_center_defaults_dir"], baseline_filename
    )
    local_layer = framework.get("_local", {})
    cc_local_layer = _validate_overrides(
        tdm_path, framework, target.label, baseline, overrides, general_parameter_overrides,
        local_layer, repo_root,
    )

    # --- prep script (hard failure stops this run before execution; a
    # scenario never declares one) ---
    prep.run_prep_scripts(calib_run, cr_dir, target.label)

    folder = run_folder_path(tdm_path, framework, target.folder_key)
    folder.mkdir(parents=True, exist_ok=True)

    # --- seed from a prior calibration run's raw folder, if declared
    # (before this run's own Control Center/driver script are written, so
    # they overwrite any stale copies rather than the other way around).
    # A scenario seeds only when its set or own YAML declares start_from_copy
    # (always its base run; see scenarios.py). ---
    seeded_from = seed.seed(repo_root, target.label, calib_run, folder)

    # NOTE: ModelDir, not ParentDir -- see module docstring. TDM step scripts
    # throughout 2_ModelScripts/ reference '@ScenarioDir@' standalone (e.g.
    # 0_FolderSetup.s's `FILEO PRINTO = '@ScenarioDir@\0_FolderSetup.txt'`),
    # so ScenarioDir must be absolute, not relative -- matching the baseline
    # template's own convention (Scenarios/_default/_ControlCenter -
    # BY_2023.block sets `ScenarioDir = ModelDir + 'Scenarios\...\'`, itself
    # absolute since ModelDir is). A relative ScenarioDir instead produces
    # F(102) "cannot find the path specified" errors, since RunModel.bat
    # pushes into the scenario folder before invoking Voyager, so a relative
    # ScenarioDir resolves against itself. vizToolDir/ModelDir_Py/
    # ScenarioDir_Py/vizToolDir_Py are left untouched -- they're PILOT
    # expressions built from ModelDir/ScenarioDir in the baseline itself, so
    # they resolve correctly once ModelDir is.
    identity_fields = {
        "ScenarioName": target.folder_key,
        "ScenarioDir": _windows_style(str(folder.resolve()), trailing_sep=True),
        "ModelDir": _windows_style(str(tdm_path.resolve()), trailing_sep=True),
    }
    rendered = cc.render(overrides, cc_local_layer, identity_fields)
    baseline_path = tdm_path / framework["control_center_defaults_dir"] / baseline_filename
    control_center_path = folder / "_ControlCenter.block"
    cc.write_block_file(baseline_path, rendered, control_center_path)

    # --- write the General Parameter override file, if declared (see
    # general_parameters.py) -- driver_script.stage() below inserts the
    # extra READ FILE line that picks this up ---
    if general_parameter_overrides:
        gp.write_override_file(general_parameter_overrides, folder / gp.OVERRIDE_FILENAME)

    # --- stage the driver script: driver_script is required, no framework default.
    # A copy with start_at_label/driver_script swapped, not a mutation of calib_run
    # itself, so a --start-at/--driver-script override never leaks into anything else
    # read from calib_run below. ---
    staged_overrides = {}
    if start_at_override:
        staged_overrides["start_at_label"] = effective_start_at_label
    if driver_script_override:
        staged_overrides["driver_script"] = effective_driver_script
    staged_calib_run = {**calib_run, **staged_overrides} if staged_overrides else calib_run
    driver_script_path = ds.stage(
        cr_dir,
        tdm_path,
        framework["control_center_defaults_dir"],
        staged_calib_run,
        folder,
    )

    # --- execute ---
    command = build_command(framework, repo_root, control_center_path, folder)
    log_path = folder / "logs" / "orchestrator_invocation.log"

    # Write a "running" record to run_info/ *before* invoking the model, not
    # after. invoke() below can run for hours (Cube Voyager); without this,
    # an attempt killed mid-run by a crash or power loss leaves zero trace
    # anywhere -- run_info/ is supposed to be the permanent audit trail of
    # every attempt, so "started but never finished" needs its own record
    # rather than nothing. Overwritten in place (same run_id -> same
    # filename) with the terminal status once the attempt actually finishes.
    _write_running_record(
        framework, run_dir,
        control_center_path=control_center_path,
        driver_script_path=driver_script_path,
        command=command,
        log_path=log_path,
        scenario=target.scenario,
        calib_run_id=calib_run_id,
        run_id=run_id,
        started_at=started_at,
        framework_commit_sha=fw_commit,
        tdm_state=version_state.as_dict(),
        baseline_file=baseline_filename,
        overrides=overrides,
        general_parameter_overrides=general_parameter_overrides,
        seeded_from=seeded_from,
        scenario_folder=str(folder),
        start_at_label=effective_start_at_label,
        start_at_override=start_at_override,
        driver_script_override=driver_script_override,
    )

    exit_code = invoke(
        command,
        cwd=tdm_path,
        log_path=log_path,
        timeout_seconds=framework["execution"]["timeout_seconds"],
        env={"VOYAGER_EXE": local_layer.get("Voyager_EXE", "")},
    )
    model_log_result = mlog.read_model_log(folder)
    status, error, status_source, model_log_result = decide_status(
        exit_code, model_log_result, log_path, folder
    )
    if status == "failed":
        error = _append_prn_errors(error, folder)

    # --- inventory always (for run_metadata's inventory_count/bytes), but
    # only curate/extract outputs once decide_status's model-log check above
    # -- the only check trusted for this -- has confirmed a clean finish. No
    # more "best effort on failure": a run that didn't unambiguously
    # complete doesn't get its outputs pulled into runs/, partial or not.
    full_inventory = out.inventory(folder)
    # Only the latest attempt's outputs are ever kept on disk for a
    # calib_run_id -- wipe whatever a previous attempt left (everything but
    # run_info/'s permanent history) before this attempt's own curate()
    # recreates it, so a narrowed outputs.include or a failed re-run can't
    # leave stale files behind.
    _reset_run_outputs(run_dir)
    raw_archive = None
    if status == "success":
        status, error, curated, raw_archive = _curate_two_tier(
            repo_root, framework, tdm_path, target.archive_key, general_parameter_overrides,
            folder, full_inventory, output_spec, run_dir, status, error,
        )
    else:
        curated = []

    run_metadata = md.build(
        schema_version=framework["run_metadata_schema_version"],
        calib_run_id=calib_run_id,
        run_id=run_id,
        status=status,
        started_at=started_at,
        framework_commit_sha=fw_commit,
        tdm_state=version_state.as_dict(),
        baseline_file=baseline_filename,
        overrides=overrides,
        general_parameter_overrides=general_parameter_overrides,
        rendered_path=str(control_center_path),
        driver_script=driver_script_path,
        start_at_label=effective_start_at_label,
        start_at_override=start_at_override,
        driver_script_override=driver_script_override,
        seeded_from=seeded_from,
        scenario_folder=str(folder),
        command=command,
        exit_code=exit_code,
        log_path=str(log_path),
        status_source=status_source,
        model_log=model_log_result,
        inventory_count=len(full_inventory),
        inventory_total_bytes=sum(e["size_bytes"] for e in full_inventory),
        curated=curated,
        finished_at=md.utc_now_iso(),
        error=error,
    )
    if raw_archive is not None:
        run_metadata["raw_archive"] = raw_archive
    return _finish(repo_root, framework, target, run_metadata)


def import_manual_run(repo_root: Path, calib_run_id: str, scenario_folder: Path = None) -> dict:
    """
    Curates outputs and records metadata for a calibration run that was
    executed outside the CLI -- e.g. Cube Voyager invoked directly against a
    raw working folder. Applies the same select/size-check/copy sequence
    run() uses after a real execution, so runs/ stays the one place curated
    outputs land regardless of how the model was actually invoked. Does not
    check out, fetch, or otherwise touch the TDM submodule -- only its
    current (read-only) state is recorded, since a checkout here would not
    reflect what was actually used for this manual run anyway.

    scenario_folder defaults to the run's declared manual_scenario_folder
    (relative to the TDM submodule root) when not passed explicitly, falling
    back further to the scenario_folder_template convention
    (Scenarios/<calib_run_id>) already used for CLI-driven runs.

    Unlike run(), there's no skip-if-already-successful check: this is only
    ever invoked deliberately, so the invocation itself is the signal that
    outputs should be (re-)gathered -- every call creates a new timestamped
    run rather than guessing whether the raw folder changed since the last
    import.
    """
    return _import(repo_root, _calib_target(repo_root, calib_run_id), scenario_folder)


def import_manual_scenario(
    repo_root: Path, set_id: str, scenario_id: str, scenario_folder: Path = None,
) -> dict:
    """import_manual_run() for one scenario. scenario_folder defaults to the
    folder `scenario run` would use: Scenarios/<set>__<scenario>/."""
    return _import(repo_root, _scenario_target(repo_root, set_id, scenario_id), scenario_folder)


def _import(repo_root: Path, target: _Target, scenario_folder: Path = None) -> dict:
    framework = cfg.load_framework_config(repo_root)
    calib_run = target.config

    tdm_path = repo_root / framework["tdm_submodule_path"]
    if scenario_folder is None:
        scenario_folder = (
            run_folder_path(tdm_path, framework, target.folder_key) if target.is_scenario
            else cfg.resolved_manual_run_folder(tdm_path, framework, target.label, calib_run)
        )

    requested_ref = calib_run["tdm_ref"]
    baseline_filename = calib_run["baseline_control_center"]
    overrides = cfg.resolved_control_center_overrides(calib_run, target.config_dir)
    general_parameter_overrides = cfg.resolved_general_parameter_overrides(calib_run)
    output_spec = cfg.resolved_output_spec(framework, calib_run)

    run_id = generate_run_id()
    started_at = md.utc_now_iso()
    fw_commit = md.framework_commit(repo_root)
    version_state = sub.current_state(tdm_path, requested_ref)

    full_inventory = out.inventory(scenario_folder)
    run_dir = target.run_dir
    # Same "latest attempt only" wipe as run() -- see its comment.
    _reset_run_outputs(run_dir)
    status, error, curated, raw_archive = _curate_two_tier(
        repo_root, framework, tdm_path, target.archive_key, general_parameter_overrides,
        scenario_folder, full_inventory, output_spec, run_dir, "success", None,
    )

    run_metadata = md.build(
        schema_version=framework["run_metadata_schema_version"],
        calib_run_id=target.record_id,
        run_id=run_id,
        status=status,
        started_at=started_at,
        framework_commit_sha=fw_commit,
        tdm_state=version_state.as_dict(),
        baseline_file=baseline_filename,
        overrides=overrides,
        general_parameter_overrides=general_parameter_overrides,
        scenario_folder=str(scenario_folder),
        inventory_count=len(full_inventory),
        inventory_total_bytes=sum(e["size_bytes"] for e in full_inventory),
        curated=curated,
        finished_at=md.utc_now_iso(),
        error=error,
        execution_mode="manual",
    )
    if raw_archive is not None:
        run_metadata["raw_archive"] = raw_archive
    return _finish(repo_root, framework, target, run_metadata)


def import_manual_run_all(repo_root: Path, only: list = None) -> list:
    """
    Runs import_manual_run() for every calibration run declared under
    calib-set-configs/, resolving each one's raw folder via
    resolved_manual_run_folder(). A run whose resolved folder doesn't
    actually hold the declared outputs.include patterns is recorded as a
    failed result rather than stopping the rest.
    """
    calib_run_ids = cfg.list_calibration_run_ids(repo_root)
    if only:
        calib_run_ids = [c for c in calib_run_ids if c in only]
    results = []
    for calib_run_id in calib_run_ids:
        try:
            results.append(import_manual_run(repo_root, calib_run_id))
        except Exception as e:  # noqa: BLE001 -- one run's error shouldn't stop the rest
            results.append(
                {
                    "calib_run_id": calib_run_id,
                    "run_id": None,
                    "status": "failed",
                    "error": str(e),
                }
            )
    return results


def run_all(repo_root: Path, only: list = None, force: bool = False) -> list:
    """
    Runs every calibration run declared under calib-set-configs/ sequentially.
    A failed run does not stop the rest -- successful runs already on disk
    are untouched, and the function returns metadata for every attempted
    run so the caller can report a clear success/failure summary.
    """
    calib_run_ids = cfg.list_calibration_run_ids(repo_root)
    if only:
        calib_run_ids = [c for c in calib_run_ids if c in only]
    results = []
    for calib_run_id in calib_run_ids:
        try:
            results.append(run(repo_root, calib_run_id, force=force))
        except Exception as e:  # noqa: BLE001 -- config/version errors stop this run, not the rest
            results.append(
                {
                    "calib_run_id": calib_run_id,
                    "run_id": None,
                    "status": "failed",
                    "error": str(e),
                }
            )
    return results
