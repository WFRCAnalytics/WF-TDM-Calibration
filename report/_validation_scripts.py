import glob
import json
import re
from pathlib import Path

import numpy as np

# Mirrors src/tdmcalib/paths.py (without importing the package): C## runs
# live in calib-set-configs/ + runs/; I##.## investigations (topic series,
# then run: I01.03) in investigation-configs/I##-<topic>/ +
# investigations/I##-<topic>/. The calibration report lists runs/ only, so
# investigations never appear in it; their own pages
# (report/investigations/I##-<topic>.qmd) list them with
# list_investigation_runs().
_INVESTIGATION_ID = re.compile(r"^I[0-9]{2}\.[0-9]{2}$")


def is_investigation(run: str) -> bool:
    return bool(_INVESTIGATION_ID.match(run or ""))


def _investigation_topic(repo_root: Path, run: str) -> str:
    """The topic folder named for run's series: I01.03 -> I01-<topic>."""
    series = run.split(".")[0]
    hits = sorted({p.name for base in ("investigation-configs", "investigations")
                   for p in (Path(repo_root) / base).glob(f"{series}-*") if p.is_dir()})
    if not hits:
        raise FileNotFoundError(f"No investigation topic for '{run}' (investigation-configs/{series}-<topic>/).")
    return hits[0]


def run_config_file(repo_root: Path, run: str) -> Path:
    """calib-set-configs/<run>.yaml, or investigation-configs/<topic>/<run>.yaml."""
    repo_root = Path(repo_root)
    if is_investigation(run):
        return repo_root / "investigation-configs" / _investigation_topic(repo_root, run) / f"{run}.yaml"
    return repo_root / "calib-set-configs" / f"{run}.yaml"


def run_results_dir(repo_root: Path, run: str) -> Path:
    """runs/<run>/, or investigations/<topic>/<run>/."""
    repo_root = Path(repo_root)
    if is_investigation(run):
        return repo_root / "investigations" / _investigation_topic(repo_root, run) / run
    return repo_root / "runs" / run


def list_investigation_runs(repo_root: Path, topic: str) -> list:
    """The successful investigation runs under investigations/<topic>/, sorted."""
    topic_dir = Path(repo_root) / "investigations" / topic
    available = []
    for d in sorted(topic_dir.glob("*")) if topic_dir.is_dir() else []:
        if not (d.is_dir() and is_investigation(d.name)):
            continue
        try:
            resolve_latest_run_outputs(repo_root, d.name)
            available.append(d.name)
        except FileNotFoundError:
            pass
    return available


def resolve_latest_run_outputs(repo_root: Path, calib_run: str) -> Path:
    """Finds this calibration run's curated output dir (runs/{calib_run}/,
    where curated files land directly -- no outputs/ subfolder) -- mirrors
    tdmcalib.metadata.latest_run() without importing the package, since
    these reports may be rendered in an environment that doesn't have it
    installed (e.g. the "reports" Jupyter kernel vs. the "dev" venv). Only
    the latest attempt's outputs are ever kept on disk for a calib_run_id
    (though every attempt's metadata is kept forever under run_info/ -- see
    tdmcalib's metadata.py), so a failed re-run makes this raise even if an
    earlier attempt once succeeded. run_id sorts chronologically (a UTC
    timestamp prefix), so the lexicographically-last run_info/*.json is the
    latest attempt."""
    calib_run_dir = run_results_dir(repo_root, calib_run)
    attempts = sorted((calib_run_dir / "run_info").glob("*.json"))
    if attempts:
        with open(attempts[-1]) as f:
            metadata = json.load(f)
        if metadata.get("status") == "success":
            return calib_run_dir
    raise FileNotFoundError(
        f"No successful tdmcalib run found under {calib_run_dir} -- "
        f"run `tdmcalib run --run {calib_run}` (or import-manual-run) first."
    )


def resolve_run_inputs(repo_root: Path, calib_run: str) -> Path:
    """Where this run's full curated outputs (the report cache's input) live:
    runs/{calib_run}/_staging/ (gitignored, local -- see config/framework.yaml's
    outputs.staging_dir), falling back to runs/{calib_run}/ itself for a run
    curated before staging existed. Only report/preprocess/ should read raw
    outputs; report pages read the committed cache (load_cached_per_run())."""
    run_dir = resolve_latest_run_outputs(repo_root, calib_run)
    staging = run_dir / "_staging"
    return staging if staging.is_dir() else run_dir


