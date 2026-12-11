"""Sensitivity test results: each scenario's metrics, its change from what it
is compared with, and a rating against the response its YAML expected
(Practice Guide 3.6).

A scenario is compared with its compare_to scenario, or else with the set's
base calibration run itself. Metrics are read from curated outputs
(runs/<id>/_staging/ for the base run, scenarios/<set>/<scenario>/_staging/
for a scenario; both gitignored), so summarize() needs them on this machine.
What it computes is kept small and committed, so the report needs no model
output:

  scenarios/<set>/sensitivity_metrics.csv  one row per run (base and each
                                           scenario) and metric: its value
  scenarios/<set>/sensitivity_results.csv  one row per scenario and expected
                                           metric: values, change, rating

A metric this module doesn't compute yet (a corridor or district metric,
which needs the changed links/lines/TAZs) is listed with rating
"not measured".

Rating (Practice Guide 3.6, rule 2): Good inside the stated range, Watch in
the expected direction but outside the range, Off in the wrong direction (no
change at all counts as wrong). A metric with a direction but no range is
Good in that direction, else Off.
"""

import csv
import io
from pathlib import Path

import pandas as pd

from tdmcalib import config as cfg
from tdmcalib import scenarios as scen

METRICS_FILE = "sensitivity_metrics.csv"
RESULTS_FILE = "sensitivity_results.csv"

# metric -> (label, unit of its value, how its change is measured)
#   pct: percent change in the value
#   pp:  change in percentage points (a share)
#   diff_pct: the value is a pair (a, b); change is pct change of a minus pct change of b
METRICS = {
    "vmt_region": ("Daily VMT, roads with a segment ID (no centroid connectors)", "VMT", "pct"),
    "vmt_peak_vs_offpeak": ("Peak (AM + PM) VMT change minus off-peak (MD + EV)", "VMT", "diff_pct"),
    "transit_share": ("Transit share of person trips", "%", "pct"),
    "walk_bike_share": ("Walk and bike share of person trips", "%", "pct"),
    "transit_boardings": ("Daily linked transit trips, all modes", "trips", "pct"),
    "transit_trips_bus_vs_rail": ("Bus linked-trip change minus rail (LRT + CRT)", "trips", "diff_pct"),
    "managed_lane_volume": ("HOT/managed lane daily VMT (volume x length)", "VMT", "pct"),
    "parallel_gp_volume": ("General-purpose freeway daily VMT on segments with HOT lanes", "VMT", "pct"),
    "hbw_trips": ("Daily home-based work trips", "trips", "pct"),
}

_BUS = ("Local Bus", "Core Bus", "Bus-Rapid Transit", "Express Bus")
_RAIL = ("Light-Rail Transit", "Commuter-Rail Transit")


# ---- reading curated outputs --------------------------------------------------

