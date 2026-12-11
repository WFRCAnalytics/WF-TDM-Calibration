"""Command-line interface. Run `tdmcalib --help` from anywhere inside the repo.

Ported from WF-TDM-Runs' src/tdmruns/cli.py. Commands lose their "-scenario"/
"-set" framing since there's no run_set/scenario nesting here -- each command
operates on one calibration run (--run C50) or all of them (run-all).
Retirement (snapshot-run-set/purge-run-set-outputs) is not ported in this
version -- calibration runs don't obviously need the same many-GB-then-purge
lifecycle a multi-scenario sensitivity study does; revisit once runs/
actually accumulates enough volume to matter."""

import sys
from pathlib import Path

import click

from tdmcalib import config as cfg
from tdmcalib import execution as ex
from tdmcalib import metadata as md
from tdmcalib import prep
from tdmcalib import scenarios as scen
from tdmcalib import submodule as sub
from tdmcalib.exceptions import ConfigValidationError, tdmcalibError
from tdmcalib import paths
from tdmcalib.paths import find_repo_root


@click.group()
@click.pass_context
def main(ctx):
    """TDM calibration run framework."""
    try:
        ctx.obj = {"repo_root": find_repo_root()}
    except tdmcalibError as e:
        click.echo(str(e), err=True)
        sys.exit(2)


@main.command("check-release")
@click.option("--run", "calib_run_id", default=None,
              help="Calibration run to check (default: every run whose YAML declares `release:`).")
@click.option("--tag", default=None, help="TDM release tag (default: the run's own `release:`).")
@click.pass_context
def check_release_cmd(ctx, calib_run_id, tag):
    """Verify a TDM release tag ships a calibration run's calibration:
    the run's general_parameter_overrides vs the release's
    GeneralParameters.block, and its final mode choice constants vs the
    release's MC_Constants files (src/tdmcalib/releases.py). Exits 1 on any
    mismatch, so a wrong or stale `release:` mark fails loudly."""
    from tdmcalib import releases

    repo_root = ctx.obj["repo_root"]
    framework = cfg.load_framework_config(repo_root)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    if calib_run_id:
        targets = [calib_run_id]
    else:
        targets = [p.stem for p in sorted((repo_root / "calib-set-configs").glob("*.yaml"))
                   if cfg.load_calibration_run(repo_root, p.stem).get("release")]
        if not targets:
            click.echo("No calibration run declares `release:`.")
            return
    failed = False
    for run_id in targets:
        calib_run = cfg.load_calibration_run(repo_root, run_id)
        release_tag = tag or calib_run.get("release")
        if not release_tag:
            click.echo(f"[FAIL] {run_id}: no --tag given and its YAML declares no `release:`", err=True)
            failed = True
            continue
        try:
            result = releases.compare(
                tdm_path, framework["general_parameters_path"], release_tag,
                cfg.resolved_general_parameter_overrides(calib_run), paths.runs_dir(repo_root, run_id),
            )
        except ValueError as e:
            click.echo(f"[FAIL] {run_id} vs {release_tag}: {e}", err=True)
            failed = True
            continue
        click.echo(f"[{'OK' if result['ok'] else 'FAIL':4}] {run_id} vs {release_tag}")
        for label, key in (("parameters", "parameters"), ("MC constants", "mc_constants")):
            section = result[key]
            click.echo(f"       {label}: {section['status']} ({section['checked']} checked)")
            for d in section["differences"][:15]:
                click.echo(f"         - {d}")
            if len(section["differences"]) > 15:
                click.echo(f"         - ... and {len(section['differences']) - 15} more")
        failed |= not result["ok"]
        since = _targets_changed_since_tag(repo_root, tdm_path, release_tag)
        if since is not None:
            click.echo(f"       targets changed since the tag: {len(since)}"
                       + "".join(f"\n         - {c['id']} {c['name']} ({c['kind']})" for c in reversed(since)))
    if failed:
        sys.exit(1)


def _targets_changed_since_tag(repo_root, tdm_path, tag):
    """Target-registry versions after a release tag's date (data/targets.yaml):
    what the calibration site now scores the adopted run against that the release
    was not. Informational; None if the tag's date can't be read."""
    import datetime as dt
    import subprocess

    from tdmcalib import targets
    try:
        day = subprocess.run(["git", "-C", str(tdm_path), "log", "-1", "--format=%ad", "--date=short", tag],
                             capture_output=True, text=True, check=True).stdout.strip()
        return targets.changed_since(targets.load(repo_root), dt.date.fromisoformat(day))
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        return None


