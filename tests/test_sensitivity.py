"""Sensitivity test results (src/tdmcalib/sensitivity.py): metric reading
from curated outputs, change, and the Practice Guide 3.6 rating."""
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from tdmcalib import sensitivity as sens

SHARES = """TripCategory,HBWtrip,HBWabs,HBWrel,HBCtrip,HBCabs,HBCrel,TOTtrip,TOTabs,TOTrel,
1) Total Trips,    {hbw}, 100.00, 100.00,    100, 100.00, 100.00,   {tot}, 100.00, 100.00,
    2) Non-Motorized,     10,   2.60,   2.60,     5,  22.86,  22.86,    {nm},   7.27,   7.27,
    2) Motorized,    880,  97.40,  97.40,     95,  77.14,  77.14,   900,  92.73,  92.73
        3) Transit,     20,   2.10,   2.15,     5,  1,1,    {tr}, 1, 1,
            4) Local Bus (LCL),      6,   0.77,  36.61,  1,1,1, {bus}, 1, 1,
                    LCL Walk,      6,   0.72,  94.35,  1,1,1, 5, 1, 1,
            4) Light-Rail Transit (LRT),      6,   0.73, 1,1,1,1, {rail}, 1, 1,
  
   Model: v10.0-beta.2,
"""


def _staging(d: Path, vmt=1000.0, managed=100.0, tr=30, bus=20, rail=10, hbw=400):
    d.mkdir(parents=True)
    pd.DataFrame({"SEGID": ["a", "b"], "DIRECTION": ["Both", "Both"], "DY_VMT": [vmt / 2] * 2,
                  "AM_VMT": [vmt / 8] * 2, "PM_VMT": [vmt / 8] * 2, "MD_VMT": [vmt / 8] * 2,
                  "EV_VMT": [vmt / 8] * 2}).to_csv(d / "_Summary_SEGID.csv", index=False)
    pd.DataFrame({"SEGID": ["a", "a", "a", "b", "a"], "DIRECTION": ["Both", "Both", "Both", "Both", "D1"],
                  "FUNCGROUP": ["Total", "Freeway", "Managed", "Freeway", "Managed"],
                  "DY_VMT": [500, 400, managed, 500, 999]}).to_csv(d / "_Summary_SEGID_Detailed.csv", index=False)
    for p in ("Pk", "Ok"):
        (d / f"_RegionShares_{p}.csv").write_text(
            SHARES.format(hbw=hbw, tot=1000, nm=70, tr=tr, bus=bus, rail=rail), encoding="utf-8")
    return d


def test_compute_metrics(tmp_path):
    m = sens.compute_metrics(_staging(tmp_path / "s"))
    assert m["vmt_region"] == 1000
    assert m["managed_lane_volume"] == 100  # D1/D2 rows left out
    assert m["parallel_gp_volume"] == 400   # freeway rows only on segments with managed lanes
    assert m["transit_boardings"] == 60     # Pk + Ok
    assert m["transit_share"] == pytest.approx(3.0)
    assert m["walk_bike_share"] == pytest.approx(7.0)
    assert m["transit_trips_bus_vs_rail__a"] == 40 and m["transit_trips_bus_vs_rail__b"] == 20
    assert m["hbw_trips"] == 800


@pytest.mark.parametrize("expected, pct, rating", [
    ({"direction": "down", "measure": "elasticity", "input_pct_change": 25, "range": [-0.3, -0.1]}, -5, "Good"),
    ({"direction": "down", "measure": "elasticity", "input_pct_change": 25, "range": [-0.3, -0.1]}, -1, "Watch"),
    ({"direction": "down", "measure": "elasticity", "input_pct_change": 25, "range": [-0.3, -0.1]}, 2, "Off"),
    ({"direction": "up", "measure": "elasticity", "input_pct_change": -25, "range": [-0.3, -0.1]}, 5, "Good"),
    ({"direction": "up"}, 0, "Off"),
    ({"direction": "up"}, 0.1, "Good"),
    ({"direction": "down", "range": [-6, -4]}, -5, "Good"),
])
def test_rate(expected, pct, rating):
    assert sens.rate(expected, pct)[1] == rating


def test_change_diff_pct():
    base = {"x__a": 100, "x__b": 100}
    sens.METRICS.setdefault("x", ("", "", "diff_pct"))
    assert sens.change("x", {"x__a": 90, "x__b": 95}, base)[2] == pytest.approx(-5)


def test_summarize(repo_root, tmp_path):
    stage = "_staging"
    _staging(repo_root / "runs" / "C94" / stage)
    setd = repo_root / "scenario-set-configs" / "S"
    setd.mkdir(parents=True)
    (setd / "set.yaml").write_text(yaml.safe_dump({"scenario_set_id": "S", "base_run": "C94"}))
    (setd / "T.yaml").write_text(yaml.safe_dump({
        "scenario_id": "T", "kind": "sensitivity",
        "expected": [{"metric": "managed_lane_volume", "direction": "down", "measure": "elasticity",
                      "input_pct_change": 25, "range": [-0.5, 0.0], "source": "x"},
                     {"metric": "corridor_volume", "direction": "up", "source": "x"}]}))
    run = repo_root / "scenarios" / "S" / "T"
    _staging(run / stage, managed=95.0)
    (run / "run_info").mkdir(parents=True)
    (run / "run_info" / "20261211-000000-aaaa.json").write_text(json.dumps({"run_id": "20261211-000000-aaaa", "status": "success"}))
    out = sens.summarize(repo_root, "S")
    res = pd.read_csv(out["results"]).set_index("metric")
    assert res.loc["managed_lane_volume", "rating"] == "Good"
    assert res.loc["managed_lane_volume", "measured"] == pytest.approx(-0.2)
    assert res.loc["corridor_volume", "rating"] == "not measured"
