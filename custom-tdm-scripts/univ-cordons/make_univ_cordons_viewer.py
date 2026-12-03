"""Build a standalone HTML map (Leaflet) of the university cordons for review.

Shows, around each campus: the cordon (dashed black), TAZ outlines (campus TAZ in yellow),
and the segment shapefile colored by each segment's role from cordon_segments.csv
(red = crossed by the cordon, blue = campus perimeter, green = internal, grey = freeway
kept outside, light grey = other nearby segments). The other screenlines can be toggled on.
Click anything for its attributes. Basemap tiles need an internet connection; the
data is embedded.

Run after build_univ_cordons.py (from the repo root):
  .venv/Scripts/python.exe custom-tdm-scripts/univ-cordons/make_univ_cordons_viewer.py
Writes univ_cordons_viewer.html next to this script.
"""
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
TAZ_SHP = REPO / "tdm/1_Inputs/1_TAZ/WFv1000_TAZ.shp"
SEG_SHP = REPO / "tdm/1_Inputs/6_Segment/Master_Segs_withFactors_20251229_Direction.shp"
SCR_SHP = REPO / "custom-tdm-inputs/Screenlines/CVM_Screenlines_V10b_Univ.shp"
WINDOW = 1500  # m around each cordon to include reference TAZs/segments
ROLE_RANK = {"target": 0, "edge": 1, "internal": 2, "freeway": 3, "corner_cut": 4}


def to_geojson(gdf, cols, tol):
    g = gdf[cols + ["geometry"]].copy()
    g["geometry"] = g.geometry.simplify(tol)
    g = g.to_crs(4326)
    return json.loads(g.to_json(drop_id=True, to_wgs84=False))


