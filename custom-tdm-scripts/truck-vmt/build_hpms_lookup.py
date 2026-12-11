"""Build the 2023 HPMS lookups the I03 truck VMT investigation reads.

The calibration VMT targets (report/data/4-assignhwy/
VMT_Targets_by_SuperDistrict_FacilityType.csv) come from FHWA's 2023 HPMS
extract for Utah, summed by HPMS functional class (f_system) and super-district
in the DATA-Commercial-Vehicle-Observed-for-TDM repo
(scripts/build_hpms_vmt_by_county_facility.py there), then scaled by the
2025/2003 reclass ratio. To compare the model with them like for like, each
model segment needs the HPMS class and owner of the road it sits on. This
script writes two small files from that repo's HPMS layer, so the report reads
only files committed here:

  report/data/4-assignhwy/hpms/hpms_2023_segid_class.csv
      SEGID -> HPMS f_system and owner (State / Local-agency) of the HPMS
      mainline sections within 25 m of the model segment, by the longest
      overlap; overlap_share = overlapping HPMS length / segment length.
      Segments with no HPMS mainline nearby are left out. limited_access: the
      matched HPMS road is one of the state's other limited-access highways the
      targets count as Freeway since 2026-12-11 (SR-201 west of I-15, Legacy
      Parkway, US-89 from Farmington to I-84).

limited_access comes from the target script's own LIMITED_ACCESS list
(is_limited_access, imported from the CV repo), so the two stay in step.

  report/data/4-assignhwy/hpms/hpms_2023_sections_summary.csv
      HPMS sections with an AADT inside the model's super-districts (assigned
      by centroid, as the target script does), summed by county, route
      (routeid[:4]), routeid type (PM mainline, PR/NR ramps, PC/NC
      collector-distributors), f_system, owner, and limited_access: centerline miles, AADT-VMT,
      single-unit (MD) and combination (HV) truck AADT-VMT. Before the reclass
      ratio, which the report applies.

Two things about the source layer (HPMS_FULL_UT_2023.gpkg):
  - its county_id and ownership columns are swapped: `ownership` holds county
    FIPS codes (35, 49, ...) and `county_id` holds HPMS ownership codes
    (1 = State Highway Agency, 2 = County, 4 = City, ...). Checked below.
  - truck AADT is reported only on state-owned roads; city- and county-owned
    roads have an AADT but no truck counts, so they add nothing to the truck
    targets.

Run manually after the HPMS layer or the model segments change:

    python custom-tdm-scripts/truck-vmt/build_hpms_lookup.py --cv-repo D:/GitHub/DATA-Commercial-Vehicle-Observed-for-TDM
"""

import argparse
import importlib.util
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio

REPO = Path(__file__).resolve().parents[2]
SEG_SHP = REPO / "report/data/4-assignhwy/seg_shp/WFv1000_Segments.shp"
OUT_DIR = REPO / "report/data/4-assignhwy/hpms"
CRS_UTM = 26912
BUFFER_M = 25
MIN_PIECE_M = 20
COUNTY_FIPS = {3: "Box Elder", 11: "Davis", 35: "Salt Lake", 49: "Utah", 57: "Weber"}


