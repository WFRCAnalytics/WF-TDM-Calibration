# CRT end-of-line boarding

> Investigation **I02-crt-terminal-boarding** (`investigation-configs/I02-crt-terminal-boarding/`). Results: `investigations/I02-crt-terminal-boarding/`.

## The problem

Weekday FrontRunner boardings in C95, against UTA's passenger counts (APC, fall 2023) and the 2024 on-board survey (OBS):

| Station | C95 | Counts | C95 ÷ counts | Drive access, C95 | Drive access, OBS |
|---|---|---|---|---|---|
| Provo Central (south end) | 851 | 1,983 | 0.43 | 253 | 966 |
| Orem Central | 1,485 | 1,307 | 1.14 | 1,090 | 508 |
| Ogden Central (north end) | 1,140 | 1,145 | 1.00 | 638 | 563 |
| Roy | 541 | 413 | 1.31 | 341 | 192 |
| Clearfield | 626 | 529 | 1.18 | 324 | 239 |

The model sends Provo-area drivers to the Orem lot. Riders choose the terminal for reasons the path builder doesn't see: the train is already at the platform and leaves on schedule, a seat is certain, and the lot is large. The north end is only half the pattern (Ogden right, Roy and Clearfield high), so a bonus at both ends has to be checked against Ogden.

## How the TDM picks a CRT station

- `04_Create_drive_access_links.s` links each zone to its 2 closest CRT lots (`Mode80_NumCon`) by AM drive time, within 30 minutes (25 in Salt Lake County, 35 in Utah County). Each link is a non-transit leg with `COST` = drive time, and `DIST` and `SPEED` that give the same time.
- `05_Skim_Tran.s` builds the CRT paths with `FAC_8_CRT_*.FAC`: drive access weighted 2.7 (`RUNFACTOR[80]`), CRT in-vehicle time 1.0, and initial and transfer waits 2.0 (`WAITFACTOR`) at every node. The skims record actual times (`TIMEA`, `IWAITA`), not the weighted ones.
- `15_AsnTran.s` loads the trips onto the routes 05 enumerated (`ROUTEI`), so the assignment follows the skims' station choice.

Mode choice reads the actual times of the chosen path. A bonus applied in path building therefore changes which station a trip uses, and mode choice only through the actual times of the new path. Expect riders to move between stations more than total CRT ridership to change.

## The two options

Both default to stock, so the custom scripts with every switch off reproduce the stock run.

**A. Lower wait weight at the terminals** (`CRT_TermWaitFactor`, default 0 = stock). `write_terminal_fac.py` copies the three CRT factor files into `Temp\4_ModeChoice\` at the start of 05 and, when the switch is set, adds

```
WAITFACTOR    = <CRT_TermWaitFactor>,  NODES=<CRT_TermNodes>
```

after the stock all-node `WAITFACTOR = 2.0`. A later `NODES` line overrides an earlier one for the nodes it lists, the way the stock files layer `XWAITCURVE`. This applies to walk and drive access. The benefit grows with the wait, so it's larger off-peak.

**B. Credit on drive-access links to terminal lots** (`CRT_TermDriveCredit`, CRT in-vehicle minutes, default 0 = stock). In 04, a terminal lot is ranked and costed at the drive time less `CRT_TermDriveCredit / CRT_DriveRunFactor` (2.7, the drive-access weight; the build checks it), at least 0.1 minute. Ranking matters: a zone can only use a lot that is one of its 2 closest. `DIST`, `SPEED`, and the catchment test keep the real time. This applies to drive access only, which is where the shortfall is.

`CRT_TermNodes` (default `'50024,10046'`, Provo Central and Ogden Central in 2023) lists the terminals. A forecast with a different end of the line lists its own.

## Files

| File | What it is |
|---|---|
| `_build_from_tdm.py` | Builds the two script copies and the driver from the pinned `tdm/`, asserting every substitution; also checks the factor files the switches assume. Rerun when `tdm_ref` moves to a version where 04, 05, the CRT factor files, or the driver changed |
| `04_Create_drive_access_links_CRTTerminal.s` | Option B (generated) |
| `05_Skim_Tran_CRTTerminal.s` | Option A: CRT skims read the factor files from `Temp\4_ModeChoice\` (generated) |
| `write_terminal_fac.py` | Writes those factor files; run by Cube with the TDM's Python |
| `../hail-mary/__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics_CRTTerminal.s` | C96's driver with STEP4_04 and STEP4_05 on the copies, and `StopAfterModeChoice` (generated) |
| `../CustomGeneralParameters.block` | The switches' defaults |

## Runs

Each run copies C96's finished run (`start_from_copy: C96`), reruns from STEP4_04 through mode choice, transit assignment, and the mode choice reports, and stops (`StopAfterModeChoice: 1`). Mode choice calibration is off, so the constants are the same in every run. Curation takes mode choice outputs only (`outputs.final_assignment: false`): the copied folder's final assignment is C96's.

| Run | Change | Purpose |
|---|---|---|
| I02.01 | None (switches at stock) | Control and smoke test; every other run compares with it |
| I02.02 | A: terminal wait weight 1.0 | Wait-based benefit |
| I02.03 | B: 5-minute drive credit | Drive-access benefit, small |
| I02.04 | B: 10-minute drive credit | Drive-access benefit, large |
| I02.05 (later) | The best of the above, Provo only if Ogden overshoots, with mode choice calibration on | What the constants do |

## Checks

- **I02.01 matches its inputs:** the copied factor files equal the stock ones (curated as `FAC_8_CRT_*.FAC`), and boardings are C96's at C96's starting constants.
- **Skimmed drive time unchanged in I02.03 and I02.04** (`skm_d8_*` `DRIVETIME`, `DRIVEDIST`) for the same station. If Voyager took a non-transit leg's time from `COST` instead of `DIST` / `SPEED`, the credit would leak into the skimmed time, and so into mode choice.
- **I02.02's factor files** carry the terminal line.

## What to measure

- Boardings at all 16 stations by walk and drive access, against counts and the OBS: Provo against Orem, and Ogden against Roy and Clearfield.
- Total CRT boardings and the regional transit share.
- In I02.05, the CRT constants as head-start minutes, before and after.
