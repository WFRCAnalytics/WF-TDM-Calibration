"""Trip Distribution & HBW Destination Choice stage preprocessing --
extracted from report/2-distribution.qmd so the expensive per-run parsing
(OMX skims/trip matrices, household-disaggregation files) happens once per
tdmcalib run/import, not on every `quarto render`. See
report/preprocess/build_cache.py and report/README.md.

The household-disaggregation files are curated from Cube Voyager .dbf
outputs, but curation always converts a .dbf to CSV (src/tdmcalib/outputs.py's
_write_dbf_as_csv()), so they're read here as plain CSV, not via dbfread.

Static/shared reference data (TAZ shapefile, HTS survey CSVs) isn't
run-specific, so it's duplicated here rather than shared with the qmd file
(which isn't itself importable) -- same pattern as the other preprocess
modules. See report/preprocess/modechoice.py's _load_observed_data() for the
precedent."""

from functools import reduce
from pathlib import Path

import geopandas as gpd
import re

import numpy as np
import openmatrix as omx
import pandas as pd

TAZ_SHP = Path("data/4-assignhwy/taz/WFv1000_TAZ.shp")
HTS_TRIPS_CSV = Path("data/UT_HTS_2023_Linked_Trips.csv")
HTS_HH_CSV = Path("data/UT_HTS_2023_Households.csv")
SKM_OBS_OMX = Path("data/trips_output_CVM_PVM.omx")

# ------------------------------------------------------------------ #
# Static purpose/matrix-name maps -- duplicated from 2-distribution.qmd's
# "CONFIGURATION"/"1. Define Standardization Maps" cells
# ------------------------------------------------------------------ #
PURP_MATS = ["HBW", "HBShp", "HBOth", "HBSch_Pr", "HBSch_Sc", "HBC", "NHBW", "NHBNW"]
TRUCK_MATS = [
    "II_LT", "II_MD", "II_HV",
    "II_LT_D2D", "II_LT_HnS", "II_LT_Lcl", "II_LT_Reg", "II_LT_LHl", "II_LT_Unk",
    "II_MD_D2D", "II_MD_HnS", "II_MD_Lcl", "II_MD_Reg", "II_MD_LHl", "II_MD_Unk", "II_MD_Adj",
    "II_HV_D2D", "II_HV_HnS", "II_HV_Lcl", "II_HV_Reg", "II_HV_LHl", "II_HV_Unk", "II_HV_Adj",
]
EXT_MATS = ["IX", "XI", "IX_MD", "XI_MD", "IX_HV", "XI_HV"]

PURP_MATS_OBS = ["HBW", "HBSHP", "HBOTH", "HBSCH_PR", "HBSCH_SC", "HBC", "NHBW", "NHBNW"]
TRUCK_MATS_OBS = [mat for mat in TRUCK_MATS if mat not in ["II_LT", "II_MD", "II_HV"]]
EXT_MATS_OBS = ["IX", "XI", "IX_MD", "XI_MD", "IX_HV", "XI_HV"]

PURP_MATS_SKIM = ["HBW", "HBShp", "HBOth", "NHBW", "NHBNW", "HBS", "LT", "MD", "HV", "Ext"]

MOD_TRIP_MAP = {"II_LT": "LT", "II_MD": "MD", "II_HV": "HV"}
OBS_TRIP_MAP = {
    "HBSHP": "HBShp", "HBOTH": "HBOth", "HBSCH_PR": "HBSch_Pr", "HBSCH_SC": "HBSch_Sc",
}
SKIM_JOIN_MAP = {
    "IX": "Ext", "XI": "Ext", "IX_MD": "Ext", "XI_MD": "Ext", "IX_HV": "Ext", "XI_HV": "Ext",
    "HBSch_Pr": "HBS", "HBSch_Sc": "HBS",
    "II_LT_D2D": "LT", "II_LT_HnS": "LT", "II_LT_Lcl": "LT", "II_LT_Reg": "LT",
    "II_LT_LHl": "LT", "II_LT_Unk": "LT",
    "II_MD_D2D": "MD", "II_MD_HnS": "MD", "II_MD_Lcl": "MD", "II_MD_Reg": "MD",
    "II_MD_LHl": "MD", "II_MD_Unk": "MD", "II_MD_Adj": "MD",
    "II_HV_D2D": "HV", "II_HV_HnS": "HV", "II_HV_Lcl": "HV", "II_HV_Reg": "HV",
    "II_HV_LHl": "HV", "II_HV_Unk": "HV", "II_HV_Adj": "HV",
}