@main.command("freeze-validation")
@click.option("--release", "tag", required=True, help="TDM release tag, e.g. v10.0.0-beta.2.")
@click.option("--force", is_flag=True, help="Remake an existing snapshot (only one never published).")
@click.pass_context
def freeze_validation_cmd(ctx, tag, force):
    """Freeze a release's validation snapshot (Practice Guide 3.5) from
    releases/<tag>/freeze.yaml: the adopted run scored against the target
    versions in force on the release date (data/targets.yaml), written to
    releases/<tag>/ for its Validation page (src/tdmcalib/validation.py)."""
    from tdmcalib import validation

    repo_root = ctx.obj["repo_root"]
    framework = cfg.load_framework_config(repo_root)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    try:
        out = validation.freeze(repo_root, tag, tdm_path, force=force)
    except (FileNotFoundError, FileExistsError) as e:
        click.echo(f"[FAIL] {e}", err=True)
        sys.exit(1)
    click.echo(f"[OK  ] {tag}: snapshot in {out.relative_to(repo_root)}")


@main.command("validate-config")
@click.option("--run", "calib_run_id", default=None, help="Validate only this calibration run.")
@click.pass_context
def validate_config(ctx, calib_run_id):
    """Validate calibration run configs against schema, and check every
    declared override key exists in its baseline Control Center file."""
    repo_root = ctx.obj["repo_root"]
    calib_run_ids = ([calib_run_id] if calib_run_id else
                     cfg.list_calibration_run_ids(repo_root) + cfg.list_investigation_ids(repo_root))
    if not calib_run_ids:
        click.echo("No calibration runs found under calib-set-configs/.")
        return
    framework = cfg.load_framework_config(repo_root)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    had_error = False
    if not calib_run_id:
        for problem in cfg.check_investigation_topics(repo_root):
            click.echo(f"[FAIL] investigation topic {problem}", err=True)
            had_error = True
    for crid in calib_run_ids:
        try:
            calib_run = cfg.load_calibration_run(repo_root, crid)
            _check_overrides(repo_root, framework, tdm_path, calib_run,
                             paths.calibration_runs_dir(repo_root, crid), f"calibration run '{crid}'")
            click.echo(f"[OK]   {crid}")
        except tdmcalibError as e:
            click.echo(f"[FAIL] {crid}: {e}", err=True)
            had_error = True
    sys.exit(1 if had_error else 0)


def _check_overrides(repo_root, framework, tdm_path, conf, config_dir, label):
    """Raises if any Control Center / General Parameter override key in conf
    (a calibration-run-shaped config) isn't in its baseline file, or if its
    outputs block doesn't resolve. Shared by validate-config and scenario
    validate."""
    from tdmcalib import controlcenter as cc
    from tdmcalib import general_parameters as gp

    baseline = cc.load_baseline(
        tdm_path, framework["control_center_defaults_dir"], conf["baseline_control_center"]
    )
    overrides = cfg.resolved_control_center_overrides(conf, config_dir)
    cc.validate_overrides(baseline, overrides, f"{label}.control_center_overrides")
    general_parameter_overrides = cfg.resolved_general_parameter_overrides(conf)
    if general_parameter_overrides:
        gp_baseline = gp.load_baseline(
            tdm_path,
            framework["general_parameters_path"],
            cfg.resolved_custom_general_parameters_path(repo_root, framework),
        )
        cc.validate_overrides(
            gp_baseline, general_parameter_overrides, f"{label}.general_parameter_overrides"
        )
    cfg.resolved_output_spec(framework, conf)
    # Same lookup as driver_script.stage_driver_script: the config's own folder
    # (one level deeper for an investigation), then the TDM's defaults folder.
    declared = conf.get("driver_script")
    if declared and not ((Path(config_dir) / declared).is_file()
                         or (tdm_path / framework["control_center_defaults_dir"] / declared).is_file()):
        raise ConfigValidationError(
            f"{label}.driver_script not found: '{declared}' (relative to {config_dir}, "
            f"or a file in {framework['control_center_defaults_dir']})"
        )


