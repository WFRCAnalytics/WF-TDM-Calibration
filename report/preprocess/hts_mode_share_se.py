"""Sampling error of the HTS 2023 mode shares the scorecard's mode share checks use as
targets: drive alone, shared ride, and non-motorized, by purpose and by period. Writes
data/hts_mode_share_se.csv, the basis for those checks' good / watch limits
(data/scorecard_tolerances.yaml, set 2026-12-08).

Each share's standard error comes from a household bootstrap: households are resampled
with replacement (their trips kept together, since one household's trips are correlated),
the weighted shares recomputed, and the standard deviation taken over the replicates.
Trips are filtered and grouped as report/preprocess/modechoice.py's observed_mode_trips()
does; transit is left out (its targets come from the On-Board Survey), so shares here are
of non-transit trips, within about a tenth of a point of the scorecard's targets.

    .venv/Scripts/python.exe -m report.preprocess.hts_mode_share_se

Not run on render: the survey doesn't change between runs. Rerun if the HTS files or the
trip filters change."""

from pathlib import Path

import numpy as np
import pandas as pd

from report.preprocess import modechoice as mcp

OUT_CSV = Path("data/hts_mode_share_se.csv")
REPLICATES = 200
SEED = 1
MODES = ["Drive Alone", "Shared Ride", "Non-Motorized"]


def hts_trips(repo_root: Path) -> pd.DataFrame:
    hts = pd.read_csv(repo_root / mcp.HTS_TRIPS_CSV, low_memory=False)
    hts = hts.rename(columns=mcp.CONFIG_HTS["col_map"]).query(mcp.CONFIG_HTS["filters"])
    hts["period"] = hts["period"].astype(str).replace({"AM": "PK", "PM": "PK", "MD": "OK", "EV": "OK"})
    hts["purpose"] = hts["purpose"].replace({"HBSch": "HBO"})
    hts.loc[hts["purpose"] == "HBC", "period"] = "PK"  # HBC is peak-only in the model
    hts["mode_raw"] = hts["mode_raw"].replace({"walk-to-transit": "transit", "drive-to-transit": "transit"})
    mode_map = mcp.CONFIG_HTS["mode_hierarchy_map"]
    for i, col in enumerate(mcp.HIER_COLS):
        hts[col] = hts["mode_raw"].map(lambda x, i=i: mode_map.get(x, [""] * 6)[i])
    nm_col = next(c for c in mcp.HIER_COLS if hts[c].eq("Non-Motorized").any())
    auto_col = next(c for c in mcp.HIER_COLS if hts[c].isin(["Drive Alone", "Shared Ride"]).any())
    hts["mode"] = np.where(hts[nm_col] == "Non-Motorized", "Non-Motorized", hts[auto_col])
    return hts[hts["mode"].isin(MODES)][["hh_id", "purpose", "period", "mode", "weight"]]


def _shares(df: pd.DataFrame, by: str) -> pd.Series:
    w = df.groupby([by, "mode"])["weight"].sum()
    return w / w.groupby(level=0).transform("sum")


def standard_errors(trips: pd.DataFrame) -> pd.DataFrame:
    rng = np.random.default_rng(SEED)
    households = trips["hh_id"].unique()
    rows_of = trips.groupby("hh_id").indices
    out = []
    for by in ("purpose", "period"):
        reps = []
        for _ in range(REPLICATES):
            pick = rng.choice(households, len(households))
            reps.append(_shares(trips.iloc[np.concatenate([rows_of[h] for h in pick])], by))
        se = pd.concat(reps, axis=1).std(axis=1)
        d = pd.DataFrame({"share_pct": _shares(trips, by) * 100, "se_pts": se * 100,
                          "n_trips": trips.groupby([by, "mode"]).size()})
        d.index.names = ["group", "mode"]
        out.append(d.reset_index().assign(by=by))
    res = pd.concat(out, ignore_index=True)
    res = res[res["mode"].isin(MODES)]
    res["households"], res["replicates"], res["seed"] = len(households), REPLICATES, SEED
    return res[["by", "group", "mode", "share_pct", "se_pts", "n_trips", "households", "replicates", "seed"]]


if __name__ == "__main__":
    root = Path(".")
    res = standard_errors(hts_trips(root))
    res.round({"share_pct": 2, "se_pts": 3}).to_csv(root / OUT_CSV, index=False)
    print(res.round(2).to_string(index=False))
    print(f"wrote {OUT_CSV}")