_HBW_VEH_FILES = [
    "pa_HBW_0veh_hi.omx",
    "pa_HBW_0veh_lo.omx",
    "pa_HBW_1veh_hi.omx",
    "pa_HBW_1veh_lo.omx",
    "pa_HBW_2veh_hi_noXI.omx",
    "pa_HBW_2veh_lo_noXI.omx",
]


def _load_taz(repo_root: Path) -> gpd.GeoDataFrame:
    """No .to_crs() -- matches 2-distribution.qmd's own (unprojected) read."""
    return gpd.read_file(repo_root / "report" / TAZ_SHP, low_memory=False)


def _iter_omx_sources(omx_path: Path):
    """Yields every physical OMX file backing omx_path -- normally just
    omx_path itself, but tdmcalib's output curation splits an oversized
    multi-tab matrix into one file per tab instead (see
    src/tdmcalib/outputs.py's _split_omx_by_tab()), named
    "<stem>__<tab>.omx" and left as siblings of where the combined file
    would have been. Raises if neither the combined file nor any split
    sibling exists, so a genuinely missing output still fails loudly."""
    if omx_path.exists():
        yield omx_path
        return
    split_paths = sorted(omx_path.parent.glob(f"{omx_path.stem}__*{omx_path.suffix}"))
    if not split_paths:
        raise FileNotFoundError(
            f"{omx_path} not found (and no split '{omx_path.stem}__*{omx_path.suffix}' siblings either)"
        )
    yield from split_paths


def _iter_omx_matrices(omx_path, matrix_names):
    """Yields (mat_name, 2-D float array) for each name in matrix_names,
    one at a time (a full matrix is ~100MB, so callers shouldn't have them
    all in memory at once), reading from whichever physical file (combined
    or per-tab split -- see _iter_omx_sources()) holds it. A name found in
    no source prints a warning and is skipped, same as the combined-file-only
    loaders this replaces did. Yield order is by source file, then
    matrix_names order within it."""
    found = set()
    for path in _iter_omx_sources(Path(omx_path)):
        with omx.open_file(path, "r") as f:
            available = set(f.list_matrices())
            for mat_name in matrix_names:
                if mat_name in available and mat_name not in found:
                    found.add(mat_name)
                    yield mat_name, f[mat_name][:].astype(float)
    for mat_name in matrix_names:
        if mat_name not in found:
            print(f"Warning: {mat_name} not found in OMX")


def _extract_omx_to_df(omx_path, matrix_names, val_col_name, rename_dict=None, optional_missing=None):
    df_list = []
    found = set()
    taz_ids = np.arange(1, 3630)
    rename_lookup = {k.upper(): v for k, v in (rename_dict or {}).items()}
    optional_missing = {m.upper() for m in (optional_missing or [])}

    for path in _iter_omx_sources(Path(omx_path)):
        with omx.open_file(path, "r") as f:
            matrix_lookup = {mat.upper(): mat for mat in f.list_matrices()}

            for mat_name in matrix_names:
                mat_key = mat_name.upper()
                if mat_key in found:
                    continue
                actual_mat_name = matrix_lookup.get(mat_key)
                if actual_mat_name is None:
                    continue
                found.add(mat_key)

                mat = np.array(f[actual_mat_name]).astype(float)
                ii, jj = np.nonzero(mat)
                std_purpose = rename_lookup.get(mat_key, mat_name)

                df_list.append(pd.DataFrame({
                    "i": taz_ids[ii],
                    "j": taz_ids[jj],
                    val_col_name: mat[ii, jj],
                    "Purpose": std_purpose,
                }))

    for mat_name in matrix_names:
        if mat_name.upper() not in found and mat_name.upper() not in optional_missing:
            print(f"Warning: {mat_name} not found in OMX")

    if df_list:
        return pd.concat(df_list, ignore_index=True)
    return pd.DataFrame(columns=["i", "j", val_col_name, "Purpose"])


