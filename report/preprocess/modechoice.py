"""Mode Choice stage preprocessing -- extracted from report/3-modechoice.qmd
so the expensive per-run parsing (RegionShares_*.csv,
transit_brding_summary_node.csv, skim/trip OMX matrices) happens once per
tdmcalib run/import, not on every `quarto render`. See
report/preprocess/build_cache.py and report/README.md.

Two of the four loaders here (load_boardings, load_crt_dist) need the
observed on-board-survey data (df_obs/df_obs_agg) that report/3-modechoice.qmd
builds once, non-run-specific, in its own "PHASE 2" cells -- duplicated here
via _load_observed_data() rather than shared with the qmd directly, matching
every other stage's self-contained report/preprocess/ module. load_boardings
also needs load_tdm_agg()'s own output for the same run, so it calls that
function directly rather than re-deriving it -- the only cross-loader
dependency among this session's migrated stages so far.
"""

from pathlib import Path

import re

import numpy as np
import openmatrix as omx
import pandas as pd

from report import _validation_scripts as vs

# ==============================================================================
# Static config (mirrors report/3-modechoice.qmd's own CONFIGURATION cell --
# duplicated, not imported, since it's only defined inline in the qmd; keep
# in sync if that cell changes).
# ==============================================================================

CONFIG_HIERARCHY = {
    "mnm": "Motorized / Non-Motorized",
    "at": "Auto / Transit",
    "dasr": "Drive Alone / Shared Ride",
    "occ": "Shared Ride # of Occupants",
    "transit": "Transit Mode",
    "access": "Transit Access Mode",
}

CONFIG_OUTPUT = {
    "period": "Period",
    "purpose": "TripPurpose",
    "mode_group": "ModeGroup",
    "mode_detail": "Mode",
    "trips_model": "TripsModel",
    "trips_obs": "TripsObserved",
    "share_model": "ShareModel",
    "share_obs": "ShareObserved",
    "diff": "Difference",
    "pct_diff": "% Difference",
}

_MODES = [
    (4, "LCL", "Local Bus"),
    (5, "COR", "Core Bus"),
    (6, "EXP", "Express Bus"),
    (7, "LRT", "LRT"),
    (8, "CRT", "CRT"),
    (9, "BRT", "BRT"),
    (1, "MT", "Microtransit"),
]
_MODE_MAP = {k: n for c, a, n in _MODES for k in (c, a)}

CONFIG_OBS = {
    "col_map": {
        "ID": "id",
        "Purp5_text": "purpose",
        "PK_OK": "period",
        "Veh_Cat3p": "veh_own",
        "Ac_Mode2_Model": "access_mode",
        "Linked_Mode_txt": "transit_mode",
        "Mode_Fin": "boarding_mode",
        "trip_weight": "weight",
        "boarding_weight": "weight_board",
    },
    "filters": "transit_mode != 'MT' and DATE_TYPE == 'Weekday'",
    "mode_map": _MODE_MAP,
}

CONFIG_TDM_MAP = {
    "2) Non-Motorized": ["Non-Motorized", "", "", "", "", ""],
    "4) Auto 1 pers": ["Motorized", "Auto", "Drive Alone", "", "", ""],
    "4) Auto 2 pers": ["Motorized", "Auto", "Shared Ride", "Shared Ride 2 Occupants", "", ""],
    "4) Auto 3+pers": ["Motorized", "Auto", "Shared Ride", "Shared Ride 3+ Occupants", "", ""],
    "3) Transit": ["Motorized", "Transit", "", "", "", ""],
    "LCL Walk": ["", "", "", "", "Local Bus", "Walk"],
    "LCL Drive": ["", "", "", "", "Local Bus", "Drive"],
    "COR Walk": ["", "", "", "", "Core Bus", "Walk"],
    "COR Drive": ["", "", "", "", "Core Bus", "Drive"],
    "BRT Walk": ["", "", "", "", "BRT", "Walk"],
    "BRT Drive": ["", "", "", "", "BRT", "Drive"],
    "EXP Walk": ["", "", "", "", "Express Bus", "Walk"],
    "EXP Drive": ["", "", "", "", "Express Bus", "Drive"],
    "LRT Walk": ["", "", "", "", "LRT", "Walk"],
    "LRT Drive": ["", "", "", "", "LRT", "Drive"],
    "CRT Walk": ["", "", "", "", "CRT", "Walk"],
    "CRT Drive": ["", "", "", "", "CRT", "Drive"],
}

HIER_COLS = list(CONFIG_HIERARCHY.values())

SKIM_COLS = [
    "Board_FromSkim_LCL",
    "Board_FromSkim_COR",
    "Board_FromSkim_EXP",
    "Board_FromSkim_BRT",
    "Board_FromSkim_LRT",
    "Board_FromSkim_CRT",
]

