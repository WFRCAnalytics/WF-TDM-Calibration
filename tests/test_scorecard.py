"""report/preprocess/scorecard.py: tolerance judging and run-over-run trend."""

import math

import pandas as pd
import pytest

sc = pytest.importorskip("report.preprocess.scorecard")

TOL = {
    "vmt": {"measure": "pct_diff", "good": 0.10, "watch": 0.15,
            "by_group": {"Region": {"good": 0.05, "watch": 0.10}}},
    "mode_share": {"measure": "share_pts", "good": 1, "watch": 3},
    "ccs_pct_rmse": {"measure": "value", "good": 0.30, "watch": 0.40},
}


def test_judge_pct_diff_with_group_override():
    assert sc.judge("vmt", "Davis", 108, 100, TOL)[2] == "good"
    assert sc.judge("vmt", "Region", 108, 100, TOL)[2] == "watch"
    assert sc.judge("vmt", "Region", 80, 100, TOL)[1:] == (pytest.approx(-0.2), "off")


def test_judge_share_points_and_value():
    measure, score, status = sc.judge("mode_share", "Transit", 0.035, 0.02, TOL)
    assert (measure, status) == ("share_pts", "watch") and score == pytest.approx(1.5)
    assert sc.judge("ccs_pct_rmse", "Utah", 0.35, math.nan, TOL)[2] == "watch"


def test_judge_missing_target_is_na():
    assert sc.judge("vmt", "Davis", 100, 0, TOL)[2] == "n/a"
    assert sc.judge("vmt", "Davis", math.nan, 100, TOL)[2] == "n/a"


def test_with_previous_uses_closest_earlier_run_and_deadband():
    rows = []
    for run, score in [("C1", 0.08), ("C3", 0.02), ("C4", 0.025)]:
        rows.append({"calib_run": run, "indicator_key": "vmt", "group": "Davis", "period": "",
                     "measure": "pct_diff", "score": score, "status": "good"})
    rows.append({"calib_run": "C2", "indicator_key": "vmt", "group": "Weber", "period": "",
                 "measure": "pct_diff", "score": -0.2, "status": "off"})
    out = sc.with_previous(pd.DataFrame(rows), ["C1", "C2", "C3", "C4"], TOL).set_index(["calib_run", "group"])
    assert out.loc[("C1", "Davis"), "trend"] == "new"
    assert out.loc[("C3", "Davis"), "prev_run"] == "C1"           # C2 has no Davis row
    assert out.loc[("C3", "Davis"), "trend"] == "better"
    assert out.loc[("C4", "Davis"), "trend"] == "same"            # 0.005 < 0.1 x 0.10
    assert out.loc[("C2", "Weber"), "trend"] == "new"


def test_judge_value_min_higher_is_better():
    tol = {"tlf_coincidence": {"measure": "value_min", "good": 0.70, "watch": 0.60}}
    assert sc.judge("tlf_coincidence", "HBW", 0.75, math.nan, tol)[2] == "good"
    assert sc.judge("tlf_coincidence", "HBW", 0.65, math.nan, tol)[2] == "watch"
    assert sc.judge("tlf_coincidence", "HBW", 0.50, math.nan, tol)[2] == "off"


def test_judge_small_group_gets_no_status():
    tol = {"ccs_volume_class": {"measure": "pct_diff", "good": 0.10, "watch": 0.15, "min_n": 10}}
    assert sc.judge("ccs_volume_class", "Collector", 150, 100, tol, n=4)[1:] == (pytest.approx(0.5), "small n")
    assert sc.judge("ccs_volume_class", "Freeway", 150, 100, tol, n=35)[2] == "off"


def test_limits_by_group_override_carries_source():
    lim = sc.limits("vmt", "Region", {**TOL, "vmt": {**TOL["vmt"], "source": "judgment",
                                                     "by_group": {"Region": {"good": 0.02, "watch": 0.05, "source": "FDOT"}}}})
    assert lim == {"good": 0.02, "watch": 0.05, "source": "FDOT"}


def test_tlf_coincidence_ratio():
    from report.preprocess import distribution as dp
    tlf = pd.DataFrame({
        "calib_run": "C1", "TRIPPURP": "HBW", "TLFTYPE": "Dist",
        "BIN": [0, 1, 0, 1], "freqSource": ["freqMod", "freqMod", "freqTgt", "freqTgt"],
        "freq": [0.5, 0.5, 0.25, 0.75]})
    # min: 0.25 + 0.5 = 0.75, max: 0.5 + 0.75 = 1.25
    assert dp.tlf_coincidence(tlf)["coincidence"].iloc[0] == pytest.approx(0.6)


