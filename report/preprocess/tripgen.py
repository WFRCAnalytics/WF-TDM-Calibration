"""Trip Generation stage preprocessing -- extracted from report/1-tripgen.qmd
so the expensive per-run parsing (pa_final.csv, SE_File.csv) happens once
per tdmcalib run/import, not on every `quarto render`. See
report/preprocess/build_cache.py and report/README.md.

SE_File is curated from a Cube Voyager .dbf output, but curation always
converts a .dbf to CSV (src/tdmcalib/outputs.py's _write_dbf_as_csv()) --
"SE_File.csv" below is that curated name, not the raw TDM output's own
(.dbf) name. TAZ_DBF, below, is a different, static reference file (checked
into report/data/, not a curated run output), so it's still read as .dbf."""

from pathlib import Path

import numpy as np
import openmatrix as omx
import pandas as pd
from dbfread import DBF

from report import _validation_scripts as vs

TAZ_DBF = Path("data/0-hhdisag-autoown/WFv1000_TAZ.dbf")
CV_MATS = ["II_LT", "II_MD", "II_HV"]


# ---- IX in person trips ------------------------------------------------------
# Every other purpose in pa_final.csv is person trips (mode choice later splits
# them by mode). IX skips mode choice, so trip generation converts it to vehicle
# trips (divides by IX_VehOcc) to match the external stations' vehicle counts.
# The HTS side is person trips, all modes -- so for a consistent comparison the
# model's IX is multiplied back by the IX_VehOcc that run used.
IX_OCC_PARAM = "IX_VehOcc"


def ix_veh_occ(repo_root: Path, calib_run: str) -> float:
    """IX_VehOcc a run used: its YAML override, else GeneralParameters.block
    at the TDM commit it ran on (metadata.source_commit), else the current
    tdm/ checkout's."""
    import yaml
    from tdmcalib import mc_constants as mcc
    from tdmcalib import metadata as md

    repo_root = Path(repo_root)
    yp = vs.run_config_file(repo_root, calib_run)
    if yp.is_file():
        over = (yaml.safe_load(yp.read_text(encoding="utf-8")) or {}).get("general_parameter_overrides") or {}
        if IX_OCC_PARAM in over:
            return float(over[IX_OCC_PARAM])
    framework = yaml.safe_load((repo_root / "config" / "framework.yaml").read_text(encoding="utf-8"))
    gp_path = framework["general_parameters_path"]
    commit = md.source_commit(repo_root, calib_run)
    text = mcc.git_reader(repo_root / "tdm", commit)(gp_path) if commit else None
    if not text:
        text = mcc.disk_reader(repo_root / "tdm")(gp_path)
    value = mcc.parse_assignments(text or "").get(IX_OCC_PARAM)
    if value is None:
        raise ValueError(f"{calib_run}: {IX_OCC_PARAM} not found in {gp_path}")
    return float(value)


def ix_to_person_trips(mod_df: pd.DataFrame, repo_root: Path) -> pd.DataFrame:
    """Cached modeled_tripgen rows with the IX purpose converted from vehicle
    to person trips (x each run's IX_VehOcc), so every purpose compares person
    trips with the HTS. Other purposes unchanged."""
    df = mod_df.copy()
    is_ix = df["Purpose"] == "IX"
    occ = {run: ix_veh_occ(repo_root, run) for run in df.loc[is_ix, "calib_run"].unique()}
    factor = df.loc[is_ix, "calib_run"].map(occ)
    for col in ("Trips per Household", "Trips per Person"):
        if col in df:
            df.loc[is_ix, col] = df.loc[is_ix, col] * factor
    return df


def _iter_omx_sources(omx_path: Path):
    """Yields every physical OMX file backing omx_path -- normally just
    omx_path itself, but tdmcalib's output curation splits an oversized
    multi-tab matrix into one file per tab instead (see
    src/tdmcalib/outputs.py's _split_omx_by_tab()), named
    "<stem>__<tab>.omx" and left as siblings of where the combined file
    would have been. Raises if neither the combined file nor any split
    sibling exists, so a genuinely missing output still fails loudly. Same
    helper as report/preprocess/distribution.py's -- duplicated rather than
    shared, matching this package's per-module convention (see this
    module's own docstring)."""
    if omx_path.exists():
        yield omx_path
        return
    split_paths = sorted(omx_path.parent.glob(f"{omx_path.stem}__*{omx_path.suffix}"))
    if not split_paths:
        raise FileNotFoundError(
            f"{omx_path} not found (and no split '{omx_path.stem}__*{omx_path.suffix}' siblings either)"
        )
    yield from split_paths