# Mode Label | Skim Code (Col) | Mode ID (Row)
VALIDATION_CONFIG = [
    ("Local Bus", "LCL", 4),
    ("Core Bus", "COR", 5),
    ("Express Bus", "EXP", 6),
    ("BRT", "BRT", 9),
    ("LRT", "LRT", 7),
    ("CRT", "CRT", 8),
]

_STATION_STOP_NAMES = [
    "Provo Central", "Orem Central", "Vineyard", "American Fork", "Lehi", "Draper",
    "South Jordan", "Murray Central", "Salt Lake Central", "North Temple",
    "Woods Cross", "Farmington", "Layton", "Clearfield", "Roy", "Ogden Central",
]
_STATION_MODEL_N = [
    50024, 50029, 50030, 50035, 50040,
    10008, 10010, 10016, 10019, 10021, 10025, 10031, 10035, 10036, 10042, 10046,
]
DF_STATION_MASTER = pd.DataFrame(
    {"Stop_Name": _STATION_STOP_NAMES, "Model_N": _STATION_MODEL_N}
)

OBS_CSV = Path("data/UTA_OBS_2024_Linked_FactorAdjusted.csv")


def _load_observed_data(repo_root: Path):
    """df_obs (trip-level, with the Microtransit->Local Bus boarding_mode
    reclassification already applied -- report/3-modechoice.qmd applies
    this in place, later, before its own loaders run, so it must be applied
    here too to match) and df_obs_agg (period x purpose x hierarchy
    summary). Not run-specific -- same for every calibration run."""
    df_obs = pd.read_csv(repo_root / OBS_CSV, low_memory=False)
    df_obs = df_obs.rename(columns=CONFIG_OBS["col_map"])
    df_obs = df_obs.query(CONFIG_OBS["filters"])

    df_obs["transit_mode"] = df_obs["transit_mode"].map(CONFIG_OBS["mode_map"])
    df_obs["boarding_mode"] = df_obs["boarding_mode"].map(CONFIG_OBS["mode_map"])
    df_obs["purpose"] = df_obs["purpose"].replace({"HBSch": "HBO"})
    df_obs.loc[df_obs["purpose"] == "HBC", "period"] = "PK"

    # Detail rows: specific transit mode, blank high-level columns
    df_obs_detail = df_obs.groupby(
        ["period", "purpose", "transit_mode", "access_mode"], as_index=False
    )["weight"].sum()
    df_obs_detail = df_obs_detail.rename(
        columns={
            "transit_mode": CONFIG_HIERARCHY["transit"],
            "access_mode": CONFIG_HIERARCHY["access"],
        }
    )
    for col in [
        CONFIG_HIERARCHY["mnm"], CONFIG_HIERARCHY["at"],
        CONFIG_HIERARCHY["dasr"], CONFIG_HIERARCHY["occ"],
    ]:
        df_obs_detail[col] = ""

    # Summary rows: high-level columns, blank transit mode
    df_obs_summary = df_obs.groupby(["period", "purpose"], as_index=False)["weight"].sum()
    df_obs_summary[CONFIG_HIERARCHY["mnm"]] = "Motorized"
    df_obs_summary[CONFIG_HIERARCHY["at"]] = "Transit"
    for col in [
        CONFIG_HIERARCHY["dasr"], CONFIG_HIERARCHY["occ"],
        CONFIG_HIERARCHY["transit"], CONFIG_HIERARCHY["access"],
    ]:
        df_obs_summary[col] = ""

    df_obs_agg = pd.concat([df_obs_detail, df_obs_summary], ignore_index=True)
    df_obs_agg = df_obs_agg.rename(columns={"weight": CONFIG_OUTPUT["trips_obs"]})

    # CRITICAL FIX (matches report/3-modechoice.qmd's PHASE 5 cell): treat
    # surveyed Microtransit (Mode 1) as "Local Bus" for boardings validation
    # only, applied to df_obs itself, after df_obs_agg is already built above
    # (df_obs_agg's own transit_mode values are untouched by this).
    df_obs["boarding_mode"] = df_obs["boarding_mode"].replace("Microtransit", "Local Bus")

    return df_obs, df_obs_agg


