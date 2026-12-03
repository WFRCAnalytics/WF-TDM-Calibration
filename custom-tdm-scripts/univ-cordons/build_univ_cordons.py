"""Build university cordon lines and merge them into a copy of the TDM's screenline shapefile.

Writes custom-tdm-inputs/Screenlines/CVM_Screenlines_V10b_Univ.shp: the pinned TDM's
CVM_Screenlines_V10b.shp (unchanged, read from tdm/) plus one closed cordon per campus
(ID2 4.01-4.09) whose in-person enrollment is over MIN_ENROLL. tdm/ itself is never
written to. A run uses it via the Control Center
override
    Screenline_shp: "../../../../custom-tdm-inputs/Screenlines/CVM_Screenlines_V10b_Univ.shp"
(the TDM joins Screenline_shp onto tdm/1_Inputs/6_Segment/Screenlines/).

Campus filter: in-person enrollment = headcount (tdm/1_Inputs/0_GlobalData/0_TripTables/
TripTableControlTotal.csv, base year) x (1 - Pct_Remove, the concurrent/online share in
College_Factors.csv in the same folder) -- the same basis the TDM's college trips use.
Campuses at or below MIN_ENROLL get no cordon; ID2s stay fixed per campus either way.

Method, per campus:
  campus area = campus TAZ (GeneralParameters.block's college list) plus the modeled
                segments running along its perimeter ("edge") or inside it ("internal")
  targets     = modeled segments touching the campus area from outside -- the roads going
                in and out of campus -- excluding freeway mainline
  cordon      = closed ring RING m outside the campus area, with a finger out along each
                target so the ring crosses it once, at the midpoint of its outside part
                (capped at MAX_REACH m); cut back off any nearby freeway so freeways stay
                outside the cordon
"Modeled" = present in a reference run's _Summary_SEGID.csv (segments with no model
links contribute nothing to a screenline). The result is checked with the same
sjoin(intersects) the TDM uses to build its screenline-segment lookup.

Also writes, next to this script:
  cordon_report.csv    one row per cordon: targets vs segments actually crossed
  cordon_segments.csv  every segment considered, with its role (for the viewer)

A run made with the Screenline_shp override above writes the cordons into its own
Summary_Screenline.csv / Screenline_Segment_Lookup.csv, so the calibration report's
Screenline Comparison (report/4-assignhwy.qmd) picks them up like any other screenline.

Usage (from the repo root):
  .venv/Scripts/python.exe custom-tdm-scripts/univ-cordons/build_univ_cordons.py
      [--ref-run C91] [--year 2023] [--min-enroll 1000]
"""
import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import linemerge, substring, unary_union

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
TAZ_SHP = REPO / "tdm/1_Inputs/1_TAZ/WFv1000_TAZ.shp"
SEG_SHP = REPO / "tdm/1_Inputs/6_Segment/Master_Segs_withFactors_20251229_Direction.shp"
SCR_SHP = REPO / "tdm/1_Inputs/6_Segment/Screenlines/CVM_Screenlines_V10b.shp"
OUT_SHP = REPO / "custom-tdm-inputs/Screenlines/CVM_Screenlines_V10b_Univ.shp"
TRIPTBL = REPO / "tdm/1_Inputs/0_GlobalData/0_TripTables"

E = 20           # m: tolerance for "on the TAZ edge"
RING = 30        # m: ring offset outside the campus area
FINGER_W = 12    # m: half-width of the fingers along target segments
MAX_REACH = 250  # m: max distance of a crossing point from the campus area
FWY_CLEAR = 25   # m: clearance kept between a cordon and freeway mainline
CUT_R = 90       # m: radius of a corner cut (see CORNER_CUTS)

# Corner cuts: {ID2: [SEGID, ...]}. Each listed segment leads into a campus-corner
# intersection but carries traffic that isn't campus traffic. The cordon is pulled back
# inside that intersection (a CUT_R disk around the segment's campus-side end is removed),
# so it crosses the campus perimeter roads meeting there instead of the roads leaving the
# corner (the listed segment and any other approach at the same intersection).
CORNER_CUTS = {
    # SR-232 Hill Field Rd north of SR-193: no count in any year, ~48k modeled; appears to
    # be the Hill AFB South Gate approach (base traffic, not WSU Davis traffic)
    4.02: ["0232_002.3"],
}

