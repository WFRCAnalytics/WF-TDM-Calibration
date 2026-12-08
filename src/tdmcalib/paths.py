"""Shared path resolution. The CLI can be invoked from anywhere inside the
repo; these helpers find the repo root by looking for config/framework.yaml,
rather than assuming the current working directory is the root.

Two kinds of run share one pipeline, told apart by ID:

  calibration run  C##  calib-set-configs/C##.yaml
                        -> runs/C##/
  investigation    I##  investigation-configs/<topic>/I##.yaml
                        -> investigations/<topic>/I##/

An investigation runs, curates and records exactly like a calibration run,
but its results live outside runs/, so the calibration report (which lists
runs/) never shows it. Investigations are grouped by topic (one question,
several runs, one report/investigations/<topic>.qmd); I numbers are unique
across topics, so an ID alone finds its topic folder. I01-I04 were C96-C99
before 2026-12-07; each moved run_info record keeps its old ID in
`renamed_from`."""

import re
from pathlib import Path

from tdmcalib.exceptions import tdmcalibError

CALIB_CONFIG_DIR = "calib-set-configs"
CALIB_RESULTS_DIR = "runs"
INVESTIGATION_CONFIG_DIR = "investigation-configs"
INVESTIGATION_RESULTS_DIR = "investigations"

_INVESTIGATION_ID = re.compile(r"^I[0-9]{2,3}$")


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


def investigation_topic(repo_root: Path, run_id: str) -> str:
    """The topic folder holding investigation run_id: found from its config
    (investigation-configs/<topic>/<id>.yaml), else from its results
    (investigations/<topic>/<id>/)."""
    repo_root = Path(repo_root)
    hits = [p.parent.name for p in (repo_root / INVESTIGATION_CONFIG_DIR).glob(f"*/{run_id}.yaml")]
    if not hits:
        hits = [p.parent.name for p in (repo_root / INVESTIGATION_RESULTS_DIR).glob(f"*/{run_id}") if p.is_dir()]
    if not hits:
        raise tdmcalibError(
            f"No investigation '{run_id}' (expected {INVESTIGATION_CONFIG_DIR}/<topic>/{run_id}.yaml)."
        )
    if len(set(hits)) > 1:
        raise tdmcalibError(f"Investigation '{run_id}' is in more than one topic: {sorted(set(hits))}.")
    return hits[0]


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
