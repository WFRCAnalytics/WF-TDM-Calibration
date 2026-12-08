"""Two-tier run storage: curated outputs staged locally (gitignored),
reference files promoted for commit, optional raw archive -- see
src/tdmcalib/outputs.py's promote()/archive_staging()/restore_staging()."""

import json

import pytest

from report import _validation_scripts as vs
from tdmcalib import config as cfg
from tdmcalib import outputs as out
from tdmcalib.exceptions import OutputCollectionError


def _staging(tmp_path):
    run_dir = tmp_path / "runs" / "C99"
    staging = run_dir / "_staging"
    staging.mkdir(parents=True)
    for name, text in {
        "mc_constants.csv": "a,b\n1,2\n",
        "_RegionShares_Pk.csv": "x\n1\n",
        "Skm_AM.omx": "big",
        "TLF_Dist.csv": "d\n3\n",
    }.items():
        (staging / name).write_text(text)
    return run_dir, staging


def test_promote_copies_only_matching_files(tmp_path):
    run_dir, staging = _staging(tmp_path)
    entries = out.promote(staging, run_dir, ["mc_*.csv", "*RegionShares_Pk.csv", "TLF_*.csv"], tmp_path, 95)
    promoted = sorted(p.name for p in run_dir.iterdir() if p.is_file())
    assert promoted == ["TLF_Dist.csv", "_RegionShares_Pk.csv", "mc_constants.csv"]
    assert all(e["committed"] for e in entries)
    assert {e["repo_path"] for e in entries} == {f"runs/C99/{n}" for n in promoted}
    assert (staging / "Skm_AM.omx").exists()  # staged copy stays put


def test_mark_staged_never_committed():
    assert out.mark_staged([{"committed": True}]) == [{"committed": False}]


def test_archive_skipped_without_root(tmp_path):
    _, staging = _staging(tmp_path)
    assert out.archive_staging(staging, "", "C99")["status"] == "skipped"


def test_archive_and_restore_round_trip(tmp_path):
    _, staging = _staging(tmp_path)
    archive = tmp_path / "archive"
    archive.mkdir()
    result = out.archive_staging(staging, str(archive), "C99")
    assert result["status"] == "success"
    assert (archive / "C99" / "Skm_AM.omx").read_text() == "big"

    # replaces an earlier copy rather than merging into it
    (staging / "Skm_AM.omx").unlink()
    out.archive_staging(staging, str(archive), "C99")
    assert not (archive / "C99" / "Skm_AM.omx").exists()

    restored = tmp_path / "elsewhere" / "_staging"
    out.restore_staging(restored, str(archive), "C99")
    assert (restored / "mc_constants.csv").read_text() == "a,b\n1,2\n"


def test_restore_without_archive_raises(tmp_path):
    with pytest.raises(OutputCollectionError):
        out.restore_staging(tmp_path / "_staging", "", "C99")
    with pytest.raises(OutputCollectionError):
        out.restore_staging(tmp_path / "_staging", str(tmp_path), "C99")


def test_output_spec_defaults():
    spec = cfg.resolved_output_spec({"outputs": {"max_file_size_mb": 95}}, {})
    assert spec["staging_dir"] == "_staging"
    assert spec["commit"] == []


def test_resolve_run_inputs_prefers_staging(tmp_path):
    run_dir, staging = _staging(tmp_path)
    (run_dir / "run_info").mkdir()
    (run_dir / "run_info" / "20260101-000000-abcd.json").write_text(json.dumps({"status": "success"}))
    assert vs.resolve_run_inputs(tmp_path, "C99") == staging
    for p in staging.iterdir():
        p.unlink()
    staging.rmdir()
    assert vs.resolve_run_inputs(tmp_path, "C99") == run_dir  # pre-staging layout


def test_output_spec_final_assignment_flag():
    framework = {"outputs": {"max_file_size_mb": 95}}
    assert cfg.resolved_output_spec(framework, {})["final_assignment"] is True
    assert cfg.resolved_output_spec(framework, {"outputs": {"final_assignment": False}})["final_assignment"] is False


def test_curation_skips_final_assignment_collectors(tmp_path, monkeypatch):
    """A run that stops after mode choice (outputs.final_assignment: false) never
    runs the collectors that read the final assignment's networks: in a copied
    run folder those are the source run's."""
    from tdmcalib import execution as ex

    called = []
    for name in ("_try_collect_hot_tolls", "_try_collect_ramp_penalties", "_try_collect_true_gap",
                 "_try_collect_fb_tolls"):
        monkeypatch.setattr(ex, name, lambda *a, _n=name, **k: (called.append(_n), ([], None))[1])
    monkeypatch.setattr(ex, "_try_collect_mc_constants", lambda *a, **k: ([], None))
    monkeypatch.setattr(ex.out, "curate", lambda *a, **k: ("success", None, []))
    monkeypatch.setattr(ex.out, "promote", lambda *a, **k: [])
    monkeypatch.setattr(ex.out, "archive_staging", lambda *a, **k: None)
    spec = cfg.resolved_output_spec({"outputs": {"max_file_size_mb": 95}}, {"outputs": {"final_assignment": False}})
    run_dir = tmp_path / "investigations" / "I02-x" / "I02.01"
    ex._curate_two_tier(tmp_path, {}, tmp_path / "tdm", "I02.01", {}, tmp_path / "src", [], spec, run_dir, "success", None)
    assert called == ["_try_collect_fb_tolls"]