def load_tdm_agg(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled trips by period x purpose x hierarchy, for one calibration
    run. Pure function of outputs_dir -- no shared/reference data needed
    (also called directly by load_boardings() for the same run, not just
    registered standalone in build_cache.py's LOADERS)."""
    tdm_dfs = []
    for period_key, period_label in [("RegionShares_Pk.csv", "PK"), ("RegionShares_Ok.csv", "OK")]:
        df_t = pd.read_csv(vs.find_one(outputs_dir, f"*{period_key}"))
        df_t["period"] = period_label
        tdm_dfs.append(df_t)

    df_tdm_raw = pd.concat(tdm_dfs)

    df_tdm_long = pd.melt(
        df_tdm_raw,
        id_vars=["period", "TripCategory"],
        value_vars=["HBCtrip", "HBOtrip", "HBWtrip", "NHBtrip"],
        var_name="purpose",
        value_name="trips",
    )
    df_tdm_long["purpose"] = df_tdm_long["purpose"].str.replace("trip", "")
    df_tdm_long["TripCategory"] = df_tdm_long["TripCategory"].str.strip()
    df_tdm_long["trips"] = pd.to_numeric(df_tdm_long["trips"], errors="coerce").fillna(0)

    df_tdm_long = df_tdm_long[df_tdm_long["TripCategory"].isin(CONFIG_TDM_MAP.keys())].copy()

    for i, col_name in enumerate(HIER_COLS):
        df_tdm_long[col_name] = df_tdm_long["TripCategory"].map(
            lambda x: CONFIG_TDM_MAP.get(x, [""] * 6)[i]
        )

    df_agg = df_tdm_long.groupby(["period", "purpose"] + HIER_COLS, as_index=False)["trips"].sum()
    return df_agg.rename(columns={"trips": CONFIG_OUTPUT["trips_model"]})


def load_boardings(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Boardings/trips validation views (by hierarchical mode, by mode
    surveyed, transfer ratio), for one calibration run."""
    df_obs, df_obs_agg = _load_observed_data(repo_root)
    df_tdm_agg_run = load_tdm_agg(calib_run, outputs_dir, repo_root)

    df_tdm_brd_raw = pd.read_csv(vs.find_one(outputs_dir, "*transit_brding_summary_node.csv"))

    def get_tdm_hier_boardings(skim_code):
        target_col = f"Board_FromSkim_{skim_code}"
        if target_col in df_tdm_brd_raw.columns:
            return df_tdm_brd_raw[target_col].sum()
        return 0

    def get_tdm_surv_boardings(mode_id):
        subset = df_tdm_brd_raw[df_tdm_brd_raw["Mode"] == mode_id]
        return subset[SKIM_COLS].sum().sum()

    validation_rows = []
    for mode_label, skim_code, mode_id in VALIDATION_CONFIG:
        trips_mod = df_tdm_agg_run[df_tdm_agg_run[CONFIG_HIERARCHY["transit"]] == mode_label][
            CONFIG_OUTPUT["trips_model"]
        ].sum()
        trips_obs = df_obs_agg[df_obs_agg[CONFIG_HIERARCHY["transit"]] == mode_label][
            CONFIG_OUTPUT["trips_obs"]
        ].sum()
        brd_mod_hier = get_tdm_hier_boardings(skim_code)
        brd_obs_hier = df_obs[df_obs["transit_mode"] == mode_label]["weight_board"].sum()
        brd_mod_surv = get_tdm_surv_boardings(mode_id)
        brd_obs_surv = df_obs[df_obs["boarding_mode"] == mode_label]["weight_board"].sum()
        validation_rows.append(
            {
                "Mode": mode_label,
                "Trips_Mod": trips_mod,
                "Trips_Tgt": trips_obs,
                "Board_Mod": brd_mod_hier,
                "Board_Tgt": brd_obs_hier,
                "Board_Surv_Mod": brd_mod_surv,
                "Board_Surv_Tgt": brd_obs_surv,
            }
        )

    df_val = pd.DataFrame(validation_rows)

    system_trips_obs = df_obs["weight"].sum()
    system_board_obs = df_obs["weight_board"].sum()
    system_board_mod = df_val["Board_Mod"].sum()
    total_row = {
        "Mode": "All",
        "Trips_Mod": df_val["Trips_Mod"].sum(),
        "Trips_Tgt": system_trips_obs,
        "Board_Mod": system_board_mod,
        "Board_Tgt": system_board_obs,
        "Board_Surv_Mod": system_board_mod,
        "Board_Surv_Tgt": system_board_obs,
    }
    df_val = pd.concat([df_val, pd.DataFrame([total_row])], ignore_index=True)

    def make_view_df(title, col_mod, col_tgt):
        df = df_val[["Mode", col_mod, col_tgt]].copy()
        df.columns = ["Mode", "Model", "Target"]
        df["Title"] = title
        df["Difference"] = df["Model"] - df["Target"]
        df["% Difference"] = (df["Difference"] / df["Target"]).fillna(0)
        return df

    df_v1 = make_view_df("Trips by Hierarchical Mode", "Trips_Mod", "Trips_Tgt")
    df_v2 = make_view_df("Boardings by Hierarchical Mode", "Board_Mod", "Board_Tgt")
    df_v3 = make_view_df("Boardings by Mode Surveyed", "Board_Surv_Mod", "Board_Surv_Tgt")

    df_v4 = df_val[["Mode"]].copy()
    df_v4["Model"] = df_val["Board_Mod"] / df_val["Trips_Mod"].replace(0, np.nan)
    df_v4["Target"] = df_val["Board_Tgt"] / df_val["Trips_Tgt"].replace(0, np.nan)
    df_v4["Title"] = "Transfer Ratio"
    df_v4["Difference"] = df_v4["Model"] - df_v4["Target"]
    df_v4["% Difference"] = (df_v4["Difference"] / df_v4["Target"]).fillna(0)

    return pd.concat([df_v1, df_v2, df_v3, df_v4], ignore_index=True)


def load_mod_boarding(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """CRT boardings/alightings by station (averaged), for one calibration
    run."""
    df = (
        pd.read_csv(vs.find_one(outputs_dir, "*transit_brding_summary_node.csv"))
        .query("Mode == 8")
        .groupby(["N", "AccessMode"])[["Board", "Alight"]]
        .sum()
        .mean(axis=1)
        .reset_index(name="Boardings")
    )
    df = df.merge(
        DF_STATION_MASTER[["Stop_Name", "Model_N"]], left_on="N", right_on="Model_N", how="left"
    )
    df["Access_Type"] = df["AccessMode"].str.title()
    df["Source"] = "Modeled"
    return df


def _load_skm(outputs_dir: Path, filename: str):
    with omx.open_file(outputs_dir / filename) as f:
        return np.array(f["D8"])


def _load_trips(outputs_dir: Path, filename: str, matrix: str):
    # values are trips x 100, so divide
    with omx.open_file(outputs_dir / filename) as f:
        return np.array(f[matrix]) / 100.0


def load_crt_dist(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """CRT trip distance frequency (modeled + observed, distance looked up
    from the modeled skim in both cases), for one calibration run."""
    df_obs, _df_obs_agg = _load_observed_data(repo_root)

    skm_w8_pk = _load_skm(outputs_dir, "skm_w8_Pk.omx")
    skm_w8_ok = _load_skm(outputs_dir, "skm_w8_Ok.omx")
    skm_d8_pk = _load_skm(outputs_dir, "skm_d8_Pk.omx")
    skm_d8_ok = _load_skm(outputs_dir, "skm_d8_Ok.omx")

    trp_w8_pk = _load_trips(outputs_dir, "AllTrips_Pk.omx", "wCRT")
    trp_w8_ok = _load_trips(outputs_dir, "AllTrips_Ok.omx", "wCRT")
    trp_d8_pk = _load_trips(outputs_dir, "AllTrips_Pk.omx", "dCRT")
    trp_d8_ok = _load_trips(outputs_dir, "AllTrips_Ok.omx", "dCRT")

    _model_chunks = []
    for trips, skm, period, access in [
        (trp_w8_pk, skm_w8_pk, "PK", "Walk"),
        (trp_w8_ok, skm_w8_ok, "OK", "Walk"),
        (trp_d8_pk, skm_d8_pk, "PK", "Drive"),
        (trp_d8_ok, skm_d8_ok, "OK", "Drive"),
    ]:
        mask = trips > 0
        _model_chunks.append(
            pd.DataFrame(
                {
                    "Distance": skm[mask],
                    "Trips": trips[mask],
                    "Period": period,
                    "AccessMode": access,
                    "Source": "Modeled",
                }
            )
        )
    df_crt_model = pd.concat(_model_chunks, ignore_index=True)

    df_crt_obs_raw = df_obs[df_obs["transit_mode"] == "CRT"].copy()

    _skim_map = {
        ("PK", "Walk"): skm_w8_pk,
        ("PK", "Drive"): skm_d8_pk,
        ("OK", "Walk"): skm_w8_ok,
        ("OK", "Drive"): skm_d8_ok,
    }

    _obs_chunks = []
    for (period, access), grp in df_crt_obs_raw.groupby(["period", "access_mode"]):
        skm = _skim_map.get((period, access))
        if skm is None:
            continue
        grp = grp.dropna(subset=["p_TAZID", "a_TAZID"])
        if grp.empty:
            continue
        r = grp["p_TAZID"].astype(int).values - 1
        c = grp["a_TAZID"].astype(int).values - 1
        valid = (r >= 0) & (r < skm.shape[0]) & (c >= 0) & (c < skm.shape[1])
        _obs_chunks.append(
            pd.DataFrame(
                {
                    "Distance": skm[r[valid], c[valid]],
                    "Trips": grp["weight"].values[valid],
                    "Period": period,
                    "AccessMode": access,
                    "Source": "Target",
                }
            )
        )

    df_crt_obs = (
        pd.concat(_obs_chunks, ignore_index=True)
        if _obs_chunks
        else pd.DataFrame(columns=["Distance", "Trips", "Period", "AccessMode", "Source"])
    )

    df_all = (
        pd.concat([df_crt_model, df_crt_obs], ignore_index=True)
        .query("Distance > 0 and Distance < 200")  # guard against skim fill-values
    )
    # Raw skim/trip-matrix rows are one per non-zero OD cell (millions of
    # rows, most with near-zero trip weight) -- the chart only ever needs
    # total trips per distance value (client-side binning in 3-modechoice.qmd
    # sums Trips within each bucket), so collapse OD pairs sharing the same
    # rounded distance before this ever reaches ojs_define(). Non-lossy for
    # the chart, ~2000x smaller payload.
    df_all["Distance"] = df_all["Distance"].round(2)
    return (
        df_all.groupby(["Distance", "Period", "AccessMode", "Source"], as_index=False)["Trips"]
        .sum()
        .round({"Trips": 4})
    )


# ==============================================================================
# Mode choice constants: IVT equivalents + calibration convergence
# ==============================================================================
# Reads the mc_*.csv files tdmcalib captures into runs/<id>/ (see
# src/tdmcalib/mc_constants.py) -- replaces running the TDM's own
# calib_const/_constant-ivt-equivalents and _constant-calibration-trends
# notebooks by hand. A run without those files (curated before capture
# existed and not backfilled) just gets empty frames, not a failed build.

MC_IVT_COLS = [
    "purpose", "period", "source", "asc_name", "label", "segment", "category",
    "asc_value", "ivt_coef", "ivt_raw", "order",
]
MC_COMBINED_COLS = [
    "purpose", "period", "source", "alternative", "segment", "label", "category",
    "total_ivt", "components", "order",
]
MC_ITER_COLS = ["purpose", "period", "iteration", "asc_name", "label", "group", "asc_value"]
MC_CONV_COLS = [
    "purpose", "period", "iteration", "converge_threshold", "converge_count",
    "metric", "target", "model", "diff", "converged",
]

_VEH_SEGS = ["0veh", "1veh", "2veh"]
_TRANSIT_LINES = ("lcl", "cor", "exp", "brt", "lrt", "crt")
_CRT_BINS = ["LT05", "0515", "1525", "2535", "3545", "GT45"]

# Every leaf utility in tdm/2_ModelScripts/4_ModeChoice/block/
# {HBW_HBO,NHB_HBC}_calculate_utilities.block is
#   (sum of its ASCs + ivt_coef * IVT + ...) / (product of its nest parameters)
# -- constants and IVT share one denominator, so a constant's IVT equivalent
# is simply -ASC / ivt_coef, with no nest scaling. The ASCs each leaf adds
# (verified against those blocks; HBW_HBO_calculate_asc.block lists
# motor/walk/auto/alone/sr2/walkacc/wLCL/dLCL as reference -- no constant):
_LEAF_ASCS = (
    [
        ("Drive alone", "auto", []),
        ("Drive alone toll", "auto", ["toll"]),
        ("SR2", "auto", ["shared"]),
        ("SR2 HOV", "auto", ["hov", "shared"]),
        ("SR2 toll", "auto", ["toll", "shared"]),
        ("SR3+", "auto", ["sr3", "shared"]),
        ("SR3+ HOV", "auto", ["hov", "sr3", "shared"]),
        ("SR3+ toll", "auto", ["toll", "sr3", "shared"]),
        ("Walk", "nonmotor", ["nonmotor"]),
        ("Bike", "nonmotor", ["bike", "nonmotor"]),
        ("Walk to local bus", "walk_transit", ["transit"]),
        ("Walk to core bus", "walk_transit", ["wCOR", "transit"]),
        ("Walk to express bus", "walk_transit", ["wEXP", "transit"]),
        ("Walk to BRT", "walk_transit", ["wBRT", "transit"]),
        ("Walk to LRT", "walk_transit", ["wLRT", "transit"]),
    ]
    + [(f"Walk to CRT {b}", "walk_transit", [f"wCRT{b}", "transit"]) for b in _CRT_BINS]
    + [
        ("Drive to local bus", "drive_transit", ["driveacc", "transit"]),
        ("Drive to core bus", "drive_transit", ["dCOR", "driveacc", "transit"]),
        ("Drive to express bus", "drive_transit", ["dEXP", "driveacc", "transit"]),
        ("Drive to BRT", "drive_transit", ["dBRT", "driveacc", "transit"]),
        ("Drive to LRT", "drive_transit", ["dLRT", "driveacc", "transit"]),
    ]
    + [(f"Drive to CRT {b}", "drive_transit", [f"dCRT{b}", "driveacc", "transit"]) for b in _CRT_BINS]
)


def _split_asc(name):
    core = name[4:] if name.lower().startswith("asc_") else name
    for seg in ("all", *_VEH_SEGS):
        if core.endswith("_" + seg):
            return core[: -len(seg) - 1], seg
    return core, ""


def _asc_label(base, seg):
    return base + (f" ({seg})" if seg and seg != "all" else "")


def _asc_category(base):
    b = base.lower()
    if b in ("nonmotor", "bike", "walk"):
        return "nonmotor"
    if b in ("transit", "driveacc", "walkacc"):
        return b
    if b in ("shared", "sr3", "hov", "toll"):
        return "auto"
    if b[:1] == "w" and b[1:4] in _TRANSIT_LINES:
        return "walk_transit"
    if b[:1] == "d" and b[1:4] in _TRANSIT_LINES:
        return "drive_transit"
    return "other"


def _iter_group(base):
    """Small groups (<= 6 constants) for the convergence chart's selector."""
    b = base.lower()
    if b.startswith("wcrt"):
        return "Walk to CRT (by distance)"
    if b.startswith("dcrt"):
        return "Drive to CRT (by distance)"
    return {
        "walk_transit": "Walk to transit (non-CRT)",
        "drive_transit": "Drive to transit (non-CRT)",
        "nonmotor": "Non-motorized",
        "transit": "Transit", "driveacc": "Transit access", "walkacc": "Transit access",
        "auto": "Auto (shared / HOV / toll)",
    }.get(_asc_category(base), "Other")


def _read_mc(outputs_dir, name):
    p = Path(outputs_dir) / name
    return pd.read_csv(p) if p.is_file() else None


def _final_constants(outputs_dir):
    """The constants behind this run's result per purpose/period: the last
    calibration iteration on a CALIB_MC=1 run, else coeffs/ as pinned."""
    df = _read_mc(outputs_dir, "mc_constants.csv")
    if df is None or df.empty:
        return None
    parts = []
    for _, g in df.groupby(["purpose", "period"], sort=False):
        cal = g[g["source"] == "calib_const"]
        if not cal.empty:
            last = int(cal["iteration"].max())
            parts.append(cal[cal["iteration"] == last].assign(source=f"calibration iteration {last}"))
        else:
            parts.append(g[g["source"] == "coeffs"].assign(source="coeffs (pinned TDM)"))
    return pd.concat(parts, ignore_index=True)


def _ivt_coefs(outputs_dir):
    coefs = _read_mc(outputs_dir, "mc_coefficients.csv")
    if coefs is None:
        return None
    return {
        p: float(v)
        for p, n, v in zip(coefs["purpose"], coefs["name"], coefs["value"])
        if n.lower() == f"ivt_coef_{p.lower()}"
    }


def load_mc_ivt(calib_run, outputs_dir, repo_root):
    """One row per ASC: its IVT equivalent, -ASC / ivt_coef (minutes)."""
    df = _final_constants(outputs_dir)
    ivt = _ivt_coefs(outputs_dir)
    if df is None or ivt is None:
        return pd.DataFrame(columns=MC_IVT_COLS)
    rows = []
    for i, r in enumerate(df.itertuples(index=False)):
        base, seg = _split_asc(r.asc_name)
        coef = ivt.get(r.purpose, np.nan)
        rows.append({
            "purpose": r.purpose, "period": r.period, "source": r.source,
            "asc_name": r.asc_name, "label": _asc_label(base, seg), "segment": seg,
            "category": _asc_category(base), "asc_value": float(r.asc_value),
            "ivt_coef": coef, "ivt_raw": -float(r.asc_value) / coef if coef else np.nan, "order": i,
        })
    return pd.DataFrame(rows, columns=MC_IVT_COLS)


def load_mc_ivt_combined(calib_run, outputs_dir, repo_root):
    """One row per alternative (and vehicle segment, where any of its
    constants is segmented): the IVT equivalent of every constant its
    utility adds (see _LEAF_ASCS). A constant the purpose doesn't define
    counts as 0, the same as Cube's unset variable."""
    df = _final_constants(outputs_dir)
    ivt = _ivt_coefs(outputs_dir)
    if df is None or ivt is None:
        return pd.DataFrame(columns=MC_COMBINED_COLS)
    rows = []
    for (purp, per), g in df.groupby(["purpose", "period"], sort=False):
        vals = {}
        for name, v in zip(g["asc_name"], g["asc_value"]):
            vals[_split_asc(name)] = float(v)
        coef = ivt.get(purp, np.nan)
        segmented = any(s in _VEH_SEGS for _, s in vals)
        source = g["source"].iloc[0]

        def lookup(base, seg):
            for s in (seg, "all", ""):
                if (base, s) in vals:
                    return vals[(base, s)]
            return None

        for i, (alt, cat, bases) in enumerate(_LEAF_ASCS):
            fan = segmented and any((b, "0veh") in vals for b in bases)
            for j, seg in enumerate(_VEH_SEGS if fan else [""]):
                parts = [(b, lookup(b, seg)) for b in bases]
                parts = [(b, v) for b, v in parts if v is not None]
                total = sum(-v / coef for _, v in parts) if coef else np.nan
                rows.append({
                    "purpose": purp, "period": per, "source": source,
                    "alternative": alt, "segment": seg,
                    "label": alt + (f" ({seg})" if seg else ""), "category": cat,
                    "total_ivt": total,
                    "components": "; ".join(f"{b} {-v / coef:+.1f}" for b, v in parts) if coef else "",
                    "order": i * 10 + j,
                })
    return pd.DataFrame(rows, columns=MC_COMBINED_COLS)


def load_mc_const_iter(calib_run, outputs_dir, repo_root):
    """Per-iteration constants from a CALIB_MC=1 run (empty otherwise)."""
    df = _read_mc(outputs_dir, "mc_constants.csv")
    if df is None:
        return pd.DataFrame(columns=MC_ITER_COLS)
    df = df[df["source"] == "calib_const"].copy()
    if df.empty:
        return pd.DataFrame(columns=MC_ITER_COLS)
    df["iteration"] = df["iteration"].astype(int)
    parts = [_split_asc(n) for n in df["asc_name"]]
    df["label"] = [_asc_label(b, s) for b, s in parts]
    df["group"] = [_iter_group(b) for b, _ in parts]
    return df[MC_ITER_COLS].reset_index(drop=True)


def load_mc_convergence(calib_run, outputs_dir, repo_root):
    """Convergence/status log rows from a CALIB_MC=1 run (empty otherwise)."""
    df = _read_mc(outputs_dir, "mc_convergence_log.csv")
    if df is None or df.empty:
        return pd.DataFrame(columns=MC_CONV_COLS)
    for c in MC_CONV_COLS[2:]:
        if c != "metric":
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df[MC_CONV_COLS]


DC_LOG = "py_LogFile - mc_HBW_dest_choice.txt"
DC_CONV_COLS = ["calib_run", "iter", "pct_conv", "converged"]
_DC_LINE = re.compile(r"Iteration (\d+): ([\d.]+)% of zones converged")


def load_dc_convergence(calib_run, outputs_dir, repo_root):
    """HBW destination choice attraction balancing (tdm/2_ModelScripts/
    _Python/mc_HBW_dest_choice.py), one row per iteration: the share of
    zones whose modeled HBW attractions are within 2% or 10 trips of the
    target. The model stops past 99% or after 10 iterations; `converged`
    flags the iteration that passed. Read from the script's log, the only
    place it's written. Empty for runs curated before the log was."""
    path = Path(outputs_dir) / DC_LOG
    if not path.is_file():
        return pd.DataFrame(columns=DC_CONV_COLS)
    rows = [(int(i), float(p) / 100) for i, p in _DC_LINE.findall(path.read_text(errors="replace"))]
    if not rows:
        return pd.DataFrame(columns=DC_CONV_COLS)
    df = pd.DataFrame(rows, columns=["iter", "pct_conv"]).assign(calib_run=calib_run)
    df["converged"] = df["pct_conv"] > 0.99
    return df[DC_CONV_COLS]


# ---------------------------------------------------------------------------
# Mode share comparison shared by report/3-modechoice.qmd and
# report/scorecard.qmd: HTS 2023 (auto / non-motorized) + OBS 2024 (transit)
# observed trips vs every run's cached tdm_agg.
# ---------------------------------------------------------------------------

HTS_TRIPS_CSV = Path("data/UT_HTS_2023_Linked_Trips.csv")
HTS_HH_CSV = Path("data/UT_HTS_2023_Households.csv")

CONFIG_HTS = {
    "col_map": {
        "unique_id": "id",
        "PURP5_t": "purpose",
        "depart_per": "period",
        "num_vehicles_4cat": "veh_own",
        "model_trip_mode_WFv10": "mode_raw",
        "trip_weight": "weight",
        "pSUBAREAID": "prod_area",
        "aSUBAREAID": "attr_area",
    },
    "filters": "prod_area == 1 and attr_area == 1 and mode_raw != 'school_bus'",
    # HTS raw modes -> hierarchy groups [MnM, AT, DASR, Occ, Transit, Access]
    "mode_hierarchy_map": {
        "bike": ["Non-Motorized", "", "", "", "", ""],
        "walk": ["Non-Motorized", "", "", "", "", ""],
        "auto-sov": ["Motorized", "Auto", "Drive Alone", "", "", ""],
        "auto-occ2": ["Motorized", "Auto", "Shared Ride", "Shared Ride 2 Occupants", "", ""],
        "auto-occ3p": ["Motorized", "Auto", "Shared Ride", "Shared Ride 3+ Occupants", "", ""],
        "transit": ["Motorized", "Transit", "", "", "", ""],
    },
}


def observed_mode_trips(repo_root: Path) -> pd.DataFrame:
    """Observed trips by period x purpose x mode hierarchy: HTS 2023 for
    auto / non-motorized (its transit rows dropped) plus OBS 2024 for all
    transit (summary + mode/access detail rows) -- column TripsObserved.
    Same for every calibration run."""
    hts = pd.read_csv(repo_root / HTS_TRIPS_CSV, low_memory=False)
    hh = pd.read_csv(repo_root / HTS_HH_CSV, low_memory=False)
    hts = hts.merge(hh[["hh_id", "num_vehicles_4cat"]], on="hh_id", how="left")
    hts = hts.rename(columns=CONFIG_HTS["col_map"]).query(CONFIG_HTS["filters"])
    hts["period"] = hts["period"].astype(str).replace({"AM": "PK", "PM": "PK", "MD": "OK", "EV": "OK"})
    hts["purpose"] = hts["purpose"].replace({"HBSch": "HBO"})
    hts.loc[hts["purpose"] == "HBC", "period"] = "PK"  # HBC is peak-only in the model
    hts["mode_raw"] = hts["mode_raw"].replace({"walk-to-transit": "transit", "drive-to-transit": "transit"})
    mode_map = CONFIG_HTS["mode_hierarchy_map"]
    for i, col in enumerate(HIER_COLS):
        hts[col] = hts["mode_raw"].map(lambda x, i=i: mode_map.get(x, [""] * 6)[i])
    # hybrid: transit comes from OBS, not HTS
    hts = hts[hts[CONFIG_HIERARCHY["at"]] != "Transit"]
    hts_agg = hts.groupby(["period", "purpose"] + HIER_COLS, as_index=False)["weight"].sum()
    hts_agg = hts_agg.rename(columns={"weight": CONFIG_OUTPUT["trips_obs"]})

    _, obs_agg = _load_observed_data(repo_root)
    return pd.concat([hts_agg, obs_agg], ignore_index=True).fillna("")


def mode_share_compare(tdm_agg: pd.DataFrame, observed: pd.DataFrame) -> pd.DataFrame:
    """Model (cache tdm_agg, any number of runs) vs observed trips at every
    hierarchy level: one row per ModeGroup x Mode x Period (PK/OK/DY) x
    TripPurpose (incl. 'All') x calib_run with TripsModel, TripsObserved,
    AllModel/AllObs (the level's totals), Model / Target shares, and
    Difference (share points)."""
    tm, to = CONFIG_OUTPUT["trips_model"], CONFIG_OUTPUT["trips_obs"]
    comp = pd.merge(tdm_agg, observed, on=["period", "purpose"] + HIER_COLS, how="outer").fillna(0)
    frames = []
    for col in CONFIG_HIERARCHY.values():
        # only rows that belong to this level (OBS detail rows have a blank
        # high-level column, and vice versa) -- prevents double counting
        sub = comp[comp[col] != ""].copy()
        view = sub.groupby([col, "period", "purpose", "calib_run"], as_index=False)[[tm, to]].sum()
        dy = view.groupby([col, "purpose", "calib_run"], as_index=False).sum(numeric_only=True)
        dy["period"] = "DY"
        view = pd.concat([view, dy])
        allp = view.groupby([col, "period", "calib_run"], as_index=False).sum(numeric_only=True)
        allp["purpose"] = "All"
        view = pd.concat([view, allp])
        totals = view.groupby(["period", "purpose", "calib_run"], as_index=False).sum(numeric_only=True)
        totals = totals.rename(columns={tm: "AllModel", to: "AllObs"})
        view = view.merge(totals, on=["period", "purpose", "calib_run"], how="left")
        view[CONFIG_OUTPUT["share_model"]] = view[tm] / view["AllModel"].replace(0, np.nan)
        view[CONFIG_OUTPUT["share_obs"]] = view[to] / view["AllObs"].replace(0, np.nan)
        view[CONFIG_OUTPUT["mode_group"]] = col
        view = view.rename(columns={col: CONFIG_OUTPUT["mode_detail"]})
        frames.append(view)
    out = pd.concat(frames, ignore_index=True).rename(columns={"period": "Period", "purpose": "TripPurpose"})
    out = out.rename(columns={CONFIG_OUTPUT["share_model"]: "Model", CONFIG_OUTPUT["share_obs"]: "Target"})
    out["Difference"] = out["Model"] - out["Target"]
    return out
