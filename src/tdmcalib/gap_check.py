"""Independent relative gap of a finished final highway assignment.

Cube reports a relative gap each iteration, but in the stock setup it measures it on
travel time while every class builds paths on its own generalized cost, and its value
can fall 100-fold on a 2% step (custom-tdm-scripts/assignhwy/README.md, "What the gap is
telling us"). This computes the user-equilibrium gap directly, at the volumes the
assignment ended with:

    gap = sum_k [ sum_a c_ka * v_ka  -  sum_a c_ka * aon_ka ] / sum_k sum_a c_ka * v_ka

over every class k and link a, where c_ka is class k's generalized cost (minutes) on
link a at the final congested times, v_ka the final class volume, and aon_ka the class's
all-or-nothing volume on its cheapest paths at those same costs. Turn penalties are only
prohibitions (-1), so path costs are sums of link costs.

The cheapest paths come from Cube itself, with the assignment's own block
(custom-tdm-scripts/assignhwy/4pd_mainbody_managedlanes_ConsistentCost.block) so paths,
lane exclusions, and cost terms are exactly the run's: a copy of the block, written to a
work folder, runs one iteration (an all-or-nothing load) with every class cost set from
the loaded network's final congested time (TIME_1) and applied tolls and ramp penalties
(LW_TPEN_1, LW_RPEN_1), and writes its files to the work folder, not the run's. Truck
terms follow the run's own AsgnFreezeTrk_FinAsgn: frozen at the feedback-loop values
(as the run used them), or recomputed from the final speed (stock).

For a stock run (prices recalculated every iteration) the tolls and ramp penalties are
the ones its last iteration used, not ones recomputed from the final volumes.
"""
import re
import tempfile
from pathlib import Path

from tdmcalib.network_utils import _run_voyager_script

PERIODS = {"AM": 1, "MD": 2, "PM": 3, "EV": 4}
MATS = {"AM": "am3hr", "MD": "md6hr", "PM": "pm3hr", "EV": "ev12hr"}

# class (volume set) -> the path cost it is loaded on (PATHLOAD statements in the block)
CLASS_COST = {
    **{k: "COST_Auto_Wrk" for k in (1, 2, 3)},
    **{k: "COST_Auto_Wrk_tol" for k in (4, 5)},
    **{k: "COST_Auto_Per" for k in (6, 7, 8, 11, 12, 13, 16, 17, 18, 21, 22)},
    **{k: "COST_Auto_Per_tol" for k in (9, 10, 14, 15, 19, 20)},
    **{k: "COST_Auto_Ext" for k in (23, 24, 25)},
    26: "COST_Truck_LT",
    **{k: "COST_Truck_MD" for k in (27, 29)},
    **{k: "COST_Truck_HV" for k in (28, 30)},
}
COSTS = sorted(set(CLASS_COST.values()))
# short copies of the costs (Cube network fields are at most 13 characters)
GC = {c: f"GC{i}" for i, c in enumerate(COSTS, 1)}

# final-time cost override, placed at the end of LINKREAD's ITERATION=0 block (after the
# county truck factors and the frozen starting values are set)
_OVERRIDE = """
                ;GAP CHECK: every class cost at the assignment's final congested time and applied
                ;tolls / ramp penalties (same formulas as ILOOP's per-iteration update)
                lw.Time_Auto = li.GAPTIME
                lw.Spd_Auto  = li.DISTANCE * 60 / MAX(0.0001, li.GAPTIME)
                lw.TPen = li.GAPTPEN
                lw.RPen = li.GAPRPEN
                lw.TrkSpd_MD = MAX(@TrkSpdMin_MD@, (lw.Spd_Auto - @TrkSpdRedux_MD@))
                lw.TrkSpd_HV = MAX(@TrkSpdMin_HV@, (lw.Spd_Auto - @TrkSpdRedux_HV@))
                lw.TrkTime_MD = li.DISTANCE * 60 / lw.TrkSpd_MD
                lw.TrkTime_HV = li.DISTANCE * 60 / lw.TrkSpd_HV
                lw.TrkPen_MD = MAX(0, lw.TrkTime_MD - lw.Time_Auto)
                lw.TrkPen_HV = MAX(0, lw.TrkTime_HV - lw.Time_Auto)
{costs}
{copies}
"""


