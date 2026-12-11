"""The calibration target registry (data/targets.yaml): every observed dataset the
calibration and validation compare the model with, and every recorded version of
it.

The calibration site scores every run against the current version of each
dataset. A release's Validation page is scored against the versions in force on
the day the release was tagged: versions_as_of() gives those.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import yaml

REGISTRY = Path("data/targets.yaml")
KINDS = {"added", "changed", "method", "moved", "supporting"}
# kinds that change the target values a check is scored against
VALUE_KINDS = {"added", "changed", "method"}
REPOS = {
    "this": ("WF-TDM-Calibration", "https://github.com/WFRCAnalytics/WF-TDM-Calibration"),
    "docs": ("WF-TDM-Documentation", "https://github.com/WFRCAnalytics/WF-TDM-Documentation"),
    "cv": ("DATA-Commercial-Vehicle-Observed-for-TDM", "https://github.com/WFRCAnalytics/DATA-Commercial-Vehicle-Observed-for-TDM"),
}


def load(repo_root: Path) -> dict:
    """The registry, as data/targets.yaml has it."""
    return yaml.safe_load((Path(repo_root) / REGISTRY).read_text(encoding="utf-8"))


def _date(version_id: str) -> dt.date:
    """'2026-12-10' or '2026-12-10b' -> date."""
    return dt.date.fromisoformat(str(version_id)[:10])


def commit_url(repo: str, commit: str) -> str:
    return f"{REPOS[repo][1]}/commit/{commit}"


def changes(registry: dict) -> list[dict]:
    """Every version of every dataset, newest first: dataset, name, anchor,
    checks, and the version's own fields (id, date, repo, commit, kind, change, why)."""
    out = []
    for key, ds in registry["datasets"].items():
        for v in ds.get("versions", []):
            out.append({"dataset": key, "name": ds["name"], "anchor": ds.get("anchor", ""),
                        "checks": ds.get("checks", []), **v, "date": _date(v["id"])})
    return sorted(out, key=lambda r: (r["date"], str(r["id"])), reverse=True)


def versions_as_of(registry: dict, when: dt.date) -> dict:
    """{dataset: its latest version on or before `when`, or None if it had none yet}."""
    out = {}
    for key, ds in registry["datasets"].items():
        vs = [v for v in ds.get("versions", []) if _date(v["id"]) <= when]
        out[key] = vs[-1] if vs else None
    return out


def last_value_change(registry: dict, check: str, when: dt.date | None = None) -> list[dict]:
    """For a scorecard check, each dataset behind it with its latest version that
    changed target values (added / changed / method), on or before `when` (default: any)."""
    out = []
    for key, ds in registry["datasets"].items():
        if check not in ds.get("checks", []):
            continue
        vs = [v for v in ds.get("versions", [])
              if v["kind"] in VALUE_KINDS and (when is None or _date(v["id"]) <= when)]
        if vs:
            out.append({"dataset": key, "name": ds["name"], **vs[-1], "date": _date(vs[-1]["id"])})
    return out


def changed_since(registry: dict, when: dt.date) -> list[dict]:
    """Versions after `when` that changed target values: what a release tagged on
    `when` was not scored against."""
    return [r for r in changes(registry) if r["date"] > when and r["kind"] in VALUE_KINDS]


def problems(registry: dict, repo_root: Path, tolerance_keys: set[str]) -> list[str]:
    """Consistency checks: valid kinds and repos, ids in date order, checks that
    exist in data/scorecard_tolerances.yaml, files that exist."""
    out = []
    for key, ds in registry["datasets"].items():
        for c in ds.get("checks", []):
            if c not in tolerance_keys:
                out.append(f"{key}: check {c!r} is not in data/scorecard_tolerances.yaml")
        for f in ds.get("files", []):
            if not (Path(repo_root) / f).exists():
                out.append(f"{key}: file {f} does not exist")
        ids = [str(v["id"]) for v in ds.get("versions", [])]
        if ids != sorted(ids):
            out.append(f"{key}: versions are not in date order")
        if len(set(ids)) != len(ids):
            out.append(f"{key}: duplicate version ids")
        for v in ds.get("versions", []):
            try:
                _date(v["id"])
            except ValueError:
                out.append(f"{key} {v['id']}: id is not a YYYY-MM-DD date")
            if v.get("kind") not in KINDS:
                out.append(f"{key} {v['id']}: kind {v.get('kind')!r} is not one of {sorted(KINDS)}")
            if v.get("repo") not in REPOS:
                out.append(f"{key} {v['id']}: repo {v.get('repo')!r} is not one of {sorted(REPOS)}")
            for field in ("commit", "change", "why"):
                if not v.get(field):
                    out.append(f"{key} {v['id']}: no {field}")
    return out
