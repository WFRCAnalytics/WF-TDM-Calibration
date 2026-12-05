"""Household Disaggregation & Vehicle Ownership stage preprocessing --
extracted from report/0-hhdisag-autoown.qmd so the expensive per-run
parsing (Joint_HHSize_Income_Worker.csv, VO_HHSize_VehOwn.csv) happens once
per tdmcalib run/import, not on every `quarto render`. See
report/preprocess/build_cache.py and report/README.md.

Both source files are curated from Cube Voyager .dbf outputs, but curation
itself always converts a .dbf to CSV (src/tdmcalib/outputs.py's
_write_dbf_as_csv()) -- the filenames below are the curated (.csv) names,
not the raw TDM output's own (.dbf) names."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

TAZ_SHP = Path("data/4-assignhwy/taz/WFv1000_TAZ.shp")
PROJECT_CRS = "EPSG:26912"

_GEO_COLS = [
    "TAZID",
    "DISTSUPER", "DSUP_NAME",
    "DISTLRG", "DLRG_NAME",
    "DISTMED", "DMED_NAME",
    "DISTSML", "DSML_NAME",
]


def load_hhdisag(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Household counts by TAZ x household size x income x workers, for one
    calibration run. Pure function of outputs_dir -- no shared/reference
    data needed."""
    hhdis_df = pd.read_csv(outputs_dir / "Joint_HHSize_Income_Worker.csv")

    value_vars = [col for col in hhdis_df.columns if col.startswith("S") and col[1].isdigit()]
    id_vars = ["Z", "CO_FIPS"]

    df = hhdis_df.melt(
        id_vars=id_vars, value_vars=value_vars, var_name="Variable", value_name="COUNT"
    )
    df["HHSIZE"] = df["Variable"].str[1].astype(int)
    df["INC"] = (
        df["Variable"]
        .str[3]
        .map({"1": "<$50k", "2": "$50k–$100k", "3": "$100k–$150k", "4": ">$150k"})
    )
    df["WRKS"] = df["Variable"].str[5]
    return df[["Z", "CO_FIPS", "HHSIZE", "INC", "WRKS", "COUNT"]]


