"""report/preprocess/assignhwy.py's final-assignment convergence loader and
the scorecard's stalled-assignment note."""
from pathlib import Path

from report.preprocess import assignhwy

CSV = """PERIOD,ITERATION,LAMBDA,BALANCE,RGAP,RGAPCUTOFF,GAP,GAPCUTOFF
AM,         2,    0.2048,         0, 0.0553035, 0.0001000, 0.04,         0
AM,         3,    0.0054,         1, 0.0000528, 0.0001000, 0.00,         0
MD,         2,    0.0415,         0, 0.0021939, 0.0001000, 0.00,         0
MD,         3,         0,         0, 0.0006313, 0.0001000,    0,         0
"""


def test_load_asgn_convergence(tmp_path):
    (tmp_path / assignhwy.ASGN_CONV_FILE).write_text(CSV)
    df = assignhwy.load_asgn_convergence("C99", tmp_path, Path("."))
    assert list(df.columns) == assignhwy.ASGN_CONV_COLS
    last = df.groupby("period").tail(1).set_index("period")
    assert last.loc["AM", "rgap"] < last.loc["AM", "rgap_target"]
    assert last.loc["MD", "step"] == 0 and last.loc["MD", "rgap"] > last.loc["MD", "rgap_target"]
    assert (df["calib_run"] == "C99").all() and df["iter"].dtype.kind == "i"


def test_missing_file_is_empty(tmp_path):
    assert assignhwy.load_asgn_convergence("C99", tmp_path, Path(".")).empty


def test_ix_to_person_trips(monkeypatch):
    import pandas as pd
    from report.preprocess import tripgen

    monkeypatch.setattr(tripgen, "ix_veh_occ", lambda repo_root, run: {"C1": 1.5, "C2": 2.0}[run])
    df = pd.DataFrame({
        "calib_run": ["C1", "C1", "C2"], "Purpose": ["IX", "HBW", "IX"],
        "Trips per Household": [0.1, 1.0, 0.1], "Trips per Person": [0.04, 0.4, 0.04],
    })
    out = tripgen.ix_to_person_trips(df, Path("."))
    assert out["Trips per Household"].round(6).tolist() == [0.15, 1.0, 0.2]
    assert out["Trips per Person"].round(6).tolist() == [0.06, 0.4, 0.08]
    assert df["Trips per Household"].tolist() == [0.1, 1.0, 0.1]  # input untouched
