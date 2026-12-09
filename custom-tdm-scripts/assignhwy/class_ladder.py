"""I01.05: class ladder for the MD and EV final assignments.

Which part of the multiclass final assignment first stops MD or EV from converging?
Each step reruns I01.04's last MD and EV round (its starting network, with the HOT tolls
and ramp penalties it settled on, held fixed) with the demand merged into fewer classes,
then adds one ingredient back:

    1  one class, travel time only            (AOC_Auto 0, RampPenWeight 0)
    2  one class, + distance cost             (RampPenWeight 0)
    3  one class, + ramp penalties
    4  work, personal, and external classes on their own values of time; trucks in
       the external class at their PCE; no HOV / HOT lanes
    5  + the HOV, HOT, and toll classes, with their lane exclusions and tolls
    6  + light trucks on their own cost
    7  + medium and heavy trucks: every stock class (I01.04's setup)
    7a step 7 with every county truck cost factor 1 (the *_FwyTruckCostFac and
       *_NonFwyTruckCostFac that multiply the medium and heavy truck costs)
    7b step 7 with no truck speed penalty (TrkSpdRedux_MD / _HV 0, trucks at auto speed)
    7c step 7 with each county's freeway and non-freeway truck cost factors both set to
       their average (read from tdm/'s GeneralParameters.block, which the reruns read):
       keeps the county level, drops the freeway vs non-freeway contrast

Step 7's true gap was 8.1 times Cube's gap in MD (steps 1-6: 1.2-1.5); 7a and 7b look for
which medium and heavy truck cost term does it. 7a cleared it; 7c tests whether the cause is
the factors' freeway vs non-freeway contrast (trucks trading between freeways and arterials,
which the step size's volume-weighted average cost does not see).

Every step loads the same total PCE demand, so congestion is the same. Everything else
is I01.04's: generalized-cost step size, tolls and ramp penalties fixed, trucks on the
autos' congested time, gap target 0.0001, at most 100 iterations. The demand merge is
the block's AsgnClassStep_FinAsgn switch (_build_from_tdm.py, change 6); the reruns and
the true gap are src/tdmcalib/gap_check.py's rerun() and check(), in work folders under
tdm/Scenarios/I01.05/ (I01.04's folder is only read).

Writes, after each step, to investigations/I01-final-assignment/I01.05/:
    class_ladder_steps.csv       one row per step and period: how it ended, Cube's gap,
                                 the true gap, Cube's gap formula on the generalized cost
    class_ladder_iterations.csv  Cube's per-iteration step size and gap
    class_ladder_meta.json       commits, base folder, block hash, start / finish times

    .venv/Scripts/python.exe custom-tdm-scripts/assignhwy/class_ladder.py [--steps 1-7] [--periods MD,EV]
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
from tdmcalib import config as cfg  # noqa: E402
from tdmcalib import gap_check  # noqa: E402

BASE = "I01.04"
RUN = "I01.05"
BLOCK = REPO / "custom-tdm-scripts" / "assignhwy" / "4pd_mainbody_managedlanes_ConsistentCost.block"
OUT = REPO / "investigations" / "I01-final-assignment" / RUN
MAXITERS = 50  # 100 (I01.04's) for step 1 MD only, run before the cap was lowered
# Cube Cluster processes per assignment iteration (gap_check: DistributeIntrastep, CoresAvailable);
# steps 1 MD, 1 EV, and the first step 2 MD attempt ran on 1, before gap_check distributed them
PROCESSES_BEFORE = 1

STEPS = {
    1: ("One class, travel time only", {"AOC_Auto": 0, "RampPenWeight": 0}),
    2: ("One class, + distance cost", {"RampPenWeight": 0}),
    3: ("One class, + ramp penalties", {}),
    4: ("Work, personal, external (trucks as PCE); no HOV / HOT lanes", {}),
    5: ("+ HOV, HOT, and toll classes", {}),
    6: ("+ light trucks", {}),
    7: ("+ medium and heavy trucks (every stock class, I01.04)", {}),
    "7a": ("Step 7, county truck cost factors 1",
           {f"{c}_{f}TruckCostFac": 1 for c in ("BE", "DA", "SL", "UT", "WE") for f in ("Fwy", "NonFwy")}),
    "7b": ("Step 7, no truck speed penalty", {"TrkSpdRedux_MD": 0, "TrkSpdRedux_HV": 0}),
    "7c": ("Step 7, county truck cost factors fwy = non-fwy (their average)", None),  # _county_avg()
}
COUNTIES = ("BE", "DA", "SL", "UT", "WE")


def _county_avg() -> dict:
    """7c: each county's *_FwyTruckCostFac and *_NonFwyTruckCostFac set to their average, from
    the GeneralParameters.block gap_check's reruns READ (tdm/'s checkout)."""
    text = (REPO / "tdm" / "1_Inputs" / "0_GlobalData" / "GeneralParameters.block").read_text()
    val = {m.group(1): float(m.group(2))
           for m in re.finditer(r"^\s*(\w+_(?:Fwy|NonFwy)TruckCostFac)\s*=\s*([\d.]+)", text, re.M)}
    out = {}
    for c in COUNTIES:
        avg = round((val[f"{c}_FwyTruckCostFac"] + val[f"{c}_NonFwyTruckCostFac"]) / 2, 6)
        out[f"{c}_FwyTruckCostFac"] = out[f"{c}_NonFwyTruckCostFac"] = avg
    return out
STEP_FIELDS = ["step", "label", "period", "max_iterations", "processes", "iterations", "ended", "first_step0_iter", "cube_gap",
               "cube_gap_min", "true_gap", "cube_gencost_gap", "tstt", "minutes"]
ITER_FIELDS = ["step", "period", "iteration", "lambda", "balance", "rgap"]


def _steps(s: str) -> list:
    out = []
    for part in s.split(","):
        a, _, b = part.partition("-")
        if not a.isdigit():  # a variant, e.g. 7a
            out.append(a)
            continue
        out += list(range(int(a), int(b or a) + 1))
    return out


def _git(*args, cwd=REPO) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True).stdout.strip()


def _conv(work: Path, period: str) -> list:
    """Cube's per-iteration step size and gap (the block's per-round history; AsgnOL 0 in a rerun)."""
    rows = []
    for line in (work / f"_Convergence - {period} - outer 0.csv").read_text().splitlines():
        f = [x.strip() for x in line.split(",")]
        if len(f) >= 4 and f[0]:
            rows.append({"iteration": int(float(f[0])), "lambda": float(f[1] or 0),
                         "balance": int(float(f[2] or 0)), "rgap": float(f[3])})
    return rows


def _ended(conv: list) -> str:
    last = conv[-1]
    if last["balance"] == 1:
        return "target met"
    if last["iteration"] >= MAXITERS:
        return "iteration limit"
    if last["lambda"] == 0:
        return "step size 0"
    return "other"


def _write(path: Path, fields: list, rows: list):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--steps", default="1-7")
    ap.add_argument("--periods", default="MD,EV")
    ap.add_argument("--append", action="store_true",
                    help="keep the rows already in the output CSVs (resume a ladder)")
    a = ap.parse_args()
    steps, periods = _steps(a.steps), a.periods.split(",")

    voyager = cfg.load_framework_config(REPO).get("_local", {}).get("Voyager_EXE")
    if not voyager:
        sys.exit("Voyager_EXE is not set (config/local.yaml)")
    scen = REPO / "tdm" / "Scenarios" / BASE
    for p in periods:
        if not (scen / "Temp" / "5_AssignHwy" / f"tmp_{p}.net").is_file():
            sys.exit(f"{BASE} has no {p} final assignment network")
    work_root = REPO / "tdm" / "Scenarios" / RUN
    cores = re.search(r"^\s*CoresAvailable\s*=\s*(\d+)", (scen / "_ControlCenter.block").read_text(errors="ignore"), re.M)
    processes = int(cores.group(1)) if cores else None
    OUT.mkdir(parents=True, exist_ok=True)

    meta = {"run": RUN, "base_folder": f"tdm/Scenarios/{BASE}", "steps": steps, "periods": periods,
            "max_iterations": MAXITERS, "repo_commit": _git("rev-parse", "HEAD"),
            "repo_dirty_files": _git("status", "--porcelain").splitlines(),
            "tdm_commit": _git("rev-parse", "HEAD", cwd=REPO / "tdm"),
            "block_sha256": hashlib.sha256(BLOCK.read_bytes()).hexdigest(),
            "started_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "finished_at": None}
    step_rows, iter_rows = [], []
    if a.append:
        for path, rows in ((OUT / "class_ladder_steps.csv", step_rows), (OUT / "class_ladder_iterations.csv", iter_rows)):
            if path.is_file():
                with open(path, newline="") as f:
                    rows += list(csv.DictReader(f))
        for r in step_rows:
            r.setdefault("processes", PROCESSES_BEFORE)
        old = OUT / "class_ladder_meta.json"
        if old.is_file():
            meta["earlier"] = json.loads(old.read_text())

    def save():
        _write(OUT / "class_ladder_steps.csv", STEP_FIELDS, step_rows)
        _write(OUT / "class_ladder_iterations.csv", ITER_FIELDS, iter_rows)
        (OUT / "class_ladder_meta.json").write_text(json.dumps(meta, indent=2) + "\n")

    for s in steps:
        label, extra = STEPS[s]
        if extra is None:  # 7c
            extra = _county_avg()
            print(f"  7c factors: {extra}", flush=True)
        params = {"AsgnClassStep_FinAsgn": int(str(s)[0]), **extra}  # 7a / 7b / 7c: class step 7
        for p in periods:
            t0 = time.time()
            work = work_root / f"step{s}_{p}"
            shutil.rmtree(work, ignore_errors=True)  # a fresh rerun: check() would reuse an old gap check
            print(f"[{dt.datetime.now():%H:%M}] step {s} {p}: {label}", flush=True)
            net = gap_check.rerun(scen, p, REPO, voyager, work, MAXITERS, params=params)
            conv = _conv(work, p)
            r = gap_check.check(scen, p, REPO, voyager, keep=work / "gapcheck", net=net, params=params)
            step0 = next((c["iteration"] for c in conv if c["lambda"] == 0), None)
            row = {"step": s, "label": label, "period": p, "max_iterations": MAXITERS, "processes": processes,
                   "iterations": conv[-1]["iteration"],
                   "ended": _ended(conv), "first_step0_iter": step0, "cube_gap": conv[-1]["rgap"],
                   "cube_gap_min": min(c["rgap"] for c in conv), "true_gap": r["gap"],
                   "cube_gencost_gap": r["cube_gencost"], "tstt": r["tstt"],
                   "minutes": round((time.time() - t0) / 60, 1)}
            step_rows.append(row)
            iter_rows += [{"step": s, "period": p, **c} for c in conv]
            save()
            print(f"    {row['ended']} after {row['iterations']} iterations; Cube gap {row['cube_gap']:.7f}, "
                  f"true gap {row['true_gap']:.7f} ({row['minutes']} min)", flush=True)
    meta["finished_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    save()


if __name__ == "__main__":
    main()
