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
from tdmcalib import submodule as sub
from tdmcalib.exceptions import tdmcalibError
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
                cfg.resolved_general_parameter_overrides(calib_run), repo_root / "runs" / run_id,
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
    if failed:
        sys.exit(1)


@main.command("validate-config")
@click.option("--run", "calib_run_id", default=None, help="Validate only this calibration run.")
@click.pass_context
def validate_config(ctx, calib_run_id):
    """Validate calibration run configs against schema, and check every
    declared override key exists in its baseline Control Center file."""
    repo_root = ctx.obj["repo_root"]
    calib_run_ids = [calib_run_id] if calib_run_id else cfg.list_calibration_run_ids(repo_root)
    if not calib_run_ids:
        click.echo("No calibration runs found under calib-set-configs/.")
        return
    framework = cfg.load_framework_config(repo_root)
    tdm_path = repo_root / framework["tdm_submodule_path"]
    had_error = False
    for crid in calib_run_ids:
        try:
            from tdmcalib import controlcenter as cc
            from tdmcalib import general_parameters as gp

            calib_run = cfg.load_calibration_run(repo_root, crid)
            baseline_filename = calib_run["baseline_control_center"]
            baseline = cc.load_baseline(
                tdm_path, framework["control_center_defaults_dir"], baseline_filename
            )
            cr_dir = repo_root / "calib-set-configs"
            overrides = cfg.resolved_control_center_overrides(calib_run, cr_dir)
            cc.validate_overrides(
                baseline, overrides, f"calibration run '{crid}'.control_center_overrides"
            )

            general_parameter_overrides = cfg.resolved_general_parameter_overrides(calib_run)
            if general_parameter_overrides:
                gp_baseline = gp.load_baseline(
                    tdm_path,
                    framework["general_parameters_path"],
                    cfg.resolved_custom_general_parameters_path(repo_root, framework),
                )
                cc.validate_overrides(
                    gp_baseline,
                    general_parameter_overrides,
                    f"calibration run '{crid}'.general_parameter_overrides",
                )

            cfg.resolved_output_spec(framework, calib_run)
            click.echo(f"[OK]   {crid}")
        except tdmcalibError as e:
            click.echo(f"[FAIL] {crid}: {e}", err=True)
            had_error = True
    sys.exit(1 if had_error else 0)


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
def run_cmd(calib_run_id, force, start_at_label, driver_script):
    """Run a single calibration run end to end."""
    repo_root = find_repo_root()
    try:
        result = ex.run(
            repo_root, calib_run_id, force=force,
            start_at_label=start_at_label, driver_script=driver_script,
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
        cr_dir = repo_root / "calib-set-configs"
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

    run_dir = repo_root / "runs" / calib_run_id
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
    run_dir = repo_root / "runs" / calib_run_id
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


if __name__ == "__main__":
    main()
