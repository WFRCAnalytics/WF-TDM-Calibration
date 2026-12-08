"""FrontRunner (CRT) weekday boardings by station and access mode, for several
runs side by side, from each run's curated _transit_brding_summary_node.csv
(runs/<id>/_staging/ or investigations/<topic>/<id>/_staging/). Also checks
each run's curated CRT factor files against the stock ones.

    .venv/Scripts/python.exe custom-tdm-scripts/crt-terminal/station_boardings.py C96 I02.01 I02.02

Boardings are summed over both periods for Purpose All, mode 8; AccessMode is
the trip's access to transit (a drive-access trip's boarding at a later
station after a transfer still counts as drive)."""

import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
from tdmcalib.paths import runs_dir  # noqa: E402

STATIONS = {  # model node -> name, south to north (report/preprocess/modechoice.py)
    50024: "Provo Central", 50029: "Orem Central", 50030: "Vineyard", 50035: "American Fork",
    50040: "Lehi", 10008: "Draper", 10010: "South Jordan", 10016: "Murray Central",
    10019: "Salt Lake Central", 10021: "North Temple", 10025: "Woods Cross", 10031: "Farmington",
    10035: "Layton", 10036: "Clearfield", 10042: "Roy", 10046: "Ogden Central",
}
STOCK_FAC = REPO / "tdm/1_Inputs/4_Transit/Lin_2023/PT_Parameter"


def boardings(run_id: str) -> pd.DataFrame:
    staging = runs_dir(REPO, run_id) / "_staging"
    d = pd.read_csv(staging / "_transit_brding_summary_node.csv", skipinitialspace=True)
    d = d[(d["Mode"] == 8) & (d["Purpose"] == "All")]
    t = d.groupby(["N", "AccessMode"])["Board"].sum().unstack(fill_value=0)
    t.index = t.index.astype(int)
    t = t.reindex(list(STATIONS), fill_value=0)
    t["total"] = t.sum(axis=1)
    return t[["drive", "walk", "total"]]


def fac_check(run_id: str) -> str:
    staging = runs_dir(REPO, run_id) / "_staging"
    found = sorted(staging.glob("FAC_8_CRT_*.FAC"))
    if not found:
        return "no curated FAC_8_CRT_*.FAC"
    out = []
    for f in found:
        same = f.read_bytes() == (STOCK_FAC / f.name).read_bytes()
        out.append(f"{f.name}: {'stock' if same else 'CHANGED'}")
    return "; ".join(out)


def main(run_ids):
    tables = {r: boardings(r) for r in run_ids}
    base = run_ids[0]
    rows = []
    for n, name in STATIONS.items():
        row = {"station": name}
        for r, t in tables.items():
            for col in ("drive", "walk", "total"):
                row[(r, col)] = t.loc[n, col]
            if r != base:
                row[(r, "d_total")] = t.loc[n, "total"] - tables[base].loc[n, "total"]
        rows.append(row)
    df = pd.DataFrame(rows).set_index("station")
    df.columns = pd.MultiIndex.from_tuples(df.columns)
    tot = df.sum().to_frame("All stations").T
    with pd.option_context("display.width", 250, "display.max_columns", 50):
        print(pd.concat([df, tot]).round(0).astype(int).to_string())
    print()
    for r in run_ids:
        if not r.startswith("I"):
            continue
        print(f"{r} factor files: {fac_check(r)}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["C96", "I02.01"])