def load_modeled_tripgen(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Trip-end productions by county x purpose, plus a 'Region' total row
    (CO_FIPS left as None on that row), for one calibration run. County
    *names* and the 'Data Source' label are deliberately left for
    report/1-tripgen.qmd to add after loading from cache -- keeps this
    preprocessing step free of the BigQuery dependency the qmd's
    counties_df otherwise needs (cheap, shared, non-run-specific reference
    data, out of scope for per-run caching -- see the plan's "what does not
    move" note)."""
    taz_df = pd.DataFrame(DBF(repo_root / "report" / TAZ_DBF, load=True))

    # from tdm 2_TripGen output
    mod_pa_wide_df = pd.read_csv(outputs_dir / "pa_final.csv")

    # from tdm 0_InputProcessing output
    mod_se_df = pd.read_csv(outputs_dir / "SE_File.csv")
    mod_se_df = mod_se_df[["Z", "TOTHH", "HHPOP"]].rename(columns={"Z": "TAZID"})
    mod_se_county_df = (
        mod_se_df.merge(taz_df[["TAZID", "CO_FIPS"]], on="TAZID")
        .groupby(["CO_FIPS"], as_index=False)
        .agg(TOTHH=("TOTHH", "sum"), HHPOP=("HHPOP", "sum"))
    )

    # calculate the total number of trip end productions for the modeled data
    mod_p_wide_df = mod_pa_wide_df.filter(regex="^(TAZID|.*_P)$").copy()
    mod_p_wide_df["HBSCH_P"] = mod_p_wide_df["HBSCHPR_P"] + mod_p_wide_df["HBSCHSC_P"]

    # filter to only columns to compare here, including removing college which is not part of trip gen
    mod_p_wide_df = mod_p_wide_df[
        ["TAZID", "HBW_P", "HBSHP_P", "HBOTH_P", "HBSCH_P", "NHBW_P", "NHBNW_P", "IX_P"]
    ]
    mod_p_wide_df = mod_p_wide_df.rename(columns=lambda x: x.rstrip("_P"))
    mod_p_wide_df = mod_p_wide_df.rename(columns={"HBSH": "HBShp", "HBOTH": "HBOth", "HBSCH": "HBSch"})

    # make the data long
    mod_p_df = mod_p_wide_df.melt(id_vars=["TAZID"], var_name="Purpose", value_name="Trips")

    # summarize by county
    mod_p_county_df = (
        mod_p_df.merge(taz_df[["TAZID", "CO_FIPS"]], on="TAZID")
        .groupby(["CO_FIPS", "Purpose"], as_index=False)
        .agg(Trips=("Trips", "sum"))
    )
    mod_p_se_county_df = mod_p_county_df.merge(mod_se_county_df, on="CO_FIPS")

    # add total row for all counties (region) -- CO_FIPS=None marks it, so
    # 1-tripgen.qmd's post-load county-name merge can turn it into 'Region'
    totals_by_year = (
        mod_p_se_county_df.groupby(["Purpose"], as_index=False)[["Trips", "TOTHH", "HHPOP"]].sum()
    )
    totals_by_year["CO_FIPS"] = None
    mod_p_se_county_reg_df = pd.concat([mod_p_se_county_df, totals_by_year], ignore_index=True)
    # pd.concat of an int column against an all-None column produces object
    # dtype (mixed Python ints and None), not a clean numeric column with
    # NaN -- normalize explicitly so the cached parquet (and the qmd's
    # post-load merge against counties_df, which BigQuery already returns
    # as nullable Int64) both get one consistent dtype.
    mod_p_se_county_reg_df["CO_FIPS"] = mod_p_se_county_reg_df["CO_FIPS"].astype("Int64")

    mod_p_se_county_reg_df["Trips per Person"] = (
        mod_p_se_county_reg_df["Trips"] / mod_p_se_county_reg_df["HHPOP"]
    )
    mod_p_se_county_reg_df["Trips per Household"] = (
        mod_p_se_county_reg_df["Trips"] / mod_p_se_county_reg_df["TOTHH"]
    )

    return mod_p_se_county_reg_df.drop(columns=["Trips", "TOTHH", "HHPOP"])


def load_modeled_cvtripgen(calib_run: str, outputs_dir: Path, repo_root: Path) -> pd.DataFrame:
    """Daily commercial-vehicle trips (production end) by county and vehicle
    type (LT/MD/HV) -- both the raw total and a rate per job (TOTEMP, from
    SE_File.csv -- CV trip generation is employment-driven, unlike person
    trip generation's household/population rates) -- plus a 'Region' total
    row (CO_FIPS left as None, same convention as load_modeled_tripgen), for
    one calibration run.

    Unlike person trip generation, there's no independent household-survey
    equivalent for commercial vehicles (see cvm-update.qmd's own "About the
    LOCUS Data" note and report/2-distribution.qmd's trip-length-frequency
    note) -- so this is a plain model summary, not a Model-vs-Target
    comparison."""
    taz_df = pd.DataFrame(DBF(repo_root / "report" / TAZ_DBF, load=True))[["TAZID", "CO_FIPS"]]
    taz_ids = np.arange(1, 3630)

    se_df = pd.read_csv(outputs_dir / "SE_File.csv")[["Z", "TOTEMP"]].rename(columns={"Z": "TAZID"})
    emp_county_df = (
        se_df.merge(taz_df, on="TAZID")
        .groupby("CO_FIPS", as_index=False)
        .agg(TOTEMP=("TOTEMP", "sum"))
    )
    emp_region_row = pd.DataFrame([{"CO_FIPS": None, "TOTEMP": emp_county_df["TOTEMP"].sum()}])
    emp_with_region = pd.concat([emp_county_df, emp_region_row], ignore_index=True)
    emp_with_region["CO_FIPS"] = emp_with_region["CO_FIPS"].astype("Int64")

    records = []
    for path in _iter_omx_sources(outputs_dir / "PA_AllPurp_GRAVITY.omx"):
        with omx.open_file(path, "r") as f:
            matrix_lookup = {mat.upper(): mat for mat in f.list_matrices()}
            for mat_name in CV_MATS:
                actual_mat_name = matrix_lookup.get(mat_name.upper())
                if actual_mat_name is None:
                    continue
                mat = np.array(f[actual_mat_name]).astype(float)
                records.append(pd.DataFrame({
                    "TAZID": taz_ids,
                    "Trips": mat.sum(axis=1),  # production-end total
                    "Vehicle Type": mat_name.removeprefix("II_"),
                }))

    mod_cv_df = pd.concat(records, ignore_index=True)
    mod_cv_county_df = (
        mod_cv_df.merge(taz_df, on="TAZID")
        .groupby(["CO_FIPS", "Vehicle Type"], as_index=False)
        .agg(Trips=("Trips", "sum"))
    )

    # add total row for all counties (region) -- CO_FIPS=None marks it, same
    # convention as load_modeled_tripgen
    totals_by_veh = mod_cv_county_df.groupby(["Vehicle Type"], as_index=False)["Trips"].sum()
    totals_by_veh["CO_FIPS"] = None
    mod_cv_county_reg_df = pd.concat([mod_cv_county_df, totals_by_veh], ignore_index=True)
    mod_cv_county_reg_df["CO_FIPS"] = mod_cv_county_reg_df["CO_FIPS"].astype("Int64")

    mod_cv_county_reg_df = mod_cv_county_reg_df.merge(emp_with_region, on="CO_FIPS", how="left")
    mod_cv_county_reg_df["Trips per Job"] = mod_cv_county_reg_df["Trips"] / mod_cv_county_reg_df["TOTEMP"]

    return mod_cv_county_reg_df.drop(columns=["TOTEMP"])


def hts_trip_rates(client, counties_df: pd.DataFrame, debug: bool = False) -> pd.DataFrame:
    """HTS 2023 and 2012 resident trip production rates (II and IX trips
    per household / per person) by county x purpose, plus a 'Region' row
    per purpose -- columns Purpose, County, Trips per Household, Trips per
    Person, Data Source ('HTS 2023' / 'HTS 2012'). Queries BigQuery
    (client from global-functions' BigQuery module); counties_df: CO_FIPS +
    County names. Moved verbatim from report/1-tripgen.qmd so
    report/scorecard.qmd reports the same numbers."""
    from IPython.display import display  # noqa: F401 (used by debug output)

    # household travel survey (hts) data from bigquery
    # union multiple sources to get single table for ease of queries
    # make sure each year field names translate to same resulting names
    
    hts_hh_df = client.query("""
      SELECT
        2023                          AS hts_year,
        CAST(hh_id AS STRING)         AS hh_id,
        hh_weight                     AS hh_weight,
        CAST(taz_v4.CO_TAZID AS INT)  AS hCO_TAZID,
        CAST(taz_v4.CO_FIPS AS INT)   AS hCO_FIPS,
        CAST(taz_v4.SUBAREAID AS INT) AS hSAID
      FROM `wfrc-modeling-data.prd_tdm_hts_2023.hh` AS hh
      JOIN `wfrc-modeling-data.prd_tdm_taz.ustm_v4_taz_2025_07_29_geo_enhanced` AS taz_v4
        ON hh.hCO_TAZID_USTMv4 = taz_v4.CO_TAZID
      WHERE hh_weight > 0
    
      UNION ALL
    
      SELECT
        2012                          AS hts_year,
        password                      AS hh_id,
        weight                        AS hh_weight,
        CAST(taz_v3.CO_TAZID AS INT)  AS hCO_TAZID,
        CAST(taz_v3.CO_FIPS AS INT)   AS hCO_FIPS,
        CAST(taz_v3.SUBAREAID AS INT) AS hSAID
      FROM `wfrc-modeling-data.prd_tdm_hts_2012.household` AS hh
      JOIN `wfrc-modeling-data.prd_tdm_taz.ustm_v3_taz_2021_09_22_geo` AS taz_v3
        ON hh.h_CoTAZID_v30 = taz_v3.CO_TAZID
      WHERE weight > 0
    
      ORDER BY hts_year, hCO_TAZID
    """).to_dataframe()
    
    if debug: display(hts_hh_df)
    
    # display results by county and subarea
    
    if debug:
        # --- Build + display pivot by hSAID, hCO_FIPS (years as columns) ---
        hh_pivot_cfips = (
            hts_hh_df
            .groupby(['hts_year', 'hSAID', 'hCO_FIPS'], as_index=False)['hh_weight']
            .sum()
            .pivot_table(
                index=['hSAID', 'hCO_FIPS'],
                columns='hts_year',
                values='hh_weight',
                fill_value=0
            )
            .reset_index()
        )
    
        # remove the columns index name
        hh_pivot_cfips.columns.name = None
    
        # format only pivoted hh_weight columns (the year columns)
        year_cols = [c for c in hh_pivot_cfips.columns if isinstance(c, int)]
        display(hh_pivot_cfips.style.format({c: "{:,.0f}" for c in year_cols}))
    
    
        # --- Build + display pivot by hSAID only (years as columns) ---
        # --- Build pivot ---
        hh_pivot_subarea = (
            hts_hh_df
            .groupby(['hts_year', 'hSAID'], as_index=False)['hh_weight']
            .sum()
            .pivot_table(
                index=['hSAID'],
                columns='hts_year',
                values='hh_weight',
                fill_value=0
            )
            .reset_index()
        )
    
        # remove the columns index name
        hh_pivot_subarea.columns.name = None
    
        # --- Add TOTAL row ---
        year_cols = [c for c in hh_pivot_subarea.columns if isinstance(c, int)]
    
        total_row = (
            hh_pivot_subarea[year_cols]
            .sum()
            .to_frame()
            .T
        )
    
        total_row['hSAID'] = 'TOTAL'
    
        # align column order
        total_row = total_row[hh_pivot_subarea.columns]
    
        hh_pivot_subarea = pd.concat(
            [hh_pivot_subarea, total_row],
            ignore_index=True
        )
    
        # --- Display with formatting ---
        display(
            hh_pivot_subarea.style.format(
                {c: "{:,.0f}" for c in year_cols}
            )
        )
    
    # household travel survey (hts) person data from bigquery
    # make sure each year field names translate to same resulting names
    hts_person_df = client.query(f"""
      SELECT
        2023                          AS hts_year,
        CAST(hh_id AS STRING)         AS hh_id,
        CAST(person_id AS STRING)     AS person_id,
        person_weight                 AS person_weight
      FROM `wfrc-modeling-data.prd_tdm_hts_2023.person`
      WHERE
        person_weight > 0
    
      UNION ALL
    
      SELECT
        2012                          AS hts_year,
        password                      AS hh_id,
        HHMemberID                    AS person_id,
        weight                        AS person_weight
      FROM `wfrc-modeling-data.prd_tdm_hts_2012.person`
      WHERE
        weight > 0
      
      ORDER BY hts_year
    """).to_dataframe()
    
    hts_person_df = hts_person_df.merge(hts_hh_df[['hts_year','hh_id','hCO_TAZID','hCO_FIPS','hSAID']], on=['hts_year','hh_id'])
    
    if debug: display(hts_person_df)
    
    # display results by county and subarea
    
    if debug:
        # --- Build + display pivot by hSAID, hCO_FIPS (years as columns) ---
        person_pivot_cfips = (
            hts_person_df
            .groupby(['hts_year', 'hSAID', 'hCO_FIPS'], as_index=False)['person_weight']
            .sum()
            .pivot_table(
                index=['hSAID', 'hCO_FIPS'],
                columns='hts_year',
                values='person_weight',
                fill_value=0
            )
            .reset_index()
        )
    
        # remove the columns index name
        person_pivot_cfips.columns.name = None
    
        # format only pivoted person_weight columns (the year columns)
        year_cols = [c for c in person_pivot_cfips.columns if isinstance(c, int)]
        display(person_pivot_cfips.style.format({c: "{:,.0f}" for c in year_cols}))
    
    
        # --- Build + display pivot by hSAID only (years as columns) ---
        # --- Build pivot ---
        person_pivot_subarea = (
            hts_person_df
            .groupby(['hts_year', 'hSAID'], as_index=False)['person_weight']
            .sum()
            .pivot_table(
                index=['hSAID'],
                columns='hts_year',
                values='person_weight',
                fill_value=0
            )
            .reset_index()
        )
    
        # remove the columns index name
        person_pivot_subarea.columns.name = None
    
        # --- Add TOTAL row ---
        year_cols = [c for c in person_pivot_subarea.columns if isinstance(c, int)]
    
        total_row = (
            person_pivot_subarea[year_cols]
            .sum()
            .to_frame()
            .T
        )
    
        total_row['hSAID'] = 'TOTAL'
    
        # align column order
        total_row = total_row[person_pivot_subarea.columns]
    
        person_pivot_subarea = pd.concat(
            [person_pivot_subarea, total_row],
            ignore_index=True
        )
    
        # --- Display with formatting ---
        display(
            person_pivot_subarea.style.format(
                {c: "{:,.0f}" for c in year_cols}
            )
        )
    
    
    # household travel survey (hts) trip data from bigquery
    # make sure each year field names translate to same resulting names
    # CO_FIPS and SUBAREA should be consistent no matter the TAZ version structure
    # HBC college trips are produced as a special trip table, so remove here
    
    hts_trip_df = client.query(f"""
      SELECT
        2023                          AS hts_year,
        CAST(hh_id AS STRING)         AS hh_id,
        PURP7_t                       AS trip_purpose_7,
        trip_weight                   AS trip_weight,
        pCO_FIPS                      AS pCO_FIPS,
        aCO_FIPS                      AS aCO_FIPS,
        pSUBAREAID                    AS pSAID,
        aSUBAREAID                    AS aSAID
      FROM `wfrc-modeling-data.prd_tdm_hts_2023.trip_linked`
      WHERE
        PURP7_t != 'HBC' AND
        trip_weight > 0
    
      UNION ALL
    
      SELECT
        2012                          AS hts_year,
        password                      AS hh_id,
        PURP7_t                       AS trip_purpose_7,
        weight                        AS trip_weight,
        p_CO_FIPS_v30                 AS pCO_FIPS,
        a_CO_FIPS_v30                 AS aCO_FIPS,
        p_SUBAREA_v30                 AS pSAID,
        a_SUBAREA_v30                 AS aSAID
      FROM `wfrc-modeling-data.prd_tdm_hts_2012.trip`
      WHERE
        PURP7_t != 'HBC' AND
        weight > 0
      
      ORDER BY hts_year
    """).to_dataframe()
    
    hts_trip_df = hts_trip_df.merge(hts_hh_df[['hts_year','hh_id','hCO_TAZID','hCO_FIPS','hSAID']], on=['hts_year','hh_id'])
    
    if debug: display(hts_trip_df)
    
    # display results by county and subarea
    
    if debug:
        # --- Build + display pivot by hSAID, hCO_FIPS (years as columns) ---
        trip_pivot_cfips = (
            hts_trip_df
            .groupby(['hts_year', 'hSAID', 'hCO_FIPS'], as_index=False)['trip_weight']
            .sum()
            .pivot_table(
                index=['hSAID', 'hCO_FIPS'],
                columns='hts_year',
                values='trip_weight',
                fill_value=0
            )
            .reset_index()
        )
    
        # remove the columns index name
        trip_pivot_cfips.columns.name = None
    
        # format only pivoted trip_weight columns (the year columns)
        year_cols = [c for c in trip_pivot_cfips.columns if isinstance(c, int)]
        display(trip_pivot_cfips.style.format({c: "{:,.0f}" for c in year_cols}))
    
    
        # --- Build + display pivot by hSAID only (years as columns) ---
        # --- Build pivot ---
        trip_pivot_subarea = (
            hts_trip_df
            .groupby(['hts_year', 'hSAID'], as_index=False)['trip_weight']
            .sum()
            .pivot_table(
                index=['hSAID'],
                columns='hts_year',
                values='trip_weight',
                fill_value=0
            )
            .reset_index()
        )
    
        # remove the columns index name
        trip_pivot_subarea.columns.name = None
    
        # --- Add TOTAL row ---
        year_cols = [c for c in trip_pivot_subarea.columns if isinstance(c, int)]
    
        total_row = (
            trip_pivot_subarea[year_cols]
            .sum()
            .to_frame()
            .T
        )
    
        total_row['hSAID'] = 'TOTAL'
    
        # align column order
        total_row = total_row[trip_pivot_subarea.columns]
    
        trip_pivot_subarea = pd.concat(
            [trip_pivot_subarea, total_row],
            ignore_index=True
        )
    
        # --- Display with formatting ---
        display(
            trip_pivot_subarea.style.format(
                {c: "{:,.0f}" for c in year_cols}
            )
        )
        
    
    # calculate the total number of houses in the household travel survey in WF model area
    
    # r = resident
    # v = visitor
    # a = all = resident + visitor
    # t = trip
    # tr = trip rate
    
    wf_hh_sum_df = hts_hh_df[(hts_hh_df['hSAID']==1)].groupby(['hts_year'], as_index=False)['hh_weight'].agg('sum')
    if debug:
        print('HTS WF Resident Households:')
        display(wf_hh_sum_df.style.format( {"hh_weight": "{:,.0f}"}))
    
    # calculate thte total number of people in the household travel survey
    wf_pop_sum_df = hts_person_df[(hts_person_df['hSAID']==1)].groupby(['hts_year'], as_index=False)['person_weight'].agg('sum')
    if debug:
        print('HTS WF Resident Population:')
        display(wf_pop_sum_df.style.format( {"person_weight": "{:,.0f}"}))
    
    # calculate the number of II productions in the Household Travel Survey
    wf_r_ii_t_df = hts_trip_df[(hts_trip_df['hSAID']==1) & 
                               (hts_trip_df['pSAID']==1) &
                               (hts_trip_df['aSAID']==1) ]
    
    wf_r_ii_t_sum_df = wf_r_ii_t_df.groupby(['hts_year'], as_index=False)['trip_weight'].agg('sum')
    if debug:
        print('HTS WF Resident II Trips:')
        display(wf_r_ii_t_sum_df.style.format( {"trip_weight": "{:,.0f}"}))
    
    # calculate rates
    wf_r_tr_df = pd.merge(wf_r_ii_t_sum_df, wf_hh_sum_df, on=('hts_year'))
    wf_r_tr_df['trips_per_hh'] = wf_r_tr_df['trip_weight'] / wf_r_tr_df['hh_weight']
    wf_r_tr_df = pd.merge(wf_r_tr_df, wf_pop_sum_df, on=('hts_year'))
    wf_r_tr_df['trips_per_person'] = wf_r_tr_df['trip_weight'] / wf_r_tr_df['person_weight']
    
    if debug:
        print('HTS WF Resident II Trips Rates:')
        display(wf_r_tr_df.drop(columns=['trip_weight','person_weight','hh_weight']).style.format( {"trips_per_hh": "{:.2f}", "trips_per_person": "{:.2f}"}))
    
    # calculate visitor II Trip Ends and add to resident II trips visitor has hh not in SUBAREAID 1
    wf_v_ii_t_df = hts_trip_df[(hts_trip_df['hSAID'] != 1) &
                               (hts_trip_df['pSAID'] == 1) &
                               (hts_trip_df['aSAID'] == 1) ]
    
    wf_v_ii_t_df
    
    wf_v_ii_t_sum_df = wf_v_ii_t_df.groupby(['hts_year'], as_index=False)['trip_weight'].agg('sum')
    if debug:
        print('HTS WF Visitor II Trips:')
        display(wf_v_ii_t_sum_df.style.format( {"trip_weight": "{:,.0f}"}))
    
    
    # combine resident and visitor II trips
    wf_a_ii_t_df = pd.concat([wf_r_ii_t_df, wf_v_ii_t_df])
    
    wf_a_ii_t_sum_df = wf_a_ii_t_df.groupby(['hts_year'], as_index=False)['trip_weight'].agg('sum')
    if debug:
        print('HTS WF Resident + Visitor II Trips:')
        display(wf_a_ii_t_sum_df.style.format( {"trip_weight": "{:,.0f}"}))
    
    
    # calculate the number of IX productions in the Household Travel Survey
    wf_a_ix_t_df = hts_trip_df[(hts_trip_df['pSAID'] == 1) &
                               (hts_trip_df['aSAID'] != 1) ].copy()
    
    # change all purpose for ix trips to IX, since model doesn't breakdown ix by ii purposes
    wf_a_ix_t_df['trip_purpose_7'] = 'IX'
    
    wf_a_ix_t_sum_df = wf_a_ix_t_df.groupby(['hts_year'], as_index=False)['trip_weight'].agg('sum')
    
    if debug:
        print('HTS WF Resident + Visitor IX Trips:')
        display(wf_a_ix_t_sum_df.style.format( {"trip_weight": "{:,.0f}"}))
    
    # calculate the total number of production in Household Travel Survey
    wf_a_ii_ix_t_df = pd.concat([wf_a_ii_t_df,wf_a_ix_t_df])
    wf_a_ii_ix_t_sum_df = wf_a_ii_ix_t_df.groupby(['hts_year'], as_index=False)['trip_weight'].agg('sum')
    
    if debug:
        print('HTS WF Resident + Visitor II and IX Productions:')
        display(wf_a_ii_ix_t_sum_df.style.format( {"trip_weight": "{:,.0f}"}))
    
    # calculate rates
    wf_a_ii_ix_tr_df = pd.merge(wf_a_ii_ix_t_sum_df, wf_hh_sum_df, on=('hts_year'))
    wf_a_ii_ix_tr_df = pd.merge(wf_a_ii_ix_tr_df, wf_pop_sum_df, on=('hts_year'))
    wf_a_ii_ix_tr_df['trips_per_hh'    ] = wf_a_ii_ix_tr_df['trip_weight'] / wf_a_ii_ix_tr_df['hh_weight'    ]
    wf_a_ii_ix_tr_df['trips_per_person'] = wf_a_ii_ix_tr_df['trip_weight'] / wf_a_ii_ix_tr_df['person_weight']
    
    if debug:
        print('HTS WF Resident II and IX Trip Rates (including visitor trips):')
        display(wf_a_ii_ix_tr_df.drop(columns=['trip_weight','person_weight','hh_weight']).style.format( {"trips_per_hh": "{:.2f}", "trips_per_person": "{:.2f}"}))
    
    #### prepare by purpose and by county ####
    
    # aggregate by county
    wf_pop_co_df = hts_person_df[(hts_person_df['hSAID']==1)].groupby(['hts_year','hCO_FIPS'], as_index=False)['person_weight'].agg('sum').rename(columns={'hCO_FIPS':'CO_FIPS'})
    wf_hh_co_df = hts_hh_df[(hts_hh_df['hSAID']==1)].groupby(['hts_year','hCO_FIPS'], as_index=False)['hh_weight'].agg('sum').rename(columns={'hCO_FIPS':'CO_FIPS'})
    wf_a_ii_ix_t_co_df = wf_a_ii_ix_t_df.groupby(['hts_year','pCO_FIPS','trip_purpose_7'], as_index=False)['trip_weight'].agg('sum').rename(columns={'pCO_FIPS':'CO_FIPS'})
    
    # start prepping for rates
    wf_a_ii_ix_tr_p_df = wf_a_ii_ix_t_co_df.copy()
    
    # add total row for all purpose
    totals_by_year = (wf_a_ii_ix_tr_p_df.groupby('hts_year', as_index=False).sum(numeric_only=True))
    totals_by_year['trip_purpose_7'] = 'Total'
    wf_a_ii_ix_tr_p_tot_df = pd.concat([wf_a_ii_ix_tr_p_df, totals_by_year],ignore_index=True)
    
    # join with hh and pop
    wf_a_ii_ix_tr_p_tot_df = pd.merge(wf_a_ii_ix_tr_p_tot_df, wf_hh_co_df, on=(['hts_year','CO_FIPS']))
    wf_a_ii_ix_tr_p_tot_df = pd.merge(wf_a_ii_ix_tr_p_tot_df, wf_pop_co_df, on=(['hts_year','CO_FIPS']))
    
    # add county name
    wf_a_ii_ix_tr_p_tot_df = wf_a_ii_ix_tr_p_tot_df.merge(counties_df[['CO_FIPS','County']], on='CO_FIPS').drop(columns='CO_FIPS')
    
    # add total row for all counties (region)
    totals_by_year = (wf_a_ii_ix_tr_p_tot_df.groupby(['hts_year','trip_purpose_7'], as_index=False).sum(numeric_only=True))
    totals_by_year['County'] = 'Region'
    wf_a_ii_ix_tr_p_tot_reg_df = pd.concat([wf_a_ii_ix_tr_p_tot_df, totals_by_year],ignore_index=True)
    
    
    # calculate rates
    wf_a_ii_ix_tr_p_tot_reg_df['Trips per Household'] = wf_a_ii_ix_tr_p_tot_reg_df['trip_weight'] / wf_a_ii_ix_tr_p_tot_reg_df['hh_weight']
    wf_a_ii_ix_tr_p_tot_reg_df['Trips per Person'] = wf_a_ii_ix_tr_p_tot_reg_df['trip_weight'] / wf_a_ii_ix_tr_p_tot_reg_df['person_weight']
    
    wf_a_ii_ix_tr_p_tot_reg_df['Data Source'] = 'HTS ' + wf_a_ii_ix_tr_p_tot_reg_df['hts_year'].astype(str)
    wf_a_ii_ix_tr_p_tot_reg_df.drop(columns=['hts_year'], inplace=True)
    wf_a_ii_ix_tr_p_tot_reg_df.rename(columns={'trip_weight':'Trips',
                                               'trip_purpose_7':'Purpose',
                                               'hh_weight':'Households',
                                               'person_weight':'Population'
                                              }, inplace=True)
    
    wf_a_ii_ix_tr_p_tot_reg_df.drop(columns=['Trips','Population','Households'], inplace=True)
    
    if debug:
        print('HTS WF Resident II and IX Trip Rates (including visitor trips):')
        display(wf_a_ii_ix_tr_p_tot_reg_df.style.format( {"Trips per Household": "{:.2f}", "Trips per Person": "{:.2f}"}))

    return wf_a_ii_ix_tr_p_tot_reg_df
