"""HOT lane tolls after each distribution feedback loop, by period and HOT zone.

The feedback loop's assignments do not use HOT lanes (custom-tdm-scripts/assignhwy/
README.md). After the last loop, tdm/2_ModelScripts/3_Distribute/2_EstimateHOTspeedtoll.s
sets each HOT zone's toll from the average speed on the zone's general-purpose freeway
lanes, and those tolls are what mode choice prices HOT lanes at and what the final
assignment starts from. The TDM computes them once, from the last loop. This applies the
same rule to every loop's network (Temp/3_Distribute/<n>_tmp.net, the network loop n
hands on), so the report can show how the tolls move from loop to loop:

    zone GP speed = 60 x sum(distance) / sum(time), each link's time to 0.01 minute
                    over links with HOT_ZONEID > 0 and FT 22-26 or 32-36
    toll          = HOT_Toll_Min + (HOT_Toll_Max - HOT_Toll_Min) / (1 + exp(-0.15 x (48 - speed)))
                    rounded to a whole cent, then to the nearest 5 cents
                    (HOT_Toll_Min / HOT_Toll_Max from the run's _ControlCenter.block)

The last loop's result reproduces the TDM's own tolls (checked against HOT_CHRG<period>
on 3_Distribute/Distrib_Network__Summary.net, written to tdm_toll for that loop).

    _HOT_Tolls - Feedback Loop.csv
    loop, period, HOT_ZONEID, gp_speed, toll, tdm_toll   (mph, cents)

A .net file is Voyager's binary format, so Cube's NETWORK program exports the links.
curate() runs it after the model outputs are staged (execution.py); non-fatal there.
"""
import csv
import math
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from tdmcalib.network_utils import _run_voyager_script

OUT_NAME = "_HOT_Tolls - Feedback Loop.csv"
LINKS_NAME = "_HOT_Links.csv"   # HOT lane links with end coordinates, for the report's toll map
LINK_FIELDS = ["HOT_ZONEID", "A", "B", "STREET", "lon_a", "lat_a", "lon_b", "lat_b"]
PERIODS = ("AM", "MD", "PM", "EV")
FIELDS = ["loop", "period", "HOT_ZONEID", "gp_speed", "toll", "tdm_toll"]
GP_FT = set(range(22, 27)) | set(range(32, 37))
SUMMARY_NET = Path("3_Distribute") / "Distrib_Network__Summary.net"


def _toll_limits(scenario_folder: Path) -> tuple:
    text = (Path(scenario_folder) / "_ControlCenter.block").read_text(errors="replace")
    vals = {}
    for key in ("HOT_Toll_Min", "HOT_Toll_Max"):
        m = re.search(rf"^\s*{key}\s*=\s*([0-9.]+)", text, re.M)
        if not m:
            raise ValueError(f"{key} not found in {scenario_folder}/_ControlCenter.block")
        vals[key] = float(m.group(1))
    return vals["HOT_Toll_Min"], vals["HOT_Toll_Max"]


def _round5(cents: float) -> int:
    """The TDM's rounding: to a whole cent (Cube ROUND, half away from zero), then the
    ones digit D to 0 (D < 2.5), 5 (2.5 <= D < 7.5), or 10."""
    c = int(math.floor(cents + 0.5))
    d = c % 10
    return c - d + (0 if d < 2.5 else 5 if d < 7.5 else 10)


def toll(speed: float, tmin: float, tmax: float) -> int:
    return _round5(tmin + (tmax - tmin) / (1 + math.exp(-0.15 * (48 - speed))))


def _script(nets: dict, dbfs: dict, summary: Path = None, summary_dbf: Path = None) -> str:
    times = ", ".join(f"{p}_TIME" for p in PERIODS)
    steps = []
    for n, net in nets.items():
        steps.append(
            "RUN PGM=NETWORK\n"
            f'    FILEI LINKI[1] = "{net.resolve()}"\n'
            f'    FILEO LINKO = "{dbfs[n].resolve()}", INCLUDE=A, B, HOT_ZONEID, FT, DISTANCE, {times}\n'
            "    PHASE=LINKMERGE\n"
            "        if (HOT_ZONEID=0) DELETE\n"
            "    ENDPHASE\n"
            "ENDRUN\n"
        )
    if summary:
        tolls = ", ".join(f"HOT_CHRG{p}" for p in PERIODS)
        steps.append(
            "RUN PGM=NETWORK\n"
            f'    FILEI LINKI[1] = "{summary.resolve()}"\n'
            f'    FILEO LINKO = "{summary_dbf.resolve()}", INCLUDE=A, B, HOT_ZONEID, HOT_CHRGPT, {tolls}\n'
            "    PHASE=LINKMERGE\n"
            "        if (HOT_ZONEID=0 | HOT_CHRGPT=0) DELETE\n"
            "    ENDPHASE\n"
            "ENDRUN\n"
        )
    return "\n".join(steps)