def load_is_limited_access(cv_repo: Path):
    """is_limited_access() from the CV repo's target script."""
    path = cv_repo / "scripts/build_hpms_vmt_by_county_facility.py"
    spec = importlib.util.spec_from_file_location("cv_hpms_targets", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.is_limited_access


def read_hpms(gpkg: Path, bbox, is_limited_access) -> gpd.GeoDataFrame:
    hp = pyogrio.read_dataframe(
        gpkg,
        columns=["routeid", "beginpoint", "endpoint", "f_system", "aadt", "aadt_single_unit",
                 "aadt_combination", "county_id", "ownership"],
        bbox=tuple(bbox),
    )
    # the two columns are swapped in this extract: confirm before renaming
    assert set(hp["ownership"].dropna().unique()) & set(COUNTY_FIPS), "ownership column no longer holds county codes"
    assert not set(hp["county_id"].dropna().unique()) & {35, 49, 57}, "county_id column now holds county codes"
    hp = hp.rename(columns={"county_id": "own_code", "ownership": "county_fips"})
    hp["owner"] = np.where(hp["own_code"] == 1, "State", "Local-agency")
    rid = hp["routeid"].astype(str)
    hp["route"] = rid.str[:4]
    hp["rid_type"] = rid.str[4:6].where(rid.str.match(r"^\d{4}[PN][A-Z]"), "other")
    hp["miles"] = hp["endpoint"] - hp["beginpoint"]
    hp["limited_access"] = is_limited_access(hp["routeid"], hp["beginpoint"], hp["endpoint"])
    return hp[hp["f_system"].between(1, 6) & (hp["miles"] > 0)].to_crs(CRS_UTM)


def segid_lookup(hp: gpd.GeoDataFrame) -> pd.DataFrame:
    seg = gpd.read_file(SEG_SHP)[["SEGID", "CO_FIPS", "geometry"]]
    seg["SEGID"] = seg["SEGID"].astype(str)
    seg = seg[seg["CO_FIPS"].isin(COUNTY_FIPS)].drop_duplicates("SEGID").to_crs(CRS_UTM)
    main = hp[(hp["rid_type"] == "PM") & hp["aadt"].notna()][["f_system", "owner", "limited_access", "route", "geometry"]]
    buf = seg[["SEGID", "geometry"]].copy()
    buf["geometry"] = seg.buffer(BUFFER_M, cap_style=2)
    ov = gpd.overlay(main, buf, how="intersection", keep_geom_type=True)
    ov["len"] = ov.length
    ov = ov[ov["len"] > MIN_PIECE_M]
    seglen = seg.set_index("SEGID").length
    by = ov.groupby(["SEGID", "f_system", "owner", "limited_access"], as_index=False)["len"].sum()
    best = by.sort_values("len", ascending=False).drop_duplicates("SEGID")
    tot = ov.groupby("SEGID")["len"].sum()
    routes = ov.groupby("SEGID")["route"].agg(lambda s: ",".join(sorted(s.unique())))
    out = best.assign(
        overlap_share=lambda d: (tot.reindex(d["SEGID"]).values / seglen.reindex(d["SEGID"]).values).round(3),
        class_share=lambda d: (d["len"] / tot.reindex(d["SEGID"]).values).round(3),
        hpms_routes=lambda d: routes.reindex(d["SEGID"]).values,
    )
    out["f_system"] = out["f_system"].astype(int)
    return out.drop(columns="len").sort_values("SEGID").reset_index(drop=True)


def sections_summary(hp: gpd.GeoDataFrame, dsup_path: Path) -> pd.DataFrame:
    dsup = gpd.read_file(dsup_path).to_crs(CRS_UTM)
    h = hp[hp["aadt"].notna()].copy()
    pts = h.copy()
    pts["geometry"] = h.geometry.centroid
    j = gpd.sjoin(pts, dsup[["DSUP_NAME", "geometry"]], how="inner", predicate="within")
    j["County"] = j["DSUP_NAME"].str.replace(" County", "", regex=False)
    j["AADT_VMT"] = j["aadt"] * j["miles"]
    j["MD_VMT"] = j["aadt_single_unit"].fillna(0) * j["miles"]
    j["HV_VMT"] = j["aadt_combination"].fillna(0) * j["miles"]
    j["has_truck"] = j["aadt_combination"].notna()
    out = (j.groupby(["County", "route", "rid_type", "f_system", "owner", "limited_access", "has_truck"], as_index=False)
           [["miles", "AADT_VMT", "MD_VMT", "HV_VMT"]].sum())
    out["f_system"] = out["f_system"].astype(int)
    return out.round({"miles": 3, "AADT_VMT": 0, "MD_VMT": 0, "HV_VMT": 0})


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cv-repo", required=True, type=Path,
                    help="DATA-Commercial-Vehicle-Observed-for-TDM checkout (its data/ holds the HPMS layer and super-districts)")
    a = ap.parse_args()
    gpkg = a.cv_repo / "data/HPMS_FULL_UT_2023.gpkg"
    dsup = a.cv_repo / "data/WFv1000_TAZ__DSUP.geojson"
    bbox = gpd.read_file(dsup).total_bounds
    hp = read_hpms(gpkg, bbox, load_is_limited_access(a.cv_repo))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lk = segid_lookup(hp)
    lk.to_csv(OUT_DIR / "hpms_2023_segid_class.csv", index=False)
    sm = sections_summary(hp, dsup)
    sm.to_csv(OUT_DIR / "hpms_2023_sections_summary.csv", index=False)
    print(f"{len(lk)} model segments matched to an HPMS class; {len(sm)} summary rows")


if __name__ == "__main__":
    main()