def load_vehown(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Household counts by TAZ x household size x vehicle ownership, joined
    to TAZ geography columns (no geometry -- _GEO_COLS is attribute columns
    only, so this stays a plain, parquet-cacheable DataFrame), for one
    calibration run."""
    taz_shp = gpd.read_file(repo_root / "report" / TAZ_SHP).to_crs(PROJECT_CRS)
    taz_shp["TAZID"] = taz_shp["TAZID"].astype(int)

    df_mod_vehown = pd.read_csv(outputs_dir / "VO_HHSize_VehOwn.csv")
    df_mod_vehown["Z"] = df_mod_vehown["Z"].astype(int)

    sv_cols = [col for col in df_mod_vehown.columns if col.startswith("S") and "V" in col]
    df_subset = df_mod_vehown[["Z"] + sv_cols]

    df_melted = df_subset.melt(id_vars="Z", var_name="Category", value_name="Households")

    df_melted["HHSize_Num"] = df_melted["Category"].str.extract(r"S(\d+)")[0].astype(int)
    df_melted["VehOwn_Num"] = df_melted["Category"].str.extract(r"V(\d+)")[0].astype(int)

    df_melted["HHSize"] = np.where(
        df_melted["HHSize_Num"] >= 4, "4+", df_melted["HHSize_Num"].astype(str)
    )
    df_melted["VehOwn"] = np.where(
        df_melted["VehOwn_Num"] >= 3, "3+", df_melted["VehOwn_Num"].astype(str)
    )

    df_mod_long = df_melted.groupby(["Z", "HHSize", "VehOwn"])["Households"].sum().reset_index()
    df_mod_long = df_mod_long.rename(columns={"Z": "TAZID"})

    return df_mod_long.merge(taz_shp[_GEO_COLS], on="TAZID", how="left")


# ---------------------------------------------------------------------------
# Vehicle ownership comparison shared by report/0-hhdisag-autoown.qmd and
# report/scorecard.qmd: ACS 2023 5-year B08201 (tract, spread to block
# groups by B11001 household weights) and HTS 2023 households, tagged to
# county / city / district levels, vs every run's cached vehown.
# ---------------------------------------------------------------------------

ACS_TRACT_GPKG = Path("data/0-hhdisag-autoown/ACS5Y_2023_B08201_Tract.gpkg")
ACS_BG_GPKG = Path("data/0-hhdisag-autoown/ACS5Y_2023_B11001_BG.gpkg")
CENSUS_PLACES_GPKG = Path("data/0-hhdisag-autoown/Census_2023_Places.gpkg")
CENSUS_COUNTIES_GPKG = Path("data/0-hhdisag-autoown/Census_2023_Counties.gpkg")
HTS_HH_CSV = Path("data/UT_HTS_2023_Households.csv")

# ACS B08201 household size x vehicles available -> "<HHSize>_<VehOwn>"
ACS_VAR_MAP = {
    "1_0": ["B08201_008E"], "1_1": ["B08201_009E"], "1_2": ["B08201_010E"],
    "1_3+": ["B08201_011E", "B08201_012E"],
    "2_0": ["B08201_014E"], "2_1": ["B08201_015E"], "2_2": ["B08201_016E"],
    "2_3+": ["B08201_017E", "B08201_018E"],
    "3_0": ["B08201_020E"], "3_1": ["B08201_021E"], "3_2": ["B08201_022E"],
    "3_3+": ["B08201_023E", "B08201_024E"],
    "4+_0": ["B08201_026E"], "4+_1": ["B08201_027E"], "4+_2": ["B08201_028E"],
    "4+_3+": ["B08201_029E", "B08201_030E"],
}
_DIST_COLS = ["DISTSUPER", "DSUP_NAME", "DISTLRG", "DLRG_NAME",
              "DISTMED", "DMED_NAME", "DISTSML", "DSML_NAME"]


def vehown_geography(repo_root: Path) -> dict:
    """Run-independent half of the vehicle-ownership comparison. Returns
    dict with: acs_tagged (ACS households by block group x HHSize x VehOwn,
    tagged with TAZ/district/City/County), taz_mapped (TAZ -> City/County by
    centroid), bg_mapped (block group -> TAZ/district/City/County by
    centroid), taz_bounds, places_clean, counties_clean (polygons, for maps)."""
    report_dir = repo_root / "report"
    taz = gpd.read_file(report_dir / TAZ_SHP).to_crs(PROJECT_CRS)
    taz["TAZID"] = taz["TAZID"].astype(int)
    acs_tract = gpd.read_file(report_dir / ACS_TRACT_GPKG, ignore_geometry=True)
    acs_bg = gpd.read_file(report_dir / ACS_BG_GPKG).to_crs(PROJECT_CRS)
    places = gpd.read_file(report_dir / CENSUS_PLACES_GPKG).to_crs(PROJECT_CRS)
    counties = gpd.read_file(report_dir / CENSUS_COUNTIES_GPKG).to_crs(PROJECT_CRS)

    # ACS tract categories, spread to block groups by their share of the
    # tract's households (B11001 Total_HHE)
    tract = acs_tract[["GEOID"]].copy().rename(columns={"GEOID": "TRACT_GEOID"})
    for new_col, acs_cols in ACS_VAR_MAP.items():
        tract[new_col] = acs_tract[acs_cols].clip(lower=0).fillna(0).sum(axis=1)
    acs_bg["TRACT_GEOID"] = acs_bg["GEOID"].str[:11]
    tract_hh = acs_bg.groupby("TRACT_GEOID")["Total_HHE"].sum().reset_index(name="Tract_Total_HH")
    weights = acs_bg[["GEOID", "TRACT_GEOID", "Total_HHE", "geometry"]].merge(tract_hh, on="TRACT_GEOID", how="left")
    weights["Weight"] = np.where(weights["Tract_Total_HH"] > 0, weights["Total_HHE"] / weights["Tract_Total_HH"], 0)
    disagg = weights.merge(tract, on="TRACT_GEOID", how="left")
    cat_cols = list(ACS_VAR_MAP.keys())
    missing = disagg[disagg[cat_cols[0]].isna()]["TRACT_GEOID"].unique()
    if len(missing) > 0:
        print(f"WARNING: {len(missing)} Tracts unmatched — affected BGs will have zero disaggregated counts.")
    disagg[cat_cols] = disagg[cat_cols].fillna(0)
    disagg[cat_cols] = disagg[cat_cols].mul(disagg["Weight"], axis=0)
    acs_long = (
        disagg.melt(id_vars=["GEOID", "geometry"], value_vars=cat_cols, var_name="Category", value_name="Households")
        .assign(HHSize=lambda d: d["Category"].str.split("_").str[0],
                VehOwn=lambda d: d["Category"].str.split("_").str[1])
        .drop(columns=["Category"])
    )
    acs_final = gpd.GeoDataFrame(acs_long, geometry="geometry", crs=PROJECT_CRS)

    # Spatial tagging by centroid (first match wins)
    places_clean = places[["NAME", "geometry"]].rename(columns={"NAME": "City"})
    counties_clean = counties[["NAME", "geometry"]].rename(columns={"NAME": "County"})
    taz_bounds = taz[["TAZID"] + _DIST_COLS + ["geometry"]]

    taz_pts = taz_bounds.copy()
    taz_pts["geometry"] = taz_pts.centroid
    taz_mapped = gpd.sjoin(taz_pts, places_clean, how="left", predicate="intersects").drop(columns=["index_right"])
    taz_mapped = taz_mapped.drop_duplicates(subset=["TAZID"], keep="first")
    taz_mapped = gpd.sjoin(taz_mapped, counties_clean, how="left", predicate="intersects").drop(columns=["index_right"])
    taz_mapped = taz_mapped.drop_duplicates(subset=["TAZID"], keep="first")

    bg_pts = acs_bg[["GEOID", "geometry"]].copy()
    bg_pts["geometry"] = bg_pts.centroid
    bg_mapped = gpd.sjoin(bg_pts, taz_bounds, how="left", predicate="intersects").drop(columns=["index_right"])
    bg_mapped = bg_mapped.drop_duplicates(subset=["GEOID"], keep="first")
    bg_mapped = gpd.sjoin(bg_mapped, places_clean, how="left", predicate="intersects").drop(columns=["index_right"])
    bg_mapped = bg_mapped.drop_duplicates(subset=["GEOID"], keep="first")
    bg_mapped = gpd.sjoin(bg_mapped, counties_clean, how="left", predicate="intersects").drop(columns=["index_right"])
    bg_mapped = bg_mapped.drop_duplicates(subset=["GEOID"], keep="first")

    acs_tagged = acs_final.merge(bg_mapped[["GEOID", "TAZID"] + _DIST_COLS + ["City", "County"]], on="GEOID", how="left")
    acs_tagged = pd.DataFrame(acs_tagged.drop(columns=["geometry"]))
    return {"acs_tagged": acs_tagged, "taz_mapped": taz_mapped, "bg_mapped": bg_mapped,
            "taz_bounds": taz_bounds, "places_clean": places_clean, "counties_clean": counties_clean}


def tag_model_vehown(vehown: pd.DataFrame, taz_mapped) -> pd.DataFrame:
    """Cache vehown (any number of runs) tagged with City / County by TAZ."""
    return pd.DataFrame(vehown.merge(taz_mapped[["TAZID", "City", "County"]], on="TAZID", how="left"))


def hts_vehown(hts_hh: pd.DataFrame, bg_mapped) -> pd.DataFrame:
    """HTS 2023 households in the model area with HHSize (1-3, 4+) and VehOwn
    (0-2, 3+) categories, tagged to district / City / County via their home
    block group."""
    h = hts_hh[hts_hh["hSUBAREAID_USTMv4"] == 1].copy()
    h["HHSize"] = np.where(h["hhsize_6cat"] >= 4, "4+", h["hhsize_6cat"].astype(str))
    h["VehOwn"] = np.where(h["num_vehicles_4cat"] >= 3, "3+", h["num_vehicles_4cat"].astype(str))
    h["GEOID"] = h["home_bg_2020"].astype(str)
    return h.merge(bg_mapped[["GEOID"] + _DIST_COLS + ["City", "County"]].drop_duplicates(subset=["GEOID"]),
                   on="GEOID", how="left")


def summarize_vehown(mod_tagged: pd.DataFrame, acs_tagged: pd.DataFrame, hts_tagged, geo_cols: list) -> pd.DataFrame:
    """Model vs ACS (and HTS, if given) households by geo_cols x HHSize x
    VehOwn: Model_HH, ACS_HH, HTS_HH, Diff, Pct_Diff, Diff_HTS, Pct_Diff_HTS.
    calib_run rides along on the model side (ACS/HTS repeat per run)."""
    group_cols = geo_cols + ["HHSize", "VehOwn"]
    mod_agg = (mod_tagged.groupby(group_cols + ["calib_run"])["Households"]
               .sum().reset_index().rename(columns={"Households": "Model_HH"}))
    acs_agg = (acs_tagged.groupby(group_cols)["Households"]
               .sum().reset_index().rename(columns={"Households": "ACS_HH"}))
    out = pd.merge(mod_agg, acs_agg, on=group_cols, how="outer")
    if hts_tagged is not None:
        hts_agg = (hts_tagged.groupby(group_cols)["hh_weight"]
                   .sum().reset_index().rename(columns={"hh_weight": "HTS_HH"}))
        out = pd.merge(out, hts_agg, on=group_cols, how="outer")
    else:
        out["HTS_HH"] = 0.0
    out = out.fillna({"Model_HH": 0, "ACS_HH": 0, "HTS_HH": 0})
    out["Diff"] = out["Model_HH"] - out["ACS_HH"]
    out["Pct_Diff"] = np.where(out["ACS_HH"] > 0, out["Diff"] / out["ACS_HH"], 0)
    out["Diff_HTS"] = out["Model_HH"] - out["HTS_HH"]
    out["Pct_Diff_HTS"] = np.where(out["HTS_HH"] > 0, out["Diff_HTS"] / out["HTS_HH"], 0)
    return out
