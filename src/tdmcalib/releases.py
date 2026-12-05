"""Verify that a TDM release tag ships a calibration run's calibration.

A run's YAML can declare `release: <TDM tag>` (e.g. C70: v10.0.0-beta.2) --
the one calibration run whose settings that release adopted. Being a git
ancestor of the release only shows the run's TDM *code* was included; most
calibration values live in this repo's general_parameter_overrides, and a
CALIB_MC=1 run's constants only exist in the TDM commit they were saved to.
So this compares values, read via git at the release tag:

- every numeric general_parameter_override of the run (CALIB_MC* excluded --
  a release never ships with the calibration loop on) against the release's
  GeneralParameters.block;
- the run's final mode choice constants (runs/<id>/mc_constants.csv: its
  last calibration iteration, else the coeffs it ran with) against the
  release's MC_Constants_<purpose>_<period>.txt.

SFAC/CFAC and master network aren't compared yet: no release has shipped
them (they start at C72).
"""

import csv
from pathlib import Path

from tdmcalib import mc_constants as mcc

TOL = 1e-6


def _final_constants(mc_csv: Path) -> dict:
    """{(purpose, period): {asc_name: value}} -- last calib_const iteration
    per purpose/period if the run calibrated it, else its coeffs values."""
    rows = list(csv.DictReader(mc_csv.open(encoding="utf-8")))
    out = {}
    for key in {(r["purpose"], r["period"]) for r in rows}:
        mine = [r for r in rows if (r["purpose"], r["period"]) == key]
        calib = [r for r in mine if r["source"] == "calib_const"]
        if calib:
            last = max(int(r["iteration"]) for r in calib)
            mine = [r for r in calib if int(r["iteration"]) == last]
        else:
            mine = [r for r in mine if r["source"] == "coeffs"]
        out[key] = {r["asc_name"]: float(r["asc_value"]) for r in mine}
    return out


def compare(tdm_path: Path, general_parameters_path: str, tag: str,
            overrides: dict, run_dir: Path) -> dict:
    """Returns {"parameters": {...}, "mc_constants": {...}, "ok": bool}.
    Each section has "status" (match / mismatch / skipped), "checked",
    and "differences" (human-readable strings)."""
    read = mcc.git_reader(tdm_path, tag)

    gp_text = read(general_parameters_path)
    if gp_text is None:
        raise ValueError(f"{general_parameters_path} not found at TDM {tag}")
    released = mcc.parse_assignments(gp_text)
    numeric = {k: float(v) for k, v in (overrides or {}).items()
               if isinstance(v, (int, float)) and not isinstance(v, bool) and not k.startswith("CALIB_MC")}
    diffs = []
    for k, v in sorted(numeric.items()):
        rel = released.get(k)
        if rel is None:
            diffs.append(f"{k}: run {v:g}, release has no such parameter")
        elif abs(rel - v) > TOL:
            diffs.append(f"{k}: run {v:g}, release {rel:g}")
    params = {"status": "skipped" if not numeric else ("mismatch" if diffs else "match"),
              "checked": len(numeric), "differences": diffs}

    mc_csv = run_dir / mcc.OUT_CONSTANTS
    if not mc_csv.is_file():
        mc = {"status": "skipped", "checked": 0,
              "differences": [f"no {mcc.OUT_CONSTANTS} for this run (see `tdmcalib collect-mc-constants`)"]}
    else:
        run_consts = _final_constants(mc_csv)
        diffs, checked = [], 0
        for (purpose, period), consts in sorted(run_consts.items()):
            text = read(f"{mcc.COEFFS_REL}/MC_Constants_{purpose}_{period}.txt")
            if text is None:
                diffs.append(f"{purpose} {period}: release has no MC_Constants file")
                continue
            rel = mcc.parse_assignments(text)
            for name in sorted(set(consts) | set(rel)):
                checked += 1
                a, b = consts.get(name), rel.get(name)
                if a is None or b is None or abs(a - b) > TOL:
                    diffs.append(f"{purpose} {period} {name}: run {a if a is not None else '-'}, "
                                 f"release {b if b is not None else '-'}")
        mc = {"status": "mismatch" if diffs else "match", "checked": checked, "differences": diffs}

    ok = "mismatch" not in (params["status"], mc["status"]) and "match" in (params["status"], mc["status"])
    return {"parameters": params, "mc_constants": mc, "ok": ok}
