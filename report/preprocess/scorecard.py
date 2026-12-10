"""Calibration Scorecard: headline model-vs-target checks for every model
step, for every calibration run -- report/scorecard.qmd renders it.

Every comparison here calls the same functions the step's own report page
uses (hhdisag.summarize_vehown, tripgen.hts_trip_rates,
distribution.hts_intrazonal_shares, modechoice.mode_share_compare,
assignhwy.vmt_compare / ccs_* / region_speed_summary) or reads a cache that
already holds both sides (dist_gc_avg, dist_gc_tlf, boardings), so the
scorecard can't drift from the pages. Tolerances, Practice Guide levels and
labels, minimum group sizes and sources are data:
data/scorecard_tolerances.yaml.

build(repo_root, bq_client) -> (scorecard DataFrame, notes). One row per
calib_run x check x group x period:
  stage, stage_order, indicator_key, indicator, group, group_order, period,
  unit, model, target, diff (model - target), measure, score (the value the
  tolerance judges: signed pct diff, signed share points, or the value
  itself), status (good / watch / off / small n / not rated / n/a), level (1 / 2),
  label, source, note (open question from the YAML's `notes`), n
  (observations behind the group, where counted), page
  (report page with the detail), model_trips / target_trips (mode shares).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from report import _validation_scripts as vs
from report.preprocess import assignhwy as ah
from report.preprocess import distribution as dp
from report.preprocess import hhdisag as hhp
from report.preprocess import modechoice as mcp
from report.preprocess import tripgen as tgp

TOLERANCES_YAML = Path("data/scorecard_tolerances.yaml")
CONFORMITY_YAML = Path("data/scorecard_conformity.yaml")
CONFORMITY_STATUSES = ("met", "partly", "not yet", "outside")
COUNTY_ORDER = ["Box Elder", "Weber", "Davis", "Salt Lake", "Utah"]
VOLUME_BANDS = [  # (label, lower bound inclusive) -- Practice Guide 3.2 rule 4
    ("Under 5k", 0), ("5k to 10k", 5_000), ("10k to 25k", 10_000),
    ("25k to 50k", 25_000), ("50k and over", 50_000),
]
FT_ORDER = ["Freeway", "Expressway", "Principal Arterial", "Minor Arterial", "Collector"]
PERIOD_ORDER = ["AM", "MD", "PM", "EV"]
VMT_CLASS_ORDER = ["Freeway", "Non-freeway (w/o Local)", "All roads (w/o Local)"]
FUNCLASS_ORDER = ["Expressway + principal arterial", "Minor arterial", "Collector"]
PEAK_GROUPS = {"AM": "Peak (AM + PM)", "PM": "Peak (AM + PM)", "MD": "Off-peak (MD + EV)", "EV": "Off-peak (MD + EV)"}

COLUMNS = ["calib_run", "stage", "stage_order", "indicator_key", "indicator", "group", "group_order",
           "period", "unit", "model", "target", "diff", "measure", "score", "status",
           "level", "label", "source", "note", "n", "page", "model_trips", "target_trips"]


def load_tolerances(repo_root: Path) -> dict:
    return yaml.safe_load((repo_root / TOLERANCES_YAML).read_text(encoding="utf-8"))


def load_conformity(repo_root: Path) -> list:
    """Air quality conformity requirements (40 CFR 93.122(b)) and how the
    TDM meets each -- data/scorecard_conformity.yaml."""
    path = repo_root / CONFORMITY_YAML
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else []


def band_limit(bands, observed):
    """The limit of the band `observed` falls in: bands are [lower bound, limit]
    pairs, ascending, lower bound inclusive; below the first band, its limit."""
    out = bands[0][1]
    for lower, lim in bands:
        if observed >= lower:
            out = lim
    return out


def limits(key: str, group: str, tolerances: dict, observed=None) -> dict:
    """good / watch / source for one check's group (by_group overrides). With
    `watch_bands` (the screenlines: NCHRP 255 by observed volume), Watch is the
    band limit at the row's observed value, unless the group sets its own
    watch; with no observed value it falls back to the flat `watch`."""
    tol = tolerances[key]
    grp = (tol.get("by_group") or {}).get(group, {})
    out = {"good": tol["good"], "watch": tol["watch"], "source": tol.get("source", ""), **grp}
    # good_bands (the screenlines): Good is the band limit at the observed value,
    # Watch that plus watch_margin -- unless the group sets its own good
    bands = tol.get("good_bands")
    if bands and "good" not in grp and observed is not None and np.isfinite(observed):
        out["good"] = band_limit(bands, observed)
        out["watch"] = round(out["good"] + tol.get("watch_margin", 0), 6)
    return out


def not_rated_reason(key: str, group: str, period: str, tolerances: dict):
    """The reason a group isn't rated (its target data aren't trusted), or
    None. `not_rated` in the YAML maps a group or period value, or a
    "<period> / <group>" pair (e.g. "HBC / Drive Alone" for one purpose's
    mode in mode_share_purpose), to the reason; the row keeps its numbers but
    gets status "not rated"."""
    reasons = tolerances[key].get("not_rated") or {}
    return reasons.get(group) or reasons.get(period) or reasons.get(f"{period} / {group}")


def judge(key: str, group: str, model, target, tolerances: dict, n=None):
    """(measure, score, status) for one row. score is signed (pct diff,
    share points, or the difference in the check's own units) except for
    `value` / `value_min` measures. A by_group entry may set its own measure
    (e.g. abs_diff for a group too small for a percentage). status compares
    |score| (or the value) against the group's good / watch limits; a group
    with fewer than the check's min_n observations is "small n"."""
    tol = tolerances[key]
    lim = limits(key, group, tolerances,
                 observed=target if isinstance(target, (int, float, np.number)) else None)
    measure = lim.get("measure", tol["measure"])
    if measure == "pct_diff":
        score = (model - target) / target if target else np.nan
    elif measure == "share_pts":
        score = (model - target) * 100
    elif measure == "abs_diff":
        score = model - target
    else:
        score = model
    if score is None or not np.isfinite(score):
        return measure, np.nan, "n/a"
    min_n = tol.get("min_n")
    if min_n and n is not None and np.isfinite(n) and n < min_n:
        return measure, score, "small n"
    if measure == "value_min":
        status = "good" if score >= lim["good"] else "watch" if score >= lim["watch"] else "off"
    else:
        size = abs(score) if measure != "value" else score
        status = "good" if size <= lim["good"] else "watch" if size <= lim["watch"] else "off"
    return measure, score, status


def _rows(df, key, stage, stage_order, indicator, unit, page, tolerances, period="", group_order=None):
    """df: calib_run, group, model, target (+ optional period / n / *_trips)."""
    tol = tolerances[key]
    out = []
    for r in df.to_dict("records"):
        n = r.get("n", np.nan)
        measure, score, status = judge(key, r["group"], r["model"], r["target"], tolerances, n)
        source = limits(key, r["group"], tolerances)["source"]
        excused = not_rated_reason(key, r["group"], r.get("period", period), tolerances)
        if excused and status != "n/a":
            status, source = "not rated", excused
        notes = tol.get("notes") or {}
        note = notes.get(r["group"]) or notes.get(r.get("period", period)) or r.get("note") or ""
        out.append({
            "calib_run": r["calib_run"], "stage": stage, "stage_order": stage_order,
            "indicator_key": key, "indicator": indicator, "group": r["group"],
            "group_order": (group_order or {}).get(r["group"], 99),
            "period": r.get("period", period), "unit": unit,
            "model": r["model"], "target": r["target"], "diff": r["model"] - r["target"],
            "measure": measure, "score": score, "status": status,
            "level": tol.get("level", 2), "label": tol.get("label", ""),
            "source": source, "note": note, "n": n, "page": page,
            "model_trips": r.get("model_trips", np.nan), "target_trips": r.get("target_trips", np.nan),
        })
    return out


def _order(names):
    return {n: i for i, n in enumerate(names)}


# ---- 0: households by vehicles owned (share of households) -----------------
_VEH_ORDER = ["0 vehicles", "1 vehicle", "2 vehicles", "3+ vehicles"]


def _veh_label(v):
    return "1 vehicle" if str(v) == "1" else f"{v} vehicles"


def households_by_vehicles(repo_root, tol):
    geo = hhp.vehown_geography(repo_root)
    mod = hhp.tag_model_vehown(vs.load_cached_per_run(repo_root, "vehown"), geo["taz_mapped"])
    val = hhp.summarize_vehown(mod, geo["acs_tagged"], None, ["County"])
    region, county = [], []
    for run, v in val.groupby("calib_run"):
        # region = the counties this run's model actually covers
        hh = v.groupby("County")["Model_HH"].sum()
        v = v[v["County"].isin(hh[hh > 0].index)]
        by = v.groupby("VehOwn")[["Model_HH", "ACS_HH"]].sum()
        for veh, r in (by / by.sum()).iterrows():
            region.append({"calib_run": run, "group": _veh_label(veh), "model": r["Model_HH"], "target": r["ACS_HH"]})
        for cty, c in v.groupby("County"):
            byc = c.groupby("VehOwn")[["Model_HH", "ACS_HH"]].sum()
            for veh, r in (byc / byc.sum()).iterrows():
                county.append({"calib_run": run, "group": _veh_label(veh), "period": cty,
                               "model": r["Model_HH"], "target": r["ACS_HH"]})
    order = _order(_VEH_ORDER)
    county_df = pd.DataFrame(county)
    if len(county_df):  # counties in north-to-south order within each vehicle group
        county_df["period"] = pd.Categorical(county_df["period"], [c for c in COUNTY_ORDER if c in set(county_df["period"])] +
                                             sorted(set(county_df["period"]) - set(COUNTY_ORDER)), ordered=True)
        county_df = county_df.sort_values(["calib_run", "group", "period"])
        county_df["period"] = county_df["period"].astype(str)
    return (_rows(pd.DataFrame(region), "households_by_vehicles", "Households & Auto Ownership", 0,
                  "Households by vehicles owned (share, region) vs ACS 2023", "share",
                  "0-hhdisag-autoown.html", tol, group_order=order)
            + _rows(county_df, "households_by_vehicles_county", "Households & Auto Ownership", 0,
                    "Households by vehicles owned (share, by county) vs ACS 2023", "share",
                    "0-hhdisag-autoown.html", tol, group_order=order))


# ---- 1: trip production rates (trips per household) -----------------------
def hts_households_by_county(repo_root: Path) -> pd.Series:
    """Unweighted HTS 2023 households in the model area by 3-digit county FIPS
    -- the sample behind each county's trip-rate target."""
    hh = pd.read_csv(repo_root / hhp.HTS_HH_CSV,
                     usecols=["hh_id", "home_county", "hSUBAREAID_USTMv4", "hh_weight"], low_memory=False)
    hh = hh[(hh["hSUBAREAID_USTMv4"] == 1) & (hh["hh_weight"] > 0)]
    return hh.groupby(hh["home_county"] % 1000).size()  # 3-digit county FIPS, like the model's CO_FIPS


def trip_rates(repo_root, tol, client):
    """Region trips per household by purpose (+ 'All'), and each county's
    trips per household over all purposes, vs HTS 2023."""
    counties = client.query("SELECT CO_FIPS, CO_NAME FROM `wfrc-modeling-data.prd_boundary.county_geo`").to_dataframe()
    counties["County"] = counties["CO_NAME"].str.title()
    hts = tgp.hts_trip_rates(client, counties)
    hts = hts[hts["Data Source"] == "HTS 2023"]
    target = hts[hts["County"] == "Region"].set_index("Purpose")["Trips per Household"]
    target["All"] = target.sum()
    mod_all = tgp.ix_to_person_trips(vs.load_cached_per_run(repo_root, "modeled_tripgen"), repo_root)  # IX: person trips, like the HTS
    mod = mod_all[mod_all["CO_FIPS"].isna()]  # the preprocessed Region row
    rows = []
    for run, m in mod.groupby("calib_run"):
        rates = m.set_index("Purpose")["Trips per Household"]
        rates["All"] = rates.sum()
        for purp in rates.index.intersection(target.index):
            rows.append({"calib_run": run, "group": purp, "model": rates[purp], "target": target[purp]})
    order = ["All", "HBW", "HBShp", "HBOth", "HBSch", "NHBW", "NHBNW", "IX"]
    out = _rows(pd.DataFrame(rows), "trip_rates", "Trip Generation", 1,
                "Trip productions per household by purpose (region) vs HTS 2023", "trips/HH",
                "1-tripgen.html", tol, group_order=_order(order))

    # county, all purposes: sum the purposes both sides have for that county
    names = counties.set_index("CO_FIPS")["County"]
    n_hh = hts_households_by_county(repo_root)
    hts_cty = hts[hts["County"] != "Region"]
    cty_rows = []
    mod_cty = mod_all[mod_all["CO_FIPS"].notna()].assign(County=lambda d: d["CO_FIPS"].astype(int).map(names))
    for (run, county, fips), m in mod_cty.groupby(["calib_run", "County", "CO_FIPS"]):
        t = hts_cty[hts_cty["County"] == county].set_index("Purpose")["Trips per Household"]
        r = m.set_index("Purpose")["Trips per Household"]
        purposes = r.index.intersection(t.index)
        if len(purposes) == 0:
            continue
        cty_rows.append({"calib_run": run, "group": county, "model": r[purposes].sum(),
                         "target": t[purposes].sum(), "n": n_hh.get(int(fips) % 1000, np.nan)})
    out += _rows(pd.DataFrame(cty_rows), "trip_rates_county", "Trip Generation", 1,
                 "Trip productions per household, all purposes, by county vs HTS 2023", "trips/HH",
                 "1-tripgen.html", tol, group_order=_order(COUNTY_ORDER))
    return out


# ---- 2: trip length, trip-length distribution, intrazonal share ------------
def avg_trip_length(repo_root, tol):
    d = vs.load_cached_per_run(repo_root, "dist_gc_avg")
    d = d[(d["Variable"] == "Dist") & d["Purpose"].isin(dp.INTERNAL_TRIP_PURPOSES)]
    w = d.pivot_table(index=["calib_run", "Purpose"], columns="DataSource", values="AVG_TRIP_LEN").reset_index()
    w = w.rename(columns={"Purpose": "group", "Model": "model", "Target": "target"}).dropna(subset=["model", "target"])
    return _rows(w, "avg_trip_length", "Trip Distribution", 2,
                 "Average trip length by purpose (miles) vs target", "miles",
                 "2-distribution.html", tol, group_order=_order(dp.INTERNAL_TRIP_PURPOSES))


def tlf_coincidence(repo_root, tol):
    c = dp.tlf_coincidence(vs.load_cached_per_run(repo_root, "dist_gc_tlf"), "Dist")
    c = c[c["TRIPPURP"].isin(dp.INTERNAL_TRIP_PURPOSES)]
    d = c.rename(columns={"TRIPPURP": "group", "coincidence": "model"}).assign(target=np.nan)
    return _rows(d, "tlf_coincidence", "Trip Distribution", 2,
                 "Trip-length distribution coincidence ratio by purpose (distance) vs target", "ratio",
                 "2-distribution.html", tol, group_order=_order(dp.INTERNAL_TRIP_PURPOSES))


def intrazonal_share(repo_root, tol):
    obs = dp.hts_intrazonal_shares(dp.hts_internal_trips(repo_root)).set_index("PURP")
    mod = vs.load_cached_per_run(repo_root, "mod_intra")
    mod = mod[mod["PURP"].isin(obs.index)]
    d = pd.DataFrame({"calib_run": mod["calib_run"], "group": mod["PURP"],
                      "model": mod["pct_intrazonal"] / 100,
                      "target": mod["PURP"].map(obs["pct_intrazonal"]) / 100,
                      "n": mod["PURP"].map(obs["records"])})  # unweighted HTS trips behind the target
    return _rows(d, "intrazonal_share", "Trip Distribution", 2,
                 "Intrazonal share of trips by purpose vs HTS 2023", "share",
                 "2-distribution.html", tol, group_order=_order(dp.INTERNAL_TRIP_PURPOSES + ["HBC"]))


# ---- 3: mode shares, transit trips & boardings -----------------------------
_MODE_ROWS = [  # (group label, ModeGroup level key, Mode)
    ("Non-Motorized", "mnm", "Non-Motorized"),
    ("Drive Alone", "dasr", "Drive Alone"),
    ("Shared Ride", "dasr", "Shared Ride"),
    ("Transit", "at", "Transit"),
]
_PURPOSE_ORDER = ["All", "HBW", "HBO", "NHB", "HBC"]


def _mode_share_rows(comp):
    """Share of ALL trips in each (run, Period, TripPurpose): every level's
    trips over the Motorized/Non-Motorized level's total (the only level
    whose rows cover every trip)."""
    totals = comp[comp["ModeGroup"] == mcp.CONFIG_HIERARCHY["mnm"]].groupby(
        ["calib_run", "Period", "TripPurpose"])[["TripsModel", "TripsObserved"]].sum()
    rows = []
    for label, level, mode in _MODE_ROWS:
        sub = comp[(comp["ModeGroup"] == mcp.CONFIG_HIERARCHY[level]) & (comp["Mode"] == mode)]
        for r in sub.to_dict("records"):
            tot = totals.loc[(r["calib_run"], r["Period"], r["TripPurpose"])]
            if not (tot["TripsModel"] > 0 and tot["TripsObserved"] > 0):
                continue  # no trips in this purpose x period on one side
            rows.append({"calib_run": r["calib_run"], "group": label, "Period": r["Period"],
                         "TripPurpose": r["TripPurpose"],
                         "model": r["TripsModel"] / tot["TripsModel"], "target": r["TripsObserved"] / tot["TripsObserved"],
                         "model_trips": r["TripsModel"], "target_trips": r["TripsObserved"]})
    return pd.DataFrame(rows)


def mode_shares(repo_root, tol):
    comp = mcp.mode_share_compare(vs.load_cached_per_run(repo_root, "tdm_agg"), mcp.observed_mode_trips(repo_root))
    s = _mode_share_rows(comp)
    order = _order([r[0] for r in _MODE_ROWS])
    by_purpose = s[s["Period"] == "DY"].copy()
    by_purpose["period"] = pd.Categorical(by_purpose["TripPurpose"], _PURPOSE_ORDER, ordered=True)
    by_purpose = by_purpose.sort_values(["calib_run", "group", "period"])
    by_purpose["period"] = by_purpose["period"].astype(str)
    by_period = s[s["TripPurpose"] == "All"].rename(columns={"Period": "period"})
    return (_rows(by_purpose, "mode_share_purpose", "Mode Choice", 3,
                  "Mode share of all trips by purpose (daily) vs HTS 2023 + transit OBS 2024", "share",
                  "3-modechoice.html", tol, group_order=order)
            + _rows(by_period, "mode_share", "Mode Choice", 3,
                    "Mode share of all trips by period vs HTS 2023 + transit OBS 2024", "share",
                    "3-modechoice.html", tol, group_order=order))


def transit_access(repo_root, tol):
    """Share of transit trips by access mode (walk / drive), daily, by purpose."""
    comp = mcp.mode_share_compare(vs.load_cached_per_run(repo_root, "tdm_agg"), mcp.observed_mode_trips(repo_root))
    a = comp[(comp["ModeGroup"] == mcp.CONFIG_HIERARCHY["access"]) & (comp["Period"] == "DY")
             & (comp["Mode"].isin(["Walk", "Drive"])) & (comp["AllModel"] > 0) & (comp["AllObs"] > 0)].copy()
    a["group"] = a["Mode"] + " access"
    a["period"] = pd.Categorical(a["TripPurpose"], _PURPOSE_ORDER, ordered=True)
    a = a.sort_values(["calib_run", "group", "period"])
    a["period"] = a["period"].astype(str)
    d = a.rename(columns={"Model": "model", "Target": "target", "TripsModel": "model_trips", "TripsObserved": "target_trips"})
    return _rows(d, "transit_access_mode", "Mode Choice", 3,
                 "Transit access mode share of transit trips, by purpose (daily) vs OBS 2024", "share",
                 "3-modechoice.html", tol, group_order=_order(["Walk access", "Drive access"]))


def transit(repo_root, tol):
    b = vs.load_cached_per_run(repo_root, "boardings")
    trips = b[(b["Title"] == "Trips by Hierarchical Mode") & (b["Mode"] != "Core Bus")].copy()
    trips["group"] = np.where(trips["Mode"] == "All", "Linked trips (all transit)", "Linked trips: " + trips["Mode"])
    boards = b[(b["Title"] == "Boardings by Mode Surveyed") & (b["Mode"] != "Core Bus")].copy()
    boards["group"] = np.where(boards["Mode"] == "All", "Boardings (all transit)", "Boardings: " + boards["Mode"])
    d = pd.concat([trips, boards])[["calib_run", "group", "Model", "Target"]].rename(columns={"Model": "model", "Target": "target"})
    # linked trips (all transit and by hierarchical mode) and total boardings are Level 1;
    # boardings by observed mode, a secondary check on route loading, Level 2
    modes = ["Local Bus", "Express Bus", "BRT", "LRT", "CRT"]
    total = ~d["group"].str.startswith("Boardings: ")
    order = (["Linked trips (all transit)"] + [f"Linked trips: {m}" for m in modes]
             + ["Boardings (all transit)"] + [f"Boardings: {m}" for m in modes])
    return (_rows(d[total], "transit_trips_boardings", "Mode Choice", 3,
                  "Transit linked trips by hierarchical mode and total boardings vs OBS 2024", "trips",
                  "3-modechoice.html", tol, group_order=_order(order))
            + _rows(d[~total], "transit_boardings_mode", "Mode Choice", 3,
                    "Transit boardings by observed mode vs OBS 2024", "trips",
                    "3-modechoice.html", tol, group_order=_order(order))
            # its all-transit row is the Level 1 total above, so by mode only
            + _rows(_hier(b, "Boardings by Hierarchical Mode", "Boardings").query("group != 'Boardings (all transit)'"),
                    "transit_boardings_hier", "Mode Choice", 3,
                    "Transit boardings by hierarchical mode vs OBS 2024", "trips",
                    "3-modechoice.html", tol, group_order=_order(hier_order("Boardings")))
            + _rows(_hier(b, "Transfer Ratio", "Transfer ratio"), "transit_transfer_ratio", "Mode Choice", 3,
                    "Transfer ratio (boardings per linked trip) by hierarchical mode vs OBS 2024", "boardings/trip",
                    "3-modechoice.html", tol, group_order=_order(hier_order("Transfer ratio"))))


_TRANSIT_MODES = ["Local Bus", "Express Bus", "BRT", "LRT", "CRT"]


def hier_order(prefix):
    return [f"{prefix} (all transit)"] + [f"{prefix}: {m}" for m in _TRANSIT_MODES]


def _hier(b, title, prefix):
    """Rows of one 'by hierarchical mode' table in the boardings cache: all
    transit and each mode (Core Bus has no trips, so it's left out)."""
    h = b[(b["Title"] == title) & (b["Mode"] != "Core Bus")].copy()
    h["group"] = np.where(h["Mode"] == "All", f"{prefix} (all transit)", f"{prefix}: " + h["Mode"])
    return h[["calib_run", "group", "Model", "Target"]].rename(columns={"Model": "model", "Target": "target"})


# ---- 4: VMT, CCS volumes / %RMSE / time of day, speeds ---------------------
def vmt(repo_root, tol):
    seg = ah._build_seg_shp(repo_root)[["SEGID", "FAC_WDAVG"]]
    seg["SEGID"] = seg["SEGID"].astype(str)
    fac = seg.drop_duplicates("SEGID").set_index("SEGID")["FAC_WDAVG"]
    out, _ = ah.vmt_compare(vs.load_cached_per_run(repo_root, "segid_summary"), fac,
                            repo_root / "report" / ah.PATH_IN_VMT_TARGETS)
    base = out[out["vehType"] == "All"].copy()
    # HPMS has no local-road VMT target, so local roads are left out on both
    # sides: take the model's local VMT back out of the totals that include it.
    local = base[(base["ClassLevel"] == "FTCLASS") & (base["FTCLASS"] == "Local")].set_index(
        ["calib_run", "County"])["VMT_Mod"]
    # (vmt_compare's FTGROUP NonFreeway already leaves local roads out)
    has_local = (base["FTCLASS"] == "All Roadways")
    key = pd.MultiIndex.from_frame(base[["calib_run", "County"]])
    base.loc[has_local, "VMT_Mod"] -= pd.Series(local.reindex(key).fillna(0).to_numpy(), index=base.index)[has_local]
    allr = base[(base["FTCLASS"] == "All Roadways") & (base["ClassLevel"] == "FTCLASS")]
    d = allr.rename(columns={"County": "group", "VMT_Mod": "model", "VMT_Target": "target"}).dropna(subset=["target"])
    rows = _rows(d, "vmt", "Highway Assignment", 4,
                 "VMT by county, all vehicles, local roads excluded (AADT basis) vs HPMS", "VMT",
                 "4-assignhwy.html", tol, group_order=_order(COUNTY_ORDER + ["Region"]))
    # Region, freeway / non-freeway (vmt_compare's FTGROUP level)
    reg = base[(base["County"] == "Region") & (base["ClassLevel"] == "FTGROUP")].copy()
    reg["group"] = reg["FTCLASS"].replace({"NonFreeway": "Non-freeway (w/o Local)"})
    reg = pd.concat([reg, allr[allr["County"] == "Region"].assign(group="All roads (w/o Local)")])[["calib_run", "group", "VMT_Mod", "VMT_Target"]]
    reg = reg.rename(columns={"VMT_Mod": "model", "VMT_Target": "target"})
    rows += _rows(reg, "vmt_ftclass", "Highway Assignment", 4,
                  "Region VMT, freeway and non-freeway (w/o Local), AADT basis, vs HPMS", "VMT",
                  "4-assignhwy.html", tol, group_order=_order(VMT_CLASS_ORDER))
    # Level 2: county x freeway / non-freeway (county in the period column, as other
    # county breakdowns); non-freeway has the model's local VMT taken out above
    cty = base[(base["County"] != "Region") & (base["ClassLevel"] == "FTGROUP")].copy()
    cty["group"] = cty["FTCLASS"].replace({"NonFreeway": "Non-freeway (w/o Local)"})
    cty["period"] = pd.Categorical(cty["County"], COUNTY_ORDER, ordered=True)
    cty = cty.dropna(subset=["period", "VMT_Target"]).sort_values(["calib_run", "group", "period"])
    cty["period"] = cty["period"].astype(str)
    cty = cty.rename(columns={"VMT_Mod": "model", "VMT_Target": "target"})[["calib_run", "group", "period", "model", "target"]]
    rows += _rows(cty, "vmt_county_ftclass", "Highway Assignment", 4,
                  "VMT by county, freeway and non-freeway (w/o Local), AADT basis, vs HPMS", "VMT",
                  "4-assignhwy.html", tol, group_order=_order(VMT_CLASS_ORDER))
    # Level 2: medium and heavy truck VMT, freeway / non-freeway (w/o Local), region and
    # county (geography in the period column). vmt_compare's FTGROUP NonFreeway already
    # leaves local roads out, for each vehicle type as for all vehicles.
    trk = out[out["vehType"].isin(["MD", "HV"]) & (out["ClassLevel"] == "FTGROUP")].copy()
    trk["group"] = trk["vehType"] + " · " + trk["FTCLASS"].replace({"NonFreeway": "Non-freeway (w/o Local)"})
    trk["period"] = pd.Categorical(trk["County"], ["Region"] + COUNTY_ORDER, ordered=True)
    trk = trk.dropna(subset=["period", "VMT_Target"]).sort_values(["calib_run", "group", "period"])
    trk["period"] = trk["period"].astype(str)
    trk = trk.rename(columns={"VMT_Mod": "model", "VMT_Target": "target"})[["calib_run", "group", "period", "model", "target"]]
    rows += _rows(trk, "vmt_truck_ftclass", "Highway Assignment", 4,
                  "Medium and heavy truck VMT by region and county, freeway and non-freeway (w/o Local), AADT basis, vs HPMS", "VMT",
                  "4-assignhwy.html", tol,
                  group_order=_order([f"{v} · {c}" for v in ("MD", "HV") for c in VMT_CLASS_ORDER[:2]]))
    # Level 2: region by functional class below freeway. The model codes more roads as
    # expressway than HPMS does (HPMS has most of them as principal arterials): combined.
    fc = base[(base["County"] == "Region") & (base["ClassLevel"] == "FTCLASS")].copy()
    fc["group"] = fc["FTCLASS"].replace({"Expressway": FUNCLASS_ORDER[0], "Principal Arterial": FUNCLASS_ORDER[0],
                                          "Minor Arterial": "Minor arterial"})
    fc = fc[fc["group"].isin(FUNCLASS_ORDER)].groupby(["calib_run", "group"], as_index=False)[["VMT_Mod", "VMT_Target"]].sum(min_count=1)
    fc = fc.rename(columns={"VMT_Mod": "model", "VMT_Target": "target"}).dropna(subset=["target"])
    rows += _rows(fc, "vmt_funclass", "Highway Assignment", 4,
                  "Region VMT by functional class, local roads excluded (AADT basis) vs HPMS", "VMT",
                  "4-assignhwy.html", tol, group_order=_order(FUNCLASS_ORDER))
    return rows


def _volume_band(v):
    label = VOLUME_BANDS[0][0]
    for name, lo in VOLUME_BANDS:
        if v >= lo:
            label = name
    return label


VEHCLASS_LABELS = {"Auto": "Autos (cars and light trucks)", "SUT": "Medium trucks (single-unit)",
                   "CUT": "Heavy trucks (combination)"}


def ccs_vehicle_class(repo_root, tol):
    """Region daily count-station volume by vehicle class: autos, single-unit
    (the model's medium trucks) and combination trucks (heavy)."""
    bridge = ah._build_bridge(repo_root, override_615=False)
    seg = ah.ccs_segment_compare(ah.ccs_period_targets(repo_root, bridge), vs.load_cached_per_run(repo_root, "mod_tidy"))
    d = seg.groupby(["calib_run", "VEHICLE_TYPE"], as_index=False).agg(
        model=("MODELED", "sum"), target=("TARGET", "sum"), n=("MATCHED_SEGID", "nunique"))
    d["group"] = d["VEHICLE_TYPE"].map(VEHCLASS_LABELS)
    d = d.dropna(subset=["group"])
    return _rows(d, "ccs_volume_vehclass", "Highway Assignment", 4,
                 "CCS count-station daily volume by vehicle class (region) vs counts", "vehicles",
                 "4-assignhwy.html", tol, group_order=_order(list(VEHCLASS_LABELS.values())))


def screenlines(repo_root, tol):
    """Daily screenline volume vs HPMS segment volumes summed across each
    screenline: major TDM screenlines (observed over the check's
    min_volume) are Level 1 (`screenlines`); smaller ones and the university
    cordons (4.xx) are Level 2 (`screenlines_other`)."""
    seg = ah._build_seg_shp(repo_root)
    seg["SEGID"] = seg["SEGID"].astype(str)
    mw = vs.load_cached_per_run(repo_root, "segid_summary")
    ft = mw.sort_values("calib_run").drop_duplicates("SEGID", keep="last")[["SEGID", "FTCLASS"]].copy()
    ft["SEGID"] = ft["SEGID"].astype(str)
    tgt = ah.hpms_segment_targets(seg, ft, repo_root / "report" / ah.PATH_IN_CCS_RECLASS_RATIO)
    lk = ah.screenline_lookup_static(vs.load_cached_per_run(repo_root, "screenline_lookup"))
    obs = ah.screenline_observed(tgt, lk)
    obs = obs[obs["vehType"] == "All"]
    mod = ah.screenline_model_long(vs.load_cached_per_run(repo_root, "screenline_model"))
    mod = mod[mod["vehType"] == "All"]
    d = mod.merge(obs, on=["ScreenlineID", "vehType"], how="inner").rename(
        columns={"Modeled": "model", "Observed": "target", "n_segments": "n"})
    d = d[d["target"] > 0]
    cutoff = tol["screenlines"].get("min_volume", 200000)
    cordon = d["ScreenlineID"].astype(str).str.startswith("4.")
    major = (~cordon) & (d["target"] >= cutoff)
    names = ah.screenline_names(repo_root)
    label = d["ScreenlineID"].map(lambda i: f"{i} {names[i]}" if i in names else i)
    d["group"] = np.where(cordon, label + " (university cordon)", label)
    d1 = d[major]
    tot = d1.groupby("calib_run", as_index=False)[["model", "target", "n"]].sum().assign(group="All major screenlines")
    order1 = ["All major screenlines"] + sorted(d1["group"].unique(), key=lambda g: -d1.loc[d1["group"] == g, "target"].iloc[0])
    d2 = d[~major]
    order2 = sorted(d2["group"].unique())
    return (_rows(pd.concat([tot, d1]), "screenlines", "Highway Assignment", 4,
                  f"Major screenlines (over {cutoff:,.0f} a day), daily volume vs HPMS", "vehicles",
                  "4-assignhwy.html", tol, group_order=_order(order1))
            + _rows(d2, "screenlines_other", "Highway Assignment", 4,
                    "Other screenlines and university cordons, daily volume vs HPMS", "vehicles",
                    "4-assignhwy.html", tol, group_order=_order(order2)))


def ccs(repo_root, tol):
    bridge = ah._build_bridge(repo_root, override_615=False)  # same matching as the page's CCS table
    seg = ah.ccs_segment_compare(ah.ccs_period_targets(repo_root, bridge), vs.load_cached_per_run(repo_root, "mod_tidy"))
    # daily, all vehicles: one row per counted segment
    daily = seg.groupby(["calib_run", "MATCHED_SEGID", "COUNTY_NAME", "FTCLASS"], as_index=False, dropna=False)[
        ["TARGET", "MODELED"]].sum()
    daily["BAND"] = daily["TARGET"].map(_volume_band)

    def summary(df, by, group=None):
        s = ah.ccs_summary(df, ["calib_run"] + ([by] if by else []))
        s = s.rename(columns={by: "group"}) if by else s.assign(group=group)
        return s.rename(columns={"Segments": "n"})

    rows = []
    # Level 1: functional class + all stations (volume), volume band + all stations (%RMSE)
    cls = pd.concat([summary(daily, "FTCLASS"), summary(daily, None, group="All stations")], ignore_index=True)
    rows += _rows(cls.rename(columns={"Mod_Total": "model", "Tgt_Total": "target"}), "ccs_volume_class",
                  "Highway Assignment", 4, "CCS count-station daily volume by functional class vs counts", "vehicles",
                  "4-assignhwy.html", tol, group_order=_order(FT_ORDER + ["All stations"]))
    band = pd.concat([summary(daily, "BAND"), summary(daily, None, group="All stations")], ignore_index=True)
    rows += _rows(band.assign(model=band["Percent_RMSE"], target=np.nan), "ccs_pct_rmse_band",
                  "Highway Assignment", 4, "CCS count-station %RMSE by observed daily volume band", "%RMSE",
                  "4-assignhwy.html", tol, group_order=_order([b[0] for b in VOLUME_BANDS] + ["All stations"]))
    # Level 1: time of day -- each period's share of daily volume over all stations
    per = seg.groupby(["calib_run", "PERIOD"], as_index=False)[["TARGET", "MODELED"]].sum()
    day = per.groupby("calib_run")[["TARGET", "MODELED"]].transform("sum")
    tod = pd.DataFrame({"calib_run": per["calib_run"], "group": per["PERIOD"],
                        "model": per["MODELED"] / day["MODELED"], "target": per["TARGET"] / day["TARGET"]})
    rows += _rows(tod, "tod_share", "Highway Assignment", 4,
                  "Share of daily count-station volume by period vs counts", "share",
                  "4-assignhwy.html", tol, group_order=_order(PERIOD_ORDER))
    # Level 1: by period and peak / off-peak (40 CFR 93.122(b)(1)(i)), one row per segment
    seg_per = seg.groupby(["calib_run", "MATCHED_SEGID", "PERIOD"], as_index=False)[["TARGET", "MODELED"]].sum()
    pk = seg_per.assign(PERIOD=seg_per["PERIOD"].map(PEAK_GROUPS)).groupby(
        ["calib_run", "MATCHED_SEGID", "PERIOD"], as_index=False)[["TARGET", "MODELED"]].sum()
    prd = summary(pd.concat([pk, seg_per], ignore_index=True), "PERIOD")
    porder = _order(["Peak (AM + PM)", "Off-peak (MD + EV)"] + PERIOD_ORDER)
    rows += _rows(prd.rename(columns={"Mod_Total": "model", "Tgt_Total": "target"}), "ccs_volume_period",
                  "Highway Assignment", 4, "CCS count-station volume by period vs counts", "vehicles",
                  "4-assignhwy.html", tol, group_order=porder)
    rows += _rows(prd.assign(model=prd["Percent_RMSE"], target=np.nan), "ccs_pct_rmse_period",
                  "Highway Assignment", 4, "CCS count-station %RMSE by period (per segment)", "%RMSE",
                  "4-assignhwy.html", tol, group_order=porder)
    # Level 2: county (volume and %RMSE)
    cty = pd.concat([summary(daily[daily["COUNTY_NAME"].isin(COUNTY_ORDER)], "COUNTY_NAME"),
                     summary(daily, None, group="Region")], ignore_index=True)
    order = _order(COUNTY_ORDER + ["Region"])
    rows += _rows(cty.rename(columns={"Mod_Total": "model", "Tgt_Total": "target"}), "ccs_volume",
                  "Highway Assignment", 4, "CCS count-station daily volume by county vs counts", "vehicles",
                  "4-assignhwy.html", tol, group_order=order)
    rows += _rows(cty.assign(model=cty["Percent_RMSE"], target=np.nan), "ccs_pct_rmse",
                  "Highway Assignment", 4, "CCS count-station %RMSE by county (daily, per segment)", "%RMSE",
                  "4-assignhwy.html", tol, group_order=order)
    return rows


def feedback(repo_root, tol):
    """Final feedback iteration's convergence (40 CFR 93.122(b)(1)(v)):
    share of trip-table cells and of daily links converged -- the TDM's own
    stopping test. Links by period are not a scorecard check (time-of-day
    factors are fixed, so period demand settles with daily; period route
    choice is asgn_rgap's); they're on the Model Convergence page."""
    fb = vs.load_cached_per_run(repo_root, "fb_convergence")
    if fb.empty:
        return []
    fb = fb[fb["iter"] == fb.groupby("calib_run")["iter"].transform("max")]
    fb = fb.assign(group=np.where(fb["measure"] == "cells", "Trip-table cells",
                                  "Links, " + fb["period"].replace({"DY": "daily"})),
                   model=fb["pct_conv"], target=np.nan)
    head = fb[fb["group"].isin(["Trip-table cells", "Links, daily"])]
    page = "convergence.html"
    rows = _rows(head, "fb_convergence", "Trip Distribution", 2,
                 "Distribution feedback loop convergence, final iteration (share converged)", "share", page, tol,
                 group_order=_order(["Trip-table cells", "Links, daily"]))
    return rows


def assignment_convergence(repo_root, tol):
    """Final highway assignment's relative gap by period, last iteration --
    the volumes and speeds emissions use (40 CFR 93.122(b)(1)(iv), (b)(2)).
    An assignment whose step size reached 0 short of the model's own target
    stopped improving; the note says so."""
    ac = vs.load_cached_per_run(repo_root, "asgn_convergence")
    if ac.empty:
        return []
    last = ac[ac["iter"] == ac.groupby(["calib_run", "period"])["iter"].transform("max")].copy()
    stalled = (last["step"] == 0) & (last["rgap"] > last["rgap_target"])
    last["note"] = np.where(
        stalled,
        "Stopped improving after " + last["iter"].astype(str) + " iterations (step size 0), short of the model's target of "
        + last["rgap_target"].map(lambda v: f"{v:.5f}".rstrip("0")),
        "")
    # Calibration is scored on Cube's own gap. The independent true gap
    # (src/tdmcalib/gap_check.py) is kept for investigation I01 only.
    last = last.assign(group=last["period"], model=last["rgap"], target=np.nan)
    return _rows(last, "asgn_rgap", "Highway Assignment", 4,
                 "Final assignment relative gap by period (Cube)", "gap",
                 "convergence.html", tol, group_order=_order(PERIOD_ORDER))


def speeds(repo_root, tol):
    s = ah.region_speed_summary(ah.xx_speeds(vs.load_cached_per_run(repo_root, "xx")))
    s = s.rename(columns={"Period": "group", "modMean": "model", "obsMean": "target"})
    s["group"] = s["group"].replace({"ALL": "All day"})
    return _rows(s, "speeds", "Highway Assignment", 4,
                 "Average O-D travel speed by period (mph) vs Google 2023", "mph",
                 "4-assignhwy.html", tol, group_order=_order(PERIOD_ORDER + ["All day"]))


def build(repo_root: Path, bq_client=None):
    """All checks for every available run. A failing check (missing cache, no
    BigQuery client) is skipped with a note, not fatal."""
    tol = load_tolerances(repo_root)

    def need_client():
        raise RuntimeError("no BigQuery client")

    steps = [
        ("Households by vehicles owned", lambda: households_by_vehicles(repo_root, tol)),
        ("Trip production rates", lambda: trip_rates(repo_root, tol, bq_client) if bq_client is not None else need_client()),
        ("Average trip length", lambda: avg_trip_length(repo_root, tol)),
        ("Trip-length coincidence ratio", lambda: tlf_coincidence(repo_root, tol)),
        ("Intrazonal share", lambda: intrazonal_share(repo_root, tol)),
        ("Distribution feedback loop convergence", lambda: feedback(repo_root, tol)),
        ("Mode shares", lambda: mode_shares(repo_root, tol)),
        ("Transit trips and boardings", lambda: transit(repo_root, tol)),
        ("Transit access mode", lambda: transit_access(repo_root, tol)),
        ("VMT by county and functional class", lambda: vmt(repo_root, tol)),
        ("Count-station volumes", lambda: ccs(repo_root, tol)),
        ("Count-station volumes by vehicle class", lambda: ccs_vehicle_class(repo_root, tol)),
        ("Screenlines", lambda: screenlines(repo_root, tol)),
        ("Speeds by period", lambda: speeds(repo_root, tol)),
        ("Final assignment convergence", lambda: assignment_convergence(repo_root, tol)),
    ]
    rows, notes = [], []
    for name, fn in steps:
        try:
            rows += fn()
        except Exception as e:  # keep the rest of the scorecard
            notes.append(f"{name}: skipped ({type(e).__name__}: {e})")
    return pd.DataFrame(rows, columns=COLUMNS), notes


ROW_KEY = ["indicator_key", "group", "period"]


def with_previous(df: pd.DataFrame, run_order: list, tolerances: dict, deadband: float = 0.1) -> pd.DataFrame:
    """Add prev_run / prev_score / prev_status: the same check row in the
    closest earlier run (in run_order) that has it, and `trend` -- "better",
    "worse" or "same" by how far the score sits from zero (for `value`
    measures, the value itself, lower better; for `value_min`, higher
    better), "new" when no earlier run has the row. A change smaller than
    `deadband` x the row's `good` tolerance is "same", so rounding-level
    wiggles don't read as progress or slippage."""
    rank = {r: i for i, r in enumerate(run_order)}
    out = df.assign(_rank=df["calib_run"].map(rank)).sort_values("_rank", kind="stable")
    g = out.groupby(ROW_KEY, sort=False, dropna=False)
    out["prev_run"] = g["calib_run"].shift()
    out["prev_score"] = g["score"].shift()
    out["prev_status"] = g["status"].shift()
    measure = out["measure"].to_numpy()
    # "badness": larger = further from target
    size = np.where(measure == "value", out["score"],
                    np.where(measure == "value_min", -out["score"], out["score"].abs()))
    prev_size = np.where(measure == "value", out["prev_score"],
                         np.where(measure == "value_min", -out["prev_score"], out["prev_score"].abs()))
    band = deadband * np.array([abs(limits(k, gr, tolerances)["good"])
                                for k, gr in zip(out["indicator_key"], out["group"])], dtype=float)
    size = size.astype(float)
    prev_size = prev_size.astype(float)
    with np.errstate(invalid="ignore"):
        trend = np.where(out["prev_run"].isna() | np.isnan(prev_size) | np.isnan(size), "new",
                         np.where(np.abs(size - prev_size) < band, "same",
                                  np.where(size < prev_size, "better", "worse")))
    out["trend"] = trend
    return out.drop(columns="_rank").sort_index()
