"""resolve_version's dirty-tree rules (src/tdmcalib/submodule.py)."""
import subprocess

import pytest

from tdmcalib.exceptions import VersionResolutionError
from tdmcalib.submodule import resolve_version


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def tdm(tmp_path):
    """A 'remote' repo with tags v1 and v2, and a clone checked out at v1."""
    remote = tmp_path / "remote"
    remote.mkdir()
    _git(remote, "init", "-q")
    _git(remote, "config", "user.email", "t@example.com")
    _git(remote, "config", "user.name", "t")
    (remote / "a.txt").write_text("1")
    _git(remote, "add", "a.txt")
    _git(remote, "commit", "-q", "-m", "one")
    _git(remote, "tag", "v1")
    (remote / "a.txt").write_text("2")
    _git(remote, "commit", "-q", "-am", "two")
    _git(remote, "tag", "v2")
    clone = tmp_path / "tdm"
    _git(tmp_path, "clone", "-q", str(remote), str(clone))
    _git(clone, "checkout", "-q", "v1")
    return clone


def test_clean_checks_out(tdm):
    state = resolve_version(tdm.parent, tdm, "v2")
    assert state.resolved_tag == "v2" and not state.dirty


def test_untracked_only_at_requested_ref_proceeds(tdm):
    (tdm / "iteration_1.txt").write_text("calib")
    state = resolve_version(tdm.parent, tdm, "v1")
    assert state.resolved_tag == "v1" and state.dirty
    assert (tdm / "iteration_1.txt").exists()


def test_untracked_only_other_ref_refuses(tdm):
    (tdm / "iteration_1.txt").write_text("calib")
    with pytest.raises(VersionResolutionError, match="not the commit checked out"):
        resolve_version(tdm.parent, tdm, "v2")


def test_tracked_change_refuses(tdm):
    (tdm / "a.txt").write_text("edited")
    with pytest.raises(VersionResolutionError, match="uncommitted local changes"):
        resolve_version(tdm.parent, tdm, "v1")
