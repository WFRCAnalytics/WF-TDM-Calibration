"""tdmcalib.mc_constants capture + report/preprocess/modechoice.py's mc_*
loaders, against a small synthetic coeffs/ tree."""

from pathlib import Path

import pytest

from report.preprocess import modechoice as mc
from tdmcalib import mc_constants as mcc

COEFFS = mcc.COEFFS_REL
CALIB = mcc.CALIB_REL


def _tree(tmp_path, calib_files=True):
    files = {
        f"{COEFFS}/MC_Coefficients_HBW.txt": "ivt_coef_hbw = -0.0450  ;IN-VEHICLE TIME\nwalk_coef = -0.1\n",
        f"{COEFFS}/MC_Constants_HBW_Pk.txt": (
            "asc_transit_0veh = 0.9\nasc_transit_1veh = -0.45\nasc_transit_2veh = -0.9\n"
            "asc_driveacc_0veh = -0.45\nasc_driveacc_1veh = 0\nasc_driveacc_2veh = 0\n"
            "asc_dLRT_all = 0.45\n"
        ),
        f"{COEFFS}/_Nesting_Constants.txt": (
            "nest_motor = 0.8\nnest_transit = 0.5\nnest_driveacc = 0.5\nnest_walkacc = 0.5\n"
        ),
    }
    if calib_files:
        files.update({
            f"{CALIB}/_calibration_convergence_log_HBW_Pk.csv": (
                "Iteration,converge_threshold,converge_count,transit_0veh_target,transit_0veh_model,transit_0veh_diff\n"
                "   1,1,   0,  0.30,  0.20,  0.10\n"
                "   2,1,   1,  0.30,  0.299,  0.001\n"
            ),
            f"{CALIB}/_calibration_status_log_HBW_Pk.csv": (
                "Iteration,converge_threshold,converge_count,transit_0veh_conv\n  1,1,0,0\n  2,1,1,1\n"
            ),
            f"{CALIB}/MC_Constants_HBW_Pk_0.txt": "asc_transit_0veh = 0.5\n",
            f"{CALIB}/MC_Constants_HBW_Pk_1.txt": "asc_transit_0veh = 0.8\n",
            f"{CALIB}/MC_Constants_HBW_Pk_2.txt": "asc_transit_0veh = 0.9\n",
            # stale file from an earlier, longer round -- must be ignored
            f"{CALIB}/MC_Constants_HBW_Pk_7.txt": "asc_transit_0veh = 99\n",
        })
    tdm = tmp_path / "tdm"
    for rel, text in files.items():
        p = tdm / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return tdm


def test_parse_assignments_strips_comments():
    assert mcc.parse_assignments("a = 1 ; x = 2\n b=-3.5e-1\n;c=4") == {"a": 1.0, "b": -0.35}


def test_calib_mc_enabled_override_wins():
    assert mcc.calib_mc_enabled({"CALIB_MC": 1}, {"CALIB_MC": "0"})
    assert not mcc.calib_mc_enabled({}, {"CALIB_MC": "0"})
    assert mcc.calib_mc_enabled(None, {"CALIB_MC": "1"})


def test_calib_mc_off_ignores_calib_const(tmp_path):
    tdm = _tree(tmp_path)
    out = tmp_path / "run"
    written = {p.name for p in mcc.collect(mcc.disk_reader(tdm), False, out)}
    assert written == {mcc.OUT_CONSTANTS, mcc.OUT_COEFFICIENTS, mcc.OUT_NESTING}
    assert mc.load_mc_const_iter("X", out, None).empty
    assert mc.load_mc_convergence("X", out, None).empty


def test_ivt_equivalents_and_combined(tmp_path):
    tdm = _tree(tmp_path)
    out = tmp_path / "run"
    mcc.collect(mcc.disk_reader(tdm), False, out)
    ivt = mc.load_mc_ivt("X", out, None).set_index("asc_name")
    assert ivt.loc["asc_transit_0veh", "ivt_raw"] == pytest.approx(20.0)  # -0.9 / -0.045
    assert (ivt["source"] == "coeffs (pinned TDM)").all()

    comb = mc.load_mc_ivt_combined("X", out, None).set_index("label")
    # drive to LRT adds dLRT + driveacc + transit, fanned out by vehicle
    # segment: 10 + (-10) + 20 for 0veh
    assert comb.loc["Drive to LRT (0veh)", "total_ivt"] == pytest.approx(20.0)
    assert {"Drive to LRT (0veh)", "Drive to LRT (1veh)", "Drive to LRT (2veh)"} <= set(comb.index)
    # reference alternative: no constants, 0 minutes, not segmented
    assert comb.loc["Drive alone", "total_ivt"] == 0
    assert comb.loc["Drive alone", "components"] == ""


def test_toll_applies_to_every_toll_alternative(tmp_path):
    tdm = _tree(tmp_path, calib_files=False)
    (tdm / COEFFS / "MC_Constants_HBW_Pk.txt").write_text(
        "asc_toll_all = -0.45\nasc_shared_0veh = 0.09\nasc_shared_1veh = 0\nasc_shared_2veh = 0\nasc_sr3_all = 0\n"
    )
    out = tmp_path / "run"
    mcc.collect(mcc.disk_reader(tdm), False, out)
    comb = mc.load_mc_ivt_combined("X", out, None).set_index("label")
    assert comb.loc["Drive alone toll", "total_ivt"] == pytest.approx(-10.0)
    assert comb.loc["SR2 toll (0veh)", "total_ivt"] == pytest.approx(-8.0)  # toll -10 + shared +2
    assert comb.loc["SR3+ toll (0veh)", "total_ivt"] == pytest.approx(-8.0)


def test_calib_run_iterations_and_convergence(tmp_path):
    tdm = _tree(tmp_path)
    out = tmp_path / "run"
    mcc.collect(mcc.disk_reader(tdm), True, out)

    it = mc.load_mc_const_iter("X", out, None)
    assert sorted(it["iteration"]) == [0, 1, 2]  # _7 is stale, beyond the log
    conv = mc.load_mc_convergence("X", out, None)
    last = conv[conv["iteration"] == 2].iloc[0]
    assert last["metric"] == "transit_0veh" and last["converged"] == 1
    ivt = mc.load_mc_ivt("X", out, None)
    assert set(ivt["source"]) == {"calibration iteration 2"}
    assert ivt.iloc[0]["asc_value"] == pytest.approx(0.9)


def test_missing_files_give_empty_frames(tmp_path):
    for fn in (mc.load_mc_ivt, mc.load_mc_ivt_combined, mc.load_mc_const_iter, mc.load_mc_convergence):
        assert fn("X", Path(tmp_path), None).empty


def test_mc_source_commit_skips_reimport_on_other_tag(tmp_path):
    """A manual re-import records whatever tdm/ had checked out (C65-C69's
    2026-08-21 re-imports all recorded calib/C70) -- the commit the model
    actually ran on is the attempt whose tag matches the ref it requested."""
    import json

    from tdmcalib.cli import _mc_source_commit

    info = tmp_path / "runs" / "C66" / "run_info"
    info.mkdir(parents=True)
    for run_id, tag, commit in [("20260818-151932-0c51", "calib/C66", "1ed76c0a"),
                                ("20260821-035204-36e9", "calib/C70", "dcce520f")]:
        (info / f"{run_id}.json").write_text(json.dumps({
            "run_id": run_id, "status": "success",
            "tdm": {"requested_ref": "calib/C66", "resolved_tag": tag, "resolved_commit": commit},
        }))
    assert _mc_source_commit(tmp_path, "C66") == "1ed76c0a"
