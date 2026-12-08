"""FrontRunner (CRT) weekday boardings by station and access mode, for several
runs side by side, from each run's curated _transit_brding_summary_node.csv
(runs/<id>/_staging/ or investigations/<topic>/<id>/_staging/). Also checks
each run's curated CRT factor files against the stock ones.

    .venv/Scripts/python.exe custom-tdm-scripts/crt-terminal/station_boardings.py C96 I02.01 I02.02

Station volume is the Mode Choice report's measure (report/preprocess/
modechoice.py load_mod_boarding): the average of boardings and alightings,
summed over both periods for Purpose All, mode 8, so it compares with UTA's
passenger counts, which are averaged the same way (fall 2023 weekdays,
report/3-modechoice.qmd). AccessMode is the trip's access to transit (a
drive-access trip's boarding at a later station after a transfer still counts
as drive)."""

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
COUNTS_CSV = REPO / "report/data/3-modechoice/rail_stop_ridership_table.csv"


def counts() -> pd.Series:
    """UTA passenger counts, fall 2023 weekdays: mean of boardings and alightings, by station."""
    d = pd.read_csv(COUNTS_CSV, encoding="utf-8-sig").query(
        "mode == 'Commuter Rail' and route == 'FrontRunner' and year_ == 2023 and servicetype == 'WKD' "
        "and month_ in ['September', 'October', 'November']")
    c = d.groupby("stopname")[["avgboardings", "avgalightings"]].mean().mean(axis=1)
    c.index = c.index.str.replace(" Station", "", regex=False)
    name_to_n = {v: k for k, v in STATIONS.items()}
    return c.rename(index=name_to_n).reindex(list(STATIONS))


def boardings(run_id: str) -> pd.DataFrame:
    staging = runs_dir(REPO, run_id) / "_staging"
    d = pd.read_csv(staging / "_transit_brding_summary_node.csv", skipinitialspace=True)
    d = d[(d["Mode"] == 8) & (d["Purpose"] == "All")]
    t = d.groupby(["N", "AccessMode"])[["Board", "Alight"]].sum().mean(axis=1).unstack(fill_value=0)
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
    cnt = counts()
    rows = []
    for n, name in STATIONS.items():
        row = {"station": name, ("Counts", "total"): cnt[n]}
        for r, t in tables.items():
            for col in ("drive", "walk", "total"):
                row[(r, col)] = t.loc[n, col]
            row[(r, "/count")] = t.loc[n, "total"] / cnt[n]
            if r != base:
                row[(r, "d_total")] = t.loc[n, "total"] - tables[base].loc[n, "total"]
        rows.append(row)
    df = pd.DataFrame(rows).set_index("station")
    df.columns = pd.MultiIndex.from_tuples(df.columns)
    tot = df.sum().to_frame("All stations").T
    for r in run_ids:
        tot[(r, "/count")] = tot[(r, "total")] / tot[("Counts", "total")]
    out = pd.concat([df, tot])
    ratio = [c for c in out.columns if c[1] == "/count"]
    fmt = {c: (lambda v: f"{v:.2f}") if c in ratio else (lambda v: f"{v:,.0f}") for c in out.columns}
    with pd.option_context("display.width", 250, "display.max_columns", 50):
        print(out.to_string(formatters=fmt))
    print()
    for r in run_ids:
        if not r.startswith("I"):
            continue
        print(f"{r} factor files: {fac_check(r)}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["C96", "I02.01"])