@main.command("sync-tdm")
@click.option("--run", "calib_run_id", required=True)
def sync_tdm_cmd(calib_run_id):
    """Make the TDM submodule match the tag/branch/commit declared in the
    calibration run's tdm_ref -- a git checkout under the hood, so it
    mutates the submodule's working tree. Refuses on a dirty tree before and
    after checkout, same as a real run, but does not render a Control Center
    or execute the model."""
    repo_root = find_repo_root()
    try:
        framework = cfg.load_framework_config(repo_root)
        calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
        ref = calib_run["tdm_ref"]
        tdm_path = repo_root / framework["tdm_submodule_path"]
        state = sub.resolve_version(repo_root, tdm_path, ref)
    except tdmcalibError as e:
        click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
        sys.exit(1)
    click.echo(f"[OK] {calib_run_id}: TDM synced to '{ref}'")
    for k, v in state.as_dict().items():
        click.echo(f"  {k}: {v}")


@main.command("run")
@click.option("--run", "calib_run_id", required=True)
@click.option("--force", is_flag=True, help="Run even if a successful run already exists.")
@click.option(
    "--start-at",
    "start_at_label",
    default=None,
    help=(
        "Override calib-set-configs/<id>.yaml's start_at_label for this attempt only "
        "(e.g. STEP4_05), without editing the committed config. For resuming a crashed "
        "attempt from its driver script's RESUME POINT -- for a deliberately partial run "
        "(e.g. paired with start_from_copy), declare start_at_label in the YAML instead."
    ),
)
@click.option(
    "--driver-script",
    "driver_script",
    default=None,
    help=(
        "Override calib-set-configs/<id>.yaml's driver_script for this attempt only, without "
        "editing the committed config. Pairs with --start-at for resuming a crashed "
        "attempt through a custom driver script variant (e.g. one staged under "
        "custom-tdm-scripts/) without ever committing that variant as the run's normal "
        "driver_script and having to remember to revert it afterward."
    ),
)
@click.option(
    "--allow-dirty",
    is_flag=True,
    help=(
        "Proceed even if the TDM submodule has tracked local changes (e.g. files a CALIB_MC "
        "run rewrote), as long as it is already at the run's tdm_ref: nothing is checked out "
        "over them, and the attempt is recorded dirty. Still refuses if a checkout is needed."
    ),
)
def run_cmd(calib_run_id, force, start_at_label, driver_script, allow_dirty):
    """Run a single calibration run end to end."""
    repo_root = find_repo_root()
    try:
        result = ex.run(
            repo_root, calib_run_id, force=force,
            start_at_label=start_at_label, driver_script=driver_script, allow_dirty=allow_dirty,
        )
    except tdmcalibError as e:
        click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
        sys.exit(1)
    click.echo(f"[{result['status'].upper()}] {calib_run_id} run {result['run_id']}")
    if result["status"] != "success":
        click.echo(f"  {result.get('error')}", err=True)
        sys.exit(1)


@main.command("run-all")
@click.option("--only", "only", default=None, help="Comma-separated calibration run IDs to run.")
@click.option(
    "--force", is_flag=True, help="Re-run even if a successful run already exists."
)
def run_all_cmd(only, force):
    """Run every calibration run declared under calib-set-configs/
    sequentially. A failed run does not stop the rest."""
    repo_root = find_repo_root()
    only_list = only.split(",") if only else None
    results = ex.run_all(repo_root, only=only_list, force=force)
    n_ok = sum(1 for r in results if r["status"] == "success")
    n_fail = sum(1 for r in results if r["status"] != "success")
    for r in results:
        click.echo(f"[{r['status'].upper():7s}] {r['calib_run_id']}  run={r.get('run_id')}")
    click.echo(f"\n{n_ok} succeeded, {n_fail} failed.")
    sys.exit(1 if n_fail else 0)


@main.command("import-manual-run")
@click.option("--run", "calib_run_id", required=True)
@click.option(
    "--scenario-folder", "scenario_folder",
    default=None,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help=(
        "Raw output folder from a run outside the CLI (e.g. Cube Voyager invoked "
        "directly). Defaults to the calibration run's manual_scenario_folder in its "
        "YAML, or, if undeclared, Scenarios/<calib-run-id> (the same convention "
        "CLI-driven runs use)."
    ),
)
@click.pass_context
def import_manual_run_cmd(ctx, calib_run_id, scenario_folder):
    """Curate outputs for a calibration run that was run manually, outside
    `run`/`run-all`. Applies the run's outputs.include glob selection and
    size ceiling exactly as a CLI-driven run would, copies the result into
    runs/<calib-run-id>/, and records this attempt's metadata into
    runs/<calib-run-id>/run_info/ with execution_mode "manual". Does not
    touch the TDM submodule. Replaces whatever outputs were previously
    curated for this calibration run (the run_info/ attempt history is
    never replaced -- see metadata.py)."""
    repo_root = ctx.obj["repo_root"]
    try:
        result = ex.import_manual_run(repo_root, calib_run_id, scenario_folder)
    except tdmcalibError as e:
        click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
        sys.exit(1)
    click.echo(f"[{result['status'].upper()}] {calib_run_id} run {result['run_id']} (manual)")
    n_curated = len(result["outputs"]["curated"])
    click.echo(f"  {n_curated} file(s) curated to runs/{calib_run_id}/")
    if result["status"] != "success":
        click.echo(f"  {result.get('error')}", err=True)
        sys.exit(1)


