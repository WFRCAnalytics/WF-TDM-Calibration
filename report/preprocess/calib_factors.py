"""Effective calibration factor values for every calibration run --
report/calibration-factors.qmd renders them.

A run's factor is its `general_parameter_overrides` value when its YAML sets
one, else the default in effect for that run: the TDM's
GeneralParameters.block at the commit the run used (read via git, like
`tdmcalib check-release` reads a release tag), or, for parameters only
custom-tdm-scripts/ read, the repo's CustomGeneralParameters.block.

build(repo_root, runs) -> DataFrame, one row per run x parameter:
  calib_run, family, family_order, param, value, default, source
  ("override" / "TDM default" / "custom default"), comment (the YAML line's
  own comment, for overrides), prev_run, prev_value, changed (value differs
  from the previous run in `runs`), varies (value not the same in every run).
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdmcalib import mc_constants as mcc
from tdmcalib import metadata as md

FRAMEWORK_YAML = Path("config/framework.yaml")
CONFIG_DIR = Path("calib-set-configs")

# (family, regex on the parameter name) -- first match wins
FAMILIES = [
    ("Trip generation: productions", r"^calibFac_tg_prod_"),
    ("Trip generation: attractions", r"^calibFac_tg_attr_"),
    ("Trip generation: college special generators", r"^calibFac_tg_saz_"),
    ("Trip generation: telecommute", r"^calibFac_tg_telecom"),
    ("Commercial vehicle trip generation (by county)", r"^calibFac_(LT|MD|HV)_"),
    ("External stations", r"^calibFac_Ext_"),
    ("Network: free-flow speed", r"^calibFac_ff_spd_"),
    ("Network: capacity", r"^calibFac_cap_"),
    ("Time of day", r"^calibFac_timeofday_"),
    ("Mode choice", r"^calibFac_mc_"),
    ("Assignment: truck route costs and ramp penalties", r"(TruckCostFac|RampTruckPenAdd|^RampPenWeight)"),
    ("Network: one-way street adjustments", r"^OneWayBump_"),
    ("Other calibration factors", r"^calibFac_"),
    ("Other overridden parameters", r"."),
]
# Calibration-loop settings (CALIB_MC on/off, tolerances, iteration counts)
# say how a run calibrated, not what it calibrated to -- the Run Log covers them.
LOOP_SETTING = re.compile(r"^(CALIB_|NUM_CALIB_)")


def family(param: str):
    for i, (name, pattern) in enumerate(FAMILIES):
        if re.search(pattern, param):
            return name, i
    return FAMILIES[-1][0], len(FAMILIES) - 1


def _numeric(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return None


def overrides_with_comments(yaml_path: Path):
    """({param: value}, {param: inline comment}) from a run YAML's
    general_parameter_overrides. Comments come from the raw text, since
    yaml.safe_load drops them."""
    text = yaml_path.read_text(encoding="utf-8")
    cfg = yaml.safe_load(text) or {}
    over = cfg.get("general_parameter_overrides") or {}
    comments, inside, block = {}, False, []
    for line in text.splitlines():
        if re.match(r"^general_parameter_overrides\s*:", line):
            inside = True
            continue
        if not inside:
            continue
        if re.match(r"^\S", line):
            break
        if not line.strip():
            block = []  # a blank line ends a comment paragraph
            continue
        c = re.match(r"^\s+#\s?(.*)$", line)
        if c:
            block.append(c.group(1).strip())
            continue
        m = re.match(r"^\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([^#]*)(?:#\s*(.+))?$", line)
        if m:
            # its own inline comment, else the comment paragraph above it
            comments[m.group(1)] = (m.group(3) or " ".join(block)).strip()
    return over, comments


def build(repo_root: Path, runs: list) -> pd.DataFrame:
    framework = yaml.safe_load((repo_root / FRAMEWORK_YAML).read_text(encoding="utf-8"))
    gp_path = framework["general_parameters_path"]
    custom = {}
    if framework.get("custom_general_parameters_path"):
        cp = repo_root / framework["custom_general_parameters_path"]
        if cp.is_file():
            custom = mcc.parse_assignments(cp.read_text(encoding="utf-8"))

    tdm_defaults = {}  # commit -> {param: value}

    def defaults_at(commit):
        if commit not in tdm_defaults:
            text = mcc.git_reader(repo_root / "tdm", commit)(gp_path) if commit else None
            tdm_defaults[commit] = mcc.parse_assignments(text) if text else {}
        return tdm_defaults[commit]

    per_run = {}
    for run in runs:
        yp = repo_root / CONFIG_DIR / f"{run}.yaml"
        over, comments = overrides_with_comments(yp) if yp.is_file() else ({}, {})
        per_run[run] = (defaults_at(md.source_commit(repo_root, run)), over, comments)

    # every calibFac_* any run's defaults or overrides know, plus any other
    # numeric parameter some run overrode (calibration-loop settings excluded)
    params = set(custom)
    for defaults, over, _ in per_run.values():
        params |= {k for k in defaults if k.startswith("calibFac_")}
        params |= {k for k, v in over.items() if _numeric(v) is not None}
    params = sorted(p for p in params if not LOOP_SETTING.match(p))

    rows = []
    for run in runs:
        defaults, over, comments = per_run[run]
        for p in params:
            o = _numeric(over.get(p)) if p in over else None
            if p in defaults:
                default, dsource = defaults[p], "TDM default"
            elif p in custom:
                default, dsource = custom[p], "custom default"
            else:
                default, dsource = np.nan, None
            value, source = (o, "override") if o is not None else (default, dsource)
            fam, order = family(p)
            rows.append({"calib_run": run, "family": fam, "family_order": order, "param": p,
                         "value": value, "default": default, "source": source or "",
                         "comment": comments.get(p, "") if o is not None else ""})
    df = pd.DataFrame(rows)
    if df.empty:
        return df.assign(prev_run=None, prev_value=np.nan, changed=False, varies=False)

    rank = {r: i for i, r in enumerate(runs)}
    df = df.assign(_rank=df["calib_run"].map(rank)).sort_values(["param", "_rank"])
    g = df.groupby("param", sort=False)
    df["prev_run"] = g["calib_run"].shift()
    df["prev_value"] = g["value"].shift()
    both = df["value"].notna() & df["prev_value"].notna()
    df["changed"] = both & ~np.isclose(df["value"].fillna(0), df["prev_value"].fillna(0), rtol=0, atol=1e-9)
    df["changed"] |= df["prev_run"].notna() & (df["value"].isna() != df["prev_value"].isna())
    df["varies"] = g["value"].transform(lambda s: s.dropna().round(9).nunique() > 1)
    return df.drop(columns="_rank").sort_values(["family_order", "param", "calib_run"]).reset_index(drop=True)
