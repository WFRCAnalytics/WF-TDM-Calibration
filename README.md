# TDM Calibration

Calibration scripts, configs, and targets for the
[TDM](https://github.com/WFRCAnalytics/WF-TDM-Development) model. The TDM itself is
included as a **pinned git submodule** at `tdm/` — this repo never floats to the latest
TDM commit automatically, so every result is tied to a specific, reproducible TDM
version.

Running the model end to end (sync the TDM to the right version, render its Control
Center, invoke Cube Voyager, curate outputs, build the report cache, re-render and
publish the report) is handled by `tdmcalib`, a CLI ported into this repo from the
sibling [WF-TDM-Runs](https://github.com/WFRCAnalytics/WF-TDM-Runs) repo's
orchestration framework.

The repo holds three kinds of model run. All three go through the same `tdmcalib`
pipeline. They differ in where their configs and results live and in which report
shows them:

| Kind | What it's for | ID | Config | Results | Report |
|---|---|---|---|---|---|
| **Calibration run** | One iteration of calibrating the base-year model | `C50` … `C99`, then `CAA`, `CAB`, … | `calib-set-configs/C##.yaml` | `runs/C##/` | Every stage page, via the Calibration Run selector |
| **Investigation** | A run that tests a change to the model's *method* (assignment, convergence, a new model feature), not its calibration | `I01.01`, `I01.02`, … grouped by topic | `investigation-configs/I##-<topic>/I##.##.yaml` | `investigations/I##-<topic>/I##.##/` | One page per topic, `report/investigations/I##-<topic>.qmd` |
| **Scenario** | A forecast year or sensitivity test run on a calibrated model | `<set>/<scenario>` | `scenario-set-configs/<set>/<scenario>.yaml` | `scenarios/<set>/<scenario>/` | None yet |

Keeping investigations out of `runs/` keeps the calibration report to calibration runs
only. A method test gets its own page and doesn't show up as a calibration iteration.
See [Investigations](#investigations) below.

## Setup

```bash
git clone https://github.com/WFRCAnalytics/WF-TDM-Calibration.git
cd WF-TDM-Calibration
./setup.sh
```

`setup.sh` runs `git submodule update --init --recursive` and prints the exact TDM
commit you're now pinned to. If you'd rather do it by hand:

```bash
git submodule update --init --recursive
```

Then, for running the model (not needed just to browse or edit configs), set up the
Python environment. Dependencies are managed with [uv](https://docs.astral.sh/uv/),
which creates and manages `.venv` from `pyproject.toml`/`uv.lock`:

```bash
uv sync --extra dev
cp config/local.example.yaml config/local.yaml   # fill in Voyager_EXE (and raw_archive_dir, optional) for this machine
uv run tdmcalib validate-config
```

`uv run <command>` runs a command inside `.venv` without activating it; activate it the
usual way (`.venv\Scripts\activate` / `source .venv/bin/activate`) if you'd rather run
`tdmcalib`/`pytest` directly. Add `--extra reports` to `uv sync` for the packages
`report/`'s Quarto reports need beyond the base dependencies (see `report/README.md`).

For rendering `report/` locally, one file is too large for git (142MB, over GitHub's
100MB limit) and isn't committed — copy it in manually before rendering:

```bash
cp "F:\SHARED\Chris\large_files_calibration\v1000\UT_HTS_2023_Linked_Trips.csv" data/
```

## Repo layout

| Path                | Contents                                                  |
|---------------------|-------------------------------------------------------------|
| `tdm/`              | TDM submodule — **do not edit directly** (see below)         |
| `config/`           | `tdmcalib` framework settings (`framework.yaml`; `local.yaml` — gitignored, per machine, copy from `local.example.yaml`) and JSON schemas for run, scenario set, scenario, and run-metadata files |
| `calib-set-configs/` | One YAML per calibration run (`C50.yaml`, …), plus `_notes.txt` (history, releases) |
| `runs/`             | Calibration run results, one folder per run (`runs/C##/`) — see [Outputs & large files](#outputs--large-files) |
| `investigation-configs/` | Investigations by topic: `I##-<topic>/topic.yaml` (the question, status, conclusion) plus one `I##.##.yaml` per run, same shape as a calibration run YAML |
| `investigations/`   | Investigation results, `investigations/I##-<topic>/I##.##/` — same layout as `runs/C##/` |
| `scenario-set-configs/` | Forecast and sensitivity scenarios: one folder per scenario set (`set.yaml` names the base run or a TDM release), one YAML per scenario declaring only what it changes |
| `scenarios/`        | Scenario results, `scenarios/{set}/{scenario}/` — same layout as `runs/C##/` |
| `src/tdmcalib/`     | The orchestrator CLI (`paths.py` routes an ID to its config and results folders) |
| `bin/`              | `RunModel.bat` — the Cube Voyager entry point `tdmcalib` invokes |
| `tests/`            | `pytest` suite for `src/tdmcalib/` |
| `data/`             | Calibration targets, counts, survey data                 |
| `custom-tdm-inputs/`| Master network and FAC input files referenced by Control Center overrides |
| `custom-tdm-scripts/` | Model-script changes developed in this repo rather than on a TDM branch, one folder per area: `hail-mary/` (custom driver scripts), `assignhwy/` (final assignment; investigation I01), `crt-terminal/` (CRT end-of-line boarding; investigation I02), `tripgen/`, `netproc/`, `univ-cordons/`. `CustomGeneralParameters.block` holds defaults for parameters only these scripts read. A folder that belongs to an investigation has a `README.md` with its write-up |
| `report/`           | Quarto reports: one page per model stage, each covering every calibration run through an in-page selector, plus `report/investigations/` (one page per investigation topic) — see `report/README.md` |
| `docs/`             | The rendered report (committed; GitHub Pages deploys it as is) |

`configs/` (parameter/target configs for `custom-tdm-scripts/`) doesn't exist yet —
create it when actually needed, not speculatively.

## Running a calibration run

```bash
tdmcalib validate-config                    # schemas + override keys, every calibration run and investigation (or --run C50)
tdmcalib sync-tdm --run C50                 # check out C50's tdm_ref in tdm/, nothing else
tdmcalib run --run C50                      # sync + render Control Center + invoke Cube Voyager + curate outputs + publish
tdmcalib run-all                            # every calibration run under calib-set-configs/, sequentially
tdmcalib status                             # latest known status per run
```

Add a calibration run by copying the latest `calib-set-configs/C##.yaml` to the next
ID and editing it. The report needs no changes: every stage page lists each run in
`runs/` whose latest attempt succeeded (except those named in
`report/hidden_runs.txt`).

A calibration run YAML's main fields (full definitions in
`config/schemas/calibration_run.schema.json`):

- `tdm_ref` — the TDM tag, branch, or commit to run (usually `calib/C##`, tagged in
  the TDM repo).
- `driver_script` — the driver to stage. A path such as
  `../custom-tdm-scripts/hail-mary/<variant>.s` uses a custom driver from this repo.
- `control_center_overrides`, `general_parameter_overrides` — changes to the baseline
  Control Center and to the TDM's `GeneralParameters.block`, applied to this run's
  copies only.
- `start_at_label` (required) — `STEP0` for a full run. A later label such as
  `STEP4_05` starts partway through, usually together with `start_from_copy`.
- `start_from_copy: C96` — seeds this run's model folder with a full copy of another
  run's finished folder first, so a change that affects only a later step skips
  everything upstream. `lock_down_copy: true` stops the copy from running again once
  the folder is seeded.
- `release` — see [Marking a release](#marking-a-release).

For a single attempt, `tdmcalib run --start-at STEP4_05` resumes a crashed run, and
`--driver-script <path>` runs a different driver. Both apply to that attempt only and
are recorded in its `run_info/` record; the YAML is left unchanged.

When `config/framework.yaml`'s `postprocess` settings are on (the default), a
successful run re-renders the report. It then commits and pushes the TDM submodule
pointer, the run's results folder, and the rendered report, staging only those paths.

### Run IDs

- Calibration runs count up from `C50`. After `C99` come `CAA`, `CAB`, … (never
  `C100`), so IDs stay three characters and sort as text.
- An ID is never reused. `C96`–`C99` were freed on 2026-12-07 when those runs moved to
  investigation I01; the current `C96`–`C98` are new runs.
- Investigation IDs are `I##.##`: the topic's series, then a two-digit run number.

If the model was run manually (Cube Voyager invoked directly, outside `tdmcalib`),
curate its outputs afterward instead of `run`:

```bash
tdmcalib import-manual-run --run C50
```

### Backfilling and rebuilding

New runs capture everything below automatically. These commands fill it in for older
runs, or rebuild it after a change to the code that reads it:

```bash
tdmcalib rebuild-cache --run C50            # rebuild runs/C50/cache/*.parquet from _staging/ after a report/preprocess/ loader change
tdmcalib collect-mc-constants --run C50     # mode choice constants/coefficients/nesting from git at the run's TDM commit
tdmcalib collect-hot-tolls --run C50        # HOT tolls: final assignment and each feedback loop
tdmcalib collect-true-gap --run C50         # independent final-assignment relative gap (needs the run's Temp/ networks)
tdmcalib collect-ramp-penalties --run C50   # ramp penalties by feedback loop and final assignment
```

### Marking a release

When a TDM release tag ships a calibration run's settings, set `release: <tag>` on that
one run's YAML (e.g. `C70.yaml`: `release: "v10.0.0-beta.2"`), not on the runs leading
up to it, and verify it:

```bash
tdmcalib check-release --run C70            # tag's GeneralParameters.block + MC constants vs the run (or no --run: every marked run)
```

The run then shows a star in the report's run selector and in the Calibration Run Log's
Releases table. Releases with no run in this repo (e.g. beta.1, which predates C50) are
described in the `RELEASES` block at the top of `calib-set-configs/_notes.txt`.

## Investigations

An investigation answers one question about the model's method, such as "why does the
midday final assignment stall above its gap target?" Its runs test changes to model
scripts and settings, so they don't belong in the calibration sequence. Calibration
runs stay on the stock method until a change is adopted, through a TDM release or a
later calibration run's `tdm_ref`.

**Topics.** Each investigation is a topic folder whose name starts with its series:

```
investigation-configs/I01-final-assignment/
    topic.yaml          # title, question, status (open | closed), conclusion, adopted_in, write_up, scenario_sets, history
    I01.01.yaml         # one run: same fields as a calibration run YAML
    I01.02.yaml
investigations/I01-final-assignment/
    I01.01/             # results, same layout as runs/C##/
report/investigations/I01-final-assignment.qmd   # the topic's report page
custom-tdm-scripts/assignhwy/README.md           # the write-up (topic.yaml's write_up)
```

**Running one.** Use the same commands with an investigation ID. `tdmcalib` finds the
topic folder from the ID's series:

```bash
tdmcalib validate-config --run I02.03       # also checks each run's ID matches its topic folder's series
tdmcalib run --run I02.03                   # model folder tdm/Scenarios/I02.03/, results investigations/I02-crt-terminal-boarding/I02.03/
tdmcalib status --run I02.03
```

**Starting a topic.** Take the next free series (`I03`). Create
`investigation-configs/I03-<topic>/` with a `topic.yaml` and the first run
`I03.01.yaml`, add `report/investigations/I03-<topic>.qmd`, and list it under the
"Investigations" section in `_quarto.yml`. A topic's model-script changes go in their
own `custom-tdm-scripts/<area>/` folder, with the write-up in its `README.md`. A
topic's run folders can also hold analysis that isn't a model run (e.g. I01.05's class
ladder, run by `custom-tdm-scripts/assignhwy/class_ladder.py` with no run YAML).

**Current topics:**

| Topic | Question | Status |
|---|---|---|
| `I01-final-assignment` | Why the midday and evening final assignments stall above their gap targets, why HOT tolls end at the maximum, and which changes make the assignment converge | Open. I01.04 (every fix) is the setup forecast scenarios use (`I01.04-needs`); not adopted in calibration |
| `I02-crt-terminal-boarding` | Why FrontRunner's end-of-line stations (Provo Central, Ogden) are short on drive-access boardings while the next stations in are high | Open. The adopted wait weight is on a WF-TDM-Development branch, not yet in a run or release. Write-up: `custom-tdm-scripts/crt-terminal/README.md` |

**Renumbering history.** I01.01–I01.04 were calibration runs C96–C99 until 2026-12-07.
They were then I01–I04 until 2026-12-08, when investigation IDs became
`<series>.<run>`. Commits before those dates use the old IDs. Each moved `run_info`
record keeps its C## ID in `renamed_from` and its I## ID in `renumbered_from`.

## Forecast and sensitivity scenarios

Forecast years and sensitivity tests run a calibrated model without becoming
calibration runs. A scenario set lives in `scenario-set-configs/<set>/`. Its `set.yaml`
names either `base_run` (a calibration run such as `C94`, or an investigation run such
as `I01.04`) or, once tagged, `release:` (a TDM release tag). Each `<scenario>.yaml`
has a `kind` (`forecast`, `sensitivity`, `base`) and only the overrides it changes. A
scenario inherits the base run's `tdm_ref`, baseline Control Center, driver script, and
overrides (except with `release:`, where the tag carries them). Overrides merge in the
order base → set → scenario. Sensitivity tests state their `expected` response before
they run. Schemas: `config/schemas/scenario_set.schema.json`, `scenario.schema.json`.

| Set | Base | Contents |
|---|---|---|
| `C94-needs` | C94 | Needs 2036/2046/2055 on the stock final assignment |
| `I01.04-needs` | I01.04 | Needs 2036/2046/2055 on I01.04's setup (every final-assignment fix) |
| `C99-sensitivity` | C99 | Practice Guide 3.6 sensitivity tests, base year with expected ranges (see the set's `README.md`) |

```bash
tdmcalib scenario validate                               # schemas + merged override keys, every set (or --set S)
tdmcalib scenario run --set C94-needs --scenario N2036   # runs in tdm/Scenarios/C94-needs__N2036/
tdmcalib scenario run-set --set C94-needs                # every scenario in the set
tdmcalib scenario import-manual-run --set S --scenario X # curate a manually run scenario
tdmcalib scenario status
```

Results go to `scenarios/<set>/<scenario>/` (staging gitignored, `run_info/` kept, as
for `runs/`). Scenarios have no report pages or report cache yet.

## Working with the TDM submodule

**Do not edit files inside `tdm/` directly.** Checking out `tdm/` puts you in a
detached-HEAD state by default; any commits made there are easy to lose track of and
won't automatically show up as a change in this repo.

If calibration work surfaces a needed fix in the TDM itself:
1. Make the fix in the TDM repo directly (on a branch, PR'd and merged there), or
   develop it under `custom-tdm-scripts/` with a custom driver script.
2. Point a run at it through that run's `tdm_ref` or `driver_script`.

### Which TDM version is checked out

Each run declares its own `tdm_ref`, and `tdmcalib sync-tdm` / `run` checks it out in
`tdm/` (fetching first). The submodule checkout therefore moves from run to run. A
run's auto-publish commit records the submodule pointer it ran with, and its
`run_info/{run_id}.json` records the exact commit. `sync-tdm` refuses to run when
`tdm/` has uncommitted changes.

```bash
git submodule status        # a leading + means the checkout differs from the committed pointer
git -C tdm log -1
```

### Bumping the pinned version by hand

Outside a run, move the committed pointer only as a deliberate, reviewed step, not as
a side effect of routine setup:

```bash
cd tdm
git fetch --tags
git checkout v2.5.0        # or a specific commit SHA
cd ..
git add tdm
git commit -m "Bump TDM submodule to v2.5.0 (updated transit skims)"
```

Avoid `git submodule update --remote`: it floats to the tracked branch's HEAD and
defeats the point of pinning.

## Outputs & large files

Raw model output stays inside the `tdm/` submodule's working tree
(`tdm/Scenarios/{id}/`, gitignored there) and never enters this repo's history.
Curation sorts what a run produces into three places in its results folder
(`runs/C##/`, `investigations/I##-<topic>/I##.##/`, or `scenarios/<set>/<scenario>/`):

| Folder content | Committed? | What it is |
|---|---|---|
| `_staging/` | No (gitignored) | Everything `outputs.include` selects in `config/framework.yaml`: skims, trip tables, network summaries, ~1.25 GB per run. Also copied to `config/local.yaml`'s `raw_archive_dir` when set |
| `cache/*.parquet` | Yes | The report cache, built from `_staging/` by `report/preprocess/`. Every report page reads only this |
| Reference CSVs, directly in the folder | Yes | Small files matched by `outputs.commit` (mode choice constants, convergence logs, HOT tolls, screenlines, trip length frequencies) |
| `run_info/{run_id}.json` | Yes | A permanent metadata record of every attempt, successful or not: requested and resolved TDM ref, overrides, start label, status. Never deleted |

A run's committed footprint is a few MB. If a report needs more from a run, add a
`report/preprocess/` loader that aggregates it into the cache, then run `tdmcalib
rebuild-cache --run <id>`; don't add a large file to `outputs.commit`.

Only the latest attempt's outputs are kept: starting a new attempt for an ID replaces
its staged files, cache, and reference CSVs, so a failed re-run replaces (not shadows)
an earlier successful one. The `run_info/` history is the record of past attempts.

## CI

If using GitHub Actions, make sure `actions/checkout` has `submodules: recursive` set
(see `.github/workflows/ci.yml`) — otherwise the `tdm/` folder will be empty and jobs
will fail silently or confusingly. CI is scoped to validation (config schema checks,
`tdmcalib validate-config`) and publishing the rendered report from `docs/`
(`publish-pages.yml`) — never model execution (Cube Voyager is licensed per machine and
runs on a researcher's workstation).