def _loop_nets(scenario_folder: Path) -> dict:
    temp = Path(scenario_folder) / "Temp" / "3_Distribute"
    nets = {}
    for f in temp.glob("*_tmp.net"):
        m = re.fullmatch(r"(\d+)_tmp\.net", f.name)
        if m and int(m.group(1)) > 0:
            nets[int(m.group(1))] = f
    return dict(sorted(nets.items()))


def export_links(scenario_folder: Path, dest_dir: Path) -> Path:
    """Writes dest_dir/_HOT_Links.csv: every HOT lane link (FT 38, HOT_ZONEID > 0) of the
    run's highway network (0_InputProcessing/c_HwyLink_withBusRailLinks.dbf) with its end
    nodes' longitude/latitude (c_HwyNodes.dbf, UTM zone 12N, NAD83), for the toll map."""
    from dbfread import DBF
    from pyproj import Transformer

    ip = Path(scenario_folder) / "0_InputProcessing"
    to_ll = Transformer.from_crs("EPSG:26912", "EPSG:4326", always_xy=True)
    xy = {r["N"]: (r["X"], r["Y"]) for r in DBF(str(ip / "c_HwyNodes.dbf"))}
    rows = []
    for r in DBF(str(ip / "c_HwyLink_withBusRailLinks.dbf")):
        if r["FT"] != 38 or not r["HOT_ZONEID"] or r["A"] not in xy or r["B"] not in xy:
            continue
        (xa, ya), (xb, yb) = to_ll.transform(*xy[r["A"]]), to_ll.transform(*xy[r["B"]])
        rows.append([int(r["HOT_ZONEID"]), r["A"], r["B"], (r["STREET"] or "").strip(),
                     round(xa, 6), round(ya, 6), round(xb, 6), round(yb, 6)])
    if not rows:
        raise RuntimeError(f"No HOT lane links (FT 38) in {ip / 'c_HwyLink_withBusRailLinks.dbf'}")
    dest = Path(dest_dir) / LINKS_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(LINK_FIELDS)
        w.writerows(rows)
    return dest


def export(scenario_folder: Path, dest_dir: Path, voyager_exe: str) -> Path:
    """Writes dest_dir/_HOT_Tolls - Feedback Loop.csv from scenario_folder's per-loop
    networks. Returns its path. Raises if no loop network exists or Cube writes nothing."""
    from dbfread import DBF

    scenario_folder = Path(scenario_folder)
    nets = _loop_nets(scenario_folder)
    if not nets:
        raise FileNotFoundError(f"No feedback loop networks (<n>_tmp.net) in {scenario_folder / 'Temp' / '3_Distribute'}")
    if not voyager_exe:
        raise RuntimeError("Voyager_EXE is not set (config/local.yaml): needed to read .net files")
    tmin, tmax = _toll_limits(scenario_folder)
    summary = scenario_folder / SUMMARY_NET
    summary = summary if summary.is_file() else None
    rows = []
    with tempfile.TemporaryDirectory(prefix="fbtolls_", ignore_cleanup_errors=True) as work:
        work = Path(work)
        dbfs = {n: work / f"fb_{n}.dbf" for n in nets}
        summary_dbf = work / "fb_summary.dbf"
        script = work / "_export_fb_tolls.s"
        script.write_text(_script(nets, dbfs, summary, summary_dbf))
        _run_voyager_script(script, work / "_export_fb_tolls.bat", voyager_exe)
        tdm = {}  # (period, zone) -> the TDM's own toll after the last loop (max over charge links)
        if summary and summary_dbf.is_file():
            for r in DBF(str(summary_dbf)):
                for p in PERIODS:
                    k = (p, int(r["HOT_ZONEID"]))
                    tdm[k] = max(tdm.get(k, 0), r[f"HOT_CHRG{p}"])
        charged = {z for _, z in tdm}
        last = max(nets)
        for n in nets:
            if not dbfs[n].is_file():
                raise RuntimeError(f"Cube wrote no export for feedback loop {n} (see {script})")
            dist = defaultdict(float)
            time = defaultdict(float)
            for r in DBF(str(dbfs[n])):
                if int(r["FT"]) not in GP_FT:
                    continue
                z = int(r["HOT_ZONEID"])
                dist[z] += r["DISTANCE"]
                for p in PERIODS:
                    time[(p, z)] += math.floor(r[f"{p}_TIME"] * 100 + 0.5) / 100  # the TDM's extract keeps 2 decimals
            for p in PERIODS:
                for z in sorted(dist):
                    if charged and z not in charged:
                        continue
                    t = time[(p, z)]
                    speed = 60 * dist[z] / t if t > 0 else 0.0
                    own = tdm.get((p, z), "") if n == last else ""
                    rows.append([n, p, z, round(speed, 2), toll(speed, tmin, tmax), own])
    dest = Path(dest_dir) / OUT_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerows(rows)
    return dest
