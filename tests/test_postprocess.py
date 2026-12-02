"""tdmcalib.postprocess.build_report_cache()/render_validation() -- the
automatic per-run report caching + quarto render after a successful run,
replacing the old preprocess toggle. Mocks shutil.which/subprocess.run
rather than requiring a real Quarto install or report/preprocess/ run."""
import subprocess

from tdmcalib import postprocess as pp


def test_build_report_cache_success(repo_root, monkeypatch):
    def fake_run(command, cwd, capture_output, text, timeout):
        assert command[:3] == [pp.sys.executable, "-m", "report.preprocess.build_cache"]
        assert command[-2:] == ["--run", "C50"]
        assert cwd == str(repo_root)
        return subprocess.CompletedProcess(command, returncode=0, stdout="[OK  ] modeled_tripgen: ok\n", stderr="")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    result = pp.build_report_cache(repo_root, "C50")
    assert result["status"] == "success"


def test_build_report_cache_failed_on_nonzero_exit(repo_root, monkeypatch):
    def fake_run(command, cwd, capture_output, text, timeout):
        return subprocess.CompletedProcess(command, returncode=1, stdout="[FAIL] modeled_tripgen: failed: boom\n", stderr="")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    result = pp.build_report_cache(repo_root, "C50")
    assert result["status"] == "failed"
    assert "exited 1" in result["reason"]
    assert "boom" in result["stdout_tail"]


def test_build_report_cache_failed_on_timeout(repo_root, monkeypatch):
    def fake_run(command, cwd, capture_output, text, timeout):
        raise subprocess.TimeoutExpired(cmd=command, timeout=timeout)

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    result = pp.build_report_cache(repo_root, "C50")
    assert result["status"] == "failed"
    assert "timed out after 1800s" in result["reason"]


def test_render_validation_skipped_when_not_configured(repo_root):
    framework = {}  # no "postprocess" key at all
    result = pp.render_validation(repo_root, framework)
    assert result["status"] == "skipped"


def test_render_validation_skipped_when_disabled(repo_root):
    framework = {"postprocess": {"render_validation": False}}
    result = pp.render_validation(repo_root, framework)
    assert result["status"] == "skipped"


def test_render_validation_failed_when_quarto_not_on_path(repo_root, monkeypatch):
    monkeypatch.setattr(pp.shutil, "which", lambda exe: None)
    framework = {"postprocess": {"render_validation": True, "quarto_exe": "quarto"}}
    result = pp.render_validation(repo_root, framework)
    assert result["status"] == "failed"
    assert "not found on PATH" in result["reason"]


def test_render_validation_success(repo_root, monkeypatch):
    monkeypatch.setattr(pp.shutil, "which", lambda exe: "/usr/bin/quarto")

    def fake_run(command, cwd, capture_output, text, timeout):
        assert command[:2] == ["quarto", "render"]
        assert cwd == str(repo_root)
        return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"render_validation": True}}
    result = pp.render_validation(repo_root, framework)
    assert result["status"] == "success"


def test_render_validation_failed_on_nonzero_exit(repo_root, monkeypatch):
    monkeypatch.setattr(pp.shutil, "which", lambda exe: "/usr/bin/quarto")

    def fake_run(command, cwd, capture_output, text, timeout):
        return subprocess.CompletedProcess(command, returncode=1, stdout="", stderr="boom")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"render_validation": True}}
    result = pp.render_validation(repo_root, framework)
    assert result["status"] == "failed"
    assert "exited 1" in result["reason"]
    assert "boom" in result["stderr_tail"]


def test_render_validation_failed_on_timeout(repo_root, monkeypatch):
    monkeypatch.setattr(pp.shutil, "which", lambda exe: "/usr/bin/quarto")

    def fake_run(command, cwd, capture_output, text, timeout):
        raise subprocess.TimeoutExpired(cmd=command, timeout=timeout)

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"render_validation": True, "timeout_seconds": 5}}
    result = pp.render_validation(repo_root, framework)
    assert result["status"] == "failed"
    assert "timed out after 5s" in result["reason"]


def _make_publish_dirs(repo_root):
    """publish_to_git() skips a group whose paths don't exist on disk --
    create the ones a real run would have produced, no real git repo needed
    since subprocess.run is mocked."""
    (repo_root / "tdm").mkdir(exist_ok=True)
    (repo_root / "calib-set-configs" / "C50.yaml").write_text("calib_run_id: C50\n")
    (repo_root / "runs" / "C50").mkdir(parents=True)
    (repo_root / "docs").mkdir()
    (repo_root / "report" / "_pictures").mkdir(parents=True)


def test_publish_to_git_skipped_when_not_configured(repo_root):
    result = pp.publish_to_git(repo_root, "C50", framework={})
    assert result["status"] == "skipped"


def test_publish_to_git_skipped_when_disabled(repo_root):
    framework = {"postprocess": {"git_publish": False}}
    result = pp.publish_to_git(repo_root, "C50", framework)
    assert result["status"] == "skipped"