def load_mod_trips_dist_gc(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled trips joined to observed trips (shared HTS-derived skim) plus
    distance/generalized-cost skims, for one calibration run.

    Dist/GC skims are dense (every TAZ pair has a nonzero distance/
    generalized cost, unlike the genuinely sparse trip tables), so
    mod_dist/mod_gc are each ~118M rows on this network's ~3629 TAZs --
    merged into df (bounded by mod_trips/obs_trips' size, ~40-50M rows) one
    at a time with its own intermediate freed right after (`del` + a manual
    gc.collect(), since Python's refcounting alone doesn't reliably reclaim
    a many-GiB DataFrame fast enough before the next allocation), rather
    than holding both ~118M-row skim frames (plus mod_trips/obs_trips/df)
    live at once -- that peak was enough to MemoryError on this network's
    two largest runs (C71/C72) once this function started getting called
    twice per run (see load_dist_gc_avg()/load_dist_gc_tlf(), below)."""
    import gc

    obs_trips = _extract_omx_to_df(
        repo_root / SKM_OBS_OMX,
        PURP_MATS_OBS + TRUCK_MATS_OBS + EXT_MATS_OBS,
        "Trips_Tgt",
        rename_dict=OBS_TRIP_MAP,
    )

    mod_trips = _extract_omx_to_df(
        outputs_dir / "PA_AllPurp_GRAVITY.omx",
        PURP_MATS + TRUCK_MATS + EXT_MATS,
        "Trips_Mod",
        rename_dict=MOD_TRIP_MAP,
    )

    df = pd.merge(mod_trips, obs_trips, on=["i", "j", "Purpose"], how="outer")
    del mod_trips, obs_trips
    gc.collect()
    df["Trips_Mod"] = df["Trips_Mod"].fillna(0)
    df["Trips_Tgt"] = df["Trips_Tgt"].fillna(0)
    df["Skim_Purpose"] = df["Purpose"].map(lambda x: SKIM_JOIN_MAP.get(x, x)).astype("category")

    # category dtype for the join key -- merging on a plain string column
    # factorizes the full column on each side (pandas/pyarrow has to hash
    # every value), which on mod_dist/mod_gc's ~118M rows was itself enough
    # to fail a ~1.3GB allocation even with GBs of RAM free system-wide
    # (fragmentation, not true exhaustion); category dtype pre-factorizes
    # Skim_Purpose's handful of distinct values into small integer codes,
    # so the merge only has to compare those instead of hashing full
    # strings on a hundred-million-plus rows.
    mod_dist = _extract_omx_to_df(outputs_dir / "skm_DY_Dist.omx", PURP_MATS_SKIM, "Dist")
    mod_dist = mod_dist.rename(columns={"Purpose": "Skim_Purpose"})
    mod_dist["Skim_Purpose"] = mod_dist["Skim_Purpose"].astype("category")
    df = pd.merge(df, mod_dist, on=["i", "j", "Skim_Purpose"], how="left")
    del mod_dist
    gc.collect()

    mod_gc = _extract_omx_to_df(outputs_dir / "skm_DY_GC.omx", PURP_MATS_SKIM, "GC")
    mod_gc = mod_gc.rename(columns={"Purpose": "Skim_Purpose"})
    mod_gc["Skim_Purpose"] = mod_gc["Skim_Purpose"].astype("category")
    df = pd.merge(df, mod_gc, on=["i", "j", "Skim_Purpose"], how="left")
    del mod_gc
    gc.collect()

    df = df.drop(columns=["Skim_Purpose"])
    df["Dist"] = df["Dist"].fillna(0)
    df["GC"] = df["GC"].fillna(0)
    return df


def load_dist_gc_avg(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Weighted-average Dist/GC trip length by Purpose x DataSource (Model
    vs. Target), for one calibration run -- a small aggregate of
    load_mod_trips_dist_gc()'s full TAZ-pair-by-purpose join (~49M rows for
    a typical run), computed here at cache-build time instead of from the
    raw join on every render. Replaces report/2-distribution.qmd's old
    inline "1. CALCULATE EXACT AVERAGES" cell, which used to rebuild this
    from vs.load_cached_per_run()'s concatenation of every run's own full
    raw join (~390M rows combined across 8 runs) -- that's what blew out
    memory on render; this is the only thing that join's Dist/GC columns
    were ever actually used for."""
    df = load_mod_trips_dist_gc(calib_run, outputs_dir, repo_root)
    records = []
    for var_col, var_name in [("Dist", "Dist"), ("GC", "GC")]:
        for source_col, source_name in [("Trips_Mod", "Model"), ("Trips_Tgt", "Target")]:
            # Vectorized weighted-average (sum(Trips*Value)/sum(Trips) per
            # Purpose) instead of groupby().apply(<python callable>) -- apply
            # has to materialize each group as its own sub-DataFrame to hand
            # to the callable, which on this ~49M-row frame was itself
            # enough to MemoryError on this network's two largest runs
            # (C71/C72); .agg() computes both sums in one vectorized pass.
            weighted = (df[source_col] * df[var_col]).groupby(df["Purpose"]).sum()
            trips = df[source_col].groupby(df["Purpose"]).sum()
            avg = (weighted / trips).where(trips > 0)
            grouped = avg.reset_index(name="AVG_TRIP_LEN")  # index name "Purpose" -> column
            grouped["DataSource"] = source_name
            grouped["Variable"] = var_name
            records.append(grouped)
    return pd.concat(records, ignore_index=True)


def load_dist_gc_tlf(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Trip-length-frequency histogram (by integer Dist/GC bin) by Purpose x
    DataSource, for one calibration run -- same rationale as
    load_dist_gc_avg() above, replacing report/2-distribution.qmd's old
    inline "2. CALCULATE TRIP LENGTH FREQUENCIES (TLF)" cell."""
    df = load_mod_trips_dist_gc(calib_run, outputs_dir, repo_root).copy()
    df["Dist_BIN"] = np.floor(df["Dist"]).astype(int)
    df["GC_BIN"] = np.floor(df["GC"]).astype(int)

    records = []
    for var_col, var_name in [("Dist_BIN", "Dist"), ("GC_BIN", "GC")]:
        for source_col, source_name in [("Trips_Mod", "freqMod"), ("Trips_Tgt", "freqTgt")]:
            binned = df.groupby(["Purpose", var_col])[source_col].sum().reset_index()
            binned.rename(columns={var_col: "BIN", source_col: "TRIPS"}, inplace=True)

            total_trips = binned.groupby("Purpose")["TRIPS"].transform("sum")
            binned = binned[total_trips > 0].copy()
            if binned.empty:
                continue

            total_trips = binned.groupby("Purpose")["TRIPS"].transform("sum")
            binned["freq"] = binned["TRIPS"] / total_trips

            binned["TLFTYPE"] = var_name
            binned["freqSource"] = source_name
            binned.rename(columns={"Purpose": "TRIPPURP"}, inplace=True)

            records.append(binned[["TRIPPURP", "BIN", "freq", "TLFTYPE", "freqSource"]])

    if not records:
        return pd.DataFrame(columns=["TRIPPURP", "BIN", "freq", "TLFTYPE", "freqSource"])
    return pd.concat(records, ignore_index=True)


def load_mod_intra(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled intrazonal trip percentage by purpose, for one calibration run."""
    results = []
    for mat_name, mat in _iter_omx_matrices(outputs_dir / "PA_AllPurp_GRAVITY.omx", PURP_MATS):
        total_trips = mat.sum()
        intra_trips = np.trace(mat)
        results.append({
            "PURP": mat_name,
            "total_trips": total_trips,
            "intra_trips": intra_trips,
            "pct_intrazonal": 100 * intra_trips / total_trips,
        })
    return pd.DataFrame(results)[["PURP", "pct_intrazonal"]]


def load_master_trips(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled trips by purpose, summarized to District and County
    geographies, for one calibration run. (Observed-side summarization
    stays inline in the qmd -- it's shared/not run-specific.)"""
    tazv10 = _load_taz(repo_root)
    taz_ids = np.arange(1, 3630)

    od_results = []
    for mat_name, mat in _iter_omx_matrices(outputs_dir / "PA_AllPurp_GRAVITY.omx", PURP_MATS):
        ii, jj = np.nonzero(mat)
        od_results.extend(
            {"i": taz_ids[i], "j": taz_ids[j], "trips": mat[i, j], "purpose": mat_name}
            for i, j in zip(ii, jj)
        )

    mod_trips = pd.DataFrame(od_results)
    mod_trips = mod_trips.merge(tazv10[["TAZID", "DISTLRG", "CO_FIPS"]], how="left", left_on="i", right_on="TAZID")
    mod_trips = mod_trips.rename(columns={"DISTLRG": "p_DistLrg", "CO_FIPS": "p_CO_FIPS"}).drop(columns={"TAZID"})
    mod_trips = mod_trips.merge(tazv10[["TAZID", "DISTLRG", "CO_FIPS"]], how="left", left_on="j", right_on="TAZID")
    mod_trips = mod_trips.rename(columns={"DISTLRG": "a_DistLrg", "CO_FIPS": "a_CO_FIPS"}).drop(columns={"TAZID"})
    mod_trips = mod_trips.rename(columns={"purpose": "PURP"})

    mod_trips_dist = mod_trips.groupby(["PURP", "p_DistLrg", "a_DistLrg"], as_index=False).agg(trips=("trips", "sum"))
    mod_trips_co = mod_trips.groupby(["PURP", "p_CO_FIPS", "a_CO_FIPS"], as_index=False).agg(trips=("trips", "sum"))
    mod_trips_dist["Geo"] = "District"
    mod_trips_co["Geo"] = "County"
    mod_trips_dist = mod_trips_dist.rename(columns={"p_DistLrg": "p_Loc", "a_DistLrg": "a_Loc", "trips": "mod"})
    mod_trips_co = mod_trips_co.rename(columns={"p_CO_FIPS": "p_Loc", "a_CO_FIPS": "a_Loc", "trips": "mod"})
    return pd.concat([mod_trips_dist, mod_trips_co], ignore_index=True)


def load_dist_sum_mod(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """HBW trips by District, from both the Destination Choice and Gravity
    models, for one calibration run. Pure function of outputs_dir -- no
    shared/reference data needed."""
    dist_sum_mod_mc = pd.read_csv(outputs_dir / "DISTLRG_PA_AllPurp.csv", low_memory=False)[
        ["I", "J", "HBW", "HBO", "NHB", "HBSch", "HBC"]
    ]
    dist_sum_mod_mc = dist_sum_mod_mc.rename(columns={"I": "p_DistLrg", "J": "a_DistLrg"})
    dist_sum_mod_mc = dist_sum_mod_mc.melt(
        id_vars=["p_DistLrg", "a_DistLrg"],
        value_vars=["HBW", "HBO", "NHB", "HBSch", "HBC"],
        var_name="PURP5_t",
        value_name="total_trips",
    )
    dist_sum_mod_mc["Source"] = "Destination Choice"

    dist_sum_mod_db = pd.read_csv(outputs_dir / "DISTLRG_PA_Gravity_AllPurp.csv", low_memory=False)
    dist_sum_mod_db["HBO"] = dist_sum_mod_db["HBOth"] + dist_sum_mod_db["HBShp"]
    dist_sum_mod_db["HBSch"] = dist_sum_mod_db["HBSch_Pr"] + dist_sum_mod_db["HBSch_Sc"]
    dist_sum_mod_db["NHB"] = dist_sum_mod_db["NHBW"] + dist_sum_mod_db["NHBNW"]
    dist_sum_mod_db = dist_sum_mod_db[["I", "J", "HBW", "HBO", "NHB", "HBSch", "HBC"]]
    dist_sum_mod_db = dist_sum_mod_db.rename(columns={"I": "p_DistLrg", "J": "a_DistLrg"})
    dist_sum_mod_db = dist_sum_mod_db.melt(
        id_vars=["p_DistLrg", "a_DistLrg"],
        value_vars=["HBW", "HBO", "NHB", "HBSch", "HBC"],
        var_name="PURP5_t",
        value_name="total_trips",
    )
    dist_sum_mod_db["Source"] = "Gravity"

    dist_sum_mod = pd.concat([dist_sum_mod_mc, dist_sum_mod_db], ignore_index=True)
    dist_sum_mod = dist_sum_mod[dist_sum_mod["PURP5_t"] == "HBW"]
    return dist_sum_mod[["Source", "p_DistLrg", "a_DistLrg", "total_trips"]]


def _parse_veh_inc(fname: str) -> str:
    base = fname.rsplit(".", 1)[0]
    base = base.replace("pa_", "")
    base = base.replace("_noXI", "")
    return base


def load_mod_dist_hbw_sum(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """HBW trips by District x vehicle-ownership/income segment, for one
    calibration run."""
    tazv10_wf = _load_taz(repo_root)[["TAZID", "DISTLRG"]]

    dfs = []
    for f in _HBW_VEH_FILES:
        with omx.open_file(outputs_dir / f, "r") as omx_file:
            mat = omx_file["trips"][:]
        df = (
            pd.DataFrame(mat)
            .reset_index()
            .melt(id_vars="index", var_name="a_taz", value_name="trips")
            .rename(columns={"index": "p_taz"})
        )
        df["p_taz"] += 1
        df["a_taz"] += 1
        df["veh_inc"] = _parse_veh_inc(f)
        dfs.append(df)
    mod_taz_hbw_0 = pd.concat(dfs, ignore_index=True)

    mod_taz_hbw_1 = mod_taz_hbw_0.merge(tazv10_wf, how="left", left_on="p_taz", right_on="TAZID")
    mod_taz_hbw_1 = mod_taz_hbw_1.rename(columns={"DISTLRG": "p_DistLrg"}).drop(columns={"TAZID"})
    mod_taz_hbw_2 = mod_taz_hbw_1.merge(tazv10_wf, how="left", left_on="a_taz", right_on="TAZID")
    mod_taz_hbw_2 = mod_taz_hbw_2.rename(columns={"DISTLRG": "a_DistLrg"}).drop(columns={"TAZID"})

    return (
        mod_taz_hbw_2[["veh_inc", "p_DistLrg", "a_DistLrg", "trips"]]
        .groupby(["veh_inc", "p_DistLrg", "a_DistLrg"], as_index=False)
        .agg(total_trips=("trips", "sum"))
    )


def load_mod_distrib_hbw_sum(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """HBW gravity-model trips by District x vehicle-ownership/income
    segment (derived from the household-disaggregation share breakdown, not
    separate OMX files like load_mod_dist_hbw_sum), for one calibration
    run."""
    tazv10_wf = _load_taz(repo_root)[["TAZID", "DISTLRG"]]

    # Curated from a Cube Voyager .dbf output, but curation always converts a
    # .dbf to CSV (src/tdmcalib/outputs.py's _write_dbf_as_csv()) -- ".csv"
    # below is the curated name, not the raw TDM output's own (.dbf) name.
    hhdisag_dfs = {
        s: pd.read_csv(outputs_dir / f"VO_HH{s}_IncLoHi_Worker_VehOwn.csv")
        for s in range(1, 7)
    }

    for s, df in hhdisag_dfs.items():
        for inc in ["L", "H"]:
            for v in range(4):
                cols = [f"S{s}I{inc}W{w}V{v}" for w in range(4)]
                df[f"S{s}I{inc}V{v}"] = df[cols].sum(axis=1)

    Z_COLS = ["Z"]
    dfs_list = [hhdisag_dfs[s] for s in range(1, 7)]
    df_merged = reduce(lambda left, right: pd.merge(left, right, on=Z_COLS, how="left"), dfs_list)

    final_hhdisag_vals = df_merged[Z_COLS].copy()
    for inc in ["L", "H"]:
        for v in range(4):
            cols = [f"S{s}I{inc}V{v}" for s in range(1, 7)]
            final_hhdisag_vals[f"I{inc}V{v}"] = df_merged[cols].sum(axis=1)

    final_hhdisag_vals = final_hhdisag_vals[Z_COLS + [c for c in final_hhdisag_vals.columns if c.startswith("I")]]

    for inc in ["L", "H"]:
        final_hhdisag_vals[f"I{inc}V2"] = final_hhdisag_vals[f"I{inc}V2"] + final_hhdisag_vals[f"I{inc}V3"]
    final_hhdisag_vals = final_hhdisag_vals.drop(columns=[f"I{inc}V3" for inc in ["L", "H"]])

    final_hhdisag_pct = final_hhdisag_vals.copy()
    row_totals = final_hhdisag_pct.drop(columns=Z_COLS).sum(axis=1)
    final_hhdisag_pct.loc[:, final_hhdisag_pct.columns.difference(Z_COLS)] = (
        final_hhdisag_pct.drop(columns=Z_COLS).div(row_totals, axis=0)
    )
    final_hhdisag_pct.loc[:, final_hhdisag_pct.columns.difference(Z_COLS)] = (
        final_hhdisag_pct.loc[:, final_hhdisag_pct.columns.difference(Z_COLS)].round(4)
    )
    final_hhdisag_pct = final_hhdisag_pct.fillna(0)

    taz_ids = list(range(1, 3630))
    # exactly one matrix expected; fail loudly rather than silently proceeding
    # with an undefined `mat` if HBW is in neither the combined file nor any split sibling
    mat = next((m for _, m in _iter_omx_matrices(outputs_dir / "PA_AllPurp_GRAVITY.omx", ["HBW"])), None)
    if mat is None:
        raise KeyError("HBW matrix not found in PA_AllPurp_GRAVITY.omx (or its per-tab split files)")

    df = pd.DataFrame(mat, index=taz_ids, columns=taz_ids)
    hbw_distrib_trips = df.stack().reset_index()
    hbw_distrib_trips.columns = ["i", "j", "trips"]

    mod_distrib_hbw = hbw_distrib_trips.merge(final_hhdisag_pct, left_on="i", right_on="Z", how="left").drop(columns=["Z"])
    mod_distrib_hbw["HBW_0veh_lo"] = mod_distrib_hbw["ILV0"] * mod_distrib_hbw["trips"]
    mod_distrib_hbw["HBW_0veh_hi"] = mod_distrib_hbw["IHV0"] * mod_distrib_hbw["trips"]
    mod_distrib_hbw["HBW_1veh_lo"] = mod_distrib_hbw["ILV1"] * mod_distrib_hbw["trips"]
    mod_distrib_hbw["HBW_1veh_hi"] = mod_distrib_hbw["IHV1"] * mod_distrib_hbw["trips"]
    mod_distrib_hbw["HBW_2veh_lo"] = mod_distrib_hbw["ILV2"] * mod_distrib_hbw["trips"]
    mod_distrib_hbw["HBW_2veh_hi"] = mod_distrib_hbw["IHV2"] * mod_distrib_hbw["trips"]

    hbw_cols = ["HBW_0veh_lo", "HBW_0veh_hi", "HBW_1veh_lo", "HBW_1veh_hi", "HBW_2veh_lo", "HBW_2veh_hi"]
    mod_distrib_hbw_long = mod_distrib_hbw.melt(
        id_vars=["i", "j"], value_vars=hbw_cols, var_name="veh_inc", value_name="hbw_trips"
    )
    mod_distrib_hbw_long = mod_distrib_hbw_long.rename(columns={"hbw_trips": "trips"})

    mod_distrib_hbw_1 = mod_distrib_hbw_long.merge(tazv10_wf, how="left", left_on="i", right_on="TAZID")
    mod_distrib_hbw_1 = mod_distrib_hbw_1.rename(columns={"DISTLRG": "p_DistLrg"}).drop(columns={"TAZID"})
    mod_distrib_hbw_2 = mod_distrib_hbw_1.merge(tazv10_wf, how="left", left_on="j", right_on="TAZID")
    mod_distrib_hbw_2 = mod_distrib_hbw_2.rename(columns={"DISTLRG": "a_DistLrg"}).drop(columns={"TAZID"})

    return (
        mod_distrib_hbw_2[["veh_inc", "p_DistLrg", "a_DistLrg", "trips"]]
        .groupby(["veh_inc", "p_DistLrg", "a_DistLrg"], as_index=False)
        .agg(total_trips=("trips", "sum"))
    )

# Internal person and truck trip purposes -- the headline set the
# Distribution page's Average Trip Length chart and report/scorecard.qmd use.
INTERNAL_TRIP_PURPOSES = ["HBW", "HBShp", "HBOth", "HBSch_Pr", "HBSch_Sc", "NHBW", "NHBNW", "LT", "MD", "HV"]


def hts_internal_trips(repo_root: Path) -> pd.DataFrame:
    """HTS 2023 linked trips with both ends in the WF model area, purpose
    PURP (HBSch split into HBSch_Pr / HBSch_Sc), positive weight, and an
    is_intra flag (same production and attraction TAZ). Moved from
    report/2-distribution.qmd so report/scorecard.qmd uses the same trips."""
    hts_trips = pd.read_csv(repo_root / HTS_TRIPS_CSV, low_memory=False)
    hts_trips = hts_trips[(hts_trips['pSUBAREAID'] == 1) & (hts_trips['aSUBAREAID'] == 1)]
    hts_trips['PURP'] = np.where(
        hts_trips['PURP7_t'] == 'HBSch',
        np.where(
            hts_trips['HBSch_lev'] == 'primary',
            'HBSch_Pr',
            np.where(
                hts_trips['HBSch_lev'] == 'secondary',
                'HBSch_Sc',
                pd.NA
            )
        ),
        hts_trips['PURP7_t']
    )
    hts_trips = hts_trips[~hts_trips['PURP'].isna()]
    hts_trips = hts_trips[hts_trips['trip_weight'] > 0]
    hts_trips = hts_trips[['linked_trip_id', 'PURP', 'pCO_TAZID_USTMv4', 'aCO_TAZID_USTMv4', 'trip_weight']]
    hts_trips['is_intra'] = (hts_trips['pCO_TAZID_USTMv4'] == hts_trips['aCO_TAZID_USTMv4'])
    return hts_trips


def hts_intrazonal_shares(hts_trips: pd.DataFrame) -> pd.DataFrame:
    """Weighted percent of HTS trips that are intrazonal, by purpose:
    PURP, pct_intrazonal (0-100), records (unweighted trip count)."""
    obs_intra = (
        hts_trips
        .assign(intra_wt=lambda x: np.where(x['is_intra'], x['trip_weight'], 0))
        .groupby('PURP', as_index=False)
        .agg(total_trips_wt=('trip_weight', 'sum'), intra_trips_wt=('intra_wt', 'sum'),
             records=('trip_weight', 'size'))
    )
    obs_intra['pct_intrazonal'] = 100 * obs_intra['intra_trips_wt'] / obs_intra['total_trips_wt']
    return obs_intra[['PURP', 'pct_intrazonal', 'records']]


def tlf_coincidence(tlf: pd.DataFrame, tlf_type: str = "Dist") -> pd.DataFrame:
    """Trip-length frequency coincidence ratio per run x purpose (FHWA 2010
    manual 6.2.2): sum over bins of min(model share, target share) / sum of
    max(...). 1.0 = identical distributions. tlf: the dist_gc_tlf cache
    (TRIPPURP, BIN, freq, TLFTYPE, freqSource freqMod/freqTgt, calib_run);
    each source is renormalized to sum to 1 first."""
    t = tlf[tlf["TLFTYPE"] == tlf_type]
    w = t.pivot_table(index=["calib_run", "TRIPPURP", "BIN"], columns="freqSource", values="freq",
                      aggfunc="sum").fillna(0.0).reset_index()
    if not {"freqMod", "freqTgt"} <= set(w.columns):
        return pd.DataFrame(columns=["calib_run", "TRIPPURP", "coincidence"])
    g = w.groupby(["calib_run", "TRIPPURP"])
    w["m"] = w["freqMod"] / g["freqMod"].transform("sum")
    w["t"] = w["freqTgt"] / g["freqTgt"].transform("sum")
    w["lo"] = np.minimum(w["m"], w["t"])
    w["hi"] = np.maximum(w["m"], w["t"])
    out = w.groupby(["calib_run", "TRIPPURP"], as_index=False)[["lo", "hi"]].sum()
    out["coincidence"] = out["lo"] / out["hi"]
    return out[["calib_run", "TRIPPURP", "coincidence"]].dropna()


# ---------------------------------------------------------------------------
# Feedback loop convergence (3_Distribute/_Stats - Distrib *.csv)
FB_COLS = ["calib_run", "iter", "measure", "period", "converged", "total", "pct_conv", "vmt_pct_change"]


def _read_fb_stats(outputs_dir, name):
    path = Path(outputs_dir) / name
    if not path.is_file():
        return None
    # rows end in a trailing comma; index_col=False keeps columns aligned
    df = pd.read_csv(path, skipinitialspace=True, index_col=False)
    df.columns = [c.strip() for c in df.columns]
    return df.dropna(subset=["Iter"]).drop(columns=["Scenario"], errors="ignore")


def load_fb_convergence(calib_run, outputs_dir, repo_root):
    """One row per feedback iteration x measure: "cells" (trip-table cells
    whose daily trips changed <= the model's threshold) and "links" by period
    (AM/MD/PM/EV/DY), with converged / total / pct_conv (0-1) and, for links,
    the VMT change from the previous iteration. Empty for runs curated
    before these files were."""
    out = []
    tt = _read_fb_stats(outputs_dir, "_Stats - Distrib Trip Table.csv")
    if tt is not None:
        out.append(pd.DataFrame({"iter": tt["Iter"], "measure": "cells", "period": "",
                                 "converged": tt["ConvCells"], "total": tt["TotSigCells"],
                                 "pct_conv": pd.to_numeric(tt["PctConv"], errors="coerce") / 100,
                                 "vmt_pct_change": np.nan}))
    ln = _read_fb_stats(outputs_dir, "_Stats - Distrib Loaded Net.csv")
    if ln is not None:
        out.append(pd.DataFrame({"iter": ln["Iter"], "measure": "links", "period": ln["period"].str.strip(),
                                 "converged": ln["ConvLinks"], "total": ln["TotLinks"],
                                 "pct_conv": pd.to_numeric(ln["PctConv"], errors="coerce") / 100,
                                 "vmt_pct_change": pd.to_numeric(ln["PctDif_VMT"], errors="coerce") / 100}))
    if not out:
        return pd.DataFrame(columns=FB_COLS)
    df = pd.concat(out, ignore_index=True).assign(calib_run=calib_run)
    df["iter"] = df["iter"].astype(int)
    return df[FB_COLS]


# ---------------------------------------------------------------------------
# Feedback-loop highway assignments (Temp/3_Distribute/_Convergence - FB <n> - <period>.csv)
FB_ASGN_COLS = ["calib_run", "fb_iter", "period", "iter", "step", "rgap", "rgap_target"]
_FB_ASGN_FILE = re.compile(r"_Convergence - FB (\d+) - (\w+)\.csv$")


def load_fb_asgn_convergence(calib_run, outputs_dir, repo_root):
    """The equilibrium assignment inside each feedback pass
    (3_Distribute/block/4pd_mainbody_distribution.block), one row per pass x
    period x iteration: step size (Cube's LAMBDA; 0 = stopped improving),
    relative gap, and that pass's target (the model tightens it from 0.01 to
    0.0001 over the passes). These volumes only feed congested times back to
    distribution. Empty for runs curated before these files were."""
    parts = []
    for path in sorted(Path(outputs_dir).glob("_Convergence - FB * - *.csv")):
        m = _FB_ASGN_FILE.search(path.name)
        if not m:
            continue
        df = pd.read_csv(path, skipinitialspace=True, index_col=False)
        df.columns = [c.strip() for c in df.columns]
        df = df.dropna(subset=["ITERATION"])
        if df.empty:
            continue
        parts.append(pd.DataFrame({
            "fb_iter": int(m.group(1)), "period": m.group(2),
            "iter": pd.to_numeric(df["ITERATION"], errors="coerce").astype(int),
            "step": pd.to_numeric(df["LAMBDA"], errors="coerce"),
            "rgap": pd.to_numeric(df["RGAP"], errors="coerce"),
            "rgap_target": pd.to_numeric(df["RGAPCUTOFF"], errors="coerce"),
        }))
    if not parts:
        return pd.DataFrame(columns=FB_ASGN_COLS)
    out = pd.concat(parts, ignore_index=True).assign(calib_run=calib_run)
    return out.sort_values(["fb_iter", "period", "iter"])[FB_ASGN_COLS].reset_index(drop=True)

