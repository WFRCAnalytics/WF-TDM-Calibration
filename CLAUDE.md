# CLAUDE.md

Guidance for Claude Code (and Claude generally) when working in this repo.

## What this repo is

Calibration scripts, configs, and targets for the TDM. The TDM model code itself
lives in a **separate repo** and is included here as a **pinned git submodule** at
`tdm/`. This repo's whole purpose is reproducible calibration runs tied to an exact
TDM version — nothing here should silently change which TDM commit is in use.

## Hard rules

- **Never edit files inside `tdm/`.** It's a submodule in detached-HEAD state by
  default. If a TDM code change is needed, that change belongs in the TDM repo itself,
  on its own branch/PR there — not here.
- **Never run `git submodule update --remote`** as part of a task unless explicitly
  asked to "bump the TDM version." That command floats the submodule to the tracked
  branch's HEAD, which defeats the pinning this repo exists to provide.
- **Never commit large binary outputs** (skims, trip tables, matrices, logs) into git.
  Raw model output lives inside the `tdm/` submodule's own working tree
  (`tdm/Scenarios/{calib_run_id}/`, already gitignored there). `tdmcalib`'s curation
  (`outputs.include` in `config/framework.yaml` / `calib-set-configs/*.yaml`) extracts
  what the reports need into `runs/{calib_run_id}/_staging/` — **gitignored, local
  only** (plus a copy under `config/local.yaml`'s `raw_archive_dir`, if set). What gets
  committed per run is small: the report cache built from staging
  (`runs/{calib_run_id}/cache/*.parquet` — every report page reads only this), the
  reference CSVs matched by `outputs.commit` (copied up into `runs/{calib_run_id}/`),
  and `run_info/`. A few MB per run, not ~1.25 GB. Don't `git add` anything under
  `tdm/Scenarios/` or `runs/*/_staging/`, and don't add a big file to `outputs.commit`
  — if a report needs more from a run, add a `report/preprocess/` loader that
  aggregates it into the cache. After changing a loader, `tdmcalib rebuild-cache --run
  <id>` rebuilds that run's cache from staging (restoring it from `raw_archive_dir`
  first if it's missing locally); commit the rebuilt `cache/`.
- **Only the latest attempt's curated outputs are ever kept** for a given calibration
  run — starting a new run (`tdmcalib run`/`import-manual-run`) wipes whatever curated
  output files were there before and replaces them with the new attempt's own (a failed
  re-run therefore replaces, not shadows, an earlier successful attempt's outputs).
  Per-attempt **metadata** is the opposite: every attempt, successful or not, gets a
  permanent record at `runs/{calib_run_id}/run_info/{run_id}.json` that is never
  deleted — this is the audit trail of every run/import invocation for that calibration
  run (see `src/tdmcalib/metadata.py`). Don't try to "preserve" an old run's curated
  outputs by copying them elsewhere as part of a routine task — that's a deliberate call
  for the user to make, not a default; the `run_info/` history is what's meant to answer
  "what happened in past attempts."
- If asked to "update the TDM" or "bump the submodule," treat it as a deliberate,
  reviewed action: fetch tags, checkout the specific target tag/commit inside `tdm/`,
  then `git add tdm && git commit` with a message stating what changed and why. Don't
  do this as a side effect of an unrelated task.

## Repo layout

| Path                | Contents                                                  |
|---------------------|-------------------------------------------------------------|
| `tdm/`              | TDM submodule — read-only from this repo's perspective       |
| `config/`           | `tdmcalib` framework settings (`framework.yaml`, `local.yaml` — gitignored, per-machine, copy from `local.example.yaml`), JSON schemas |
| `calib-set-configs/` | One YAML per calibration run (`C50.yaml`, ...) — `tdm_ref`, `control_center_overrides`/`general_parameter_overrides`, `outputs.include` — see `README.md`'s tdmcalib section |
| `investigation-configs/` | Investigations, by topic: `I##-<topic>/topic.yaml` (question, status, conclusion) + one `I##.##.yaml` per run, same shape as a calibration run YAML. The topic folder's prefix is its series (`I01-final-assignment`); its runs are `I01.01`, `I01.02`, ... (two digits). A new topic takes the next free series; `tdmcalib validate-config` checks every run matches its topic's series. `tdmcalib run --run I01.03` finds the topic itself (`src/tdmcalib/paths.py`). For runs that test a change to the model's method, not calibration. I01.01-I01.04 were C96-C99 until 2026-12-07, then I01-I04 until 2026-12-08 |
| `investigations/`   | Investigation results, `investigations/I##-<topic>/I##.##/` — same rules as `runs/`. Kept out of the calibration report (which lists `runs/` only); each topic has its own page, `report/investigations/I##-<topic>.qmd` |
| `scenario-set-configs/` | Forecast/sensitivity scenario sets: `<set>/set.yaml` (`base_run` or `release:`) + one `<scenario>.yaml` per scenario, declaring only what it changes (`src/tdmcalib/scenarios.py`) |
| `scenarios/`        | Scenario results, `scenarios/{set}/{scenario}/` — same rules as `runs/` (`_staging/` gitignored, `run_info/` permanent) |
| `runs/`             | One folder per calibration run (`runs/{calib_run_id}/`): committed report cache (`cache/*.parquet`), small reference CSVs (`outputs.commit`), and `run_info/{run_id}.json` — a permanent metadata record for every attempt, never deleted. Full curated outputs sit in `_staging/` (gitignored, local; only the latest attempt's are kept) |
| `src/tdmcalib/`     | The orchestrator (installable as the `tdmcalib` CLI) — ported from the sibling `WF-TDM-Runs` repo's `tdmruns`, flattened for a single calibration-run axis instead of run_set/scenario nesting |

### `tdmcalib` CLI commands

Installed at `.venv/Scripts/tdmcalib.exe`. Full definitions in `src/tdmcalib/cli.py`.

| Command | What it does |
|---|---|
| `sync-tdm --run <id>` | Checks out the `tdm_ref` declared in `calib-set-configs/<id>.yaml` inside the `tdm/` submodule (fetch + `git checkout`). Refuses on a dirty submodule tree before/after. This is the sanctioned way to move the submodule checkout day to day — it's checking out a ref the calibration run's own config already declares, not the CLAUDE.md-restricted "bump the pin to a new target" action. |
| `run --run <id> [--force] [--start-at <label>] [--driver-script <path>]` | Full end-to-end run: sync TDM, render Control Center, execute the model, curate outputs into `runs/<id>/`. Replaces whatever was previously recorded for that run. `--force` re-runs even if a successful run already exists. `--start-at STEP4_05` (etc.) resumes a crashed attempt from its driver script's RESUME POINT for this one attempt only — overrides the calibration run YAML's own `start_at_label` without editing it, and is recorded on the attempt's own `run_info/{run_id}.json`. Reserve editing `start_at_label` in the YAML itself for a run that's deliberately partial by design (e.g. paired with `start_from_copy`). `--driver-script` likewise overrides the YAML's own `driver_script` for this one attempt only — the way to resume through a custom driver script variant (e.g. a resume-from-partway-through variant staged under `custom-tdm-scripts/`) without ever editing the committed `driver_script` and having to remember to revert it afterward. |
| `run-all [--only a,b] [--force]` | Runs every calibration run under `calib-set-configs/` sequentially; one failure doesn't stop the rest. |
| `import-manual-run --run <id> [--scenario-folder <path>]` | Curates outputs for a run executed manually outside the CLI (e.g. Cube Voyager invoked directly). Does not touch the submodule. |
| `import-manual-run-all [--only a,b]` | Same, for every calibration run with a manual scenario folder. |
| `prep --run <id>` | Runs the prep script only, no model execution. |
| `rebuild-cache --run <id> [--only a,b]` | Rebuilds `runs/<id>/cache/*.parquet` (committed; all the report reads) from `runs/<id>/_staging/`, restoring staging from `config/local.yaml`'s `raw_archive_dir` first if it's missing locally. Use after changing a `report/preprocess/` loader, then re-render and commit the cache. |
| `collect-mc-constants --run <id> [--tdm-commit <sha>]` | Backfills `runs/<id>/mc_*.csv` (mode choice constants/coefficients/nesting the Mode Choice report's constants section reads) from git at the TDM commit that run recorded, for runs curated before `run`/`import-manual-run` captured them automatically (`src/tdmcalib/mc_constants.py`). Uses the commit of the latest attempt whose tag matches the ref it requested (a manual re-import can record a different checkout). For a `CALIB_MC: 1` run, pass `--tdm-commit` with the later TDM commit its iteration files were committed in (C65 `1ed76c0a`, C69 `dcce520f`, C70 `0e4261d7`, C71 `7ac021ac`). |
| `check-release [--run <id>] [--tag <tag>]` | Verifies a TDM release tag ships a run's calibration: its `general_parameter_overrides` vs the tag's `GeneralParameters.block`, and its final mode choice constants (`runs/<id>/mc_constants.csv`) vs the tag's `MC_Constants_*` (`src/tdmcalib/releases.py`). No `--run`: every run whose YAML declares `release:`. Exits 1 on mismatch. |
| `validate-config [--run <id>]` | Validates calibration run YAML against schema + Control Center override keys. |
| `status [--run <id>]` | Shows latest known run status per calibration run. |
| `scenario validate\|run\|run-set\|import-manual-run\|status --set <set> [--scenario <id>]` | Forecast/sensitivity scenarios (see `README.md`): same run/curate path as a calibration run, model folder `tdm/Scenarios/<set>__<scenario>/`, results in `scenarios/<set>/<scenario>/`. No report cache yet. |
| `bin/`              | `RunModel.bat` — TDM-version-independent Cube Voyager entry point `tdmcalib` invokes |
| `tests/`            | `pytest` suite for `src/tdmcalib/` |
| `data/`             | Calibration targets, counts, survey data                     |
| `custom-tdm-inputs/`| Master network / FAC input files referenced by calibration run Control Center overrides |
| `custom-tdm-scripts/` | Calibration scripts — matrix estimation, target matching |
| `report/`           | Quarto calibration reports (one file per stage, each covering every calibration run via an in-page selector), published to GitHub Pages — see `report/README.md` |

`configs/` (parameter/target configs for `custom-tdm-scripts/`, distinct from
`calib-set-configs/`'s TDM-execution config) doesn't exist yet — create it when the
first actual config needs it, not speculatively. See Conventions below for naming
once it does.

## Before doing calibration work

1. Confirm `tdm/` is initialized (`git submodule status` — if it shows `-<sha>` with a
   leading `-`, it's not initialized; run `git submodule update --init --recursive`).
2. Check what TDM version is pinned (`git -C tdm log -1 --oneline`) before assuming
   behavior — TDM interfaces/outputs can change between versions, and calibration
   scripts should match the pinned version, not the latest TDM.
3. Scripts in `custom-tdm-scripts/` should reference the TDM via the `tdm/` relative
   path, not a hardcoded absolute path or a separately-cloned copy — so the pinned
   version is always the one actually used.

## Conventions

- A run a TDM release adopted gets `release: <tag>` in its YAML (only that run, e.g.
  C70 → `v10.0.0-beta.2`); set it in the same step as tagging the release and run
  `tdmcalib check-release` — never mark one from memory. beta.1 predates this repo:
  it is tagged on C33's commit, marked in `data/early_calibration_tags.csv`'s
  `release` column (see the `RELEASES` block in `calib-set-configs/_notes.txt`).
- **Target data changes go through the target registry** (`data/targets.yaml`,
  `src/tdmcalib/targets.py`). Any change to a file a scorecard check is compared
  with, or to the code that computes a target from it (station matching, splits,
  overrides), gets a new version entry in the same commit: date, commit, kind,
  what changed, and why. Keep the previous file under a dated name when a release
  or an investigation still reads it. Every run on the site is scored against
  the current targets; a release's Validation page keeps the versions in force on
  its tag date. Scorecard limits are not targets: their record stays in
  `data/scorecard_tolerances.yaml`.
- Create `configs/` only when the first real config needs it — don't scaffold it
  speculatively.
- New calibration scripts go in `custom-tdm-scripts/`, named for what they calibrate (e.g.
  `calibrate_mode_choice.py`, not `run2_final.py`).
- Config/target files are data, not code — keep parameter values in `configs/`
  or `data/`, not hardcoded in scripts.
- If a script's output is meant to be compared across TDM versions or calibration
  iterations, include the TDM commit/tag in the output filename or a metadata header,
  so results stay traceable to the version that produced them.

## When in doubt

Prefer asking or flagging over guessing — especially before bumping the submodule
pointer, editing anything under `tdm/`, or committing anything under `runs/`.
