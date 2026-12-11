"""Freeze a release's validation (Practice Guide 3.5: a fixed snapshot per version).

releases/<tag>/freeze.yaml is the input, written by hand when a release is
adopted:

    release: v10.0.0-beta.2
    run: C70
    mode: rescore            # rescore | reference
    as_of: 2026-09-01        # optional; default: the tag's date in tdm/
    retroactive: true        # the snapshot is made after the release
    notes: >-                # shown on the page, as written
      ...
    method_changes:          # optional: what became of each code change since
      "2026-11-11": undone by the year-override substitution   #   the as-of date
    substitutions:           # tag-date fixes the registry's files can't make by
      - path: data/ccs_year_overrides.csv     #   themselves (a file that didn't
        use: header-only                      #   exist then, which the code now
        why: ...                              #   needs): header-only | <path> (a
      - path: report/data/.../V10b_Univ.shp   #   file at the as-of commit)
        use: report/data/.../V10b.shp
        why: ...
    reference:               # mode: reference only -- where the release's own
      repo: docs             #   report lives (a release before this repo)
      commit: 5d5317b6
      path: _site/v10x/v1000/validation/qmd-C33/
      pages: [0-hhdisag-autoown.html, ...]

freeze() writes, beside it, the snapshot the Validation page reads and nothing
else changes afterward: manifest.yaml (provenance, the target versions in
force, what was restored and what could not be), scorecard.csv (the run's
checks scored against those targets), and tolerances.yaml (the limits used).

mode: rescore builds a temporary git worktree of the current commit (current
code, so the snapshot is made with the same comparison code as the site),
restores every registered target file to its version on the as-of date, applies
the substitutions, and runs the scorecard there for the adopted run. Code
changes to how a target is computed ("method" versions after the as-of date)
are not undone; the manifest lists them.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from tdmcalib import targets

RELEASES_DIR = Path("releases")
BQ_FUNCTIONS = Path("../Resources/2-Python/global-functions")  # beside the repo, as the report uses it


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def load_freeze(repo_root: Path, tag: str) -> dict:
    p = Path(repo_root) / RELEASES_DIR / tag / "freeze.yaml"
    if not p.exists():
        raise FileNotFoundError(f"{p} not found: write the release's freeze.yaml first")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def tag_date(tdm_path: Path, tag: str) -> dt.date:
    return dt.date.fromisoformat(_git(tdm_path, "log", "-1", "--format=%ad", "--date=short", tag))


def _commit_as_of(repo_root: Path, when: dt.date) -> str:
    """This repo's last commit on main on or before `when` (end of day)."""
    return _git(repo_root, "rev-list", "-1", f"--before={when.isoformat()} 23:59:59", "HEAD")


def _registered_paths(registry: dict) -> list[str]:
    return sorted({f.rstrip("/") for ds in registry["datasets"].values() for f in ds.get("files", [])})


def _files_under(repo: Path, rev: str, path: str) -> set[str]:
    out = _git(repo, "ls-tree", "-r", "--name-only", rev, "--", path)
    return set(out.splitlines()) if out else set()


def _restore(wt: Path, as_of_commit: str, registry: dict) -> dict:
    """Put every registered file back to its as-of version in the worktree.
    Returns restored (changed since), absent_then (exist now, not then), unchanged counts."""
    paths = _registered_paths(registry)
    then = _files_under_all(wt, as_of_commit, paths)
    now = _files_under_all(wt, "HEAD", paths)
    absent_then = sorted(now - then)
    # files that exist then and differ now (or are gone now), in one diff
    diff = _git(wt, "diff", "--name-only", "--no-renames", as_of_commit, "HEAD", "--", *paths)
    restored = sorted(f for f in diff.splitlines() if f in then)
    for i in range(0, len(restored), 100):
        _git(wt, "checkout", as_of_commit, "--", *restored[i:i + 100])
    return {"restored": restored, "absent_then": absent_then, "unchanged": len(then) - len(restored)}


