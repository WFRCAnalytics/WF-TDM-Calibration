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

**B. Credit on drive-access links to terminal lots** (`CRT_TermDriveCredit`, CRT in-vehicle minutes, default 0 = stock). In 04, a terminal lot is ranked and costed at the drive time less `CRT_TermDriveCredit / CRT_DriveRunFactor` (2.7, the drive-access weight; the build checks it), at least 0.1 minute. Ranking matters: a zone can only use a lot that is one of its 2 closest. `DIST`, `SPEED`, and the catchment test keep the real time. This applies to drive access only, which is where the shortfall is. (The skimmed drive time did not keep the real time: see Results, "Mistake".)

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

## Results (2026-12-08)

Weekday station volume: the mean of boardings and alightings, as UTA's counts are (`station_boardings.py`). Mode choice constants are the same in every run.

| Station | Count | I02.01 (stock) | I02.02 (wait 1.0) | I02.03 (credit 5) | I02.04 (credit 10) |
|---|---|---|---|---|---|
| Provo Central | 1,983 | 827 | 1,321 | 1,308 | 1,369 |
|   drive access (OBS ~966) | | 235 | 692 | 716 | 777 |
| Orem Central | 1,307 | 1,534 | 1,199 | 1,220 | 1,212 |
| Murray Central | 1,608 | 1,445 | 1,567 | 1,572 | 1,598 |
| Salt Lake Central | 1,181 | 1,475 | 1,510 | 1,512 | 1,550 |
| North Temple | 2,224 | 2,201 | 2,249 | 2,251 | 2,306 |
| Roy | 413 | 520 | 441 | 493 | 440 |
| Ogden Central | 1,145 | 1,142 | 1,270 | 1,210 | 1,317 |
| All 16 stations | 15,225 | 13,094 | 13,506 | 13,521 | 13,749 |
|   drive access | | 8,169 | 8,504 | 8,598 | 8,830 |
|   walk access | | 4,925 | 5,002 | 4,922 | 4,919 |

The other stations move by 6 or fewer.

- **Every option moves Provo-area drivers from Orem to Provo.** Provo Central goes from 42% of its count to 66-69%, and Orem from 117% to 92-93%. The gain is drive access, as the survey says it should be. Provo stays about 600 under its count in every run.
- **Ogden overshoots.** It matched its count at stock and ends 6-15% over. Roy comes down toward its count with the wait weight and the 10-minute credit.
- **Riders added downtown are alightings.** Murray Central, Salt Lake Central, and North Temple gain because more trips start at the terminals.
- **The wait weight (I02.02) also adds walk riders** (+77): it applies to walk and drive access.

### Mistake: the drive credit leaked into mode choice

Option B was meant to change only which lot a zone drives to, with the skims keeping the real drive time (Checks, above). It didn't. Voyager takes a non-transit leg's skimmed time from the link's `COST`, which carries the credit, and not from `DIST` and `SPEED`. In `skm_d8_Pk`, for about 431,000 origin-destination pairs whose drive leg ends at a terminal lot, `DRIVETIME` is lower than I02.01's by exactly the credit ÷ 2.7: 1.85 minutes in I02.03 and 3.70 minutes in I02.04, with `DRIVEDIST` unchanged. I02.02's skims are real times (788 pairs differ, by +0.08 minutes, from rerouting).

So mode choice saw a faster drive to the terminals in I02.03 and I02.04. Their extra drive riders (+429 and +661, against +335 for the wait weight) mix two effects, a cheaper terminal lot and a faster drive, and they don't measure Option B as designed. The check that would have caught this before the runs (compare `DRIVETIME` on a credited path) was planned but only made after I02.04 finished. A fixed Option B would give the credited links their own mode, with the same factors, and add the credit back in the skim, so the skimmed time is real. It wasn't rerun: the wait weight does the job without it.

### Decision

The terminal wait weight (Option A, 1.0 at Provo Central and Ogden Central) was adopted in WF-TDM-Development on branch `feature/crt-terminal-wait-weight` (`204db875`). It's `CRT_TermWaitFactor` in `GeneralParameters.block`. The `FAC_8_CRT_*.FAC` files carry `WAITFACTOR = @CRT_TermWaitFactor@, NODES=@CRT_TermNodes@`. PUBLIC TRANSPORT doesn't fill `@tokens@` in factor files (`F(028): ... must be numeric`), so `05_Skim_Tran.s` runs `_Python/write_crt_fac.py` first. It takes the end-of-line stations from the scenario's CRT line files: each CRT line's first and last stop, unless another CRT line passes through. It writes the filled copies to the scenario's `0_InputProcessing\Transit`. Stations found: 2023 Provo Central 50024 and Ogden Central 10046; 2036–2055 50014 and 10059. The mode choice constants were calibrated at 2.0 and need recalibrating with it (the planned I02.05).