def test_shipped_tolerances_file_is_complete():
    from pathlib import Path
    tol = sc.load_tolerances(Path(__file__).resolve().parents[1])
    for key, t in tol.items():
        if t.get("not_available"):  # a Level 1 topic with no data yet: says why and what it needs, no tolerance
            assert t["level"] == 1 and t["not_available"]["why"] and t["not_available"]["needs"], key
            continue
        assert t["measure"] in {"pct_diff", "share_pts", "value", "value_min"}, key
        assert t["level"] in (1, 2) and t["label"] and t["source"], key
        for g in (t.get("by_group") or {}).values():
            assert {"good", "watch"} <= set(g), key


def test_not_rated_group_keeps_values_without_status():
    tol = {"intrazonal_share": {"measure": "share_pts", "good": 3, "watch": 5, "level": 1,
                                "label": "calibration check", "source": "FHWA",
                                "not_rated": {"HBC": "survey not trusted"}}}
    df = pd.DataFrame({"calib_run": ["C1", "C1"], "group": ["HBC", "HBW"],
                       "model": [0.088, 0.02], "target": [0.011, 0.018]})
    rows = {r["group"]: r for r in sc._rows(df, "intrazonal_share", "Trip Distribution", 2, "x", "share", "p", tol)}
    assert rows["HBC"]["status"] == "not rated" and rows["HBC"]["source"] == "survey not trusted"
    assert rows["HBC"]["score"] == pytest.approx(7.7)
    assert rows["HBW"]["status"] == "good"


def test_by_group_measure_abs_diff():
    # IX judged in trips/HH: +0.02 is good at +-0.05, though it is +13% (off at +-10% / 15%)
    tol = {"trip_rates": {"measure": "pct_diff", "good": 0.10, "watch": 0.15, "level": 1,
                          "label": "calibration check", "source": "WFRC",
                          "by_group": {"IX": {"measure": "abs_diff", "good": 0.05, "watch": 0.10}}}}
    assert sc.judge("trip_rates", "IX", 0.17, 0.15, tol) == ("abs_diff", pytest.approx(0.02), "good")
    assert sc.judge("trip_rates", "IX", 0.23, 0.15, tol)[2] == "watch"
    assert sc.judge("trip_rates", "HBW", 1.30, 1.15, tol) == ("pct_diff", pytest.approx(0.130434, rel=1e-4), "watch")


def test_not_rated_period_group_pair():
    # "HBC / Drive Alone" excuses that purpose's mode only; HBC Transit and other purposes stay rated
    tol = {"mode_share_purpose": {"measure": "share_pts", "good": 2.5, "watch": 4.5, "level": 1,
                                  "label": "calibration check", "source": "WFRC",
                                  "not_rated": {"HBC / Drive Alone": "HTS college sample too small"}}}
    df = pd.DataFrame({"calib_run": ["C1"] * 3, "period": ["HBC", "HBC", "HBW"],
                       "group": ["Drive Alone", "Transit", "Drive Alone"],
                       "model": [0.42, 0.183, 0.80], "target": [0.44, 0.180, 0.79]})
    rows = {(r["period"], r["group"]): r
            for r in sc._rows(df, "mode_share_purpose", "Mode Choice", 3, "x", "share", "p", tol)}
    assert rows[("HBC", "Drive Alone")]["status"] == "not rated"
    assert rows[("HBC", "Drive Alone")]["source"] == "HTS college sample too small"
    assert rows[("HBC", "Transit")]["status"] == "good"
    assert rows[("HBW", "Drive Alone")]["status"] == "good"


def test_note_keeps_row_rated():
    tol = {"intrazonal_share": {"measure": "share_pts", "good": 3, "watch": 5, "level": 1,
                                "label": "calibration check", "source": "FHWA",
                                "notes": {"HBC": "under investigation"}}}
    df = pd.DataFrame({"calib_run": ["C1"], "group": ["HBC"], "model": [0.088], "target": [0.011]})
    (row,) = sc._rows(df, "intrazonal_share", "Trip Distribution", 2, "x", "share", "p", tol)
    assert (row["status"], row["note"]) == ("off", "under investigation")


def test_shipped_conformity_list_is_complete():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    reqs, tol = sc.load_conformity(root), sc.load_tolerances(root)
    assert reqs
    for r in reqs:
        assert r["cite"] and r["need"] and r["how"], r
        assert r["status"] in sc.CONFORMITY_STATUSES, r["cite"]
        if r["status"] in ("partly", "not yet"):
            assert r.get("needed"), r["cite"]
        for key in r.get("checks") or []:
            assert key in tol, (r["cite"], key)
