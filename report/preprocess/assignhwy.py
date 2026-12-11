"""Highway Assignment stage preprocessing -- extracted from
report/4-assignhwy.qmd so the expensive per-run parsing (Summary_SEGID(_Detailed)
CSVs, OMX skims) plus the shared CCS-station-to-network spatial join happen
once per tdmcalib run/import, not on every `quarto render`. See
report/preprocess/build_cache.py and report/README.md.

Static/shared reference data (TAZ/segment shapefiles, CCS counts, Google API
speeds) isn't run-specific, so it's duplicated here rather than shared with
the qmd file (which isn't itself importable) -- same pattern as the other
preprocess modules. Several loaders below need the same shared
spatial-join/merge result (df_bridge, df_merged_base, the Google-speeds base
table); each recomputes it independently rather than restructuring
build_cache.py's flat loader registry -- accepted redundant computation, same
tradeoff as report/preprocess/modechoice.py's _load_observed_data()."""

import glob
import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import openmatrix as omx
import pandas as pd
from shapely.geometry import Point

from report import _validation_scripts as vs

TAZ_SHP = Path("data/4-assignhwy/taz/WFv1000_TAZ.shp")
GEOJSON_FILE = Path("data/4-assignhwy/taz/tazv10.geojson")
PATH_IN_REGION = Path("data/4-assignhwy/RegionalBoundary.gpkg")
PATH_IN_SEGMENTS = Path("data/4-assignhwy/seg_shp/WFv1000_Segments.shp")
PATH_IN_CCS_COUNTS = Path("data/4-assignhwy/UDOT_VehicleClassificationCounts/JKLP_Length_WFRC_2023_Sept_Nov.csv")
PATH_IN_CCS_SPLIT_FACTORS = Path("data/4-assignhwy/UDOT_VehicleClassificationCounts/LT_MD_HV_Split_Factors_2025.csv")
PATH_IN_CCS_LOCATIONS = Path("data/4-assignhwy/UDOT_VehicleClassificationCounts/SiteData.csv")
# Site metadata for CCS stations added after the base extract above -- see
# _build_bridge()'s merge for how these get folded in.
PATH_IN_CCS_LOCATIONS_SUPPLEMENT = Path(
    "data/4-assignhwy/UDOT_VehicleClassificationCounts/SiteData_supplement.csv"
)
GOOGLE_SPEEDS_MAG = Path("data/4-assignhwy/google-api-speeds/MAG/both_time_*_2023.csv")
GOOGLE_SPEEDS_WFRC = Path("data/4-assignhwy/google-api-speeds/WFRC/both_time_*_2023.csv")
PATH_IN_CCS_DAILY = Path("data/CCS_Observed_Counts_Raw.csv")
# Per-station override of which year's rows in PATH_IN_CCS_DAILY to use (see
# _build_merged_base()) -- for a station with no usable 2023 coverage (e.g.
# -316), rather than a blanket year for every station. Hand-maintained; not
# touched by custom-tdm-scripts/process_ccs_observed_counts.py, which only appends new
# rows to PATH_IN_CCS_DAILY itself.
PATH_IN_CCS_YEAR_OVERRIDES = Path("data/ccs_year_overrides.csv")
DEFAULT_CCS_YEAR = 2023

CRS_UTM = 26912
FIPS_MAP = {3: "Box Elder", 11: "Davis", 35: "Salt Lake", 49: "Utah", 57: "Weber"}
PERIODS = ["AM", "MD", "PM", "EV"]


def _build_bridge(repo_root: Path, override_615: bool = True) -> pd.DataFrame:
    """CCS station -> nearest network SEGID match, plus manual overrides.
    override_615=False skips the -615 stand-in segment below, matching
    4-assignhwy.qmd's own CCS calibration table (where -615 has no modeled
    volume and drops out) -- report/scorecard.qmd uses that.
    Shared/not run-specific -- duplicated from 4-assignhwy.qmd's
    ccs-region/ccs-segments/ccs-locations/ccs-spatial-join/ccs-manual-override
    cells."""
    report_dir = repo_root / "report"

    gdf_region = (
        gpd.read_file(
            report_dir / PATH_IN_REGION,
            layer="RegionalBoundaryComponents",
            where="PlanOrg IN ('MAG MPO', 'WFRC MPO')",
        )
        .dissolve()
        .to_crs(CRS_UTM)
    )
    gdf_region["geometry"] = gdf_region.buffer(1).buffer(-1).buffer(16093.4)

    gdf_segments = gpd.read_file(report_dir / PATH_IN_SEGMENTS).to_crs(CRS_UTM)
    gdf_segments["SEGID"] = gdf_segments["SEGID"].astype(str)
    temp_route = gdf_segments["SEGID"].str.split("_").str[0]
    gdf_segments["MODEL_ROUTE"] = pd.to_numeric(temp_route, errors="coerce")
    gdf_segments["MODEL_MP"] = gdf_segments["SEGID"].str.split("_").str[1].astype(float)

    gdf_network_clean = gdf_segments.dropna(subset=["MODEL_ROUTE", "MODEL_MP"]).copy()
    gdf_network_clean["MODEL_ROUTE"] = gdf_network_clean["MODEL_ROUTE"].astype(int)

    df_sites = pd.read_csv(report_dir / PATH_IN_CCS_LOCATIONS)
    # Add newly-added CCS stations from the supplemental site-metadata
    # extract -- keep="first" so the base file stays authoritative if a SITE
    # ever appears in both (as -0677 currently does, with identical data).
    df_sites_supplement = pd.read_csv(report_dir / PATH_IN_CCS_LOCATIONS_SUPPLEMENT)
    df_sites = pd.concat([df_sites, df_sites_supplement], ignore_index=True).drop_duplicates(
        subset="SITE", keep="first"
    )
    gdf_ccs_locations = (
        gpd.GeoDataFrame(
            df_sites,
            geometry=gpd.points_from_xy(df_sites.LONGITUDE, df_sites.LATITUDE),
            crs="EPSG:4326",
        )
        .to_crs(CRS_UTM)
        .clip(gdf_region)
    )
    gdf_ccs_locations["SITE"] = gdf_ccs_locations["SITE"].astype(str)
    gdf_ccs_locations["ROUTE"] = (
        pd.to_numeric(gdf_ccs_locations["ROUTE"], errors="coerce").fillna(0).astype(int)
    )
    gdf_ccs_locations["MILEPOST"] = pd.to_numeric(gdf_ccs_locations["MILEPOST"], errors="coerce")

    gdf_net_join = gdf_network_clean.copy()
    gdf_net_join["MODEL_ROUTE"] = (
        pd.to_numeric(gdf_net_join["MODEL_ROUTE"], errors="coerce").fillna(0).astype(int)
    )
    gdf_net_join["BMP"] = pd.to_numeric(gdf_net_join["BMP"], errors="coerce")
    gdf_net_join["EMP"] = pd.to_numeric(gdf_net_join["EMP"], errors="coerce")

    match_results = []
    for _, row in gdf_ccs_locations.iterrows():
        site_id = row["SITE"]
        route = row["ROUTE"]
        mp = row["MILEPOST"]
        geom = row["geometry"]

        matched_segid = None
        match_type = "None"

        if route > 0:
            route_segs = gdf_net_join[gdf_net_join["MODEL_ROUTE"] == route]
        else:
            route_segs = pd.DataFrame()

        if not route_segs.empty:
            mp_match = route_segs[
                (route_segs["BMP"] <= mp + 0.001) & (route_segs["EMP"] >= mp - 0.001)
            ]
            if not mp_match.empty:
                matched_segid = mp_match.loc[mp_match.distance(geom).idxmin(), "SEGID"]
                match_type = "1. Route + MP Match"
            elif matched_segid is None:
                matched_segid = gdf_net_join.loc[gdf_net_join.distance(geom).idxmin(), "SEGID"]
                match_type = "3. Global Nearest (Fallback)"
        elif matched_segid is None:
            matched_segid = route_segs.loc[route_segs.distance(geom).idxmin(), "SEGID"]
            match_type = "3. Global Nearest (Fallback)"

        match_results.append(
            {
                "SITE": site_id,
                "MATCHED_SEGID": matched_segid,
                "MATCH_TYPE": match_type,
                "SITE_DESCRIPTION": row["SITE_DESCRIPTION"],
                "ROUTE_NAME": row["RT_TYP"],
                "MILEPOST": mp,
            }
        )

    df_bridge = pd.DataFrame(match_results)

    # Manual Override: -615 (I-80 1 mile E of SR-36 Mills Jct, Lake Point,
    # Tooele -- MP 100.2) auto-matches to 0080_099.5 via Route+MP, but that's
    # west of the model's westernmost coded I-80 segment (0080_101.5 --
    # everything west of it is external to the assignment network and
    # carries no Summary_SEGID output). Force it to 0080_101.5, the nearest
    # segment that does have modeled volume, so -615 gets a Modeled Volume
    # stand-in instead of HAS_MODEL_DATA = false (its own HPMS AADT2023,
    # pulled from this overridden segment below, comes along for the ride and
    # is no longer -615's own precise value).
    if override_615:
        df_bridge.loc[df_bridge["SITE"] == "-615", "MATCHED_SEGID"] = "0080_101.5"

    df_bridge = df_bridge.merge(
        gdf_network_clean[["SEGID", "CO_FIPS"]].assign(
            COUNTY_NAME=lambda x: x["CO_FIPS"].map(FIPS_MAP).fillna("Other")
        ),
        left_on="MATCHED_SEGID",
        right_on="SEGID",
        how="left",
    ).drop(columns=["SEGID", "CO_FIPS"])

    # 0080_101.5 (-615's overridden MATCHED_SEGID above) is Salt Lake County,
    # but -615 itself is in Tooele -- Tooele isn't in FIPS_MAP so this
    # matches what -615 would've gotten ("Other") without the override.
    df_bridge.loc[df_bridge["SITE"] == "-615", "COUNTY_NAME"] = "Other"

    df_bridge = df_bridge[~df_bridge["SITE"].isin(["-680"])]
    df_bridge = df_bridge[~df_bridge["SITE"].isin(["-816", "-302"])]
    return df_bridge


