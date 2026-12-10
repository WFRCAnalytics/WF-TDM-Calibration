"""VMT trends for the Air Quality Conformity section (report/aq-vmt-trends.qmd).

Daily model VMT (average weekday, all vehicles) with households, household
population, and jobs, by county and for the region, for:

- the base year (2023) of every calibration run a scenario set is built on,
  plus the latest calibration run; and
- every forecast scenario that finished (scenario YAML `kind: forecast`, with
  its `year`).

Reads each run's or scenario's `_staging/_Summary_SEGID.csv` and
`_staging/SE_File.csv` (gitignored, local) and writes one small committed CSV,
report/data/aq/vmt_trends.csv, so the page renders without the staging files.
Re-run after a new forecast or base run finishes:

    .venv/Scripts/python -m report.preprocess.vmt_trends
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

OUT = Path("report/data/aq/vmt_trends.csv")
COUNTIES = {3: "Box Elder", 57: "Weber", 11: "Davis", 35: "Salt Lake", 49: "Utah"}


def _latest_status(run_info_dir: Path) -> str | None:
    files = sorted(run_info_dir.glob("*.json"))
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8")).get("status")


def _summarize(staging: Path, source: str, kind: str, year: int, base_run: str) -> pd.DataFrame:
    seg = pd.read_csv(staging / "_Summary_SEGID.csv", usecols=["CO_FIPS", "FTCLASS", "DY_VMT"])
    se = pd.read_csv(staging / "SE_File.csv")
    seg["group"] = seg["FTCLASS"].map(lambda f: "Freeway" if f == "Freeway" else "Local" if f == "Local" else "Non-freeway (w/o Local)")
    v = seg.pivot_table(index="CO_FIPS", columns="group", values="DY_VMT", aggfunc="sum", fill_value=0)
    s = se.groupby("CO_FIPS")[["TOTHH", "HHPOP", "ALLEMP"]].sum()
    df = v.join(s, how="outer").fillna(0)
    df.loc[99] = df.sum()
    df = df.reset_index().rename(columns={"index": "CO_FIPS"})
    df["County"] = df["CO_FIPS"].map({**COUNTIES, 99: "Region"})
    df = df[df["County"].notna()]
    out = pd.DataFrame({
        "source": source, "kind": kind, "year": year, "base_run": base_run,
        "County": df["County"],
        "households": df["TOTHH"].round(0), "population": df["HHPOP"].round(0), "jobs": df["ALLEMP"].round(0),
        "vmt_freeway": df.get("Freeway", 0).round(0),
        "vmt_nonfreeway_wo_local": df.get("Non-freeway (w/o Local)", 0).round(0),
        "vmt_local": df.get("Local", 0).round(0),
    })
    out["vmt_total"] = out[["vmt_freeway", "vmt_nonfreeway_wo_local", "vmt_local"]].sum(axis=1)
    return out


def build(repo_root: Path) -> pd.DataFrame:
    import sys
    sys.path.insert(0, str(repo_root / "report"))
    import _validation_scripts as vs

    frames, base_runs = [], []
    # forecast scenarios that finished, and the runs their sets are built on
    for set_dir in sorted((repo_root / "scenario-set-configs").iterdir()):
        set_yaml = set_dir / "set.yaml"
        if not set_yaml.is_file():
            continue
        set_cfg = yaml.safe_load(set_yaml.read_text(encoding="utf-8"))
        for sc_yaml in sorted(set_dir.glob("*.yaml")):
            if sc_yaml.name == "set.yaml":
                continue
            sc_cfg = yaml.safe_load(sc_yaml.read_text(encoding="utf-8"))
            if sc_cfg.get("kind") != "forecast":
                continue
            res = repo_root / "scenarios" / set_dir.name / sc_cfg["scenario_id"]
            staging = res / "_staging"
            if _latest_status(res / "run_info") != "success" or not (staging / "_Summary_SEGID.csv").is_file():
                continue
            frames.append(_summarize(staging, f"{set_dir.name} / {sc_cfg['scenario_id']}", "forecast",
                                     int(sc_cfg["year"]), set_cfg.get("base_run", "")))
            if set_cfg.get("base_run"):
                base_runs.append(set_cfg["base_run"])
    runs = vs.list_available_runs(repo_root)
    if runs:
        base_runs.append(runs[-1])
    for run in dict.fromkeys(base_runs):
        staging = repo_root / "runs" / run / "_staging"
        if (staging / "_Summary_SEGID.csv").is_file():
            frames.append(_summarize(staging, run, "base", 2023, run))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    df = build(root)
    (root / OUT).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(root / OUT, index=False)
    print(f"wrote {OUT}: {len(df)} rows from {df['source'].nunique() if len(df) else 0} sources")