def find_one(outputs_dir: Path, pattern: str) -> str:
    """Resolves a single curated output file matching a glob pattern inside
    outputs_dir -- for filenames that may or may not carry a Cube-generated
    `___{runId}___` prefix (see calib-set-configs/*.yaml's outputs.include
    comments), depending on whether the run was executed through tdmcalib
    (prefix intact, since curation preserves the original filename) or
    imported from an archived source that was already de-prefixed. Callers
    pass a prefix-agnostic pattern (e.g. "*RegionShares_Pk.csv") so either
    case matches. Raises if zero or more than one file matches."""
    matches = sorted(outputs_dir.glob(pattern))
    if not matches:
        raise FileNotFoundError(f"No file matching '{pattern}' in {outputs_dir}")
    if len(matches) > 1:
        raise FileNotFoundError(f"Multiple files matching '{pattern}' in {outputs_dir}: {matches}")
    return str(matches[0])


def _top_level_values(repo_root: Path, calib_runs: list, key: str) -> dict:
    """{calib_run_id: value} for every run whose calib-set-configs/<id>.yaml
    declares the optional top-level scalar `key`. Read with a plain line
    match rather than a YAML parser so the report kernel needs no extra
    dependency; runs without one are simply left out."""
    out = {}
    for run in calib_runs:
        path = run_config_file(repo_root, run)
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}:"):
                value = line.split(":", 1)[1].split(" #", 1)[0].strip().strip("'\"")
                if value:
                    out[run] = value
                break
    return out


def run_short_descriptions(repo_root: Path, calib_runs: list) -> dict:
    """{calib_run_id: short_description} (see
    config/schemas/calibration_run.schema.json) -- shown next to the run ID
    in report/_calib_run_selector.qmd."""
    return _top_level_values(repo_root, calib_runs, "short_description")


def run_releases(repo_root: Path, calib_runs: list) -> dict:
    """{calib_run_id: TDM release tag} for runs whose YAML declares
    `release:` -- the run a release adopted (verified by `tdmcalib
    check-release`). Starred in the run selector and the Calibration Run Log."""
    return _top_level_values(repo_root, calib_runs, "release")


def run_phases(repo_root: Path, calib_runs: list) -> dict:
    """{calib_run_id: phase} for runs whose YAML declares `phase:` -- the
    stretch of calibration work it belongs to. Consecutive runs with the same
    phase are drawn as one labelled band under the report's run slider
    (report/_calib_run_selector.qmd)."""
    return _top_level_values(repo_root, calib_runs, "phase")


def release_label(tag: str) -> str:
    """Short display form of a release tag: 'v10.0.0-beta.2' -> 'beta.2'
    (a pre-release suffix is what tells releases of one version apart);
    a plain 'v11.0.0' stays as is."""
    return re.sub(r"^v\d+(?:\.\d+)*-", "", tag)


def list_available_runs(repo_root: Path) -> list:
    """All calib_run_ids under runs/ that have at least one successful
    tdmcalib run, sorted. Reports are no longer one-per-calibration-run (see
    report/README.md) -- each stage report loads every available run's
    output at render time and lets an in-page OJS selector pick which one to
    view against observed data, so this is how each report's Python cell
    discovers what's available instead of reading a single config.json's
    calib_run.

    Runs listed in report/hidden_runs.txt (one calib_run_id per line, '#'
    comments allowed) are left out, so a run can be kept on disk and in git
    (outputs and run_info untouched) without appearing in any report's
    selector or per-run loads."""
    runs_dir = repo_root / "runs"
    if not runs_dir.is_dir():
        return []
    hidden = set()
    hidden_path = repo_root / "report" / "hidden_runs.txt"
    if hidden_path.exists():
        for line in hidden_path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                hidden.add(line)
    available = []
    # Local preview of a run still in progress: TDMCALIB_PREVIEW_RUNS=C96 lists
    # it if it has a cache/ (built by hand from what it has produced so far),
    # though its latest run_info record isn't "success" yet. Never set for a
    # render that gets committed.
    import os
    preview = {r.strip() for r in os.environ.get("TDMCALIB_PREVIEW_RUNS", "").split(",") if r.strip()}
    for calib_dir in sorted(runs_dir.iterdir()):
        if not calib_dir.is_dir() or calib_dir.name in hidden:
            continue
        if calib_dir.name in preview and (calib_dir / "cache").is_dir():
            available.append(calib_dir.name)
            continue
        try:
            resolve_latest_run_outputs(repo_root, calib_dir.name)
            available.append(calib_dir.name)
        except FileNotFoundError:
            continue
    return available


