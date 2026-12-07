"""Ramp penalties on every ramp link, by period, at each stage of a run.

A ramp penalty (minutes) is added to a ramp's path cost (x RampPenWeight). Network
processing sets FF_RAMPPEN (MinRampPen on ramp-group links); each distribution
feedback loop then sets AM/MD/PM/EV_RAMPPEN from its assignment's lw.RPen
(tdm/2_ModelScripts/3_Distribute/1_Distribution.s), which only managed-motorway
ramps (MANFWYID > 0) raise above the floor; the final assignment starts from the
last loop's values and keeps what it applied as LW_RPEN_1 on each period's loaded
network. The networks are Voyager's binary format, so Cube's NETWORK program
exports the ramp links to DBF, and this writes one CSV for the run:

    _RampPen - By Stage.csv
    period, A, B, RMPGPID, MANFWYID, fb_0, fb_1, ..., fb_<n>, final_start, final_applied

fb_<k> is the penalty after feedback loop k (Temp/3_Distribute/<k>_tmp.net; 0 =
before the first loop), final_start the final assignment's input
(Temp/5_AssignHwy/tmp_<period>.net <period>_RAMPPEN; with the outer loop, the last
round's), final_applied what it ended up applying (LW_RPEN_1). A ramp link is one
with RMPGPID > 0 or MANFWYID > 0, or a penalty at any stage.

curate() runs it after the model outputs are staged (execution.py); it is
non-fatal there. `tdmcalib collect-ramp-penalties` backfills a run whose Temp/
networks are still on disk.
"""
import csv
import re
import tempfile
from pathlib import Path

from tdmcalib.network_utils import _run_voyager_script

OUT_NAME = "_RampPen - By Stage.csv"
PERIODS = ("AM", "MD", "PM", "EV")
KEY = ["A", "B"]


def _fb_step(net: Path, dbf: Path) -> str:
    pens = " | ".join(f"{p}_RAMPPEN>0" for p in PERIODS)
    return (
        "RUN PGM=NETWORK\n"
        f'    FILEI LINKI[1] = "{net.resolve()}"\n'
        f'    FILEO LINKO = "{dbf.resolve()}", INCLUDE=A, B, RMPGPID, MANFWYID, '
        + ", ".join(f"{p}_RAMPPEN" for p in PERIODS) + "\n"
        "    PHASE=LINKMERGE\n"
        f"        if (RMPGPID=0 & MANFWYID=0 & !({pens})) DELETE\n"
        "    ENDPHASE\n"
        "ENDRUN\n"
    )


def _final_step(p: str, net: Path, dbf: Path) -> str:
    return (
        "RUN PGM=NETWORK\n"
        f'    FILEI LINKI[1] = "{net.resolve()}"\n'
        f'    FILEO LINKO = "{dbf.resolve()}", INCLUDE=A, B, RMPGPID, MANFWYID, STARTPEN, APPPEN\n'
        "    PHASE=LINKMERGE\n"
        f"        if (RMPGPID=0 & MANFWYID=0 & {p}_RAMPPEN=0 & LW_RPEN_1=0) DELETE\n"
        f"        STARTPEN = {p}_RAMPPEN\n"
        "        APPPEN = LW_RPEN_1\n"
        "    ENDPHASE\n"
        "ENDRUN\n"
    )


def export(scenario_folder: Path, dest_dir: Path, voyager_exe: str) -> Path:
    """Writes dest_dir/_RampPen - By Stage.csv from scenario_folder's feedback-loop
    and final assignment networks. Returns its path. Raises if neither exists or
    Cube writes nothing."""
    from dbfread import DBF

    scen = Path(scenario_folder)
    dist = scen / "Temp" / "3_Distribute"
    fb_nets = sorted(
        ((int(m.group(1)), f) for f in dist.glob("*_tmp.net") if (m := re.fullmatch(r"(\d+)_tmp\.net", f.name))),
    )
    asg = scen / "Temp" / "5_AssignHwy"
    fin_nets = {p: asg / f"tmp_{p}.net" for p in PERIODS if (asg / f"tmp_{p}.net").is_file()}
    if not fb_nets and not fin_nets:
        raise FileNotFoundError(f"No feedback-loop (<n>_tmp.net) or final assignment (tmp_<period>.net) networks under {scen / 'Temp'}")
    if not voyager_exe:
        raise RuntimeError("Voyager_EXE is not set (config/local.yaml): needed to read .net files")

    rows = {}  # (period, A, B) -> dict

    def row(p, r):
        k = (p, int(r["A"]), int(r["B"]))
        d = rows.setdefault(k, {"period": p, "A": k[1], "B": k[2], "RMPGPID": 0, "MANFWYID": 0})
        d["RMPGPID"] = int(r.get("RMPGPID") or d["RMPGPID"] or 0)
        d["MANFWYID"] = int(r.get("MANFWYID") or d["MANFWYID"] or 0)
        return d

    with tempfile.TemporaryDirectory(prefix="ramppen_", ignore_cleanup_errors=True) as work:
        work = Path(work)
        fb_dbfs = {n: work / f"fb_{n}.dbf" for n, _ in fb_nets}
        fin_dbfs = {p: work / f"fin_{p}.dbf" for p in fin_nets}
        steps = [_fb_step(net, fb_dbfs[n]) for n, net in fb_nets]
        steps += [_final_step(p, net, fin_dbfs[p]) for p, net in fin_nets.items()]
        script = work / "_export_ramp_penalties.s"
        script.write_text("\n".join(steps))
        _run_voyager_script(script, work / "_export_ramp_penalties.bat", voyager_exe)
        for n, _ in fb_nets:
            if not fb_dbfs[n].is_file():
                raise RuntimeError(f"Cube wrote no ramp penalty export for feedback loop {n} (see {script})")
            for r in DBF(str(fb_dbfs[n])):
                for p in PERIODS:
                    row(p, r)[f"fb_{n}"] = r[f"{p}_RAMPPEN"]
        for p in fin_nets:
            if not fin_dbfs[p].is_file():
                raise RuntimeError(f"Cube wrote no ramp penalty export for final {p} (see {script})")
            for r in DBF(str(fin_dbfs[p])):
                d = row(p, r)
                d["final_start"] = r["STARTPEN"]
                d["final_applied"] = r["APPPEN"]

    stages = [f"fb_{n}" for n, _ in fb_nets] + (["final_start", "final_applied"] if fin_nets else [])
    fields = ["period", "A", "B", "RMPGPID", "MANFWYID"] + stages
    dest = Path(dest_dir) / OUT_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        for k in sorted(rows, key=lambda k: (PERIODS.index(k[0]), k[1], k[2])):
            w.writerow(rows[k])
    return dest
