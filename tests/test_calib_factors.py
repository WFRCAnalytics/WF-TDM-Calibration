"""report/preprocess/calib_factors.py: override comments and factor families."""

import pytest

cf = pytest.importorskip("report.preprocess.calib_factors")


def test_overrides_with_comments_inline_then_paragraph(tmp_path):
    p = tmp_path / "C1.yaml"
    p.write_text(
        "tdm_ref: calib/C1\n"
        "general_parameter_overrides:\n"
        "  calibFac_HV_BE: 3.021  # 3.00 x 1.007\n"
        "  # Weber productions\n"
        "  # from the HTS\n"
        "  calibFac_tg_prod_WE_HBW: 1.15\n"
        "  calibFac_tg_prod_WE_HBO: 0.9\n"
        "\n"
        "  OneWayBump_Spd: 1\n"
        "outputs:\n"
        "  include: []  # not an override\n",
        encoding="utf-8")
    over, comments = cf.overrides_with_comments(p)
    assert over["calibFac_HV_BE"] == pytest.approx(3.021)
    assert comments["calibFac_HV_BE"] == "3.00 x 1.007"
    assert comments["calibFac_tg_prod_WE_HBW"] == "Weber productions from the HTS"
    assert comments["calibFac_tg_prod_WE_HBO"] == "Weber productions from the HTS"
    assert comments["OneWayBump_Spd"] == ""      # blank line ended the paragraph
    assert "include" not in comments


@pytest.mark.parametrize("param, fam", [
    ("calibFac_tg_prod_WE_HBW", "Trip generation: productions"),
    ("calibFac_MD_SL", "Commercial vehicle trip generation (by county)"),
    ("calibFac_Ext_PL_3604", "External stations"),
    ("RampTruckPenAdd", "Assignment: truck route costs and ramp penalties"),
    ("calibFac_something_new", "Other calibration factors"),
    ("SomeParam", "Other overridden parameters"),
])
def test_family(param, fam):
    assert cf.family(param)[0] == fam


def test_loop_settings_excluded():
    assert cf.LOOP_SETTING.match("CALIB_MC") and cf.LOOP_SETTING.match("NUM_CALIB_ITER")
    assert not cf.LOOP_SETTING.match("calibFac_HV_BE")


def test_early_tags_file_reads_with_blank_commits():
    from pathlib import Path
    et = cf.early_tags(Path(__file__).resolve().parents[1])
    assert list(et.columns) == ["tag", "date", "commit", "description", "note", "remark", "release"]
    assert et["tag"].iloc[0] == "C00.5" and len(et.loc[et["tag"] == "C46", "commit"].iloc[0]) == 40
    assert et.loc[et["tag"] == "C48", "commit"].iloc[0] == ""   # no recorded commit