def main():
    rep = pd.read_csv(HERE / "cordon_report.csv")
    roles = pd.read_csv(HERE / "cordon_segments.csv")
    ref_run = rep.ref_run.iloc[0]
    vol = pd.read_csv(REPO / "runs" / ref_run / "_Summary_SEGID.csv", usecols=["SEGID", "FTCLASS", "DY_Vol"])

    scr = gpd.read_file(SCR_SHP)
    cord = scr[scr.ID2 >= 4].merge(rep, on="ID2")
    others = scr[scr.ID2 < 4]
    win = cord.geometry.buffer(WINDOW).union_all()

    taz = gpd.read_file(TAZ_SHP)
    taz = taz[taz.intersects(win)][["TAZID", "CITY_NAME", "geometry"]].copy()
    taz["campus"] = taz.TAZID.map(dict(zip(rep.TAZID, rep.name))).fillna("")

    segs = gpd.read_file(SEG_SHP)[["SEGID", "geometry"]]
    segs = segs[segs.intersects(win)].merge(vol, on="SEGID", how="left")
    # one role per segment: its strongest role across campuses (a segment can border two)
    roles["rank"] = roles.role.map(ROLE_RANK)
    best = roles.sort_values("rank").groupby("SEGID").agg(
        role=("role", "first"),
        crossed=("crossed", "any"),
        cordons=("ID2", lambda x: ", ".join(f"{v:.2f}" for v in sorted(set(x)))),
    )
    segs = segs.merge(best, on="SEGID", how="left")
    segs["role"] = segs.role.fillna("other")
    segs.loc[segs.role.eq("target") & ~segs.crossed.fillna(False).astype(bool), "role"] = "target_missed"
    segs.loc[~segs.role.eq("target") & segs.crossed.fillna(False).astype(bool), "role"] = "crossed_other"
    segs["DY_Vol"] = segs.DY_Vol.round(0)
    segs["modeled"] = segs.FTCLASS.notna()
    segs = segs.fillna({"FTCLASS": "(not modeled)", "cordons": ""})

    data = {
        "taz": to_geojson(taz, ["TAZID", "CITY_NAME", "campus"], 3),
        "segs": to_geojson(segs, ["SEGID", "FTCLASS", "DY_Vol", "role", "cordons", "modeled"], 1),
        "cordons": to_geojson(cord, ["ID2", "name", "TAZID", "enroll_year", "headcount", "enroll_in_person", "n_target", "n_crossed", "ref_run_DY_Vol",
                                     "target_not_crossed", "crossed_not_target", "freeway_kept_outside"], 0.5),
        "others": to_geojson(others, ["ID2"], 1),
        "ref_run": ref_run,
    }
    html = TEMPLATE.replace("/*DATA*/", json.dumps(data, separators=(",", ":")))
    out = HERE / "univ_cordons_viewer.html"
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out.relative_to(REPO)} ({out.stat().st_size / 1e6:.1f} MB)")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>University cordons - review map</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  html, body { height: 100%; margin: 0; font: 13px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; color: #222; }
  #wrap { display: flex; height: 100%; }
  #side { width: 340px; overflow-y: auto; padding: 12px 14px; box-sizing: border-box; border-right: 1px solid #ddd; background: #fafafa; }
  #map { flex: 1; }
  h1 { font-size: 16px; margin: 0 0 4px; }
  .sub { color: #666; margin-bottom: 10px; }
  table { border-collapse: collapse; width: 100%; }
  th, td { text-align: left; padding: 4px 4px; border-bottom: 1px solid #e5e5e5; vertical-align: top; }
  th { font-weight: 600; color: #555; font-size: 12px; }
  td.n { text-align: right; font-variant-numeric: tabular-nums; }
  tr.c { cursor: pointer; }
  tr.c:hover, tr.c.sel { background: #fff3b0; }
  .warn { color: #b45309; font-size: 11px; }
  .legend div { display: flex; align-items: center; gap: 8px; margin: 3px 0; }
  .sw { width: 26px; height: 0; border-top: 3px solid; }
  .sw.dash { border-top: 2px dashed #000; }
  .sw.box { height: 10px; border: 1px solid #b59f00; background: #fff3b0; }
  .sw.taz { height: 10px; border: 1px solid #8a8a8a; background: none; }
  h2 { font-size: 13px; margin: 14px 0 6px; }
  .leaflet-popup-content { font-size: 12px; }
  .leaflet-popup-content b { font-weight: 600; }
</style>
</head>
<body>
<div id="wrap">
  <div id="side">
    <h1>University cordons</h1>
    <div class="sub">Draft screenlines 4.01&ndash;4.09 in <code>CVM_Screenlines_V10b_Univ.shp</code>. Volumes are daily modeled volumes from <span id="rr"></span>. Only campuses with in-person enrollment over 1,000 (headcount minus concurrent/online share, per the TDM's college inputs). Click a row to zoom.</div>
    <table id="tbl"><thead><tr><th>ID2</th><th>Campus</th><th class="n">Enrolled</th><th class="n">Segs</th><th class="n">Daily vol</th></tr></thead><tbody></tbody></table>
    <h2>Legend</h2>
    <div class="legend">
      <div><span class="sw dash"></span>Cordon</div>
      <div><span class="sw" style="border-color:#d62728"></span>Crossed by cordon (in/out of campus)</div>
      <div><span class="sw" style="border-color:#1f77b4"></span>Campus perimeter (inside cordon)</div>
      <div><span class="sw" style="border-color:#2ca02c"></span>Internal to campus</div>
      <div><span class="sw" style="border-color:#6b6b6b"></span>Freeway / corner cut (kept outside)</div>
      <div><span class="sw" style="border-color:#f59e0b"></span>Target not crossed / crossed non-target</div>
      <div><span class="sw" style="border-color:#b8b8b8"></span>Other segment (dotted = not modeled)</div>
      <div><span class="sw box"></span>Campus TAZ</div>
      <div><span class="sw taz"></span>Other TAZ</div>
    </div>
  </div>
  <div id="map"></div>
</div>
<script>
const D = /*DATA*/;
document.getElementById("rr").textContent = D.ref_run;
const map = L.map("map", { preferCanvas: true });
// OSM's own tile servers refuse pages opened from file:// (no referrer), so use Esri/CARTO tiles
const esri = s => `https://server.arcgisonline.com/ArcGIS/rest/services/${s}/MapServer/tile/{z}/{y}/{x}`;
const gray = L.tileLayer(esri("Canvas/World_Light_Gray_Base"), { maxZoom: 16, maxNativeZoom: 16, attribution: "Esri, HERE, Garmin, &copy; OpenStreetMap contributors" }).addTo(map);
const grayRef = L.tileLayer(esri("Canvas/World_Light_Gray_Reference"), { maxZoom: 16, maxNativeZoom: 16 }).addTo(map);
const light = L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", { maxZoom: 20, subdomains: "abcd", attribution: "&copy; OpenStreetMap contributors &copy; CARTO" });
const streets = L.tileLayer(esri("World_Street_Map"), { maxZoom: 19, attribution: "Esri, HERE, Garmin, &copy; OpenStreetMap contributors" });
const sat = L.tileLayer(esri("World_Imagery"), { maxZoom: 19, attribution: "Esri World Imagery" });
const grayGroup = L.layerGroup([gray, grayRef]);
map.removeLayer(gray); map.removeLayer(grayRef); grayGroup.addTo(map);
const fmt = v => (v === null || v === undefined || Number.isNaN(v)) ? "&ndash;" : Math.round(v).toLocaleString();
const COLORS = { target: "#d62728", edge: "#1f77b4", internal: "#2ca02c", freeway: "#6b6b6b", corner_cut: "#6b6b6b", target_missed: "#f59e0b", crossed_other: "#f59e0b", other: "#b8b8b8" };
const ROLE_LABEL = { target: "crossed by cordon", edge: "campus perimeter", internal: "internal to campus", freeway: "freeway (kept outside)", corner_cut: "kept outside (corner cut, not campus traffic)", target_missed: "target NOT crossed", crossed_other: "crossed, not a target", other: "other" };

const tazLayer = L.geoJSON(D.taz, {
  style: f => f.properties.campus ? { color: "#b59f00", weight: 1.5, fillColor: "#fff3b0", fillOpacity: 0.55 }
                                  : { color: "#8a8a8a", weight: 0.8, fill: true, fillOpacity: 0 },
  onEachFeature: (f, l) => l.bindPopup(`<b>TAZ ${f.properties.TAZID}</b><br>${f.properties.CITY_NAME || ""}${f.properties.campus ? "<br>Campus: " + f.properties.campus : ""}`)
}).addTo(map);

const segLayer = L.geoJSON(D.segs, {
  style: f => {
    const r = f.properties.role;
    return { color: COLORS[r], weight: r === "other" ? 2 : 4, opacity: 0.9, dashArray: f.properties.modeled ? null : "2 5" };
  },
  onEachFeature: (f, l) => {
    const p = f.properties;
    l.bindPopup(`<b>${p.SEGID}</b><br>${p.FTCLASS}<br>Daily vol (${D.ref_run}): ${fmt(p.DY_Vol)}<br>Role: ${ROLE_LABEL[p.role]}${p.cordons ? "<br>Cordon: " + p.cordons : ""}`);
  }
}).addTo(map);

const cordLayers = {};
const cordLayer = L.geoJSON(D.cordons, {
  style: { color: "#000", weight: 2.5, dashArray: "8 6" },
  onEachFeature: (f, l) => {
    const p = f.properties;
    cordLayers[p.ID2] = l;
    let extra = "";
    if (p.target_not_crossed) extra += `<br><span class="warn">Target not crossed: ${p.target_not_crossed}</span>`;
    if (p.crossed_not_target) extra += `<br><span class="warn">Crossed, not a target: ${p.crossed_not_target}</span>`;
    if (p.freeway_kept_outside) extra += `<br>Freeway kept outside: ${p.freeway_kept_outside}`;
    l.bindPopup(`<b>${p.ID2.toFixed(2)} ${p.name}</b><br>Campus TAZ ${p.TAZID}<br>${p.enroll_year} enrollment: ${fmt(p.enroll_in_person)} in-person (${fmt(p.headcount)} headcount)<br>Segments crossed: ${p.n_crossed} (targets ${p.n_target})<br>Daily vol (${D.ref_run}): ${fmt(p.ref_run_DY_Vol)}${extra}`);
  }
}).addTo(map);

const otherLayer = L.geoJSON(D.others, {
  style: { color: "#7c3aed", weight: 3, dashArray: "4 4" },
  onEachFeature: (f, l) => l.bindPopup(`<b>Screenline ${f.properties.ID2.toFixed(2)}</b>`)
});

L.control.layers({ "Light gray (Esri)": grayGroup, "Light (CARTO)": light, "Streets (Esri)": streets, "Imagery (Esri)": sat },
  { "Cordons": cordLayer, "Segments": segLayer, "TAZs": tazLayer, "Other screenlines (1.xx-3.xx)": otherLayer },
  { collapsed: false }).addTo(map);
map.options.maxZoom = 19;
L.control.scale({ imperial: true, metric: false }).addTo(map);

const tbody = document.querySelector("#tbl tbody");
D.cordons.features.forEach(f => {
  const p = f.properties;
  const tr = document.createElement("tr");
  tr.className = "c";
  const flag = (p.target_not_crossed || p.crossed_not_target) ? ' <span class="warn">&#9888;</span>' : "";
  tr.innerHTML = `<td>${p.ID2.toFixed(2)}</td><td>${p.name}${flag}</td><td class="n">${fmt(p.enroll_in_person)}</td><td class="n">${p.n_crossed}</td><td class="n">${fmt(p.ref_run_DY_Vol)}</td>`;
  tr.onclick = () => {
    document.querySelectorAll("tr.sel").forEach(r => r.classList.remove("sel"));
    tr.classList.add("sel");
    const l = cordLayers[p.ID2];
    map.fitBounds(l.getBounds().pad(0.35));
    l.openPopup(l.getBounds().getCenter());
  };
  tbody.appendChild(tr);
});
map.fitBounds(cordLayer.getBounds().pad(0.05));
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
