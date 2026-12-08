"""Shared path resolution. The CLI can be invoked from anywhere inside the
repo; these helpers find the repo root by looking for config/framework.yaml,
rather than assuming the current working directory is the root.

Two kinds of run share one pipeline, told apart by ID:

  calibration run  C##  calib-set-configs/C##.yaml
                        -> runs/C##/
  investigation    I##.##  investigation-configs/I##-<topic>/I##.##.yaml
                           -> investigations/I##-<topic>/I##.##/

An investigation runs, curates and records exactly like a calibration run,
but its results live outside runs/, so the calibration report (which lists
runs/) never shows it. Investigations are grouped by topic (one question,
several runs, one report/investigations/I##-<topic>.qmd). Each topic folder
starts with its series (I01-final-assignment); its runs are the series then
a two-digit run number, so IDs sort as text: I01.01, I01.02, ... An ID's
series alone finds its topic folder. I01.01-I01.04 were C96-C99 until
2026-12-07, then I01-I04 until 2026-12-08; each moved run_info record keeps
its first ID in `renamed_from` and the I## one in `renumbered_from`."""

import re
from pathlib import Path

from tdmcalib.exceptions import tdmcalibError

CALIB_CONFIG_DIR = "calib-set-configs"
CALIB_RESULTS_DIR = "runs"
INVESTIGATION_CONFIG_DIR = "investigation-configs"
INVESTIGATION_RESULTS_DIR = "investigations"

_INVESTIGATION_ID = re.compile(r"^(I[0-9]{2})\.([0-9]{2})$")
_TOPIC_DIR = re.compile(r"^(I[0-9]{2})-[a-z0-9][a-z0-9-]*$")


def topic_series(topic_dir_name: str):
    """The series a topic folder name starts with (I01-final-assignment ->
    I01), or None if the name isn't I##-<lowercase-words>."""
    m = _TOPIC_DIR.match(topic_dir_name or "")
    return m.group(1) if m else None


def find_repo_root(start: Path = None) -> Path:
    start = Path(start or Path.cwd()).resolve()
    for candidate in [start, *start.parents]:
        if (candidate / "config" / "framework.yaml").is_file():
            return candidate
    raise tdmcalibError(
        f"Could not find a tdmcalib repo root above {start} (looked for config/framework.yaml)."
    )


def is_investigation(run_id: str) -> bool:
    return bool(run_id) and bool(_INVESTIGATION_ID.match(run_id))


def investigation_series(run_id: str) -> str:
    """The topic series an investigation ID belongs to: I01.03 -> I01."""
    m = _INVESTIGATION_ID.match(run_id or "")
    if not m:
        raise tdmcalibError(f"'{run_id}' is not an investigation ID (I##.##, e.g. I01.03).")
    return m.group(1)


def investigation_topic(repo_root: Path, run_id: str) -> str:
    """The topic folder holding investigation run_id: the folder named for its
    series (I01.03 -> I01-<topic>), in investigation-configs/ or, failing
    that, investigations/."""
    repo_root = Path(repo_root)
    series = investigation_series(run_id)
    hits = set()
    for base in (INVESTIGATION_CONFIG_DIR, INVESTIGATION_RESULTS_DIR):
        hits |= {p.name for p in (repo_root / base).glob(f"{series}-*")
                 if p.is_dir() and topic_series(p.name) == series}
    if not hits:
        raise tdmcalibError(
            f"No investigation topic for '{run_id}' (expected {INVESTIGATION_CONFIG_DIR}/{series}-<topic>/)."
        )
    if len(hits) > 1:
        raise tdmcalibError(f"Series {series} names more than one topic folder: {sorted(hits)}.")
    return hits.pop()


def calibration_runs_dir(repo_root: Path, calib_run_id: str = None) -> Path:
    """The config folder for calib_run_id: investigation-configs/<topic>/ for
    an investigation ID, calib-set-configs/ otherwise (and with no ID)."""
    repo_root = Path(repo_root)
    if is_investigation(calib_run_id):
        return repo_root / INVESTIGATION_CONFIG_DIR / investigation_topic(repo_root, calib_run_id)
    return repo_root / CALIB_CONFIG_DIR


def calibration_run_file(repo_root: Path, calib_run_id: str) -> Path:
    return calibration_runs_dir(repo_root, calib_run_id) / f"{calib_run_id}.yaml"


def runs_dir(repo_root: Path, calib_run_id: str = None) -> Path:
    """runs/<id>/, or investigations/<topic>/<id>/ for an investigation ID.
    With no ID, runs/ itself."""
    repo_root = Path(repo_root)
    if is_investigation(calib_run_id):
        return (repo_root / INVESTIGATION_RESULTS_DIR
                / investigation_topic(repo_root, calib_run_id) / calib_run_id)
    p = repo_root / CALIB_RESULTS_DIR
    if calib_run_id:
        p = p / calib_run_id
    return p


def repo_relative(repo_root: Path, path: Path) -> str:
    """path relative to repo_root, with forward slashes (for git pathspecs)."""
    return Path(path).resolve().relative_to(Path(repo_root).resolve()).as_posix()