@main.command("import-manual-run-all")
@click.option("--only", "only", default=None, help="Comma-separated calibration run IDs to import.")
def import_manual_run_all_cmd(only):
    """Curate outputs for every calibration run that was run manually, using
    each run's declared manual_scenario_folder, or, if undeclared,
    Scenarios/<calib-run-id>. A failed run does not stop the rest."""
    repo_root = find_repo_root()
    only_list = only.split(",") if only else None
    results = ex.import_manual_run_all(repo_root, only=only_list)
    n_ok = sum(1 for r in results if r["status"] == "success")
    n_fail = sum(1 for r in results if r["status"] != "success")
    for r in results:
        click.echo(f"[{r['status'].upper():7s}] {r['calib_run_id']}  run={r.get('run_id')}")
        if r["status"] != "success" and r.get("error"):
            click.echo(f"    {r['error']}", err=True)
    click.echo(f"\n{n_ok} succeeded, {n_fail} failed.")
    sys.exit(1 if n_fail else 0)


@main.command("prep")
@click.option("--run", "calib_run_id", required=True)
@click.pass_context
def prep_cmd(ctx, calib_run_id):
    """Run the prep script for a single calibration run without executing
    the model."""
    repo_root = ctx.obj["repo_root"]
    try:
        calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
        cr_dir = paths.calibration_runs_dir(repo_root, calib_run_id)
        prep.run_prep_scripts(calib_run, cr_dir, calib_run_id)
    except tdmcalibError as e:
        click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
        sys.exit(1)
    click.echo(f"[OK]   {calib_run_id} prep complete")


def _mc_source_commit(repo_root, calib_run_id):
    """See metadata.source_commit (shared with report/calibration-factors.qmd)."""
    return md.source_commit(repo_root, calib_run_id)


@main.command("collect-mc-constants")
@click.option("--run", "calib_run_id", required=True)
@click.option("--tdm-commit", default=None,
              help="Read the TDM at this commit instead of the run's own -- for a CALIB_MC=1 run, "
                   "the later TDM commit its iteration files were committed in (e.g. C71: 7ac021ac).")
@click.pass_context
def collect_mc_constants_cmd(ctx, calib_run_id, tdm_commit):
    """Backfill runs/<calib-run-id>/mc_*.csv (mode choice constants,
    coefficients, nesting -- what the Mode Choice report's constants section
    reads) for a run curated before `run`/`import-manual-run` captured them.
    Reads tdm/ via git at the TDM commit that run ran on (see
    _mc_source_commit), so the current submodule checkout doesn't matter.
    A CALIB_MC=1 run's iteration files only reach git if someone committed
    them afterward: pass that commit as --tdm-commit. Rebuilds that run's
    report cache afterward; re-render the report to see it."""
    from tdmcalib import mc_constants as mcc
    from tdmcalib import general_parameters as gp

    repo_root = ctx.obj["repo_root"]
    commit = tdm_commit or _mc_source_commit(repo_root, calib_run_id)
    if not commit:
        click.echo(f"[FAIL] {calib_run_id}: no successful attempt with a recorded TDM commit", err=True)
        sys.exit(1)
    framework = cfg.load_framework_config(repo_root)
    calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    overrides = cfg.resolved_general_parameter_overrides(calib_run)
    baseline = gp.load_baseline(
        tdm_path, framework["general_parameters_path"],
        cfg.resolved_custom_general_parameters_path(repo_root, framework),
    )
    if mcc.calib_mc_enabled(overrides, baseline) and not tdm_commit:
        click.echo(
            f"[FAIL] {calib_run_id}: CALIB_MC=1 -- pass --tdm-commit with the TDM commit its "
            "iteration files were committed in, or use import-manual-run while tdm/ still holds them.",
            err=True,
        )
        sys.exit(1)
    from tdmcalib import outputs as out

    run_dir = paths.runs_dir(repo_root, calib_run_id)
    spec = cfg.resolved_output_spec(framework, calib_run)
    staging = run_dir / spec["staging_dir"]
    # written where the cache build reads (staging, or the run folder for a
    # run curated before staging existed), then promoted for commit
    target = staging if staging.is_dir() else run_dir
    for name in mcc.ALL_OUTPUTS:
        (target / name).unlink(missing_ok=True)
        (run_dir / name).unlink(missing_ok=True)
    entries = ex.collect_mc_constants(
        repo_root, framework, tdm_path, overrides, target, spec["max_file_size_mb"], commit=commit,
    )
    if target is staging:
        out.promote(staging, run_dir, [f"{n}" for n in mcc.ALL_OUTPUTS], repo_root, spec["max_file_size_mb"])
    click.echo(f"[OK]   {calib_run_id}: {len(entries)} file(s) from TDM {commit[:8]}")
    _build_cache_or_exit(repo_root, calib_run_id, "mc_ivt,mc_ivt_combined,mc_const_iter,mc_convergence")


