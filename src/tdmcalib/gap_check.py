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


def _script(scen: Path, repo: Path, work: Path, period: str, block: Path) -> str:
    net = scen / "Temp" / "5_AssignHwy" / f"tmp_{period}.net"
    vfields = [f"V{k}_1" for k in range(1, 31)] + [f"V{k}T_1" for k in range(1, 31)]
    drop = ["V_1", "TIME_1", "VC_1", "CSPD_1", "VDT_1", "VHT_1", "VT_1"] + vfields
    keep_final = "\n".join(f"        FV{k} = V{k}_1" for k in range(1, 31))
    costs_out = ", ".join(f"lw.{GC[c]}" for c in COSTS)
    return f"""
READ FILE = '{scen}\\_ControlCenter.block'
READ FILE = '{repo}\\custom-tdm-scripts\\CustomGeneralParameters.block'
READ FILE = '{repo}\\tdm\\1_Inputs\\0_GlobalData\\GeneralParameters.block'
READ FILE = '{scen}\\_GeneralParametersOverrides.block'
ModelDir = '{repo}\\tdm\\'
ScenarioDir = '{scen}\\'
PrdTag = '{period}'
AsgnOL = 0
AsgnGenCostPrd = 0
RelGapCriteria = 0.0001
ScenarioY = ';'
ScenarioN = ' '
SGRPY = ';'
SGRPN = ' '

RUN PGM=NETWORK  MSG='Gap check {period}: final times, tolls, ramp penalties and volumes'
    FILEI LINKI[1] = '{net}'
    FILEO NETO = '{work}\\gapcheck_in.net',
        EXCLUDE={", ".join(drop)}
    PHASE=LINKMERGE
        GAPTIME = TIME_1
        GAPTPEN = LW_TPEN_1
        GAPRPEN = LW_RPEN_1
{keep_final}
    ENDPHASE
ENDRUN

RUN PGM=HIGHWAY  MSG='Gap check {period}: all-or-nothing at final costs'
    FILEI NETI     = '{work}\\gapcheck_in.net'
          TURNPENI = '{scen}\\0_InputProcessing\\turnpenalties.txt'
          MATI[1]  = '{scen}\\5_AssignHwy\\1_ODTables\\pa_{MATS[period]}_managed.mtx'
          MATI[2]  = '{scen}\\5_AssignHwy\\1_ODTables\\ap_{MATS[period]}_managed.mtx'
          LOOKUPI[1] = '{repo}\\tdm\\1_Inputs\\0_GlobalData\\5_Assignment\\MM_Ramp_Penalty_Lookup.csv'
          LOOKUPI[2] = '{scen}\\0_InputProcessing\\RampGP_Connection.csv'
          LOOKUPI[3] = '{repo}\\tdm\\1_Inputs\\0_GlobalData\\5_Assignment\\MM_Max_Ramp_Penalty.csv'
    FILEO NETO     = '{work}\\gapcheck_out.net',
        INCLUDE={costs_out.strip()}
    ZONES   = @UsedZones@
    ZONEMSG = 100
        whatperiod = {PERIODS[period]}
        READ FILE = '{block}'
ENDRUN
"""


def check(scenario_folder: Path, period: str, repo_root: Path, voyager_exe: str, keep: Path = None) -> dict:
    """Independent relative gap of scenario_folder's final {period} assignment. Returns
    {"gap", "tstt", "sptt", "by_cost": {cost: (tstt, sptt)}}."""
    import pandas as pd
    from dbfread import DBF

    scen, repo = Path(scenario_folder).resolve(), Path(repo_root).resolve()
    src = (repo / "custom-tdm-scripts" / "assignhwy" / "4pd_mainbody_managedlanes_ConsistentCost.block").read_text()
    with tempfile.TemporaryDirectory(prefix=f"gapcheck_{period}_", ignore_cleanup_errors=True) as w:
        work = Path(keep or w).resolve()
        work.mkdir(parents=True, exist_ok=True)
        block = work / "gapcheck.block"
        block.write_text(_block(src, work))
        script = work / "gapcheck.s"
        script.write_text(_script(scen, repo, work, period, block))
        _run_voyager_script(script, work / "gapcheck.bat", voyager_exe)
        out = work / "gapcheck_out.net"
        if not out.is_file():
            raise RuntimeError(f"Cube wrote no gap-check network (see {work})")
        # Cube numbers an assignment's output fields with the next unused suffix (_1, _2, ...)
        m = re.search(rb"LW_GC1_(\d+)", out.read_bytes()[:500000])
        if not m:
            raise RuntimeError(f"no LW_GC1_n field on {out}")
        n = m.group(1).decode()
        dbf = work / "gapcheck_out.dbf"
        exp = work / "export.s"
        fields = ", ".join(["A", "B"] + [f"FV{k}" for k in range(1, 31)] + [f"V{k}_{n}" for k in range(1, 31)]
                           + [f"LW_{GC[c]}_{n}" for c in COSTS])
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
    return {"gap": (tstt - sptt) / tstt, "tstt": tstt, "sptt": sptt, "by_cost": by}