def _build_seg_shp(repo_root: Path) -> gpd.GeoDataFrame:
    return gpd.read_file(
        repo_root / "report" / PATH_IN_SEGMENTS,
        include_fields=[
            "SEGID", "DISTANCE", "AADT2023", "FAC_WDAVG", "SUTRUCKS", "CUTRUCKS",
            "CO_FIPS", "FTCLASS", "geometry",
        ],
    )


def load_mod_tidy(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled volume by SEGID x period x vehicle type, filtered to CCS-matched
    segments, for one calibration run."""
    df_bridge = _build_bridge(repo_root)

    df_mod_summary = pd.read_csv(vs.find_one(outputs_dir, "*Summary_SEGID.csv"))
    df_mod_clean = df_mod_summary[
        (df_mod_summary["DIRECTION"] == "Both")
        & (df_mod_summary["FUNCGROUP"] == "Total")
        & (df_mod_summary["SEGID"].isin(df_bridge["MATCHED_SEGID"].unique()))
    ].copy()
    df_mod_clean["SEGID"] = df_mod_clean["SEGID"].astype(str)

    melt_vars = []
    for p in PERIODS:
        df_mod_clean[f"{p}_Vol_Auto"] = df_mod_clean[f"{p}_Vol_PC"] + df_mod_clean[f"{p}_Vol_LT"]
        df_mod_clean[f"{p}_Vol_SUT"] = df_mod_clean[f"{p}_Vol_MD"]
        df_mod_clean[f"{p}_Vol_CUT"] = df_mod_clean[f"{p}_Vol_HV"]
        melt_vars.extend([f"{p}_Vol_Auto", f"{p}_Vol_SUT", f"{p}_Vol_CUT"])

    df_tidy = df_mod_clean.melt(
        id_vars=["SEGID", "FTCLASS", "ATYPENAME"],
        value_vars=melt_vars,
        var_name="Metric",
        value_name="MODELED",
    )
    df_tidy[["PERIOD", "_", "VEHICLE_TYPE"]] = df_tidy["Metric"].str.split("_", expand=True)
    return df_tidy.drop(columns=["Metric", "_"])


def _build_merged_base(repo_root: Path) -> pd.DataFrame:
    """Daily CCS counts joined to matched-segment metadata (AADT2023,
    FTCLASS, ATYPENAME). Shared/not run-specific -- duplicated from
    4-assignhwy.qmd's ccs-daily-prep cell (steps 1-2).

    Which year's rows get used is per-station: DEFAULT_CCS_YEAR unless
    PATH_IN_CCS_YEAR_OVERRIDES names a different year for that station (e.g.
    -316 has no usable 2023 coverage, so it uses 2024 -- see
    custom-tdm-scripts/process_ccs_observed_counts.py for how 2024 rows were added to
    PATH_IN_CCS_DAILY in the first place)."""
    df_bridge = _build_bridge(repo_root)
    seg_shp = _build_seg_shp(repo_root)

    df_raw_daily = pd.read_csv(repo_root / PATH_IN_CCS_DAILY, dtype={"STATION": str})
    df_raw_daily["DATE_ONLY"] = pd.to_datetime(df_raw_daily["DATE_ONLY"])

    year_overrides = pd.read_csv(repo_root / PATH_IN_CCS_YEAR_OVERRIDES, dtype={"SITE": str})
    year_by_site = dict(zip(year_overrides["SITE"], year_overrides["YEAR"]))
    target_year = df_raw_daily["STATION"].map(year_by_site).fillna(DEFAULT_CCS_YEAR).astype(int)

    df_selected_year = df_raw_daily[df_raw_daily["DATE_ONLY"].dt.year == target_year].copy()
    df_selected_year = df_selected_year.rename(columns={"TOTAL_VOL": "DAILY_VOL", "STATION": "SITE"})

    df_merged_base = df_selected_year.merge(
        df_bridge[
            ["SITE", "MATCHED_SEGID", "COUNTY_NAME", "SITE_DESCRIPTION", "ROUTE_NAME", "MILEPOST"]
        ],
        on="SITE",
        how="inner",
    )
    df_merged_base = df_merged_base.merge(
        seg_shp[["SEGID", "AADT2023"]], left_on="MATCHED_SEGID", right_on="SEGID", how="left"
    )
    return df_merged_base


def load_ccs_base(repo_root: Path) -> pd.DataFrame:
    """Daily CCS volume by station -- the calib_run-INdependent side of the
    Highway Assignment report's station comparison (station roster,
    observed daily counts, HPMS AADT, site metadata). Built once
    (report/preprocess/build_cache.py's build_global(), not per-run) and
    shared by every calibration run's chart -- previously this was baked
    into each run's own per-run cache alongside MODEL_VOL (see
    load_ccs_model_vol() below for that genuinely run-specific piece), which
    meant adding/fixing a station (SiteData_supplement.csv,
    ccs_year_overrides.csv, CCS_Observed_Counts_Raw.csv) only took effect
    for whichever run's cache got rebuilt next, leaving every other run
    stuck on a stale snapshot of the shared station data until someone
    remembered to rebuild its cache too.

    FTCLASS/ATYPENAME are NOT here, even though they read as static network
    attributes -- the segment shapefile (seg_shp/_build_seg_shp()) has
    neither field, so the only place they're actually available is each
    run's own Summary_SEGID.csv output. They stay in load_ccs_model_vol()
    below, genuinely tagged per-run (a network recode could in principle
    give the same SEGID a different FTCLASS/ATYPENAME between runs)."""
    df_merged_base = _build_merged_base(repo_root)

    df = df_merged_base[
        [
            "SITE", "SEGID", "DATE_ONLY", "DAILY_VOL", "COUNTY_NAME",
            "AADT2023", "SITE_DESCRIPTION", "ROUTE_NAME", "MILEPOST",
        ]
    ].copy()
    df.rename(columns={"AADT2023": "HPMS_AADT"}, inplace=True)
    df["DATE_STR"] = df["DATE_ONLY"].dt.strftime("%Y-%m-%d")
    df = df.fillna(0)
    # SITE_DESCRIPTION/ROUTE_NAME are categorical strings, but an unmatched
    # row gets the same blanket fillna(0) as the numeric columns above --
    # cast to str so each column stays a single dtype (mixed str/int object
    # columns aren't parquet-writable).
    df["SITE_DESCRIPTION"] = df["SITE_DESCRIPTION"].astype(str)
    df["ROUTE_NAME"] = df["ROUTE_NAME"].astype(str)
    df["SEGID"] = df["SEGID"].astype(str)
    return df


def load_ccs_model_vol(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled DY volume, FTCLASS, and ATYPENAME by SEGID, for one
    calibration run -- the run-specific piece of the CCS daily-volume
    comparison (see load_ccs_base() above for the shared/global station
    side, and its docstring for why FTCLASS/ATYPENAME live here instead of
    there). report/4-assignhwy.qmd's daily_data joins this in client-side
    by SEGID for whichever calib_run is selected; a SEGID with no row here
    has no model output for that run (HAS_MODEL_DATA = false there), same
    as a missing match used to fillna(0) to here."""
    mod_df_wide = pd.read_csv(vs.find_one(outputs_dir, "*Summary_SEGID.csv"))
    if "DY_Vol" not in mod_df_wide.columns:
        mod_df_wide["DY_Vol"] = (
            mod_df_wide["DY_Vol_PC"]
            + mod_df_wide["DY_Vol_LT"]
            + mod_df_wide["DY_Vol_MD"]
            + mod_df_wide["DY_Vol_HV"]
        )
    df = mod_df_wide[["SEGID", "DY_Vol", "FTCLASS", "ATYPENAME"]].copy()
    df["SEGID"] = df["SEGID"].astype(str)
    df["FTCLASS"] = df["FTCLASS"].astype(str)
    df["ATYPENAME"] = df["ATYPENAME"].astype(str)
    df.rename(columns={"DY_Vol": "MODEL_VOL"}, inplace=True)
    return df