@main.command("collect-hot-tolls")
@click.option("--run", "calib_run_id", required=True)
@click.pass_context
def collect_hot_tolls_cmd(ctx, calib_run_id):
    """Backfill runs/<calib-run-id>/_HOT_Tolls - Final Assign.csv, the HOT tolls the
    final assignment applied, by period (src/tdmcalib/hot_tolls.py), and
    _HOT_Tolls - Feedback Loop.csv, each HOT zone's speed-based toll after every
    distribution feedback loop (src/tdmcalib/feedback_tolls.py), for a run curated
    before `run`/`import-manual-run` exported them. Reads the run's networks
    (tdm/Scenarios/<id>/Temp/) with Cube, so the run's Temp folder must still be
    there. Rebuilds the hot_tolls, toll_rounds, and fb_tolls report caches;
    re-render the report to see them."""
    from tdmcalib import feedback_tolls, hot_tolls
    from tdmcalib import outputs as out

    repo_root = ctx.obj["repo_root"]
    framework = cfg.load_framework_config(repo_root)
    calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    run_dir = paths.runs_dir(repo_root, calib_run_id)
    spec = cfg.resolved_output_spec(framework, calib_run)
    staging = run_dir / spec["staging_dir"]
    target = staging if staging.is_dir() else run_dir
    folder = ex.run_folder_path(tdm_path, framework, calib_run_id)
    exe = framework.get("_local", {}).get("Voyager_EXE")
    done, failed = [], False
    for mod in (hot_tolls, feedback_tolls):
        try:
            mod.export(folder, target, exe)
        except Exception as e:  # noqa: BLE001
            click.echo(f"[FAIL] {calib_run_id}: {mod.OUT_NAME}: {e}", err=True)
            failed = True
            continue
        done.append(mod.OUT_NAME)
        click.echo(f"[OK]   {calib_run_id}: {mod.OUT_NAME}")
    try:
        feedback_tolls.export_links(folder, target)
        done.append(feedback_tolls.LINKS_NAME)
        click.echo(f"[OK]   {calib_run_id}: {feedback_tolls.LINKS_NAME}")
    except Exception as e:  # noqa: BLE001
        click.echo(f"[FAIL] {calib_run_id}: {feedback_tolls.LINKS_NAME}: {e}", err=True)
        failed = True
    if target is staging and done:
        out.promote(staging, run_dir, done, repo_root, spec["max_file_size_mb"])
    if done:
        _build_cache_or_exit(repo_root, calib_run_id, "hot_tolls,toll_rounds,fb_tolls,hot_links")
    if failed:
        sys.exit(1)


@main.command("collect-true-gap")
@click.option("--run", "calib_run_id", required=True)
@click.pass_context
def collect_true_gap_cmd(ctx, calib_run_id):
    """Backfill runs/<calib-run-id>/_TrueGap - Final Assign.csv: the true relative gap of
    each period's final assignment (src/tdmcalib/gap_check.py), for a run curated before
    `run`/`import-manual-run` computed it. Runs Cube on the run's loaded networks
    (Temp/5_AssignHwy/tmp_<period>.net), so its Temp folder must still be there; about 2
    minutes per period. Rebuilds the true_gap report cache; re-render the report."""
    from tdmcalib import gap_check
    from tdmcalib import outputs as out

    repo_root = ctx.obj["repo_root"]
    framework = cfg.load_framework_config(repo_root)
    calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    run_dir = paths.runs_dir(repo_root, calib_run_id)
    spec = cfg.resolved_output_spec(framework, calib_run)
    staging = run_dir / spec["staging_dir"]
    target = staging if staging.is_dir() else run_dir
    try:
        gap_check.export(
            ex.run_folder_path(tdm_path, framework, calib_run_id), target, repo_root,
            framework.get("_local", {}).get("Voyager_EXE"),
        )
    except Exception as e:  # noqa: BLE001
        click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
        sys.exit(1)
    if target is staging:
        out.promote(staging, run_dir, [gap_check.OUT_NAME], repo_root, spec["max_file_size_mb"])
    click.echo(f"[OK]   {calib_run_id}: {gap_check.OUT_NAME}")
    _build_cache_or_exit(repo_root, calib_run_id, "true_gap")


