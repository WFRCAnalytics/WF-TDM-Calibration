"""HOT lane tolls the final highway assignment actually applied, by period.

The TDM's final assignment recalculates HOT tolls inside the equilibrium
(tdm/2_ModelScripts/5_AssignHwy/block/4pd_mainbody_managedlanes.block) and
keeps the result only as a work array (lw.TPen) on each period's loaded
network, Temp/5_AssignHwy/tmp_{AM,MD,PM,EV}.net, as LW_TPEN_1. The networks'
HOT_CHRG{period} fields are the input tolls, not these. A .net file is
Voyager's binary format, so Cube's NETWORK program exports the HOT charge
links to DBF, and this writes one CSV for the run:

    _HOT_Tolls - Final Assign.csv
    period, A, B, HOT_ZONEID, start_toll, input_toll, applied_toll   (cents)

start_toll is the toll the final assignment started from (HOT_CHRG{period} on
Temp/5_AssignHwy/StartNetwork4Assignment_tmp.net, set by the feedback loop). It
differs from input_toll only with the outer loop (I01.01 on), where the last
round's network carries the averaged toll: then start_toll is round 1's toll and
input_toll the last round's. Blank when the start network is gone.

curate() runs it after the model outputs are staged (execution.py); it is
non-fatal there. Temp/ is the TDM's scratch folder, so a run whose Temp/ was
cleared has no tolls to export.
"""
import csv
import tempfile
from pathlib import Path

from tdmcalib.network_utils import _run_voyager_script

OUT_NAME = "_HOT_Tolls - Final Assign.csv"
PERIODS = ("AM", "MD", "PM", "EV")
FIELDS = ["period", "A", "B", "HOT_ZONEID", "start_toll", "input_toll", "applied_toll"]
START_NET = "StartNetwork4Assignment_tmp.net"


def _script(nets: dict, dbfs: dict, start: Path = None, start_dbf: Path = None) -> str:
    steps = []
    if start:
        tolls = ", ".join(f"HOT_CHRG{p}" for p in PERIODS)
        steps.append(
            "RUN PGM=NETWORK\n"
            f'    FILEI LINKI[1] = "{start.resolve()}"\n'
            f'    FILEO LINKO = "{start_dbf.resolve()}", INCLUDE=A, B, {tolls}\n'
            "    PHASE=LINKMERGE\n"
            "        if (HOT_ZONEID=0 | HOT_CHRGPT=0) DELETE\n"
            "    ENDPHASE\n"
            "ENDRUN\n"
        )
    for p, net in nets.items():
        steps.append(
            "RUN PGM=NETWORK\n"
            f'    FILEI LINKI[1] = "{net.resolve()}"\n'
            f'    FILEO LINKO = "{dbfs[p].resolve()}", INCLUDE=A, B, HOT_ZONEID, INTOLL, APPTOLL\n'
            "    PHASE=LINKMERGE\n"
            "        if (HOT_ZONEID=0 | HOT_CHRGPT=0) DELETE\n"
            f"        INTOLL = HOT_CHRG{p}\n"
            "        APPTOLL = LW_TPEN_1\n"
            "    ENDPHASE\n"
            "ENDRUN\n"
        )
    return "\n".join(steps)


def export(scenario_folder: Path, dest_dir: Path, voyager_exe: str) -> Path:
    """Writes dest_dir/_HOT_Tolls - Final Assign.csv from scenario_folder's
    per-period loaded networks. Returns its path. Raises if no period network
    exists or Cube writes nothing."""
    from dbfread import DBF

    temp = Path(scenario_folder) / "Temp" / "5_AssignHwy"
    nets = {p: temp / f"tmp_{p}.net" for p in PERIODS if (temp / f"tmp_{p}.net").is_file()}
    if not nets:
        raise FileNotFoundError(f"No final assignment period networks (tmp_<period>.net) in {temp}")
    if not voyager_exe:
        raise RuntimeError("Voyager_EXE is not set (config/local.yaml): needed to read .net files")
    rows = []
    with tempfile.TemporaryDirectory(prefix="hottolls_", ignore_cleanup_errors=True) as work:
        work = Path(work)
        dbfs = {p: work / f"hot_{p}.dbf" for p in nets}
        start = temp / START_NET if (temp / START_NET).is_file() else None
        start_dbf = work / "hot_start.dbf"
        script = work / "_export_hot_tolls.s"
        script.write_text(_script(nets, dbfs, start, start_dbf))
        _run_voyager_script(script, work / "_export_hot_tolls.bat", voyager_exe)
        starts = {}
        if start and start_dbf.is_file():
            for r in DBF(str(start_dbf)):
                starts[(r["A"], r["B"])] = r
        for p in nets:
            if not dbfs[p].is_file():
                raise RuntimeError(f"Cube wrote no HOT toll export for {p} (see {script})")
            for r in DBF(str(dbfs[p])):
                s0 = starts.get((r["A"], r["B"]))
                rows.append([p, r["A"], r["B"], r["HOT_ZONEID"], s0[f"HOT_CHRG{p}"] if s0 else "",
                             r["INTOLL"], r["APPTOLL"]])
    dest = Path(dest_dir) / OUT_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerows(rows)
    return dest
