"""Regenerate a finished run's screenline outputs with a different screenline shapefile.

For a calibration run already executed (raw outputs still in tdm/Scenarios/<run>/), redoes
only the TDM's two screenline steps, so cordons (or any screenline change) can be applied
without re-running the model:

  1. Screenline_Segment_Lookup.csv (Temp/5_AssignHwy/) -- normally written during STEP0 by
     tdm/2_ModelScripts/_Python/ip_UpdateNetwork_WalkBuffers.py ("Create Screenline Segment
     Lookup Table"), which can't be re-run on its own. Reproduced here with the same code:
     sjoin(screenlines[ID2], segments[SEGID], inner, intersects), renamed/deduped/sorted the
     same way, against the run's own Segments_DBF from its _ControlCenter.block.
  2. <runId>Summary_Screenline.csv (5_AssignHwy/4_Summaries/) -- re-run unmodified: the TDM's
     own ah_ScreenlineSummary.py, with the TDM's own python, using the run's existing
     _Log/py_Variables - ah_ScreenlineSummary.txt.

The originals are kept beside each file as *.orig.csv (first run only). The two files are
then copied into runs/<run>/, replacing the curated copies there. Nothing else in the run is
touched, and tdm/'s tracked files are never written to.

Usage (from the repo root):
  .venv/Scripts/python.exe custom-tdm-scripts/univ-cordons/regen_screenline_outputs.py --run C92
      [--screenlines custom-tdm-inputs/Screenlines/CVM_Screenlines_V10b_Univ.shp]
"""
import argparse
import re
import shutil
import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
TDM = REPO / "tdm"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="calib run id, e.g. C92")
    ap.add_argument("--screenlines", default="custom-tdm-inputs/Screenlines/CVM_Screenlines_V10b_Univ.shp")
    args = ap.parse_args()

    scen = TDM / "Scenarios" / args.run
    cc = (scen / "_ControlCenter.block").read_text(encoding="utf-8", errors="replace")
    seg_dbf = re.search(r"^\s*Segments_DBF\s*=\s*'([^']+)'", cc, re.M).group(1)
    seg_shp = TDM / "1_Inputs" / "6_Segment" / seg_dbf.replace(".dbf", ".shp")
    scr_shp = REPO / args.screenlines

    py_vars = (scen / "_Log" / "py_Variables - ah_ScreenlineSummary.txt").read_text()
    run_id_prefix = re.search(r"^runId\s*=\s*(.*)$", py_vars, re.M).group(1).strip()

    lookup_csv = scen / "Temp" / "5_AssignHwy" / "Screenline_Segment_Lookup.csv"
    summary_csv = scen / "5_AssignHwy" / "4_Summaries" / f"{run_id_prefix}Summary_Screenline.csv"
    for f in (lookup_csv, summary_csv):
        orig = f.with_suffix(".orig.csv")
        if not orig.exists():
            shutil.copy2(f, orig)

    # 1. lookup -- same steps as ip_UpdateNetwork_WalkBuffers.py
    gdf_Screenlines = gpd.read_file(scr_shp)
    gdf_Segments = gpd.read_file(seg_shp)
    lookup = gpd.sjoin(
        gdf_Screenlines[["ID2", "geometry"]], gdf_Segments[["SEGID", "geometry"]], how="inner", predicate="intersects"
    ).rename(columns={"ID2": "ScreenlineID"})
    lookup = lookup[["ScreenlineID", "SEGID"]].drop_duplicates().sort_values(["ScreenlineID", "SEGID"]).reset_index(drop=True)
    lookup.to_csv(lookup_csv, index=False)

    # 2. summary -- the TDM's own script, unchanged, run the way 06_SegmentSummary.s runs it
    py = TDM / "2_ModelScripts" / "_Python" / "py-tdm-env" / "python.exe"
    script = TDM / "2_ModelScripts" / "_Python" / "ah_ScreenlineSummary.py"
    subprocess.run([str(py), str(script)], cwd=scen, check=True, stdin=subprocess.DEVNULL)

    # check: the original screenlines are unchanged, only new IDs were added
    old = pd.read_csv(summary_csv.with_suffix(".orig.csv"))
    new = pd.read_csv(summary_csv)
    same = new[new.ScreenlineID.isin(old.ScreenlineID)].reset_index(drop=True)
    pd.testing.assert_frame_equal(same, old.reset_index(drop=True), check_exact=False)
    added = new[~new.ScreenlineID.isin(old.ScreenlineID)]
    print(f"{args.run}: {len(old)} original screenlines unchanged; added {len(added)}: "
          + ", ".join(f"{v:.2f}" for v in added.ScreenlineID))

    # 3. replace the curated copies in runs/<run>/
    run_dir = REPO / "runs" / args.run
    for f, name in ((lookup_csv, "Screenline_Segment_Lookup.csv"), (summary_csv, summary_csv.name)):
        dest = run_dir / name
        if not dest.exists():
            raise FileNotFoundError(f"{dest} not curated for this run -- nothing to replace")
        shutil.copy2(f, dest)
        print(f"  updated {dest.relative_to(REPO)}")


if __name__ == "__main__":
    main()