@main.command("collect-ramp-penalties")
@click.option("--run", "calib_run_id", required=True)
@click.pass_context
def collect_ramp_penalties_cmd(ctx, calib_run_id):
    """Backfill runs/<calib-run-id>/_RampPen - By Stage.csv: every ramp's penalty by
    period after each feedback loop and in the final assignment
    (src/tdmcalib/ramp_penalties.py), for a run curated before `run`/`import-manual-run`
    exported them. Reads the run's Temp networks with Cube, so its Temp folder must
    still be there. Rebuilds the ramp_penalties report cache; re-render the report."""
    from tdmcalib import outputs as out
    from tdmcalib import ramp_penalties

    repo_root = ctx.obj["repo_root"]
    framework = cfg.load_framework_config(repo_root)
    calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    run_dir = paths.runs_dir(repo_root, calib_run_id)
    spec = cfg.resolved_output_spec(framework, calib_run)
    staging = run_dir / spec["staging_dir"]
    target = staging if staging.is_dir() else run_dir
    try:
        ramp_penalties.export(
            ex.run_folder_path(tdm_path, framework, calib_run_id), target,
            framework.get("_local", {}).get("Voyager_EXE"),
        )
    except Exception as e:  # noqa: BLE001
        click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
        sys.exit(1)
    if target is staging:
        out.promote(staging, run_dir, [ramp_penalties.OUT_NAME], repo_root, spec["max_file_size_mb"])
    click.echo(f"[OK]   {calib_run_id}: {ramp_penalties.OUT_NAME}")
    _build_cache_or_exit(repo_root, calib_run_id, "ramp_penalties,ramp_rounds")


def _build_cache_or_exit(repo_root, calib_run_id, only=None):
    import subprocess

    cmd = [sys.executable, "-m", "report.preprocess.build_cache", "--run", calib_run_id]
    if only:
        cmd += ["--only", only]
    r = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("[OK") or line.startswith("[FAIL"):
            click.echo(f"       {line}")
    if r.returncode != 0:
        click.echo(r.stderr[-2000:], err=True)
        sys.exit(1)


@main.command("rebuild-cache")
@click.option("--run", "calib_run_id", required=True)
@click.option("--only", "only", default=None, help="Comma-separated cache dataset names (default: all).")
@click.pass_context
def rebuild_cache_cmd(ctx, calib_run_id, only):
    """Rebuild runs/<calib-run-id>/cache/*.parquet (committed; what every
    report page reads) from that run's staged outputs in
    runs/<calib-run-id>/_staging/ (gitignored, local). If the staging folder
    is missing, it's first restored from config/local.yaml's raw_archive_dir.
    Use after changing a report/preprocess/ loader. Re-render the report and
    commit runs/<calib-run-id>/cache/ afterward."""
    from tdmcalib import outputs as out

    repo_root = ctx.obj["repo_root"]
    framework = cfg.load_framework_config(repo_root)
    calib_run = cfg.load_calibration_run(repo_root, calib_run_id)
    spec = cfg.resolved_output_spec(framework, calib_run)
    run_dir = paths.runs_dir(repo_root, calib_run_id)
    staging = run_dir / spec["staging_dir"]
    if not staging.is_dir():
        try:
            out.restore_staging(staging, framework.get("_local", {}).get("raw_archive_dir", ""), calib_run_id)
            click.echo(f"[OK]   {calib_run_id}: restored {staging} from raw_archive_dir")
        except tdmcalibError as e:
            click.echo(f"[FAIL] {calib_run_id}: {e}", err=True)
            sys.exit(1)
    click.echo(f"[OK]   {calib_run_id}: rebuilding report cache from {staging}")
    _build_cache_or_exit(repo_root, calib_run_id, only)