def _block(src: str, work: Path) -> str:
    """The assignment block in gap-check form."""
    b = src.replace("MAXITERS    = @AsgnMaxIters_FinAsgn@", "MAXITERS    = 1")
    assert "MAXITERS    = 1" in b
    # the cost formulas of ILOOP's per-iteration update, from the auto costs to the truck endif
    start = b.index("lw.COST_Auto_Wrk      =  lw.Time_Auto")
    start = b.rindex("\n", 0, start) + 1
    end = b.index("                    endif\n", b.index("if (@AsgnFreezeTrk_FinAsgn@=1)", start)) + len("                    endif\n")
    costs = b[start:end]
    # the county factors are already set in LINKREAD; keep them, drop their recomputation
    c0 = costs.index("                    ;County truck route-choice calibration factors")
    c1 = costs.index("                    lw.COST_Truck_LT")
    costs = costs[:c0] + costs[c1:]
    marker = "            endif  ;ITERATION=0"
    assert b.count(marker) == 1
    copies = "\n".join(f"                lw.{GC[c]} = lw.{c}" for c in COSTS)
    b = b.replace(marker, _OVERRIDE.format(costs=costs, copies=copies) + marker)
    # every file the block writes goes to the work folder
    b = re.sub(r"PRINT FILE='@ScenarioDir@\\Temp\\5_AssignHwy\\", lambda m: f"PRINT FILE='{work}\\", b)
    assert "PRINT FILE='@ScenarioDir@" not in b
    return b


def _params(scen: Path, repo: Path, period: str) -> str:
    """The parameter files the 02 script reads, and the values it sets before READing the block."""
    return (
        f"READ FILE = '{scen}\\_ControlCenter.block'\n"
        f"READ FILE = '{repo}\\custom-tdm-scripts\\CustomGeneralParameters.block'\n"
        f"READ FILE = '{repo}\\tdm\\1_Inputs\\0_GlobalData\\GeneralParameters.block'\n"
        f"READ FILE = '{scen}\\_GeneralParametersOverrides.block'\n"
        f"ModelDir = '{repo}\\tdm\\'\n"
        f"ScenarioDir = '{scen}\\'\n"
        f"PrdTag = '{period}'\n"
        f"AsgnGenCostPrd = AsgnGenCost_FinAsgn_{period}\n"
        "RelGapCriteria = RGAPCriteria_FinAsgn\n"
        "AsgnOL = 0\n"
        "ScenarioY = ';'\nScenarioN = ' '\nSGRPY = ';'\nSGRPN = ' '\n"
    )


def _settings(params: dict = None) -> str:
    """Parameter values set after the parameter files, e.g. {"AsgnClassStep_FinAsgn": 2}
    (custom-tdm-scripts/assignhwy/class_ladder.py)."""
    return "".join(f"{k} = {v}\n" for k, v in (params or {}).items())