def load_per_run(repo_root: Path, load_fn):
    """Calls load_fn(calib_run, outputs_dir) for every available calibration
    run (see list_available_runs()) and concatenates the results, each
    tagged with a 'calib_run' column, into one combined pandas DataFrame --
    the standard shape every report's modeled-side loader uses so an OJS
    selector can filter by calib_run client-side. load_fn should return a
    DataFrame (without a calib_run column; this adds it) or None to skip a
    run (e.g. a required file isn't in that run's outputs.include yet).
    Raises only if EVERY available run fails to load -- one run's missing
    file shouldn't blank out reports for every other run."""
    import pandas as pd

    frames = []
    errors = []
    for calib_run in list_available_runs(repo_root):
        outputs_dir = resolve_latest_run_outputs(repo_root, calib_run)
        try:
            df = load_fn(calib_run, outputs_dir)
        except Exception as e:  # noqa: BLE001 -- one run's bad/missing file shouldn't blank the report
            errors.append(f"{calib_run}: {e}")
            continue
        if df is None:
            continue
        df = df.copy()
        df["calib_run"] = calib_run
        frames.append(df)
    if not frames:
        detail = "; ".join(errors) if errors else "no calibration runs have output yet"
        raise FileNotFoundError(f"No calibration run could be loaded ({detail}).")
    return pd.concat(frames, ignore_index=True)


def load_cached_per_run(repo_root: Path, name: str, runs: list = None):
    """Like load_per_run(), but reads pre-built per-run cache files
    (runs/{calib_run}/cache/{name}.parquet, written by
    report/preprocess/build_cache.py) instead of recomputing from raw
    outputs -- the expensive OMX/DBF/CSV parsing already happened once,
    when that run was curated (see tdmcalib's
    postprocess.build_report_cache()), not on every render. Tags each
    result with a 'calib_run' column and concatenates, same contract as
    load_per_run(). Raises if every available run's cache for `name` is
    missing -- run `tdmcalib rebuild-cache --run <id>` to (re)build it.
    The cache is committed (runs/{calib_run}/cache/), so a fresh clone can
    render every page without any run's raw outputs. `runs` replaces the
    default list (every available calibration run), e.g. with
    list_investigation_runs() on an investigation page."""
    import pandas as pd

    frames = []
    missing = []
    for calib_run in (list_available_runs(repo_root) if runs is None else runs):
        cache_path = run_results_dir(repo_root, calib_run) / "cache" / f"{name}.parquet"
        if not cache_path.is_file():
            missing.append(calib_run)
            continue
        df = pd.read_parquet(cache_path)
        df["calib_run"] = calib_run
        frames.append(df)
    if not frames:
        detail = f"missing for: {', '.join(missing)}" if missing else "no calibration runs have output yet"
        raise FileNotFoundError(
            f"No cached '{name}' dataset could be loaded ({detail}). Run "
            f"`python -m report.preprocess.build_cache --run <id>` (from the repo root) first."
        )
    return pd.concat(frames, ignore_index=True)


PER_RUN_DATA_DIR = "data/perrun"  # relative to report/; served at docs/report/data/perrun/