def load_sfac_cfac(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Per-directional-link Speed Factor / Capacity Factor calibration
    adjustments (plus join/context columns), for one calibration run. Reads
    runs/{calib_run}/_Summary_filtered.csv directly -- the curated,
    column-filtered CSV config/framework.yaml's outputs.include produces from
    each scenario's 5_AssignHwy/2b_Shapefiles/_Summary.dbf (see
    src/tdmcalib/outputs.py).

    Also merges in each SEGID's already-reduced, one-row-per-SEGID DY_Vol
    from *Summary_SEGID.csv (as SEG_DY_VOL) -- a SEGID in _Summary.dbf is
    per directional *sub-link* (e.g. one row per cross-street along the
    corridor), so summing its own DY_VOL across all rows sharing a SEGID
    wildly overcounts (adds up volume along the corridor's length instead of
    reading one representative value); Summary_SEGID.csv's "Both"-direction
    DY_Vol is the correct total (the same source load_ccs_model_vol() uses
    for station MODEL_VOL), so report/4-assignhwy.qmd's sfacCfacBySegid reads it
    off here instead of re-deriving (and getting wrong) a volume of its own."""
    df = pd.read_csv(outputs_dir / "_Summary_filtered.csv", dtype={"SEGID": str})

    seg_summary = pd.read_csv(vs.find_one(outputs_dir, "*Summary_SEGID.csv"), dtype={"SEGID": str})
    seg_vol = seg_summary.loc[seg_summary["DIRECTION"] == "Both", ["SEGID", "DY_Vol"]]
    seg_vol = seg_vol.rename(columns={"DY_Vol": "SEG_DY_VOL"})
    return df.merge(seg_vol, on="SEGID", how="left")


def load_seg_detail(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Modeled managed-lane volume by SEGID x direction x period, for one
    calibration run. Pure function of outputs_dir -- no shared/reference
    data needed."""
    df = pd.read_csv(vs.find_one(outputs_dir, "*Summary_SEGID_Detailed.csv"))

    df = df[df["FUNCGROUP"] == "Managed"]
    df = df[df["DIRECTION"].isin(["D1", "D2"])]
    df = df[["SEGID", "DIRECTION", "DIRECTION_NAME", "AM_Vol", "MD_Vol", "PM_Vol", "EV_Vol"]]
    df["DY_Vol"] = df["AM_Vol"] + df["MD_Vol"] + df["PM_Vol"] + df["EV_Vol"]

    df = df.melt(
        id_vars=["SEGID", "DIRECTION", "DIRECTION_NAME"],
        value_vars=["AM_Vol", "MD_Vol", "PM_Vol", "EV_Vol", "DY_Vol"],
        var_name="Period",
        value_name="Mod_Vol",
    )
    df["Period"] = df["Period"].str.replace("_Vol", "", regex=False)

    df_both = df.groupby(["SEGID", "Period"])["Mod_Vol"].sum().reset_index()
    df_both["DIRECTION"] = "Both"
    df_both["DIRECTION_NAME"] = "Both"
    df = pd.concat([df, df_both], ignore_index=True)

    period_hours = {"AM": 3, "MD": 6, "PM": 3, "EV": 12, "DY": 24}
    df["Mod_Vph"] = df.apply(lambda row: row["Mod_Vol"] / period_hours[row["Period"]], axis=1)
    return df


def _build_base_xx(repo_root: Path) -> pd.DataFrame:
    """Observed median travel time by O/D TAZ x period, from the Google API
    speed extracts. Shared/not run-specific -- duplicated from
    4-assignhwy.qmd's Average-Travel-Time section (the cells building df1,
    dfa/dfb, and the base `xx` pivot, before the per-run OMX columns are
    added)."""
    report_dir = repo_root / "report"

    all_files = (
        glob.glob(str(report_dir / GOOGLE_SPEEDS_MAG)) + glob.glob(str(report_dir / GOOGLE_SPEEDS_WFRC))
    )
    files = pd.DataFrame([Path(p) for p in all_files], columns=["fullpath"])
    files["filename"] = files["fullpath"].apply(lambda p: p.name)
    files["fullpath"] = files["fullpath"].astype(str)

    df1 = pd.DataFrame()
    for f in files["filename"].unique():
        paths = files[files["filename"] == f]["fullpath"]
        dfs = [pd.read_csv(path) for path in paths]
        concat_df = pd.concat(dfs)

        if any(field in f for field in ["both_time_6", "both_time_7", "both_time_8", "both_time_9"]):
            concat_df["Period"] = "obsAM"
        if any(field in f for field in ["both_time_11", "both_time_12", "both_time_13"]):
            concat_df["Period"] = "obsMD"
        if any(field in f for field in ["both_time_16", "both_time_17", "both_time_18", "both_time_15"]):
            concat_df["Period"] = "obsPM"
        if any(field in f for field in ["both_time_5"]):
            concat_df["Period"] = "obsEV"

        df1 = pd.concat([df1, concat_df[pd.notnull(concat_df[" DODistance"])]])

    df1["O_Coordinate"] = df1[" O_Coordinate"].astype(str)
    df1["D_Coordinate"] = df1[" D_Coordinate"].astype(str)
    df1[["O_Coordinate_X", "O_Coordinate_Y"]] = (
        df1["O_Coordinate"].str.strip("()").str.split(",", expand=True).astype(float)
    )
    df1[["D_Coordinate_X", "D_Coordinate_Y"]] = (
        df1["D_Coordinate"].str.strip("()").str.split(",", expand=True).astype(float)
    )
    df1 = df1.drop(columns=["O_Coordinate", " O_Coordinate", "D_Coordinate", " D_Coordinate", "O_TAZID", " D_TAZID"])

    gdf_polygons = gpd.read_file(report_dir / GEOJSON_FILE)

    geometry_o = [Point(xy[::-1]) for xy in zip(df1["O_Coordinate_X"], df1["O_Coordinate_Y"])]
    gdf_o = gpd.GeoDataFrame(df1, geometry=geometry_o)
    df1["O_TAZID"] = gpd.sjoin(gdf_o, gdf_polygons, how="left", predicate="within")["TAZID"]

    geometry_d = [Point(xy[::-1]) for xy in zip(df1["D_Coordinate_X"], df1["D_Coordinate_Y"])]
    gdf_d = gpd.GeoDataFrame(df1, geometry=geometry_d)
    df1[" D_TAZID"] = gpd.sjoin(gdf_d, gdf_polygons, how="left", predicate="within")["TAZID"]

    dfa = df1[["O_TAZID", " D_TAZID", "Period", " ODDistance", " ODTime"]].copy()
    dfb = df1[["O_TAZID", " D_TAZID", "Period", " DODistance", " DOTime"]].copy()
    dfb.rename(
        columns={"O_TAZID": " D_TAZID", " D_TAZID": "O_TAZID", " DODistance": " ODDistance", " DOTime": " ODTime"},
        inplace=True,
    )
    dfa = pd.concat([dfa, dfb])
    dfx = dfa[["O_TAZID", " D_TAZID", "Period", " ODTime", " ODDistance"]]
    dfx = dfx.rename(columns={" ODTime": "Time", " D_TAZID": "D_TAZID", " ODDistance": "Distance"})
    dfx["Time"] = dfx["Time"] / 60
    dfx["Distance"] = dfx["Distance"] / 1609.344  # meters -> miles

    grouped = dfx.groupby(["O_TAZID", "D_TAZID", "Period"]).agg({"Time": "median", "Distance": "median"}).unstack()
    # Time columns keep their existing obsAM/obsMD/... names (unchanged
    # contract for callers); Distance columns get an inserted "Dist" so the
    # two metrics don't collide, e.g. obsDistAM alongside obsAM.
    grouped.columns = [
        period if metric == "Time" else f"{period[:3]}Dist{period[3:]}" for metric, period in grouped.columns
    ]
    return grouped.reset_index()