def _files_under_all(repo: Path, rev: str, paths: list[str]) -> set[str]:
    out = _git(repo, "ls-tree", "-r", "--name-only", rev, "--", *paths)
    return set(out.splitlines()) if out else set()


def _substitute(wt: Path, as_of_commit: str, subs: list[dict]) -> list[dict]:
    done = []
    for s in subs or []:
        dest = wt / s["path"]
        if s["use"] == "header-only":
            header = dest.read_text(encoding="utf-8").splitlines()[0]
            dest.write_text(header + "\n", encoding="utf-8")
        else:
            src = Path(s["use"])
            # a shapefile's companions travel with it
            stems = [src] if src.suffix != ".shp" else [src.with_suffix(x) for x in (".shp", ".shx", ".dbf", ".prj", ".cpg")]
            for sp in stems:
                dp = dest.with_suffix(sp.suffix) if src.suffix == ".shp" else dest
                try:
                    blob = subprocess.run(["git", "-C", str(wt), "show", f"{as_of_commit}:{sp.as_posix()}"],
                                          capture_output=True, check=True).stdout
                except subprocess.CalledProcessError:
                    continue
                dp.write_bytes(blob)
        done.append({"path": s["path"], "use": s["use"], "why": " ".join(str(s.get("why", "")).split())})
    return done


def _link_tdm(repo_root: Path, wt: Path) -> None:
    """The worktree has no tdm/ submodule checkout; the scorecard reads TDM files
    (GeneralParameters.block at each run's commit) through it. Link the real one,
    read-only in use."""
    link = wt / "tdm"
    if link.exists():
        shutil.rmtree(link, ignore_errors=True)
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(repo_root / "tdm")], capture_output=True, check=True)
    else:
        link.symlink_to(repo_root / "tdm", target_is_directory=True)


def _copy_local_only(repo_root: Path, wt: Path, registry: dict) -> list[str]:
    """Registered files kept out of git (local_only in data/targets.yaml, e.g. the
    HTS linked trips), copied from this checkout: not versioned, so used as they are."""
    out = []
    for ds in registry["datasets"].values():
        for f in ds.get("local_only", []):
            src = repo_root / f
            if src.exists() and not (wt / f).exists():
                (wt / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, wt / f)
                out.append(f)
    return out


_SCORE_SCRIPT = r"""
import json, sys
from pathlib import Path
wt, run, bq_dir, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
sys.path.insert(0, str(wt)); sys.path.insert(0, str(wt / "report"))
from report.preprocess import scorecard as sc
try:
    sys.path.insert(0, bq_dir)
    import BigQuery
    client = BigQuery.getBigQueryClient_Confidential2023UtahHTS()
except Exception:
    client = None
df, notes = sc.build(wt, client)
df = df[df["calib_run"] == run]
df.to_csv(out, index=False)
(out.with_suffix(".notes.json")).write_text(json.dumps({"notes": notes, "trip_rates": client is not None}), encoding="utf-8")
"""


def _score(wt: Path, run: str, bq_dir: Path, out_csv: Path) -> dict:
    script = out_csv.with_suffix(".py")
    script.write_text(_SCORE_SCRIPT, encoding="utf-8")
    subprocess.run([sys.executable, str(script), str(wt), run, str(bq_dir), str(out_csv)], check=True, cwd=wt / "report")
    script.unlink()
    meta = out_csv.with_suffix(".notes.json")
    info = json.loads(meta.read_text(encoding="utf-8"))
    meta.unlink()
    return info