def _highway(scen: Path, repo: Path, period: str, neti: Path, neto: Path, include: str, block: Path) -> str:
    return (
        f"\nRUN PGM=HIGHWAY  MSG='Gap check {period}'\n"
        f"    FILEI NETI     = '{neti}'\n"
        f"          TURNPENI = '{scen}\\0_InputProcessing\\turnpenalties.txt'\n"
        f"          MATI[1]  = '{scen}\\5_AssignHwy\\1_ODTables\\pa_{MATS[period]}_managed.mtx'\n"
        f"          MATI[2]  = '{scen}\\5_AssignHwy\\1_ODTables\\ap_{MATS[period]}_managed.mtx'\n"
        f"          LOOKUPI[1] = '{repo}\\tdm\\1_Inputs\\0_GlobalData\\5_Assignment\\MM_Ramp_Penalty_Lookup.csv'\n"
        f"          LOOKUPI[2] = '{scen}\\0_InputProcessing\\RampGP_Connection.csv'\n"
        f"          LOOKUPI[3] = '{repo}\\tdm\\1_Inputs\\0_GlobalData\\5_Assignment\\MM_Max_Ramp_Penalty.csv'\n"
        f"    FILEO NETO     = '{neto}',\n"
        f"        INCLUDE={include}\n"
        "    ZONES   = @UsedZones@\n"
        "    ZONEMSG = 100\n"
        # the zones across Cube Cluster's processes, as 02_Assign_AM_MD_PM_EV.s does (the
        # cluster is started and DISTRIBUTE INTRASTEP set by the scenario's _ControlCenter.block)
        "    DistributeIntrastep MaxProcesses=@CoresAvailable@\n"
        f"        whatperiod = {PERIODS[period]}\n"
        f"        READ FILE = '{block}'\n"
        "ENDRUN\n"
    )


# assignment outputs on a loaded network (_1: the network's first assignment)
_OUT_FIELDS = (["V_1", "TIME_1", "VC_1", "CSPD_1", "VDT_1", "VHT_1", "VT_1"]
               + [f"V{k}_1" for k in range(1, 31)] + [f"V{k}T_1" for k in range(1, 31)])
_LW_FIELDS = ["LW_RPEN_1", "LW_TPEN_1", "LW_SPD_AUTO_1", "LW_TRKSPD_MD_1", "LW_TRKSPD_HV_1", "LW_TIME_AUTO_1",
              "LW_TRKTIME_MD_1", "LW_TRKTIME_HV_1", "LW_TPEN_UPD_1", "LW_RPEN_UPD_1"]
_LW_INCLUDE = ("lw.RPen, lw.TPen, lw.Spd_Auto, lw.TrkSpd_MD, lw.TrkSpd_HV, lw.Time_Auto, lw.TrkTime_MD, "
               "lw.TrkTime_HV, lw.TPen_Upd, lw.RPen_Upd")


def _redirect(b: str, work: Path) -> str:
    """Every file the block writes goes to the work folder."""
    b = re.sub(r"PRINT FILE='@ScenarioDir@\\Temp\\5_AssignHwy\\", lambda m: f"PRINT FILE='{work}\\", b)
    assert "PRINT FILE='@ScenarioDir@" not in b
    return b


def rerun(scenario_folder: Path, period: str, repo_root: Path, voyager_exe: str, work: Path, maxiters: int,
          rgap: float = None, params: dict = None) -> Path:
    """Reruns scenario_folder's last {period} final-assignment round (its network: the
    loaded one with the assignment's outputs removed) with the iteration limit at
    maxiters, in work/. Returns the loaded network, fields named as on tmp_<period>.net;
    work/'_Convergence - <period>.csv' has its per-iteration gaps. rgap overrides the
    gap target (e.g. 1e-9 to run all maxiters iterations); params sets other parameters
    (_settings)."""
    scen, repo, work = Path(scenario_folder).resolve(), Path(repo_root).resolve(), Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    src = (repo / "custom-tdm-scripts" / "assignhwy" / "4pd_mainbody_managedlanes_ConsistentCost.block").read_text()
    b = src.replace("MAXITERS    = @AsgnMaxIters_FinAsgn@", f"MAXITERS    = {maxiters}")
    assert f"MAXITERS    = {maxiters}" in b
    block = work / "rerun.block"
    block.write_text(_redirect(b, work))
    net = scen / "Temp" / "5_AssignHwy" / f"tmp_{period}.net"
    neti, neto = work / "rerun_in.net", work / f"rerun_{period}.net"
    script = work / "rerun.s"
    script.write_text(
        _params(scen, repo, period)
        + _settings(params)
        + (f"RelGapCriteria = {rgap}\n" if rgap is not None else "")
        + f"\nRUN PGM=NETWORK  MSG='Rerun {period}: the last round input network'\n"
        + f"    FILEI LINKI[1] = '{net}'\n"
        + f"    FILEO NETO = '{neti}',\n"
        + f"        EXCLUDE={', '.join(_OUT_FIELDS + _LW_FIELDS)}\n"
        + "ENDRUN\n"
        + _highway(scen, repo, period, neti, neto, _LW_INCLUDE, block))
    _run_voyager_script(script, work / "rerun.bat", voyager_exe)
    if not neto.is_file():
        raise RuntimeError(f"Cube wrote no rerun network (see {work})")
    return neto