_XX_OMX_FILES = ["Skm_AM.omx", "Skm_MD.omx", "Skm_PM.omx", "Skm_EV.omx"]
_XX_COLUMNS = ["modAM", "modMD", "modPM", "modEV"]
_XX_DIST_COLUMNS = ["modDistAM", "modDistMD", "modDistPM", "modDistEV"]


def _extract_skim_from_omx(omx_file_path, tab_name, column_name, base_df):
    with omx.open_file(omx_file_path, "r") as f:
        matrix = f[tab_name][:]

    o_idx = base_df["O_TAZID"].to_numpy(dtype=int) - 1
    d_idx = base_df["D_TAZID"].to_numpy(dtype=int) - 1

    base_df[column_name] = matrix[o_idx, d_idx]
    return base_df


def load_xx(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Observed (Google API) vs. modeled (GP_IVT/GP_Dist skims) median travel
    time and distance by O/D TAZ x period, for one calibration run. Distance
    is each source's own: observed road distance from the Google data,
    modeled path distance (GP_Dist, already in miles) from the same skim
    file GP_IVT comes from -- so Model speed = model time over the model's
    own path, not the Google route."""
    df_run = _build_base_xx(repo_root)
    for omx_file, column_name in zip(_XX_OMX_FILES, _XX_COLUMNS):
        df_run = _extract_skim_from_omx(outputs_dir / omx_file, "GP_IVT", column_name, df_run)
    for omx_file, column_name in zip(_XX_OMX_FILES, _XX_DIST_COLUMNS):
        df_run = _extract_skim_from_omx(outputs_dir / omx_file, "GP_Dist", column_name, df_run)
    return df_run


# --- Small per-run tables 4-assignhwy.qmd used to read straight from the
# curated folder (moved here so report pages read only the committed cache).


def load_segid_summary(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Summary_SEGID.csv as-is (VMT Validation section), with DY_Vol filled
    in from its vehicle-class parts when an older TDM version omits it."""
    df = pd.read_csv(vs.find_one(outputs_dir, "*Summary_SEGID.csv"))
    if "DY_Vol" not in df.columns:
        df["DY_Vol"] = df["DY_Vol_PC"] + df["DY_Vol_LT"] + df["DY_Vol_MD"] + df["DY_Vol_HV"]
    return df


def load_screenline_model(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    return pd.read_csv(vs.find_one(outputs_dir, "*Summary_Screenline.csv"))


def load_screenline_lookup(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    return pd.read_csv(vs.find_one(outputs_dir, "Screenline_Segment_Lookup.csv"), dtype={"SEGID": str})


# ---------------------------------------------------------------------------
# Model-vs-target comparisons shared by report/4-assignhwy.qmd and
# report/scorecard.qmd. These take already-loaded data (cached per-run
# frames + static targets) rather than a single run's outputs_dir, so a page
# can call them on every run's cache at once (calib_run rides along).
# ---------------------------------------------------------------------------

PATH_IN_CCS_COUNTS_SUPPLEMENT = Path(
    "data/4-assignhwy/UDOT_VehicleClassificationCounts/JKLP_Length_WFRC_2023_Sept_Nov_supplement.csv"
)
PATH_IN_VMT_TARGETS = Path("data/4-assignhwy/VMT_Targets_by_SuperDistrict_FacilityType.csv")

# HPMS functional-class overrides (VMT validation only): routes the TDM codes
# as Freeway (FT >= 30) that the VMT targets list as another class, so they're
# compared against the matching target class. Applies to the VMT rollup only;
# the network's own FT/FTCLASS is untouched. Routes are matched on the SEGID
# route prefix (SEGID = "<route>_<milepost>..."). Each entry: route prefix ->
# {from TDM FTCLASS: to HPMS FTCLASS}.
# Empty since 2026-12-11: the targets now count the state's limited-access
# highways (SR-201 west of I-15, Legacy Parkway, and US-89 from Farmington to
# I-84) as Freeway, as the TDM does, so US-89's old override was dropped
# (DATA-Commercial-Vehicle-Observed-for-TDM, scripts/build_hpms_vmt_by_county_facility.py,
# LIMITED_ACCESS).
HPMS_FTCLASS_OVERRIDES = {}


def ccs_period_targets(repo_root: Path, df_bridge: pd.DataFrame) -> pd.DataFrame:
    """Observed CCS volume per matched segment x period x vehicle type
    (Tue-Thu mean daily, LT/MD/HV split by length bin) -- columns
    MATCHED_SEGID, COUNTY_NAME, PERIOD, VEHICLE_TYPE, TARGET, SITE (sites
    sharing a segment are summed; SITE lists them, e.g. "-675,-676").
    df_bridge: station -> SEGID match (the page's own, or _build_bridge())."""
    report_dir = repo_root / "report"
    # The supplement file adds hourly counts for newly-added CCS stations. It
    # carries a trailing "N rows selected." footer line (a database-export
    # artifact) that pandas mis-parses into a bogus row (SITE=32, every other
    # column NaN) -- drop it by requiring a real (negative) SITE code, then
    # restore the int dtypes that row's NaNs upcast to float. A few sites
    # (e.g. -0677) are re-exported in both files with identical rows, so
    # dedupe on the full key before aggregating to avoid double-counting.
    sup = pd.read_csv(report_dir / PATH_IN_CCS_COUNTS_SUPPLEMENT)
    sup = sup[sup["SITE"] < 0].astype({"HOUR": "int64", "LENGTH_BIN": "int64", "COUNT": "int64"})
    raw = pd.concat([pd.read_csv(report_dir / PATH_IN_CCS_COUNTS), sup], ignore_index=True).drop_duplicates(
        subset=["SITE", "DATE_ONLY", "HOUR", "LENGTH_BIN"]
    )
    clean = (
        raw.assign(SITE=lambda x: x["SITE"].astype(str), DATE_ONLY=lambda x: pd.to_datetime(x["DATE_ONLY"]))
        .loc[lambda x: x["DATE_ONLY"].dt.dayofweek.isin([1, 2, 3])]  # Tue, Wed, Thu
        .assign(
            PERIOD=lambda x: np.select(
                [(x.HOUR >= 6) & (x.HOUR < 9), (x.HOUR >= 9) & (x.HOUR < 15), (x.HOUR >= 15) & (x.HOUR < 18)],
                ["AM", "MD", "PM"],
                default="EV",
            )
        )
    )
    splits = (
        pd.read_csv(report_dir / PATH_IN_CCS_SPLIT_FACTORS).set_index("Length Bin")[["LT", "MD", "HV"]].div(100).fillna(0)
    )
    split = clean.merge(splits, left_on="LENGTH_DEF", right_index=True, how="left")
    for col in ["LT", "MD", "HV"]:
        split[col] = split["COUNT"] * split[col]
    tidy = (
        split.groupby(["SITE", "DATE_ONLY", "PERIOD"])[["LT", "MD", "HV"]].sum().reset_index()
        .groupby(["SITE", "PERIOD"])[["LT", "MD", "HV"]].mean().reset_index()
        .melt(id_vars=["SITE", "PERIOD"], var_name="TYPE_RAW", value_name="TARGET")
        .assign(VEHICLE_TYPE=lambda x: x["TYPE_RAW"].map({"LT": "Auto", "MD": "SUT", "HV": "CUT"}))
        .drop(columns=["TYPE_RAW"])
    )
    merged = tidy.merge(df_bridge, on="SITE", how="inner")
    return (
        merged.groupby(["MATCHED_SEGID", "COUNTY_NAME", "PERIOD", "VEHICLE_TYPE"])
        .agg({"TARGET": "sum", "SITE": lambda x: ",".join(sorted(x.unique()))})
        .reset_index()
    )


def ccs_segment_compare(obs_by_segment: pd.DataFrame, mod_tidy: pd.DataFrame) -> pd.DataFrame:
    """Join CCS targets to modeled volume (cache mod_tidy, any number of
    runs) at segment x period x vehicle type, with DIFF and PCT_DIFF."""
    df = pd.merge(
        obs_by_segment, mod_tidy,
        left_on=["MATCHED_SEGID", "PERIOD", "VEHICLE_TYPE"], right_on=["SEGID", "PERIOD", "VEHICLE_TYPE"],
        how="inner",
    )
    df = df[["SITE", "MATCHED_SEGID", "FTCLASS", "ATYPENAME", "COUNTY_NAME", "PERIOD",
             "VEHICLE_TYPE", "TARGET", "MODELED", "calib_run"]].copy()
    df["DIFF"] = df["MODELED"] - df["TARGET"]
    df["PCT_DIFF"] = np.where(df["TARGET"] > 0, df["DIFF"] / df["TARGET"], 0).round(3)
    return df


def ccs_summary(df: pd.DataFrame, by: list) -> pd.DataFrame:
    """Python twin of 4-assignhwy.qmd's arquero CCS summary (same formulas):
    per group, Segments = row count, Tgt_Total / Mod_Total sums,
    Percent_Difference = (Mod-Tgt)/Tgt, RMSE = sqrt(mean sq diff),
    Percent_RMSE = RMSE / (Tgt_Total/Segments). Pass rows at the grain you
    want RMSE over (e.g. one row per segment for daily %RMSE)."""
    g = df.assign(_sq=(df["MODELED"] - df["TARGET"]) ** 2).groupby(by, dropna=False)
    out = g.agg(Segments=("TARGET", "size"), Tgt_Total=("TARGET", "sum"),
                Mod_Total=("MODELED", "sum"), Diff_Sq_Sum=("_sq", "sum")).reset_index()
    out["Percent_Difference"] = (out["Mod_Total"] - out["Tgt_Total"]) / out["Tgt_Total"]
    out["RMSE"] = np.sqrt(out["Diff_Sq_Sum"] / out["Segments"])
    out["Percent_RMSE"] = np.where(out["Tgt_Total"] > 0, out["RMSE"] / (out["Tgt_Total"] / out["Segments"]), 0)
    return out.drop(columns=["Diff_Sq_Sum"])


def vmt_compare(segid_summary: pd.DataFrame, fac_wdavg: pd.Series, targets_csv: Path):
    """Modeled VMT (cache segid_summary, any number of runs) vs HPMS VMT
    targets by County x FTCLASS/FTGROUP x vehType, with 'All Roadways' and
    Region (CO_FIPS 99) rollups. Modeled AWDT VMT is converted to AADT VMT
    per segment (/ FAC_WDAVG; missing/non-positive factor -> unadjusted).
    fac_wdavg: FAC_WDAVG indexed by SEGID (str). Returns (sum_all_df,
    notes) -- notes are the diagnostic lines the page prints."""
    notes = []
    mod = segid_summary.copy()
    fac = mod["SEGID"].astype(str).map(fac_wdavg)
    bad = fac.isna() | (fac <= 0)
    notes.append(f"VMT AWDT->AADT: {int(bad.sum())} of {len(fac)} segment rows lack a usable "
                 f"FAC_WDAVG (left unadjusted, share of DY_VMT: "
                 f"{mod.loc[bad, 'DY_VMT'].sum() / mod['DY_VMT'].sum():.2%})")
    fac = fac.where(~bad, 1.0)
    for c in ["DY_VMT", "DY_VMT_PC", "DY_VMT_LT", "DY_VMT_MD", "DY_VMT_HV"]:
        mod[c] = mod[c] / fac

    route = mod["SEGID"].astype(str).str.split("_").str[0]
    for rt, remap in HPMS_FTCLASS_OVERRIDES.items():
        hit = (route == rt) & mod["FTCLASS"].isin(list(remap))
        notes.append(f"HPMS FTCLASS override, route {rt}: {int(hit.sum())} segment rows reclassified "
                     f"({mod.loc[hit, 'DY_VMT'].sum():,.0f} AADT-VMT)")
        mod.loc[hit, "FTCLASS"] = mod.loc[hit, "FTCLASS"].map(remap)

    mod["PCLT"] = mod["DY_VMT_PC"] + mod["DY_VMT_LT"]
    mod["MD"] = mod["DY_VMT_MD"]
    mod["HV"] = mod["DY_VMT_HV"]
    mod["MDHV"] = mod["MD"] + mod["HV"]
    mod["All"] = mod["DY_VMT"]
    # Local roads are in no facility group: HPMS has no local-road target, so
    # NonFreeway is non-freeway without local, on both sides
    mod["FTGROUP"] = np.select([mod["FTCLASS"] == "Freeway", mod["FTCLASS"] == "Local"], ["Freeway", None], "NonFreeway")
    mod["County"] = mod["CO_FIPS"].map(FIPS_MAP)
    mod_long = mod.melt(id_vars=["SEGID", "CO_FIPS", "County", "FTCLASS", "FTGROUP", "calib_run"],
                        value_vars=["All", "PCLT", "MD", "HV", "MDHV"], var_name="vehType", value_name="VMT_Mod")

    def rollup(df, class_col, group_cols, value_col):
        out = df.groupby(group_cols + [class_col, "vehType"], as_index=False)[value_col].sum()
        return out.rename(columns={class_col: "FTCLASS"})

    s_class = rollup(mod_long, "FTCLASS", ["CO_FIPS", "County", "calib_run"], "VMT_Mod")
    s_class["ClassLevel"] = "FTCLASS"
    s_group = rollup(mod_long, "FTGROUP", ["CO_FIPS", "County", "calib_run"], "VMT_Mod")
    s_group["ClassLevel"] = "FTGROUP"
    s = pd.concat([s_class, s_group], ignore_index=True)
    s_all = s[s["ClassLevel"] == "FTCLASS"].groupby(
        ["CO_FIPS", "County", "vehType", "calib_run"], as_index=False)["VMT_Mod"].sum()
    s_all["FTCLASS"] = "All Roadways"
    s_all["ClassLevel"] = "FTCLASS"
    s = pd.concat([s, s_all], ignore_index=True)
    s_reg = s.groupby(["FTCLASS", "vehType", "ClassLevel", "calib_run"], as_index=False)["VMT_Mod"].sum()
    s_reg["CO_FIPS"] = 99
    s_reg["County"] = "Region"
    s = pd.concat([s, s_reg], ignore_index=True)

    t = pd.read_csv(targets_csv).rename(columns={"Super District": "County", "Facility Type": "FTCLASS"})
    t["All"] = t["PC/LT VMT"] + t["MD VMT"] + t["HV VMT"]
    t = t.rename(columns={"PC/LT VMT": "PCLT", "MD VMT": "MD", "HV VMT": "HV"})
    t["MDHV"] = t["MD"] + t["HV"]
    t["FTGROUP"] = np.select([t["FTCLASS"] == "Freeway", t["FTCLASS"] == "Local"], ["Freeway", None], "NonFreeway")
    t_long = t.melt(id_vars=["County", "FTCLASS", "FTGROUP"], value_vars=["All", "PCLT", "MD", "HV", "MDHV"],
                    var_name="vehType", value_name="VMT_Target")
    t_class = rollup(t_long, "FTCLASS", ["County"], "VMT_Target")
    t_class["ClassLevel"] = "FTCLASS"
    t_group = rollup(t_long, "FTGROUP", ["County"], "VMT_Target")
    t_group["ClassLevel"] = "FTGROUP"
    tr = pd.concat([t_class, t_group], ignore_index=True)
    t_all = tr[tr["ClassLevel"] == "FTCLASS"].groupby(["County", "vehType"], as_index=False)["VMT_Target"].sum()
    t_all["FTCLASS"] = "All Roadways"
    t_all["ClassLevel"] = "FTCLASS"
    tr = pd.concat([tr, t_all], ignore_index=True)
    t_reg = tr.groupby(["FTCLASS", "vehType", "ClassLevel"], as_index=False)["VMT_Target"].sum()
    t_reg["County"] = "Region"
    tr = pd.concat([tr, t_reg], ignore_index=True)

    out = s.merge(tr, on=["County", "FTCLASS", "vehType", "ClassLevel"], how="left")
    out["vmtDiff"] = out["VMT_Mod"] - out["VMT_Target"]
    out["vmtDiffPct"] = out["vmtDiff"] / out["VMT_Target"]
    return out, notes


def xx_speeds(xx: pd.DataFrame) -> pd.DataFrame:
    """Cache xx (any number of runs) melted to one row per O-D x Period:
    tmeObs/tmeMod (min), distObs/distMod (mi), spdObs/spdMod (mph) -- each
    source's own distance over its own time (see load_xx)."""
    ids = ("O_TAZID", "D_TAZID", "calib_run")

    def melt(prefix, name, cut):
        m = xx.melt(id_vars=ids, var_name="Period", value_vars=[f"{prefix}{p}" for p in PERIODS], value_name=name)
        m["Period"] = m["Period"].str[cut:]
        return m

    keys = ["O_TAZID", "D_TAZID", "Period", "calib_run"]
    df = melt("obs", "tmeObs", 3).merge(melt("mod", "tmeMod", 3), on=keys)
    dist = melt("obsDist", "distObs", 7).merge(melt("modDist", "distMod", 7), on=keys)
    df = df.merge(dist, on=keys)
    df["spdObs"] = df["distObs"] / (df["tmeObs"] / 60)
    df["spdMod"] = df["distMod"] / (df["tmeMod"] / 60)
    return df


def region_speed_summary(speeds: pd.DataFrame) -> pd.DataFrame:
    """Python twin of 4-assignhwy.qmd's OJS regionTimeSummary: mean observed
    vs modeled speed per run x period, plus 'ALL' pooling every period, over
    O-D rows where both speeds are finite."""
    ok = speeds[np.isfinite(speeds["spdObs"]) & np.isfinite(speeds["spdMod"])]
    per = ok.groupby(["calib_run", "Period"], as_index=False)[["spdObs", "spdMod"]].mean()
    allp = ok.groupby("calib_run", as_index=False)[["spdObs", "spdMod"]].mean().assign(Period="ALL")
    out = pd.concat([per, allp], ignore_index=True).rename(columns={"spdObs": "obsMean", "spdMod": "modMean"})
    out["diffPct"] = (out["modMean"] - out["obsMean"]) / out["obsMean"]
    return out


# ---- final assignment convergence ------------------------------------------
ASGN_CONV_FILE = "_Stats - Final Assign.csv"
ASGN_CONV_COLS = ["calib_run", "period", "iter", "step", "rgap", "rgap_target"]


def load_asgn_convergence(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Final highway assignment (5_AssignHwy), one row per period x
    equilibrium iteration: step size (Cube's LAMBDA; 0 = the assignment
    stopped improving), relative gap, and the model's own relative gap
    target. Shows whether the volumes and speeds emissions use came from a
    converged assignment (40 CFR 93.122(b)(1)(iv), (b)(2)). Empty for runs
    curated before this file was."""
    path = Path(outputs_dir) / ASGN_CONV_FILE
    if not path.is_file():
        return pd.DataFrame(columns=ASGN_CONV_COLS)
    df = pd.read_csv(path, skipinitialspace=True, index_col=False)
    df.columns = [c.strip() for c in df.columns]
    # Cube appends: a run started from a copy of another run's folder (I01.01 from
    # C94) carries that run's rows, then a repeated header and its own. Keep the
    # rows after the last header.
    hdr = df["PERIOD"].astype(str).str.strip() == "PERIOD"
    if hdr.any():
        df = df.loc[hdr[hdr].index[-1] + 1:]
    df = df.dropna(subset=["ITERATION"])
    out = pd.DataFrame({
        "calib_run": calib_run,
        "period": df["PERIOD"].astype(str).str.strip(),
        "iter": pd.to_numeric(df["ITERATION"], errors="coerce").astype(int),
        "step": pd.to_numeric(df["LAMBDA"], errors="coerce"),
        "rgap": pd.to_numeric(df["RGAP"], errors="coerce"),
        "rgap_target": pd.to_numeric(df["RGAPCUTOFF"], errors="coerce"),
    })
    return out[ASGN_CONV_COLS].reset_index(drop=True)


# ---- final assignment outer loop (I01.01 on) -----------------------------------
ASGN_OUTER_FILE = "_OuterLoop - Final Assign.csv"
ASGN_OUTER_COLS = ["calib_run", "period", "round", "max_toll_change", "max_ramp_change",
                   "ramps_off", "ramps"]  # ramps_off / ramps: from the 1%-of-ramps stop rule on (blank before)
ASGN_ROUND_COLS = ["calib_run", "period", "round", "iter", "step", "rgap", "rgap_target"]
_ROUND_FILE = re.compile(r"_Convergence - (\w+) - outer (\d+)\.csv$")


def load_asgn_outer_loop(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """One row per period x outer-loop round of the final assignment
    (custom-tdm-scripts/assignhwy/): the largest change between the HOT
    tolls (cents) / ramp penalties (minutes) a round's assignment used and
    the ones its own volumes call for. The loop stops a period when both are
    under AsgnOuterTolToll_FinAsgn / AsgnOuterTolRamp_FinAsgn. The model
    appends to this file, so a resumed run can leave an earlier attempt's
    rows ahead of its own: only each period's last sequence starting at
    round 1 is kept. Empty for runs without the outer loop."""
    path = Path(outputs_dir) / ASGN_OUTER_FILE
    if not path.is_file():
        return pd.DataFrame(columns=ASGN_OUTER_COLS)
    df = pd.read_csv(path, header=None, names=ASGN_OUTER_COLS[1:], skipinitialspace=True)
    df["period"] = df["period"].astype(str).str.strip()
    df["round"] = pd.to_numeric(df["round"], errors="coerce")
    df = df.dropna(subset=["round"]).reset_index(drop=True)
    df["round"] = df["round"].astype(int)
    keep = []
    for _, g in df.groupby("period", sort=False):
        starts = g.index[g["round"] == 1]
        keep.append(g.loc[starts[-1]:] if len(starts) else g)
    out = pd.concat(keep).assign(calib_run=calib_run)
    for c in ("max_toll_change", "max_ramp_change"):
        out[c] = pd.to_numeric(out[c], errors="coerce")
    return out[ASGN_OUTER_COLS].reset_index(drop=True)


def load_asgn_rounds(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Gap history of every outer-loop round of the final assignment, one
    row per period x round x iteration (the model writes each round to
    Temp/5_AssignHwy/_Convergence - <period> - outer <n>.csv). Empty for
    runs without the outer loop. The model never deletes these files, so a
    rerun that stops after fewer rounds leaves an earlier attempt's later
    rounds behind (I01.02: PM rounds 3-5): a round file older than its period's
    round 1 file is from an earlier attempt and is skipped."""
    files = {}
    for path in Path(outputs_dir).glob("_Convergence - * - outer *.csv"):
        m = _ROUND_FILE.search(path.name)
        if m and int(m.group(2)) >= 1:
            files[(m.group(1), int(m.group(2)))] = path
    rows = []
    for (period, rnd), path in sorted(files.items()):
        first = files.get((period, 1))
        if first is not None and path.stat().st_mtime < first.stat().st_mtime:
            continue
        m = _ROUND_FILE.search(path.name)
        for line in path.read_text().splitlines():
            vals = [v.strip() for v in line.split(",")]
            if len(vals) < 5 or not vals[0]:
                continue
            try:
                it, step, _bal, rgap, target = (float(v) for v in vals[:5])
            except ValueError:
                continue
            rows.append((m.group(1), int(m.group(2)), int(it), step, rgap, target))
    if not rows:
        return pd.DataFrame(columns=ASGN_ROUND_COLS)
    df = pd.DataFrame(rows, columns=ASGN_ROUND_COLS[1:]).assign(calib_run=calib_run)
    # a CONVERGE phase can print an iteration more than once; keep the last
    df = df.drop_duplicates(["period", "round", "iter"], keep="last")
    return df.sort_values(["period", "round", "iter"])[ASGN_ROUND_COLS].reset_index(drop=True)


# ---- HOT tolls the final assignment applied ---------------------------------
HOT_TOLLS_FILE = "_HOT_Tolls - Final Assign.csv"
HOT_TOLLS_COLS = ["period", "A", "B", "HOT_ZONEID", "start_toll", "input_toll", "applied_toll"]


def load_hot_tolls(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """HOT charge links' tolls (cents) by period: input_toll is the network's
    HOT_CHRG<period> (set between feedback loops from corridor speeds; with the
    outer loop, the last round's averaged toll), start_toll the one the final
    assignment started from (blank in exports made before it was added),
    applied_toll what the final assignment ended up charging (lw.TPen on the
    period's loaded network) -- exported by src/tdmcalib/hot_tolls.py. Empty
    for runs without the export (Temp/ networks gone, or before it existed)."""
    path = Path(outputs_dir) / HOT_TOLLS_FILE
    if not path.is_file():
        return pd.DataFrame(columns=HOT_TOLLS_COLS)
    df = pd.read_csv(path)
    if "start_toll" not in df.columns:
        df["start_toll"] = float("nan")
    return df[HOT_TOLLS_COLS].reset_index(drop=True)


TOLL_ROUNDS_FILE = "_OuterLoop_HOTTolls - Final Assign.csv"
TOLL_ROUND_COLS = ["calib_run", "period", "HOT_ZONEID", "round", "toll", "called_for", "links"]


def load_toll_rounds(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Each HOT zone's toll (cents, the most on any of its charge links) per period x
    final-assignment outer-loop round: toll is what the round's assignment charged
    (tolls are held fixed within a round), called_for what the round's volumes call
    for (blank where not recorded). Runs from I01.04 record every round
    (_OuterLoop_HOTTolls - Final Assign.csv, all but a period's last round when it
    hits the round limit); for the rest, round 1 is the toll the final assignment
    started from and the last round the toll on its network (_HOT_Tolls - Final
    Assign.csv), so a run with more than two rounds has its middle ones missing.
    Empty for runs without the outer loop's round records (before I01.01)."""
    rounds = load_asgn_rounds(calib_run, outputs_dir, repo_root)
    if rounds.empty:
        return pd.DataFrame(columns=TOLL_ROUND_COLS)
    last = rounds.groupby("period")["round"].max().to_dict()
    hot = load_hot_tolls(calib_run, outputs_dir, repo_root)
    links = []  # period, A, B, HOT_ZONEID, round, toll, called_for
    path = Path(outputs_dir) / TOLL_ROUNDS_FILE
    if path.is_file():
        rec = pd.read_csv(path, header=None, skipinitialspace=True,
                          names=["period", "round", "A", "B", "HOT_ZONEID", "toll", "called_for", "next"])
        rec["period"] = rec["period"].astype(str).str.strip()
        rec = rec.dropna(subset=["round"]).reset_index(drop=True)
        rec["round"] = rec["round"].astype(int)
        for _, g in rec.groupby("period", sort=False):
            # keep the last attempt: it starts where round 1 follows a later round
            starts = g.index[(g["round"] == 1) & (g["round"].shift(fill_value=99) != 1)]
            g = g.loc[starts[-1]:] if len(starts) else g
            links.append(g[["period", "A", "B", "HOT_ZONEID", "round", "toll", "called_for"]])
    have = pd.concat(links) if links else pd.DataFrame(columns=["period", "round"])
    for period, n in last.items():
        h = hot[hot["period"] == period]
        done = set(have.loc[have["period"] == period, "round"])
        for rnd, col in ((1, "start_toll"), (n, "input_toll")):
            if rnd in done or h.empty or h[col].isna().all():
                continue
            links.append(h.assign(round=rnd, toll=h[col], called_for=float("nan"))
                         [["period", "A", "B", "HOT_ZONEID", "round", "toll", "called_for"]])
            done.add(rnd)
    if not links:
        return pd.DataFrame(columns=TOLL_ROUND_COLS)
    d = pd.concat(links)
    d = d[d["round"] <= d["period"].map(last).fillna(0)]
    out = (d.groupby(["period", "HOT_ZONEID", "round"])
            .agg(toll=("toll", "max"), called_for=("called_for", "max"), links=("A", "size"))
            .reset_index().assign(calib_run=calib_run))
    return out[TOLL_ROUND_COLS].sort_values(["period", "HOT_ZONEID", "round"]).reset_index(drop=True)


# ---- HOT tolls after each distribution feedback loop --------------------------
FB_TOLLS_FILE = "_HOT_Tolls - Feedback Loop.csv"
FB_TOLL_COLS = ["calib_run", "loop", "period", "HOT_ZONEID", "gp_speed", "toll", "tdm_toll"]


def load_fb_tolls(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Each HOT zone's speed-based toll (cents) after each distribution feedback loop,
    by period (src/tdmcalib/feedback_tolls.py): the TDM's own rule from
    3_Distribute/2_EstimateHOTspeedtoll.s applied to each loop's general-purpose speeds
    (gp_speed, mph). The TDM computes it once, after the last loop; tdm_toll is that
    value, for the last loop only. Empty for runs without the export."""
    path = Path(outputs_dir) / FB_TOLLS_FILE
    if not path.is_file():
        return pd.DataFrame(columns=FB_TOLL_COLS)
    d = pd.read_csv(path)
    d["calib_run"] = calib_run
    return d[FB_TOLL_COLS].sort_values(["period", "HOT_ZONEID", "loop"]).reset_index(drop=True)


HOT_LINKS_FILE = "_HOT_Links.csv"
HOT_LINK_COLS = ["calib_run", "HOT_ZONEID", "A", "B", "STREET", "lon_a", "lat_a", "lon_b", "lat_b"]


def load_hot_links(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """The run's HOT lane links (FT 38) with end coordinates (src/tdmcalib/feedback_tolls.py
    export_links), for the HOT toll map. Empty for runs without the export."""
    path = Path(outputs_dir) / HOT_LINKS_FILE
    if not path.is_file():
        return pd.DataFrame(columns=HOT_LINK_COLS)
    d = pd.read_csv(path, keep_default_na=False)
    d["calib_run"] = calib_run
    return d[HOT_LINK_COLS]


# ---- true relative gap of the final assignment ------------------------------
TRUE_GAP_FILE = "_TrueGap - Final Assign.csv"
TRUE_GAP_COLS = ["calib_run", "period", "group", "tstt", "sptt", "gap"]


def load_true_gap(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """The true relative gap of each period's final assignment (src/tdmcalib/gap_check.py):
    every class's own generalized cost x (final volume - all-or-nothing volume at the final
    costs), group "All" for the total and one row per path cost. Cube's reported gap is not
    a true gap in this multiclass setup (custom-tdm-scripts/assignhwy/README.md). Empty for
    runs without it."""
    path = Path(outputs_dir) / TRUE_GAP_FILE
    if not path.is_file():
        return pd.DataFrame(columns=TRUE_GAP_COLS)
    return pd.read_csv(path).assign(calib_run=calib_run)[TRUE_GAP_COLS].reset_index(drop=True)


# ---- ramp penalties by stage and by outer-loop round ------------------------
RAMP_PEN_FILE = "_RampPen - By Stage.csv"
RAMP_ROUNDS_FILE = "_OuterLoop_RampPen - Final Assign.csv"
RAMP_ID_COLS = ["calib_run", "period", "A", "B", "RMPGPID", "MANFWYID"]
RAMP_ROUND_COLS = RAMP_ID_COLS + ["round", "used", "updated", "next"]


def load_ramp_penalties(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Every ramp link's penalty (minutes) by period, one row per period x link, one
    column per stage: fb_0 ... fb_<n> after each distribution feedback loop (fb_0 =
    before the first), final_start and final_applied for the final assignment --
    exported by src/tdmcalib/ramp_penalties.py. Empty for runs without the export."""
    path = Path(outputs_dir) / RAMP_PEN_FILE
    if not path.is_file():
        return pd.DataFrame(columns=RAMP_ID_COLS)
    df = pd.read_csv(path).assign(calib_run=calib_run)
    stages = [c for c in df.columns if c not in RAMP_ID_COLS]
    return df[RAMP_ID_COLS + stages].reset_index(drop=True)


def load_ramp_rounds(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Each ramp link's penalty per period x final-assignment outer-loop round
    (custom-tdm-scripts/assignhwy/, I01.03 on): used by the round, what its volumes
    call for (control logic), and carried into the next round. A period's last
    round has no rows (no round follows it). The model appends to this file, so
    only each period's last sequence starting at round 1 is kept, as in
    load_asgn_outer_loop. Empty for runs without it."""
    path = Path(outputs_dir) / RAMP_ROUNDS_FILE
    if not path.is_file():
        return pd.DataFrame(columns=RAMP_ROUND_COLS)
    df = pd.read_csv(path, header=None, skipinitialspace=True,
                     names=["period", "round", "A", "B", "RMPGPID", "MANFWYID", "used", "updated", "next"])
    df["period"] = df["period"].astype(str).str.strip()
    df = df.dropna(subset=["round"]).reset_index(drop=True)
    df["round"] = df["round"].astype(int)
    keep = []
    for _, g in df.groupby("period", sort=False):
        # a new attempt starts where round 1 follows a later round
        starts = g.index[(g["round"] == 1) & (g["round"].shift(fill_value=99) != 1)]
        keep.append(g.loc[starts[-1]:] if len(starts) else g)
    out = pd.concat(keep).assign(calib_run=calib_run)
    return out[RAMP_ROUND_COLS].reset_index(drop=True)



# ---------------------------------------------------------------------------
# HPMS segment targets and screenlines -- shared by report/4-assignhwy.qmd
# (VMT and Screenline Comparison sections) and report/scorecard.qmd.
# ---------------------------------------------------------------------------
PATH_IN_CCS_RECLASS_RATIO = Path("data/4-assignhwy/UDOT_VehicleClassificationCounts/CCS_Reclass_Ratio_2025_2003.csv")
# "All stations" ratios, for classes the ratio table leaves blank (Local) or segments with no FTCLASS
MD_RATIO_FALLBACK = 0.639715
HV_RATIO_FALLBACK = 0.819032


def hpms_segment_targets(seg_shp: pd.DataFrame, ft_df: pd.DataFrame, ratio_csv: Path) -> pd.DataFrame:
    """Observed average-weekday volume per HPMS segment, long by vehType
    (All, PCLT, MD, HV, MDHV) -- columns SEGID, CO_FIPS, DISTANCE, vehType,
    AWDT. AADT2023 x FAC_WDAVG; MD / HV from the segment's single-unit /
    combination truck shares times the CCS reclass ratio for its FTCLASS
    (ft_df: SEGID -> FTCLASS); PCLT the remainder. Segments without an
    AADT2023 are left out."""
    ratio_df = pd.read_csv(ratio_csv)
    t = seg_shp[["SEGID", "DISTANCE", "AADT2023", "FAC_WDAVG", "SUTRUCKS", "CUTRUCKS", "CO_FIPS"]].copy()
    t = t[t["AADT2023"] > 0]
    t = t.merge(ft_df, on="SEGID", how="left")
    t = t.merge(ratio_df, left_on="FTCLASS", right_on="Functional Class", how="left")
    t["MD Ratio (2025/2003)"] = t["MD Ratio (2025/2003)"].fillna(MD_RATIO_FALLBACK)
    t["HV Ratio (2025/2003)"] = t["HV Ratio (2025/2003)"].fillna(HV_RATIO_FALLBACK)
    t["All"] = round(t["AADT2023"] * t["FAC_WDAVG"], 0)
    t["MD"] = round(t["All"] * (t["SUTRUCKS"] * t["MD Ratio (2025/2003)"]), 0)
    t["HV"] = round(t["All"] * (t["CUTRUCKS"] * t["HV Ratio (2025/2003)"]), 0)
    t["PCLT"] = t["All"] - t["MD"] - t["HV"]
    t["MDHV"] = t["MD"] + t["HV"]
    t = t.drop(columns=list(ratio_df.columns) + ["FTCLASS"], errors="ignore")
    return t.melt(id_vars=["SEGID", "CO_FIPS", "DISTANCE"], value_vars=["All", "PCLT", "MD", "HV", "MDHV"],
                  var_name="vehType", value_name="AWDT")


def normalize_screenline_id(value):
    """'1.1' / 1.10 / '1.10' -> '1.10' (screenline IDs are read as numbers in some files)."""
    if pd.isna(value):
        return np.nan
    text = str(value).strip()
    try:
        return f"{float(text):.2f}"
    except ValueError:
        return text


def screenline_names(repo_root: Path) -> dict:
    """ScreenlineID ('1.02') -> the name people use for it: config/screenlines.yaml's
    `name` for the TDM screenlines, config/college_cordons.yaml's `label` for the
    university cordons (4.xx). IDs with no name are left out."""
    import yaml

    names = {}
    for fname, key, field in (("screenlines.yaml", "screenlines", "name"),
                              ("college_cordons.yaml", "cordons", "label")):
        path = Path(repo_root) / "config" / fname
        if not path.is_file():
            continue
        with open(path, encoding="utf-8-sig") as f:
            for e in (yaml.safe_load(f) or {}).get(key, []) or []:
                name = str(e.get(field) or "").strip()
                if name:
                    names[normalize_screenline_id(e["screenline"])] = name
    return names


def screenline_model_long(screenline_model: pd.DataFrame) -> pd.DataFrame:
    """Summary_Screenline.csv (cache screenline_model, any runs) -> long
    ScreenlineID x calib_run x vehType -> Modeled (daily)."""
    m = screenline_model.copy()
    m["ScreenlineID"] = m["ScreenlineID"].map(normalize_screenline_id)
    out = m[["ScreenlineID", "calib_run"]].copy()
    out["PCLT"] = m["DY_Vol_PC"] + m["DY_Vol_LT"]
    for veh in ["MD", "HV"]:
        out[veh] = m[f"DY_Vol_{veh}"]
    out["All"] = out[["PCLT", "MD", "HV"]].sum(axis=1)
    out["MDHV"] = out["MD"] + out["HV"]
    return out.melt(id_vars=["ScreenlineID", "calib_run"], value_vars=["All", "PCLT", "MD", "HV", "MDHV"],
                    var_name="vehType", value_name="Modeled")


def screenline_lookup_static(screenline_lookup: pd.DataFrame) -> pd.DataFrame:
    """The SEGID -> ScreenlineID crosswalk, one copy (it is the same network every run)."""
    lk = screenline_lookup.copy()
    lk["SEGID"] = lk["SEGID"].astype(str)
    lk["ScreenlineID"] = lk["ScreenlineID"].map(normalize_screenline_id)
    return lk[["SEGID", "ScreenlineID"]].drop_duplicates()


def screenline_observed(tgt_long: pd.DataFrame, lookup: pd.DataFrame) -> pd.DataFrame:
    """HPMS segment volumes (hpms_segment_targets) summed to ScreenlineID x
    vehType -> Observed, plus n_segments: the HPMS segments behind it."""
    o = tgt_long.merge(lookup, on="SEGID", how="inner")
    return o.groupby(["ScreenlineID", "vehType"], as_index=False).agg(
        Observed=("AWDT", "sum"), n_segments=("SEGID", "nunique"))