def freeze(repo_root: Path, tag: str, tdm_path: Path, *, force: bool = False) -> Path:
    repo_root = Path(repo_root).resolve()
    out_dir = repo_root / RELEASES_DIR / tag
    fz = load_freeze(repo_root, tag)
    manifest_path = out_dir / "manifest.yaml"
    if manifest_path.exists() and not force:
        raise FileExistsError(f"{manifest_path} exists: a release snapshot is not remade (Practice Guide 3.5); "
                              "record a correction as errata, or pass --force for a snapshot never published")
    as_of = fz.get("as_of")
    as_of = dt.date.fromisoformat(str(as_of)) if as_of else tag_date(tdm_path, tag)
    registry = targets.load(repo_root)
    in_force = {k: (v["id"] if v else None) for k, v in targets.versions_as_of(registry, as_of).items()}
    manifest = {
        "release": tag, "run": fz["run"], "mode": fz.get("mode", "rescore"),
        "retroactive": bool(fz.get("retroactive", False)),
        "as_of": as_of.isoformat(),
        "tdm_tag_commit": _try(lambda: _git(tdm_path, "rev-parse", "--short", tag)),
        "frozen": dt.date.today().isoformat(),
        "calibration_repo_commit": _git(repo_root, "rev-parse", "--short", "HEAD"),
        "targets_in_force": in_force,
        # code changes since the as-of date to how targets are computed; freeze.yaml's
        # method_changes says what became of each in this snapshot (default: kept,
        # since the snapshot uses today's comparison code)
        "method_changes_since": [
            {"dataset": r["dataset"], "id": r["id"], "change": " ".join(str(r["change"]).split()),
             "in_snapshot": " ".join(str((fz.get("method_changes") or {}).get(str(r["id"]), "kept")).split())}
            for r in reversed(targets.changed_since(registry, as_of)) if r["kind"] == "method"],
        "notes": " ".join(str(fz.get("notes", "")).split()),
    }
    if manifest["mode"] == "reference":
        manifest["reference"] = fz["reference"]
    else:
        as_of_commit = _commit_as_of(repo_root, as_of)
        manifest["as_of_commit"] = _git(repo_root, "rev-parse", "--short", as_of_commit)
        tmp = Path(tempfile.mkdtemp(prefix="tdmcalib-freeze-"))
        wt = tmp / "wt"
        try:
            _git(repo_root, "worktree", "add", "--detach", "--no-checkout", str(wt), "HEAD")
            _git(wt, "sparse-checkout", "set", "--no-cone", "/*", "!/docs/", "!/tdm/")
            _git(wt, "checkout")
            _link_tdm(repo_root, wt)
            manifest["local_files_copied"] = _copy_local_only(repo_root, wt, registry)
            manifest["restore"] = _restore(wt, as_of_commit, registry)
            manifest["substitutions"] = _substitute(wt, as_of_commit, fz.get("substitutions"))
            subbed = {Path(x["path"]).with_suffix("").as_posix() for x in manifest["substitutions"]}
            manifest["restore"]["absent_then"] = [f for f in manifest["restore"]["absent_then"]
                                                  if Path(f).with_suffix("").as_posix() not in subbed]
            out_dir.mkdir(parents=True, exist_ok=True)
            info = _score(wt, fz["run"], (repo_root / BQ_FUNCTIONS).resolve(), out_dir / "scorecard.csv")
            manifest["trip_rates_scored"] = info["trip_rates"]
            manifest["scorecard_notes"] = info["notes"]
            shutil.copy(wt / "data/scorecard_tolerances.yaml", out_dir / "tolerances.yaml")
        finally:
            if (wt / "tdm").exists():  # the junction, not the submodule: remove the link only
                if sys.platform == "win32":
                    subprocess.run(["cmd", "/c", "rmdir", str(wt / "tdm")], capture_output=True)
                else:
                    (wt / "tdm").unlink()
            if (wt / "tdm").exists():
                # never delete the worktree while the link stands: it would reach the real tdm/
                raise RuntimeError(f"could not remove the tdm link in {wt}; remove it by hand "
                                   f"(rmdir, not a recursive delete), then `git worktree remove {wt}`")
            subprocess.run(["git", "-C", str(repo_root), "worktree", "remove", "--force", str(wt)], capture_output=True)
            shutil.rmtree(tmp, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
    return out_dir


def _try(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None