def _region_shares(staging: Path) -> pd.DataFrame:
    """_RegionShares_Pk/Ok.csv summed: rows by category label, columns
    HBW/HBC/HBO/NHB/HBSch/TOT trips. The files pad labels with spaces, use
    "-" for not applicable, and end in a free-text footer."""
    total = None
    for period in ("Pk", "Ok"):
        text = (staging / f"_RegionShares_{period}.csv").read_text(encoding="utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        header = [h.strip() for h in rows[0]]
        trip_cols = [i for i, h in enumerate(header) if h.endswith("trip")]
        recs = {}
        for r in rows[1:]:
            if len(r) <= max(trip_cols) or not r[0].strip():
                continue
            label = r[0].strip()
            label = label.split(") ", 1)[1] if ") " in label[:4] else label
            if label in recs:  # sub-rows repeat ("GP use", "Walk"); keep the first (the parent level's)
                continue
            vals = {}
            for i in trip_cols:
                v = r[i].strip()
                vals[header[i][:-4]] = float(v) if v not in ("", "-") else 0.0
            recs[label] = vals
        df = pd.DataFrame.from_dict(recs, orient="index")
        total = df if total is None else total.add(df, fill_value=0)
    return total


def _transit_mode_trips(shares: pd.DataFrame, names) -> float:
    return float(sum(shares.loc[i, "TOT"] for i in shares.index if i.split(" (")[0] in names))


def compute_metrics(staging: Path) -> dict:
    """Every metric in METRICS this module can read from one run's curated
    outputs. diff_pct metrics are returned as two entries, <metric>__a and
    <metric>__b (the values whose percent changes are differenced)."""
    staging = Path(staging)
    out = {}

    seg = pd.read_csv(staging / "_Summary_SEGID.csv")
    seg = seg[seg["DIRECTION"] == "Both"]
    out["vmt_region"] = float(seg["DY_VMT"].sum())
    out["vmt_peak_vs_offpeak__a"] = float(seg["AM_VMT"].sum() + seg["PM_VMT"].sum())
    out["vmt_peak_vs_offpeak__b"] = float(seg["MD_VMT"].sum() + seg["EV_VMT"].sum())

    det = pd.read_csv(staging / "_Summary_SEGID_Detailed.csv")
    det = det[det["DIRECTION"] == "Both"]
    managed = det[det["FUNCGROUP"] == "Managed"]
    out["managed_lane_volume"] = float(managed["DY_VMT"].sum())
    out["parallel_gp_volume"] = float(
        det[(det["FUNCGROUP"] == "Freeway") & det["SEGID"].isin(managed["SEGID"])]["DY_VMT"].sum()
    )

    sh = _region_shares(staging)
    total = sh.loc["Total Trips", "TOT"]
    out["transit_share"] = 100 * sh.loc["Transit", "TOT"] / total
    out["walk_bike_share"] = 100 * sh.loc["Non-Motorized", "TOT"] / total
    out["transit_boardings"] = float(sh.loc["Transit", "TOT"])
    out["transit_trips_bus_vs_rail__a"] = _transit_mode_trips(sh, _BUS)
    out["transit_trips_bus_vs_rail__b"] = _transit_mode_trips(sh, _RAIL)
    out["hbw_trips"] = float(sh.loc["Total Trips", "HBW"])
    return out


# ---- comparing and rating -----------------------------------------------------

def _pct(new: float, old: float) -> float:
    return 100 * (new - old) / old if old else float("nan")


def change(metric: str, scenario: dict, base: dict):
    """(scenario value, base value, change in percent) for one metric, or
    None if either side lacks it. diff_pct metrics give the difference of
    the two percent changes (percentage points) and no single value."""
    kind = METRICS[metric][2]
    if kind == "diff_pct":
        keys = (f"{metric}__a", f"{metric}__b")
        if not all(k in scenario and k in base for k in keys):
            return None
        return None, None, _pct(scenario[keys[0]], base[keys[0]]) - _pct(scenario[keys[1]], base[keys[1]])
    if metric not in scenario or metric not in base:
        return None
    return scenario[metric], base[metric], _pct(scenario[metric], base[metric])


def rate(expected: dict, pct_change: float) -> tuple:
    """(measured value, rating) for one expected response."""
    measure = expected.get("measure", "pct_change")
    value = pct_change
    if measure == "elasticity":
        value = pct_change / expected["input_pct_change"]
    direction = expected.get("direction")
    rng = expected.get("range")
    right = {"up": pct_change > 0, "down": pct_change < 0}.get(direction, True)
    if not right:
        return value, "Off"
    if rng:
        lo, hi = sorted(rng)
        return value, "Good" if lo <= value <= hi else "Watch"
    return value, "Good"


# ---- the set ------------------------------------------------------------------

def _staging_of_run(repo_root: Path, run_id: str, framework: dict) -> Path:
    return Path(repo_root) / "runs" / run_id / framework["outputs"].get("staging_dir", "_staging")


def _staging_of_scenario(repo_root: Path, set_id: str, scenario_id: str, framework: dict) -> Path:
    return scen.results_dir(repo_root, set_id, scenario_id) / framework["outputs"].get("staging_dir", "_staging")


def _succeeded(run_dir: Path) -> bool:
    from tdmcalib import metadata as md
    rid = md._latest_run_id(run_dir) if run_dir.is_dir() else None
    return bool(rid) and md.read(run_dir, run_id=rid).get("status") == "success"


def summarize(repo_root: Path, set_id: str) -> dict:
    """Compute and write the set's metrics and results files. Keeps a run's
    previously written metrics when its curated outputs are no longer on
    this machine. Returns {"metrics": path, "results": path, "missing": [...]}."""
    repo_root = Path(repo_root)
    framework = cfg.load_framework_config(repo_root)
    s = scen.load_set(repo_root, set_id)
    out_dir = scen.results_dir(repo_root, set_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = out_dir / METRICS_FILE

    kept = {}
    if metrics_path.is_file():
        old = pd.read_csv(metrics_path)
        for run, g in old.groupby("run"):
            kept[run] = dict(zip(g["metric"], g["value"]))

    values, missing = {}, []
    base_run = s["base_run"]
    staging = _staging_of_run(repo_root, base_run, framework)
    if staging.is_dir():
        values[base_run] = compute_metrics(staging)
    elif base_run in kept:
        values[base_run] = kept[base_run]
    else:
        missing.append(base_run)

    scenarios = {sid: scen.load_scenario(repo_root, set_id, sid) for sid in scen.list_scenario_ids(repo_root, set_id)}
    for sid in scenarios:
        run_dir = scen.results_dir(repo_root, set_id, sid)
        staging = _staging_of_scenario(repo_root, set_id, sid, framework)
        if _succeeded(run_dir) and staging.is_dir():
            values[sid] = compute_metrics(staging)
        elif sid in kept:
            values[sid] = kept[sid]

    pd.DataFrame(
        [{"run": r, "metric": m, "value": v} for r, ms in values.items() for m, v in sorted(ms.items())]
    ).to_csv(metrics_path, index=False, float_format="%.6g")

    rows = []
    for sid, sc in scenarios.items():
        if sc.get("kind") != "sensitivity":
            continue
        compare_to = sc.get("compare_to") or base_run
        for e in sc.get("expected") or []:
            m = e["metric"]
            row = {"scenario": sid, "compared_with": compare_to, "metric": m, "scope": e.get("scope", ""),
                   "direction": e.get("direction", ""), "measure": e.get("measure", "pct_change"),
                   "range_low": (sorted(e["range"])[0] if e.get("range") else None),
                   "range_high": (sorted(e["range"])[1] if e.get("range") else None),
                   "input_pct_change": e.get("input_pct_change"),
                   "scenario_value": None, "base_value": None, "pct_change": None, "measured": None,
                   "rating": ""}
            if m not in METRICS:
                row["rating"] = "not measured"
            elif sid not in values:
                row["rating"] = "not run"
            elif compare_to not in values:
                row["rating"] = "no base"
            else:
                c = change(m, values[sid], values[compare_to])
                if e.get("measure") == "elasticity" and not e.get("input_pct_change"):
                    c = None  # the input's change comes from the inputs (e.g. lane-miles), not computed yet
                if c is None:
                    row["rating"] = "not measured"
                else:
                    row["scenario_value"], row["base_value"], row["pct_change"] = c
                    row["measured"], row["rating"] = rate(e, c[2])
            rows.append(row)
    results_path = out_dir / RESULTS_FILE
    pd.DataFrame(rows).to_csv(results_path, index=False, float_format="%.6g")
    return {"metrics": metrics_path, "results": results_path, "missing": missing}
