"""Mode choice constant capture -- the inputs the report's "Mode Choice
Constants" section (report/3-modechoice.qmd) needs to show constant
convergence and IVT equivalents, without running the TDM's own
calib_const/_constant-calibration-trends and _constant-ivt-equivalents
notebooks by hand.

Those files don't live in the scenario folder, so outputs.include can't
reach them: the alternative-specific constants, coefficients and nesting
parameters are TDM *inputs* under tdm/1_Inputs/0_GlobalData/4_ModeChoice/
coeffs/, and a CALIB_MC=1 run writes its per-iteration constants
(MC_Constants_{purp}_{prd}_{n}.txt) plus _calibration_convergence_log_*.csv /
_calibration_status_log_*.csv into coeffs/calib_const/ (with CALIB_MC=0 the
TDM writes those same files empty, into the scenario's Temp/4_ModeChoice/
instead -- nothing to capture). Reading them here is read-only; nothing under
tdm/ is ever written.

Everything is consolidated into a handful of small tidy CSVs written straight
into runs/{calib_run_id}/ (flattened, like every other curated output):

  mc_constants.csv           source ("coeffs" | "calib_const"), purpose,
                             period, iteration (blank for "coeffs"),
                             asc_name, asc_value
  mc_coefficients.csv        purpose, name, value (every assignment in
                             MC_Coefficients_{purp}.txt, incl. ivt_coef_{purp})
  mc_nesting.csv             name, value (_Nesting_Constants.txt)
  mc_convergence_log.csv     purpose, period, iteration, converge_threshold,
                             converge_count, metric, target, model, diff,
                             converged -- CALIB_MC=1 runs only

calib_const/ persists across runs in the TDM working tree (seed _0 files are
committed there, and a previous round's higher-numbered files can linger), so
iteration files are only taken for a purpose/period whose convergence log
this run wrote, and only up to that log's last iteration.

Two ways to read the source files: from disk (tdm/ as checked out when the run
finished -- what run()/import_manual_run() use), or from git at a recorded TDM
commit (backfill for a run curated before this existed -- CALIB_MC=0 only,
since a CALIB_MC=1 run's iteration files were never committed)."""

import csv
import re
import subprocess
from pathlib import Path
from typing import Callable, Optional

COEFFS_REL = "1_Inputs/0_GlobalData/4_ModeChoice/coeffs"
CALIB_REL = f"{COEFFS_REL}/calib_const"

PURPOSES = ("HBW", "HBO", "NHB", "HBC")
PERIODS = ("Pk", "Ok")

OUT_CONSTANTS = "mc_constants.csv"
OUT_COEFFICIENTS = "mc_coefficients.csv"
OUT_NESTING = "mc_nesting.csv"
OUT_CONVERGENCE = "mc_convergence_log.csv"
ALL_OUTPUTS = (OUT_CONSTANTS, OUT_COEFFICIENTS, OUT_NESTING, OUT_CONVERGENCE)

_ASSIGN = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([-+]?\d*\.?\d+(?:[Ee][-+]?\d+)?)")
_LOG_SUFFIXES = ("_target", "_model", "_diff")

# read_text(repo-relative-to-tdm path) -> file text, or None if absent
Reader = Callable[[str], Optional[str]]


def parse_assignments(text: str) -> dict:
    """`name = number` pairs from a Cube block file, ';' comments stripped.
    Later assignments win, matching Cube's own semantics."""
    values = {}
    for line in text.splitlines():
        m = _ASSIGN.match(line.split(";", 1)[0])
        if m:
            values[m.group(1)] = float(m.group(2))
    return values


def disk_reader(tdm_path: Path) -> Reader:
    def read(rel: str):
        p = tdm_path / rel
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None

    return read