@main.command("status")
@click.option("--run", "calib_run_id", default=None)
def status_cmd(calib_run_id):
    """Show the latest known run status for each calibration run."""
    repo_root = find_repo_root()
    runs = md.list_runs(repo_root, calib_run_id)
    seen = set()
    for r in runs:
        key = r["calib_run_id"]
        if key in seen:
            continue
        seen.add(key)
        click.echo(f"{r['calib_run_id']}: {r['status']} (run {r['run_id']}, {r['started_at']})")
    if not runs:
        click.echo("No runs recorded yet.")


# ---- scenario sets: forecast and sensitivity runs (see scenarios.py) ----

@main.group("scenario")
def scenario_grp():
    """Forecast and sensitivity scenarios of a calibrated model:
    scenario-set-configs/<set>/set.yaml names the base calibration run (or a
    TDM release); each <scenario>.yaml declares only what it changes.
    Results land in scenarios/<set>/<scenario>/."""


def _scenario_ids(repo_root, set_id, only):
    ids = scen.list_scenario_ids(repo_root, set_id)
    if only:
        wanted = only.split(",")
        missing = [w for w in wanted if w not in ids]
        if missing:
            raise click.BadParameter(f"not in set '{set_id}': {', '.join(missing)}", param_hint="--only")
        ids = [i for i in ids if i in wanted]
    return ids


@scenario_grp.command("validate")
@click.option("--set", "set_id", default=None, help="Validate only this scenario set.")
@click.pass_context
def scenario_validate_cmd(ctx, set_id):
    """Validate scenario sets and scenarios against their schemas, merge each
    scenario onto its base run, and check every override key exists in its
    baseline Control Center / General Parameters file (against the current
    tdm/ checkout, as validate-config does)."""
    repo_root = ctx.obj["repo_root"]
    set_ids = [set_id] if set_id else scen.list_set_ids(repo_root)
    if not set_ids:
        click.echo(f"No scenario sets found under {scen.CONFIG_DIR}/.")
        return
    framework = cfg.load_framework_config(repo_root)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    had_error = False
    for sid in set_ids:
        try:
            scen.load_set(repo_root, sid)
            scenario_ids = scen.list_scenario_ids(repo_root, sid)
        except tdmcalibError as e:
            click.echo(f"[FAIL] {sid}: {e}", err=True)
            had_error = True
            continue
        if not scenario_ids:
            click.echo(f"[OK]   {sid} (no scenarios yet)")
        for sc_id in scenario_ids:
            uid = scen.unit_id(sid, sc_id)
            try:
                r = scen.resolve(repo_root, sid, sc_id)
                _check_overrides(repo_root, framework, tdm_path, r["config"],
                                 scen.set_dir(repo_root, sid), f"scenario '{uid}'")
                click.echo(f"[OK]   {uid}")
            except tdmcalibError as e:
                click.echo(f"[FAIL] {uid}: {e}", err=True)
                had_error = True
    sys.exit(1 if had_error else 0)


@scenario_grp.command("run")
@click.option("--set", "set_id", required=True)
@click.option("--scenario", "scenario_id", required=True)
@click.option("--force", is_flag=True, help="Run even if a successful run already exists.")
@click.option("--start-at", "start_at_label", default=None,
              help="Resume from this driver script label for this attempt only (see `run --start-at`).")
@click.option("--driver-script", "driver_script", default=None,
              help="Use this driver script for this attempt only (see `run --driver-script`).")
@click.pass_context
def scenario_run_cmd(ctx, set_id, scenario_id, force, start_at_label, driver_script):
    """Run one scenario end to end: sync TDM to the set's model, render its
    Control Center in Scenarios/<set>__<scenario>/, run the model, curate
    outputs into scenarios/<set>/<scenario>/."""
    repo_root = ctx.obj["repo_root"]
    uid = scen.unit_id(set_id, scenario_id)
    try:
        result = ex.run_scenario(repo_root, set_id, scenario_id, force=force,
                                 start_at_label=start_at_label, driver_script=driver_script)
    except tdmcalibError as e:
        click.echo(f"[FAIL] {uid}: {e}", err=True)
        sys.exit(1)
    click.echo(f"[{result['status'].upper()}] {uid} run {result['run_id']}")
    if result["status"] != "success":
        click.echo(f"  {result.get('error')}", err=True)
        sys.exit(1)