# (ID2, name, campus TAZ, TDM college key) -- TAZs and keys from
# tdm/1_Inputs/0_GlobalData/GeneralParameters.block's college list
CAMPUSES = [
    (4.01, "Weber State Univ (Ogden)", 437, "WSU_Main"),
    (4.02, "Weber State Univ (Davis)", 693, "WSU_Davis"),
    (4.03, "University of Utah", 1051, "UofU_Main"),
    (4.04, "Westminster Univ", 1263, "Westmin"),
    (4.05, "Ensign College", 1029, "Ensign"),
    (4.06, "Brigham Young Univ", 2966, "BYU"),
    (4.07, "Utah Valley Univ (Main)", 2931, "UVU_Main"),
    (4.08, "Utah Valley Univ (Geneva)", 2930, "UVU_Geneva"),
    (4.09, "Utah Valley Univ (Lehi)", 2552, "UVU_Lehi"),
]


def in_person_enrollment(year):
    """{college key (lowercase): (headcount, in-person enrollment)} for the given year."""
    head = pd.read_csv(TRIPTBL / "TripTableControlTotal.csv")
    head.columns = [c.lstrip(";").lower() for c in head.columns]
    head = head.set_index("year").loc[year]
    fac = pd.read_csv(TRIPTBL / "College_Factors.csv")
    fac.columns = [c.lstrip(";").lower() for c in fac.columns]
    remove = fac.set_index("var_name").loc["Pct_Remove"]
    return {k: (float(head[k]), float(head[k]) * (1 - float(remove[k]))) for k in remove.index if k in head.index}