def _script(scen: Path, repo: Path, work: Path, period: str, block: Path, net: Path, params: dict = None) -> str:
    keep_final = "\n".join(f"        FV{k} = V{k}_1" for k in range(1, 31))
    costs_out = ", ".join(f"lw.{GC[c]}" for c in COSTS)
    return (
        _params(scen, repo, period)
        + _settings(params)
        + f"\nRUN PGM=NETWORK  MSG='Gap check {period}: final times, tolls, ramp penalties and volumes'\n"
        + f"    FILEI LINKI[1] = '{net}'\n"
        + f"    FILEO NETO = '{work}\\gapcheck_in.net',\n"
        + f"        EXCLUDE={', '.join(_OUT_FIELDS)}\n"
        + "    PHASE=LINKMERGE\n"
        + "        GAPTIME = TIME_1\n        GAPTPEN = LW_TPEN_1\n        GAPRPEN = LW_RPEN_1\n"
        + keep_final + "\n"
        + "    ENDPHASE\n"
        + "ENDRUN\n"
        + _highway(scen, repo, period, work / "gapcheck_in.net", work / "gapcheck_out.net", costs_out, block))


def _pce(repo: Path) -> tuple:
    txt = (repo / "tdm" / "1_Inputs" / "0_GlobalData" / "GeneralParameters.block").read_text(errors="ignore")
    md = re.search(r"^\s*PCE_MD\s*=\s*([\d.]+)", txt, re.M)
    hv = re.search(r"^\s*PCE_HV\s*=\s*([\d.]+)", txt, re.M)
    return float(md.group(1)), float(hv.group(1))