@scenario_grp.command("run-set")
@click.option("--set", "set_id", required=True)
@click.option("--only", "only", default=None, help="Comma-separated scenario IDs to run.")
@click.option("--force", is_flag=True, help="Re-run even if a successful run already exists.")
@click.pass_context
def scenario_run_set_cmd(ctx, set_id, only, force):
    """Run every scenario in a set sequentially. A failed scenario does not
    stop the rest."""
    repo_root = ctx.obj["repo_root"]
    results = []
    for sc_id in _scenario_ids(repo_root, set_id, only):
        uid = scen.unit_id(set_id, sc_id)
        try:
            r = ex.run_scenario(repo_root, set_id, sc_id, force=force)
            results.append((uid, r["status"], r.get("run_id"), r.get("error")))
        except Exception as e:  # noqa: BLE001 -- one scenario's error shouldn't stop the rest
            results.append((uid, "failed", None, str(e)))
    for uid, status, run_id, error in results:
        click.echo(f"[{status.upper():7s}] {uid}  run={run_id}")
        if status != "success" and error:
            click.echo(f"    {error}", err=True)
    n_fail = sum(1 for r in results if r[1] != "success")
    click.echo(f"\n{len(results) - n_fail} succeeded, {n_fail} failed.")
    sys.exit(1 if n_fail else 0)


@scenario_grp.command("import-manual-run")
@click.option("--set", "set_id", required=True)
@click.option("--scenario", "scenario_id", required=True)
@click.option("--scenario-folder", "scenario_folder", default=None,
              type=click.Path(exists=True, file_okay=False, path_type=Path),
              help="Raw output folder (default: Scenarios/<set>__<scenario> in tdm/).")
@click.pass_context
def scenario_import_cmd(ctx, set_id, scenario_id, scenario_folder):
    """Curate outputs for a scenario run outside the CLI, into
    scenarios/<set>/<scenario>/. Does not touch the TDM submodule."""
    repo_root = ctx.obj["repo_root"]
    uid = scen.unit_id(set_id, scenario_id)
    try:
        result = ex.import_manual_scenario(repo_root, set_id, scenario_id, scenario_folder)
    except tdmcalibError as e:
        click.echo(f"[FAIL] {uid}: {e}", err=True)
        sys.exit(1)
    click.echo(f"[{result['status'].upper()}] {uid} run {result['run_id']} (manual)")
    click.echo(f"  {len(result['outputs']['curated'])} file(s) curated to "
               f"{scen.RESULTS_DIR}/{set_id}/{scenario_id}/")
    if result["status"] != "success":
        click.echo(f"  {result.get('error')}", err=True)
        sys.exit(1)


@scenario_grp.command("status")
@click.option("--set", "set_id", default=None)
@click.pass_context
def scenario_status_cmd(ctx, set_id):
    """Show the latest attempt's status for each scenario."""
    repo_root = ctx.obj["repo_root"]
    set_ids = [set_id] if set_id else scen.list_set_ids(repo_root)
    shown = 0
    for sid in set_ids:
        for sc_id in scen.list_scenario_ids(repo_root, sid):
            rec = ex._latest_record(scen.results_dir(repo_root, sid, sc_id))
            uid = scen.unit_id(sid, sc_id)
            if rec is None:
                click.echo(f"{uid}: not run")
            else:
                click.echo(f"{uid}: {rec['status']} (run {rec['run_id']}, {rec['started_at']})")
            shown += 1
    if not shown:
        click.echo("No scenarios declared yet.")


@scenario_grp.command("summarize")
@click.option("--set", "set_id", required=True)
@click.pass_context
def scenario_summarize_cmd(ctx, set_id):
    """Sensitivity results: each scenario's metrics, change from its base,
    and rating against its expected response (src/tdmcalib/sensitivity.py).
    Writes scenarios/<set>/sensitivity_metrics.csv and sensitivity_results.csv
    (both committed; the Sensitivity Tests page reads them). Reads curated
    outputs, so run it on the machine that ran the scenarios."""
    import pandas as pd

    from tdmcalib import sensitivity as sens

    repo_root = ctx.obj["repo_root"]
    out = sens.summarize(repo_root, set_id)
    if out["missing"]:
        click.echo(f"  no curated outputs or saved metrics for: {', '.join(out['missing'])}", err=True)
    res = pd.read_csv(out["results"])
    for r in res.itertuples():
        val = "" if pd.isna(r.measured) else f" {r.measured:+.3f} ({r.measure})"
        click.echo(f"{r.scenario:16s} {r.metric:28s} {r.rating}{val}")
    click.echo(f"Wrote {out['metrics'].relative_to(repo_root)} and {out['results'].relative_to(repo_root)}")


if __name__ == "__main__":
    main()