def write_per_run_json(repo_root: Path, page: str, name: str, df) -> None:
    """Write one JSON file per calibration run instead of embedding every run's
    rows in the page with ojs_define (which made 4-assignhwy.html >100 MB).
    report/data/perrun/{page}/{name}/{calib_run}.json holds that run's rows,
    column-oriented like ojs_define ({column: [values]}, NaN as null), so OJS
    loads only the selected run's file: see loadPerRun in the page. Old files
    for runs no longer in df are removed. The folder is gitignored (built on
    render) and copied into docs/ via _quarto.yml's resources."""
    import pandas as pd

    outs = [repo_root / "report" / PER_RUN_DATA_DIR / page / name]
    # Quarto copies resources into docs/ when a render starts, before this
    # runs, so also write the site copy directly: a page reading another
    # page's files (e.g. the step pages reading the scorecard's) sees this
    # render's data, not the last one's.
    if (repo_root / "docs" / "report").is_dir():
        outs.append(repo_root / "docs" / "report" / PER_RUN_DATA_DIR / page / name)
    for out in outs:
        out.mkdir(parents=True, exist_ok=True)
    out = outs[0]
    keep = set()
    for calib_run, g in df.groupby("calib_run", sort=False):
        g = g.reset_index(drop=True)
        cols = {}
        for c in g.columns:
            s = g[c]
            if pd.api.types.is_datetime64_any_dtype(s):
                s = s.astype(str)
            elif pd.api.types.is_float_dtype(s):
                s = s.where(np.isfinite(s))  # inf -> null, as JSON has no inf
            s = s.astype(object).where(s.notna(), None)
            cols[str(c)] = [v.item() if hasattr(v, "item") else v for v in s.tolist()]
        text = json.dumps(cols, allow_nan=False, separators=(",", ":"), default=str)
        for o in outs:
            (o / f"{calib_run}.json").write_text(text, encoding="utf8")
        keep.add(f"{calib_run}.json")
    for o in outs:
        for f in o.glob("*.json"):
            if f.name not in keep:
                f.unlink()


STATIC_DATA_DIR = "data/static"  # relative to report/; served at docs/report/data/static/


def write_static_geojson(repo_root: Path, page: str, name: str, gdf, decimals: int = 5) -> None:
    """Write run-independent geometry once to report/data/static/{page}/{name}.json
    (GeoJSON, EPSG:4326, coordinates rounded to `decimals` places, ~1 m at 5) for
    the page to fetch, instead of embedding it with ojs_define. Gitignored like
    data/perrun/; copied into docs/ via _quarto.yml's resources."""
    import shapely

    out = repo_root / "report" / STATIC_DATA_DIR / page / f"{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    g = gdf.to_crs(epsg=4326).copy()
    g["geometry"] = shapely.set_precision(g.geometry.values, 10 ** -decimals)
    out.write_text(g.to_json(drop_id=True), encoding="utf8")


def load_cached_global(repo_root: Path, name: str):
    """Like load_cached_per_run(), but for a calib_run-INdependent cache
    built once (runs/_global/cache/{name}.parquet, written by
    report/preprocess/build_cache.py's build_global()) and shared by every
    calibration run's report, rather than frozen into one run's own
    per-run cache -- see report/preprocess/assignhwy.py's load_ccs_base()
    for why this split exists (adding/fixing a CCS station takes effect
    for every run immediately, without rebuilding every run's cache).
    No 'calib_run' column/tagging, since the result isn't per-run."""
    import pandas as pd

    cache_path = repo_root / "runs" / "_global" / "cache" / f"{name}.parquet"
    if not cache_path.is_file():
        raise FileNotFoundError(
            f"No global cached '{name}' dataset found at {cache_path}. Run "
            f"`python -m report.preprocess.build_cache --run <id>` (from the repo root) first."
        )
    return pd.read_parquet(cache_path)