def test_publish_to_git_skips_groups_with_no_dirty_paths(repo_root, monkeypatch):
    _make_publish_dirs(repo_root)

    def fake_run(command, cwd, capture_output, text):
        assert command[0] == "git"
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    result = pp.publish_to_git(repo_root, "C50", framework)
    assert result["status"] == "skipped"
    assert result["reason"] == "nothing to commit"


def test_publish_to_git_skips_groups_whose_paths_do_not_exist(repo_root, monkeypatch):
    # repo_root already has a tdm/ dir (conftest's fixture). No docs/ or
    # report/_pictures/ on disk, though -- that group must never reach `git
    # status` at all.
    (repo_root / "calib-set-configs" / "C50.yaml").write_text("calib_run_id: C50\n")
    (repo_root / "runs" / "C50").mkdir(parents=True)

    seen = []

    def fake_run(command, cwd, capture_output, text):
        seen.append(command)
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    pp.publish_to_git(repo_root, "C50", framework)
    assert len(seen) == 2
    assert not any("docs" in c or "report/_pictures" in c for c in seen)


def test_publish_to_git_success_commits_each_dirty_group_and_pushes(repo_root, monkeypatch):
    _make_publish_dirs(repo_root)
    calls = []

    def fake_run(command, cwd, capture_output, text, timeout=None):
        calls.append(command)
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout=" M dummy\n", stderr="")
        if command[1] in ("add", "commit"):
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        if command[1] == "push":
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    result = pp.publish_to_git(repo_root, "C50", framework)

    assert result["status"] == "success"
    assert len(result["committed"]) == 3
    assert any("Record tdm submodule pointer for C50" in m for m in result["committed"])
    assert any("Add C50 calibration run outputs" in m for m in result["committed"])
    assert any("Re-render reports with C50" in m for m in result["committed"])
    assert calls[-1][1] == "push"


def test_publish_to_git_failed_on_commit_error_stops_further_groups(repo_root, monkeypatch):
    _make_publish_dirs(repo_root)

    def fake_run(command, cwd, capture_output, text, timeout=None):
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout=" M dummy\n", stderr="")
        if command[1] == "add":
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        if command[1] == "commit":
            return subprocess.CompletedProcess(command, returncode=1, stdout="", stderr="nothing to commit boom")
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    result = pp.publish_to_git(repo_root, "C50", framework)
    assert result["status"] == "failed"
    assert "git commit failed" in result["reason"]
    assert result["committed"] == []


def test_publish_to_git_failed_on_push_error(repo_root, monkeypatch):
    _make_publish_dirs(repo_root)

    def fake_run(command, cwd, capture_output, text, timeout=None):
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout=" M dummy\n", stderr="")
        if command[1] in ("add", "commit"):
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        if command[1] == "push":
            return subprocess.CompletedProcess(command, returncode=1, stdout="", stderr="RPC failed")
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    result = pp.publish_to_git(repo_root, "C50", framework)
    assert result["status"] == "failed"
    assert "git push failed" in result["reason"]
    assert len(result["committed"]) == 3


def test_publish_to_git_skips_docs_group_when_render_failed(repo_root, monkeypatch):
    # quarto render failing (e.g. a stale preview server locking docs/) must
    # never let a broken/partial docs/ reach origin -- the tdm pointer and
    # runs+calib-set-configs groups are unaffected and still publish normally.
    _make_publish_dirs(repo_root)
    calls = []

    def fake_run(command, cwd, capture_output, text, timeout=None):
        calls.append(command)
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout=" M dummy\n", stderr="")
        if command[1] in ("add", "commit", "push"):
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    result = pp.publish_to_git(repo_root, "C50", framework, render_status="failed")

    assert result["status"] == "success"
    assert len(result["committed"]) == 2
    assert not any("Re-render reports with C50" in m for m in result["committed"])
    assert "render_validation failed" in result["reason"]
    assert not any("docs" in c or "report/_pictures" in c for c in calls)


def test_publish_to_git_failed_on_push_timeout(repo_root, monkeypatch):
    _make_publish_dirs(repo_root)

    def fake_run(command, cwd, capture_output, text, timeout=None):
        if command[1] == "status":
            return subprocess.CompletedProcess(command, returncode=0, stdout=" M dummy\n", stderr="")
        if command[1] in ("add", "commit"):
            return subprocess.CompletedProcess(command, returncode=0, stdout="", stderr="")
        if command[1] == "push":
            raise subprocess.TimeoutExpired(cmd=command, timeout=timeout)
        raise AssertionError(f"unexpected git call: {command}")

    monkeypatch.setattr(pp.subprocess, "run", fake_run)
    framework = {"postprocess": {"git_publish": True}}
    result = pp.publish_to_git(repo_root, "C50", framework)
    assert result["status"] == "failed"
    assert "git push timed out" in result["reason"]
