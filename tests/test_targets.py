"""data/targets.yaml, the calibration target registry (src/tdmcalib/targets.py)."""

import datetime as dt
from pathlib import Path

import yaml

from tdmcalib import targets

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_registry_is_consistent():
    tol = yaml.safe_load((REPO_ROOT / "data/scorecard_tolerances.yaml").read_text(encoding="utf-8"))
    assert targets.problems(targets.load(REPO_ROOT), REPO_ROOT, set(tol)) == []


SAMPLE = {"datasets": {
    "a": {"name": "A", "checks": ["x"], "versions": [
        {"id": "2026-01-01", "repo": "this", "commit": "1", "kind": "added", "change": "c", "why": "w"},
        {"id": "2026-02-01", "repo": "this", "commit": "2", "kind": "moved", "change": "c", "why": "w"},
        {"id": "2026-03-01", "repo": "this", "commit": "3", "kind": "changed", "change": "c", "why": "w"}]},
    "b": {"name": "B", "checks": ["y"], "versions": [
        {"id": "2026-06-01", "repo": "docs", "commit": "4", "kind": "added", "change": "c", "why": "w"}]},
}}


def test_versions_as_of():
    v = targets.versions_as_of(SAMPLE, dt.date(2026, 2, 15))
    assert v["a"]["id"] == "2026-02-01"
    assert v["b"] is None


def test_last_value_change_skips_moves():
    r = targets.last_value_change(SAMPLE, "x", dt.date(2026, 2, 15))
    assert [x["id"] for x in r] == ["2026-01-01"]
    assert targets.last_value_change(SAMPLE, "x")[0]["id"] == "2026-03-01"


def test_changed_since():
    assert [r["id"] for r in targets.changed_since(SAMPLE, dt.date(2026, 2, 1))] == ["2026-06-01", "2026-03-01"]


def test_problems_flags_bad_entries(tmp_path):
    bad = {"datasets": {"a": {"name": "A", "checks": ["nope"], "files": ["missing.csv"], "versions": [
        {"id": "2026-02-01", "repo": "elsewhere", "commit": "1", "kind": "guess", "change": "c", "why": ""},
        {"id": "2026-01-01", "repo": "this", "commit": "2", "kind": "added", "change": "c", "why": "w"}]}}}
    p = targets.problems(bad, tmp_path, {"x"})
    assert any("nope" in s for s in p)
    assert any("missing.csv" in s for s in p)
    assert any("date order" in s for s in p)
    assert any("kind" in s for s in p)
    assert any("repo" in s for s in p)
    assert any("no why" in s for s in p)