def git_reader(tdm_path: Path, commit: str) -> Reader:
    def read(rel: str):
        r = subprocess.run(
            ["git", "-C", str(tdm_path), "show", f"{commit}:{rel}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return r.stdout if r.returncode == 0 else None

    return read


def calib_mc_enabled(general_parameter_overrides: dict, baseline: dict) -> bool:
    """Effective CALIB_MC for a run: its own override if set, else the
    GeneralParameters.block default."""
    raw = (general_parameter_overrides or {}).get("CALIB_MC", (baseline or {}).get("CALIB_MC", 0))
    try:
        return int(float(str(raw).strip())) == 1
    except ValueError:
        return False


def _parse_convergence(log_text: str, status_text: Optional[str], purpose: str, period: str) -> list:
    rows = list(csv.reader(log_text.splitlines()))
    if len(rows) < 2:
        return []
    header = [h.strip() for h in rows[0]]
    metrics = [h[: -len("_target")] for h in header if h.endswith("_target")]

    status = {}
    if status_text:
        srows = list(csv.reader(status_text.splitlines()))
        if srows:
            sh = [h.strip() for h in srows[0]]
            for r in srows[1:]:
                rec = dict(zip(sh, (v.strip() for v in r)))
                if rec.get("Iteration"):
                    status[int(float(rec["Iteration"]))] = rec

    out = []
    for r in rows[1:]:
        rec = dict(zip(header, (v.strip() for v in r)))
        if not rec.get("Iteration"):
            continue
        it = int(float(rec["Iteration"]))
        st = status.get(it, {})
        for m in metrics:
            conv = st.get(f"{m}_conv", "")
            out.append({
                "purpose": purpose,
                "period": period,
                "iteration": it,
                "converge_threshold": rec.get("converge_threshold", ""),
                "converge_count": rec.get("converge_count", ""),
                "metric": m,
                "target": rec.get(f"{m}_target", ""),
                "model": rec.get(f"{m}_model", ""),
                "diff": rec.get(f"{m}_diff", ""),
                "converged": conv,
            })
    return out


def collect(read: Reader, calib_mc: bool, dest_dir: Path) -> list:
    """Writes the mc_*.csv files into dest_dir; returns the written paths.
    Missing source files are skipped, not fatal -- a purpose/period the
    pinned TDM doesn't define (e.g. HBC Ok) just has no rows."""
    constants, coefficients, nesting, convergence = [], [], [], []

    for purpose in PURPOSES:
        text = read(f"{COEFFS_REL}/MC_Coefficients_{purpose}.txt")
        if text:
            coefficients += [{"purpose": purpose, "name": k, "value": v} for k, v in parse_assignments(text).items()]
        for period in PERIODS:
            text = read(f"{COEFFS_REL}/MC_Constants_{purpose}_{period}.txt")
            if text:
                constants += [
                    {"source": "coeffs", "purpose": purpose, "period": period, "iteration": "",
                     "asc_name": k, "asc_value": v}
                    for k, v in parse_assignments(text).items() if k.lower().startswith("asc_")
                ]
            if not calib_mc:
                continue
            log_text = read(f"{CALIB_REL}/_calibration_convergence_log_{purpose}_{period}.csv")
            if not log_text or not log_text.strip():
                continue
            status_text = read(f"{CALIB_REL}/_calibration_status_log_{purpose}_{period}.csv")
            conv = _parse_convergence(log_text, status_text, purpose, period)
            convergence += conv
            last_iter = max((c["iteration"] for c in conv), default=0)
            for n in range(0, last_iter + 1):
                text = read(f"{CALIB_REL}/MC_Constants_{purpose}_{period}_{n}.txt")
                if not text:
                    continue
                constants += [
                    {"source": "calib_const", "purpose": purpose, "period": period, "iteration": n,
                     "asc_name": k, "asc_value": v}
                    for k, v in parse_assignments(text).items() if k.lower().startswith("asc_")
                ]

    text = read(f"{COEFFS_REL}/_Nesting_Constants.txt")
    if text:
        nesting = [{"name": k, "value": v} for k, v in parse_assignments(text).items()]

    dest_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, rows, fields in (
        (OUT_CONSTANTS, constants, ["source", "purpose", "period", "iteration", "asc_name", "asc_value"]),
        (OUT_COEFFICIENTS, coefficients, ["purpose", "name", "value"]),
        (OUT_NESTING, nesting, ["name", "value"]),
        (OUT_CONVERGENCE, convergence, ["purpose", "period", "iteration", "converge_threshold",
                                        "converge_count", "metric", "target", "model", "diff", "converged"]),
    ):
        if not rows:
            continue
        path = dest_dir / name
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        written.append(path)
    return written