def check(scenario_folder: Path, period: str, repo_root: Path, voyager_exe: str, keep: Path = None,
          net: Path = None, params: dict = None) -> dict:
    """Independent relative gap of scenario_folder's final {period} assignment (or of the
    loaded network `net`, e.g. from rerun()). Returns {"gap", "tstt", "sptt",
    "by_cost": {cost: (tstt, sptt)}, "cube_time", "cube_gencost"}: cube_* are Cube's
    relative gap formula, sum_a COST_a * (V_a - AON_a) / sum_a COST_a * V_a over total
    PCE volumes, with COST = TIME (stock) or the PCE-weighted average of the class costs
    (AsgnGenCost_FinAsgn = 1), and AON the classes' all-or-nothing loads at the same
    final costs. With `keep`, an earlier assignment there is reused. params sets other
    parameters (_settings), as the assignment being checked had them."""
    import pandas as pd
    from dbfread import DBF

    scen, repo = Path(scenario_folder).resolve(), Path(repo_root).resolve()
    net = Path(net).resolve() if net else scen / "Temp" / "5_AssignHwy" / f"tmp_{period}.net"
    src = (repo / "custom-tdm-scripts" / "assignhwy" / "4pd_mainbody_managedlanes_ConsistentCost.block").read_text()
    with tempfile.TemporaryDirectory(prefix=f"gapcheck_{period}_", ignore_cleanup_errors=True) as w:
        work = Path(keep or w).resolve()
        work.mkdir(parents=True, exist_ok=True)
        out = work / "gapcheck_out.net"
        if not out.is_file():
            block = work / "gapcheck.block"
            block.write_text(_block(src, work))
            script = work / "gapcheck.s"
            script.write_text(_script(scen, repo, work, period, block, net, params))
            _run_voyager_script(script, work / "gapcheck.bat", voyager_exe)
        if not out.is_file():
            raise RuntimeError(f"Cube wrote no gap-check network (see {work})")
        # Cube numbers an assignment's output fields with the next unused suffix (_1, _2, ...)
        m = re.search(rb"LW_GC1_(\d+)", out.read_bytes()[:500000])
        if not m:
            raise RuntimeError(f"no LW_GC1_n field on {out}")
        n = m.group(1).decode()
        dbf = work / "gapcheck_out.dbf"
        exp = work / "export.s"
        fields = ", ".join(["A", "B", "GAPTIME"] + [f"FV{k}" for k in range(1, 31)]
                           + [f"V{k}_{n}" for k in range(1, 31)] + [f"LW_{GC[c]}_{n}" for c in COSTS])
        exp.write_text(f"RUN PGM=NETWORK\n    FILEI LINKI[1] = '{out}'\n    FILEO LINKO = '{dbf}', INCLUDE={fields}\nENDRUN\n")
        _run_voyager_script(exp, work / "export.bat", voyager_exe)
        d = pd.DataFrame(iter(DBF(str(dbf))))
    by = {}
    for k, c in CLASS_COST.items():
        cost = d[f"LW_{GC[c]}_{n}"]
        t, s = (cost * d[f"FV{k}"]).sum(), (cost * d[f"V{k}_{n}"]).sum()
        a, b = by.get(c, (0.0, 0.0))
        by[c] = (a + t, b + s)
    tstt = sum(v[0] for v in by.values())
    sptt = sum(v[1] for v in by.values())

    # Cube's formula, on total PCE volumes
    pce_md, pce_hv = _pce(repo)
    pce = {k: (pce_md if k in (27, 29) else pce_hv if k in (28, 30) else 1.0) for k in range(1, 31)}
    vol = sum(pce[k] * d[f"FV{k}"] for k in pce)
    aon = sum(pce[k] * d[f"V{k}_{n}"] for k in pce)
    wsum = sum(pce[k] * d[f"FV{k}"].clip(lower=0) for k in pce)
    wcost = sum(pce[k] * d[f"FV{k}"].clip(lower=0) * d[f"LW_{GC[CLASS_COST[k]]}_{n}"] for k in pce)
    gen = (wcost / wsum.where(wsum >= 0.01)).fillna(d[f"LW_{GC['COST_Auto_Wrk']}_{n}"])

    def cube(cost):
        return float((cost * (vol - aon)).sum() / (cost * vol).sum())

    return {"gap": (tstt - sptt) / tstt, "tstt": tstt, "sptt": sptt, "by_cost": by,
            "cube_time": cube(d["GAPTIME"]), "cube_gencost": cube(gen)}


OUT_NAME = "_TrueGap - Final Assign.csv"
OUT_FIELDS = ["period", "group", "tstt", "sptt", "gap"]


def export(scenario_folder: Path, dest_dir: Path, repo_root: Path, voyager_exe: str) -> Path:
    """Writes dest_dir/_TrueGap - Final Assign.csv: the true relative gap of each
    period's final assignment (check()), total (group "All") and by path cost, from the
    loaded networks Temp/5_AssignHwy/tmp_<period>.net. Returns its path. Raises if no
    period network exists. About 2 minutes per period."""
    import csv

    temp = Path(scenario_folder) / "Temp" / "5_AssignHwy"
    periods = [p for p in PERIODS if (temp / f"tmp_{p}.net").is_file()]
    if not periods:
        raise FileNotFoundError(f"No final assignment period networks (tmp_<period>.net) in {temp}")
    if not voyager_exe:
        raise RuntimeError("Voyager_EXE is not set (config/local.yaml): needed to run the gap check")
    rows = []
    for p in periods:
        r = check(scenario_folder, p, repo_root, voyager_exe)
        rows.append([p, "All", r["tstt"], r["sptt"], r["gap"]])
        for c, (t, s) in r["by_cost"].items():
            rows.append([p, c, t, s, (t - s) / t if t else 0.0])
    dest = Path(dest_dir) / OUT_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(OUT_FIELDS)
        w.writerows(rows)
    return dest