def plot_volume_diff(dfFiltered, varVehType, segShp):
    # Local imports: contextily/matplotlib are report-render-only
    # dependencies (the "reports" Jupyter kernel, not tdmcalib's own dev
    # venv) -- module-level imports here would make report/preprocess/'s
    # build_cache.py (which only needs this module's lightweight
    # run-discovery helpers, invoked from tdmcalib itself) require them too.
    import contextily as ctx
    import matplotlib.pyplot as plt

    dfFiltered["diff"] = round(dfFiltered["AWDT_Mod"] - dfFiltered["AWDT_Tgt"], 1)

    dfShp = segShp.merge(dfFiltered, on="SEGID")

    conditions = [
        (dfShp["diff"].lt(-10000)),
        (dfShp["diff"].ge(-10000) & dfShp["diff"].lt(-3000)),
        (dfShp["diff"].ge(-3000) & dfShp["diff"].lt(-1000)),
        (dfShp["diff"].ge(-1000) & dfShp["diff"].lt(1000)),
        (dfShp["diff"].ge(1000) & dfShp["diff"].lt(3000)),
        (dfShp["diff"].ge(3000) & dfShp["diff"].le(10000)),
        (dfShp["diff"].gt(10000)),
    ]
    choices = [2.4, 2, 1.7, 1.7, 1.7, 2, 2.4]
    dfShp["lw"] = np.select(conditions, choices)
    dfShp["lwf"] = np.where(
        dfShp["FTCLASS"] == "Freeway", dfShp["lw"], dfShp["lw"] - 1.6
    )

    # Create the figure and axis
    fig, ax = plt.subplots(figsize=(6, 12), dpi=300)

    # Check and set CRS if necessary
    if dfShp.crs is None:
        # Assuming your original df is in EPSG:4326 (WGS84)
        dfShp.set_crs(epsg=26912, inplace=True)

    # Check if we need to reproject to Web Mercator
    if dfShp.crs.to_string() != "EPSG:3857":
        dfShp = dfShp.to_crs(epsg=3857)

    bin1 = [-15000, -7500, -2500, 0, 2500, 7500, 15000]
    bin2 = [-5000, -1500, -500, 0, 500, 1500, 5000]

    if varVehType == "All":
        bin = bin1
        titleName = "All Vehicles"
    elif varVehType == "PCLT":
        bin = bin2
        titleName = "Cars + Light CV"
    elif varVehType == "MD":
        bin = bin2
        titleName = "Medium CV"
    elif varVehType == "HV":
        bin = bin2
        titleName = "Heavy CV"
    elif varVehType == "MDHV":
        bin = bin2
        titleName = "Medium + Heavy CV"
    else:
        bin = bin2
        titleName = varVehType

    # Plot your geospatial df
    dfShp.plot(
        column="diff",
        cmap="RdBu_r",
        scheme="userdefined",
        legend=True,
        classification_kwds=dict(bins=bin),
        linewidth=dfShp["lwf"],
        ax=ax,
        antialiased=True,
    )

    # Add basemap using contextily with OpenStreetMap
    ctx.add_basemap(ax, source=ctx.providers.CartoDB.PositronNoLabels, alpha=1)

    # Adjust the margins and axis
    ax.margins(0.1)
    ax.axis("off")

    # Adjust the x-axis limits to cut off the right side of the map
    xlim = ax.get_xlim()  # Get current x-axis limits
    cutoff_value = (
        xlim[1] - 65000
    )  # Define how much you want to cut off (adjust value as needed)
    ax.set_xlim(xlim[0], cutoff_value)  # Set new x-axis limits

    # Adjust legend size
    leg = ax.get_legend()  # Get the current legend
    leg.set_bbox_to_anchor((1, 1))  # Move the legend outside the plot area if necessary
    leg.set_title("Difference Scale", prop={"size": 12})  # Adjust the title size
    for text in leg.get_texts():
        text.set_fontsize(12)  # Adjust the size of the legend text

    # Set the title using the varVehType variable
    ax.set_title(f"Volume Diff.: {titleName}", loc="center", fontsize=14, pad=20)

    # Show the plot
    # plt.rcParams["figure.figsize"]=6,12
    plt.tight_layout()
    plt.savefig(
        f"_pictures/vol-diff-{varVehType}.png",
        dpi=300,
        bbox_inches="tight",
        pad_inches=0.05,
    )
    plt.close(fig)


# ---------------------------------------------------------------------------
# "How the scorecard rates ..." notes on the step pages, written from
# data/scorecard_tolerances.yaml so a page's text and limits never drift from
# the limits the scorecard actually uses. Print with `#| output: asis`.
# ---------------------------------------------------------------------------

_MEASURE_TEXT = {
    "pct_diff": "the percent difference from the target",
    "share_pts": "the difference in shares, in percentage points",
    "abs_diff": "the difference from the target in its own units",
    "value": "its own value (lower is better)",
    "value_min": "its own value (higher is better)",
}


def _fmt_num(v):
    return f"{v:g}"