def as_line(g):
    if isinstance(g, MultiLineString):
        m = linemerge(g)
        return m if isinstance(m, LineString) else max(m.geoms, key=lambda x: x.length)
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref-run", default="C91", help="calib run whose _Summary_SEGID.csv defines modeled segments")
    ap.add_argument("--year", type=int, default=2023, help="enrollment year (TripTableControlTotal.csv)")
    ap.add_argument("--min-enroll", type=float, default=1000, help="cordon only campuses with in-person enrollment above this")
    args = ap.parse_args()

    enroll = in_person_enrollment(args.year)
    campuses, dropped = [], []
    for id2, name, tazid, key in CAMPUSES:
        hc, net = enroll[key.lower()]
        (campuses if net > args.min_enroll else dropped).append((id2, name, tazid, hc, net))
    for id2, name, _, hc, net in dropped:
        print(f"skip {id2:.2f} {name}: in-person enrollment {net:,.0f} (headcount {hc:,.0f}) <= {args.min_enroll:,.0f}")

    taz = gpd.read_file(TAZ_SHP)
    segs = gpd.read_file(SEG_SHP)[["SEGID", "geometry"]].explode(index_parts=False)
    scr = gpd.read_file(SCR_SHP)
    modeled = pd.read_csv(
        REPO / "runs" / args.ref_run / "_Summary_SEGID.csv", usecols=["SEGID", "FTCLASS", "DY_Vol"]
    ).set_index("SEGID")
    segs = segs[segs.SEGID.isin(modeled.index)].copy()
    is_fwy = segs.SEGID.map(modeled.FTCLASS) == "Freeway"

    rows, report, roles = [], [], []
    for id2, name, tazid, hc, net in campuses:
        P = taz.loc[taz.TAZID == tazid].geometry.iloc[0]
        near = segs[segs.intersects(P.buffer(E))].copy()
        f_edge = near.intersection(P.boundary.buffer(E)).length / near.length
        f_in = near.intersection(P.buffer(-E)).length / near.length
        near["role"] = "target"
        near.loc[f_in > 0.6, "role"] = "internal"
        near.loc[(f_edge > 0.5) & (f_in <= 0.6), "role"] = "edge"
        near.loc[near.SEGID.map(modeled.FTCLASS).eq("Freeway"), "role"] = "freeway"
        area = unary_union([P] + list(near.loc[near.role.isin(["edge", "internal"])].geometry.buffer(E)))

        # anything else touching the perimeter roads from outside also goes in/out of campus
        more = segs[segs.intersects(area.buffer(5)) & ~segs.SEGID.isin(near.SEGID)].copy()
        more["role"] = "target"
        more.loc[more.SEGID.map(modeled.FTCLASS).eq("Freeway"), "role"] = "freeway"
        near = pd.concat([near, more])

        # corner cuts: approaches at the corner leave the cordon, perimeter roads there enter it
        cuts = []
        for sid in CORNER_CUTS.get(id2, []):
            line = as_line(unary_union(list(segs.loc[segs.SEGID == sid].geometry)))
            ends = [Point(line.coords[0]), Point(line.coords[-1])]
            corner = min(ends, key=lambda p: p.distance(P))
            cuts.append(corner.buffer(CUT_R))
            at_corner = near.geometry.distance(corner) < 5
            near.loc[at_corner & near.role.eq("target"), "role"] = "corner_cut"
            near.loc[at_corner & near.role.eq("edge"), "role"] = "target"
        tgt = near[near.role == "target"]

        fingers = []
        for _, r in tgt.iterrows():
            line = as_line(r.geometry)
            outside = line.difference(area.buffer(RING))
            if outside.is_empty:
                continue
            parts = list(outside.geoms) if hasattr(outside, "geoms") else [outside]
            part = min(parts, key=lambda g: g.distance(area))  # piece adjacent to campus
            if part.interpolate(0).distance(area) > part.interpolate(1, normalized=True).distance(area):
                part = LineString(list(part.coords)[::-1])  # orient campus -> outward
            reach = min(part.length / 2, MAX_REACH)
            a, b = sorted((line.project(part.interpolate(0)), line.project(part.interpolate(reach))))
            fingers.append(substring(line, a, b).buffer(FINGER_W, cap_style=2))
        shape = unary_union([area.buffer(RING)] + fingers)
        fwy = segs[is_fwy & segs.intersects(shape.buffer(100))]
        if len(fwy):
            shape = shape.difference(unary_union(list(fwy.geometry)).buffer(FWY_CLEAR))
        if cuts:
            shape = shape.difference(unary_union(cuts))
        if shape.geom_type == "MultiPolygon":
            shape = max(shape.geoms, key=lambda g: g.area)
        ring = LineString(Polygon(shape.exterior).simplify(2).exterior.coords)

        hit = set(segs[segs.intersects(ring)].SEGID)
        want = set(tgt.SEGID)
        report.append(dict(
            ID2=id2, name=name, TAZID=tazid, enroll_year=args.year, headcount=round(hc), enroll_in_person=round(net),
            n_target=len(want), n_crossed=len(hit),
            target_not_crossed=" ".join(sorted(want - hit)), crossed_not_target=" ".join(sorted(hit - want)),
            freeway_kept_outside=" ".join(sorted(set(near.loc[near.role == "freeway", "SEGID"]))),
            ref_run=args.ref_run, ref_run_DY_Vol=round(modeled.loc[sorted(hit), "DY_Vol"].sum()),
        ))
        near["crossed"] = near.SEGID.isin(hit)
        roles.append(near.assign(ID2=id2)[["ID2", "SEGID", "role", "crossed"]].drop_duplicates())
        rows.append(dict(ID2=id2, geometry=ring))

    cord = gpd.GeoDataFrame(rows, crs=scr.crs)
    cord["Shape_Leng"] = cord.length
    merged = gpd.GeoDataFrame(pd.concat([scr, cord[scr.columns]], ignore_index=True), crs=scr.crs)
    OUT_SHP.parent.mkdir(parents=True, exist_ok=True)
    merged.to_file(OUT_SHP)

    rep = pd.DataFrame(report)
    rep.to_csv(HERE / "cordon_report.csv", index=False)
    pd.concat(roles).sort_values(["ID2", "role", "SEGID"]).to_csv(HERE / "cordon_segments.csv", index=False)
    print(f"wrote {OUT_SHP.relative_to(REPO)} ({len(scr)} screenlines + {len(cord)} cordons)")
    print(rep.drop(columns=["freeway_kept_outside", "ref_run", "enroll_year"]).to_string(index=False))


if __name__ == "__main__":
    main()