def _fmt_limit(measure, v, unit=""):
    if v is None:
        return "–"
    if measure == "pct_diff":
        return f"±{_fmt_num(round(v * 100, 2))}%"
    if measure == "share_pts":
        return f"±{_fmt_num(v)} pts"
    if measure == "abs_diff":
        return f"±{_fmt_num(v)}{(' ' + unit) if unit else ''}"
    if measure == "value":
        return f"≤ {_fmt_num(v)}" if v < 0.01 else f"≤ {_fmt_num(round(v * 100, 2))}%"
    if measure == "value_min":
        return f"≥ {_fmt_num(round(v * 100, 2))}%"
    return _fmt_num(v)


def _fmt_off(measure, watch, unit=""):
    w = _fmt_limit(measure, watch, unit)
    if measure in ("value", "value_min"):
        return ("above " if measure == "value" else "below ") + w.lstrip("≤≥ ")
    return f"beyond {w}"


def _md_cell(text):
    return str(text).replace("|", "/").replace("\n", " ")


def rating_note(repo_root, keys, subject, extra=""):
    """Markdown for one section: a paragraph on what each of `keys` is rated
    on, which groups aren't rated and why, then a table of Good / Watch / Off
    limits by group with each limit's source. Wrapped in a .wf-tdm-secchk-note div
    (data-keys = the keys joined by "-") that sectionChecks() on the page
    moves inside its collapsible box."""
    import yaml
    tol = yaml.safe_load((Path(repo_root) / "data" / "scorecard_tolerances.yaml").read_text(encoding="utf-8"))
    sentences, rows = [], []
    for key in keys:
        t = tol[key]
        name = t.get("output") or t.get("indicator") or key
        lvl = f"Level {t.get('level', 2)}, {t.get('label', 'check')}"
        if t.get("not_available"):
            sentences.append(f"*{name}* ({lvl}) is not available yet: {t['not_available']['why']}")
            continue
        measure = t.get("measure", "pct_diff")
        sentences.append(f"*{name}* is compared with {t.get('compared_with', 'its target')} ({lvl}) and rated on "
                         f"{_MEASURE_TEXT.get(measure, measure)}.")
        if t.get("min_n"):
            sentences.append(f"A group with fewer than {t['min_n']:,} observations is shown as *n too small*, not rated.")
        for grp, why in (t.get("not_rated") or {}).items():
            sentences.append(f"{grp} is not rated: {why.rstrip('.')}.")
        unit = "trips/HH" if key.startswith("trip_rates") else ""
        by_group = t.get("by_group") or {}
        if t.get("good_bands"):
            bands = ", ".join(f"{_fmt_limit('pct_diff', lim)} from {lo:,}" for lo, lim in t["good_bands"])
            rows.append((name, "Each group, by its observed volume", f"{bands}",
                         f"Good + {_fmt_num(round(t.get('watch_margin', 0) * 100, 2))} pts", "beyond Watch", t.get("source", "")))
        else:
            rows.append((name, "All other groups" if by_group else "All groups",
                         _fmt_limit(measure, t.get("good"), unit), _fmt_limit(measure, t.get("watch"), unit),
                         _fmt_off(measure, t.get("watch"), unit), t.get("source", "")))
        for grp, g in by_group.items():
            m = g.get("measure", measure)
            rows.append(("", grp, _fmt_limit(m, g.get("good"), unit), _fmt_limit(m, g.get("watch"), unit),
                         _fmt_off(m, g.get("watch"), unit), g.get("source", t.get("source", ""))))
    out = [f'::: {{.wf-tdm-secchk-note data-keys="{"-".join(keys)}"}}', "", f"**How the scorecard rates {subject}.** " + " ".join(sentences)
           + (" " + extra if extra else "")
           + " **Good** is the preferred target and **Watch** the acceptable limit; past Watch a group is **Off**:"
           " adjust the model, or document why it misses. Most limits are guidelines, not standards."]
    if rows:
        out += ["", f'::: {{.callout-note collapse="true" appearance="simple" title="Limits for {subject}, by group, and where they come from"}}', "",
                "| Check | Group | Good | Watch | Off | Where the limit comes from |", "|---|---|--:|--:|--:|---|"]
        out += ["| " + " | ".join(_md_cell(c) for c in r) + " |" for r in rows]
        out += ["", ": Kept in `data/scorecard_tolerances.yaml`. {.striped .wf-tdm-sc-limits}", "", ":::"]
    out += ["", ":::"]
    return "\n".join(out) + "\n"
