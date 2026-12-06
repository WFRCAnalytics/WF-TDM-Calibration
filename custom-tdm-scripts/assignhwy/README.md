# Final Highway Assignment: Outer Loop, Step Cost and HOT Toll Fixes

WF-TDM calibration · December 6, 2026

## Summary

The midday (MD) and evening (EV) final highway assignments stop short of their convergence targets, and every HOT lane toll in the final assignment ends at the $2.00 maximum. Three problems in the stock TDM code explain this. Each now has a fix in this repo's custom copy of the final assignment, each behind a switch that defaults to stock behavior.

| Problem | Effect | Fix | Status |
| --- | --- | --- | --- |
| 1. Step size measured on travel time; paths built on generalized cost | MD and EV stall above their gap targets | Step-size cost uses the paths' generalized cost, set per period | Built; not yet run |
| 2. HOT tolls and ramp penalties recalculated inside every equilibrium iteration | Prices move under the assignment as it converges | Prices frozen within an assignment; optional outer loop updates them between assignments | Tested in C96 |
| 3. HOT toll calculation | Every HOT toll goes to the $2.00 maximum in every period | Count zone volume fresh each iteration, as an hourly per-lane volume | Built; not yet run |

Problem 3 has been in the TDM since v9.0 Beta (December 2022), so it affects every calibration run. C96 showed that freezing prices does not stop the MD and EV stalls, which points to problem 1. The fixes for problems 1 and 3 still need a model run: Cube's license server has been unavailable since about 2 AM on December 6.

## How the stock final assignment works

Each period (AM, MD, PM, EV) is assigned on its own with Cube's equilibrium method (`COMBINE=EQUI`). It repeats one cycle until the relative gap reaches the target, or until the step size has been 0 three times:

1. Build each vehicle class's shortest paths on the current link costs and load all of that class's trips onto them (an all-or-nothing load).
2. Choose a step size, LAMBDA, between 0 and 1: how far to move the current volumes toward that new load. Cube picks the step that most reduces an objective computed from each link's `COST` function.
3. Average: new volume = old volume + LAMBDA × (all-or-nothing volume − old volume). Update congested travel times from the new volumes.
4. Recalculate HOT lane tolls and managed-motorway ramp penalties from the new volumes, and rebuild each class's path cost.

The path cost each class uses is a generalized cost in minutes:

- congested travel time;
- distance × operating cost per mile ÷ value of time (different for work, personal, external and each truck class);
- ramp penalty × ramp penalty weight;
- toll ÷ value of time for tolls, on toll-eligible classes;
- for medium and heavy trucks: a truck speed penalty, all multiplied by a county truck cost factor.

The step-size objective in step 2 uses only travel time (`COST = TIME`, the stock setting). Relative gap targets are 0.0001 for AM, MD and PM and 0.00001 for EV.

## Problem 1: step size and path cost disagree

The paths are chosen on generalized cost, but the step size is chosen on travel time alone. Near equilibrium, a new all-or-nothing load can be cheaper in generalized cost without being faster. Cube then finds no step that lowers the time-based objective, sets LAMBDA to 0, and after three zeros stops with the gap above target.

This bites in MD and EV, not AM and PM. In the peaks, congestion makes travel time change sharply with volume, so time dominates route choice and the mismatch stays below the gap target. Off-peak, most links are well under capacity and their travel time barely moves with volume. Route choice there turns mostly on distance cost and penalties, which the step size never sees.

The stalls began with changes that make time-cheapest and cost-cheapest routes disagree more often:

| Run | Change | MD final gap (target 0.0001) | EV final gap (target 0.00001) |
| --- | --- | --- | --- |
| C87 | — | 0.000096 | 0.000003 |
| C88 | Freeway free-flow speed factor 0.95 → 0.90 | 0.003860, step 0 from iteration 2 | 0.000003 |
| C92 | — | 0.001349 | 0.000003 |
| C93 | Frontage-road network | 0.006438 | 0.001385 |
| C94 | Back to the earlier network | 0.000631 | 0.001442 |

C94 returned to the pre-C93 network, yet EV stayed stalled at almost the same gap, so the frontage network alone does not explain EV. The C88 and C93 links are inferences from timing, not tested causes.

**Fix (built, not yet run).** With `AsgnGenCost_FinAsgn_<period> = 1`, that period's step-size `COST` becomes the volume-weighted average of the classes' generalized costs — the same costs the paths are built on, so the step size and the paths aim at the same target. The switch is set per period; the test runs (C96, C97) turn it on in all four, so every period uses the same logic.

## Problem 2: prices change inside the equilibrium

Equilibrium assignment converges only if each link's cost depends on volume in a fixed, consistent way while the step size is chosen. The stock script breaks that by recalculating two prices every iteration (step 4 above):

- **HOT tolls** are set from the average volume across a whole HOT zone, then rounded to 5 cents, so they move in jumps.
- **Managed-motorway ramp penalties** depend on the volume on the freeway links downstream of the ramp, not the ramp itself.

The gap is then measured against a moving target. The base year has no managed-motorway links, so in practice only the HOT tolls move.

**Fix (tested in C96).** `AsgnFreezeCtrl_FinAsgn = 1` holds tolls and ramp penalties at their starting values for the whole assignment. Optionally, `AsgnOuterIters_FinAsgn` wraps each period in an outer loop, the standard way to handle prices that respond to volume:

1. Inner loop: assign to convergence with prices fixed.
2. Recalculate the tolls and penalties that loop's converged volumes call for.
3. Average them into the current prices with weight 1/round (method of successive averages): round 1 takes the new values in full, later rounds blend them in.
4. Stop when no toll changes by more than 5 cents and no ramp penalty by more than 0.1 minute, or at the round limit.

**What C96 showed.** C96 reran C94's final assignment with prices frozen, the outer loop on (up to 5 rounds), and the stock time-only step size. Every period stopped after 2 rounds. Round 1 moved every toll to the $2.00 maximum (problem 3); the largest move was 170 cents, from a 30-cent input toll. Round 2 changed nothing because the tolls were already at the cap. MD and EV still stalled (see Results). Freezing prices did not remove the stalls, so prices changing inside the loop are not their cause. Because the toll calculation itself is wrong, the outer loop's toll updates are not usable until problem 3 is fixed.

## Problem 3: every HOT toll ends at the $2.00 maximum

The final assignment's toll calculation works from each HOT zone's average volume (zone vehicle-miles ÷ zone lane-miles). It charges the $0.25 minimum up to 725 vehicles, follows two fitted curves from UDOT data between 725 and 1,430, and charges the $2.00 maximum above 1,430. Those thresholds are hourly volumes per lane. Two mistakes push every zone past 1,430:

1. **The zone volume is never reset.** Each iteration adds its vehicle-miles to the previous total, so by iteration 10 the "average volume" is roughly 10 times the real one.
2. **Period volumes are compared with hourly thresholds.** AM and PM are 3-hour periods, MD 6 hours and EV 12 hours.

Either mistake alone is enough to reach the cap.

**Fix (built, not yet run).** With `AsgnHOTTollFix_FinAsgn = 1`, the zone total starts from 0 each iteration, and the volume is divided by the period's hours and the HOT lanes per link before the curve is applied. The hours are the same multipliers the TDM uses to build period capacities.

What the fixed calculation would charge at C94's final volumes (an estimate from those volumes, not a model run; 16 HOT zones):

| Period | Median zone volume, per period | Median zone volume, per hour | Input toll (network) | Stock final toll | Fixed toll (estimate) |
| --- | --- | --- | --- | --- | --- |
| AM | 1,376 | 459 | $0.30–$1.30 | $2.00 | $0.25–$1.20 |
| MD | 3,410 | 568 | $0.30–$0.85 | $2.00 | $0.25–$0.45 |
| PM | 2,771 | 924 | $0.30–$1.80 | $2.00 | $0.25–$2.00 (one zone at the cap) |
| EV | 2,761 | 230 | $0.30–$0.50 | $2.00 | $0.25 |

The input toll comes from a separate step between feedback loops (`2_EstimateHOTspeedtoll.s`), which prices each corridor from its congested speed. The fixed final-assignment tolls land in the same range as those input tolls, while the stock ones sit at the cap.

## HOT lanes are not used in the feedback loop, by design

The distribution feedback loop's highway assignments do not use HOT lanes at all, on purpose. Mode choice has not run yet at that point, so the model does not know which trips are carpools and which are drive-alone trips that would pay a toll. The TDM accounts for the HOT lanes with added capacity on the freeway mainline lanes instead. Tollways keep their per-mile toll, and ramp penalties still update.

After the feedback loop, mode choice's auto skims price HOT lanes at the network's input tolls (`03_Skim_auto.s` reads `HOT_CHRG<period>`), and the final assignment applies its own calculated toll (problem 3).

## Before and after: the switches

All changes live in this folder, the custom copy of the final assignment, generated from the pinned TDM files by `_build_from_tdm.py`; nothing in the TDM itself is edited. A run uses them only through the `_ConsistentAsgn` driver script, and every switch defaults to stock behavior (`custom-tdm-scripts/CustomGeneralParameters.block`).

| Switch | Default (stock) | When on |
| --- | --- | --- |
| `AsgnGenCost_FinAsgn_AM`, `_MD`, `_PM`, `_EV` | 0: step size on travel time | 1: step size on the volume-weighted generalized cost the paths use, for that period (PM also covers the PM 1-hour assignment) |
| `AsgnFreezeCtrl_FinAsgn` | 0: tolls and ramp penalties recalculated every iteration | 1: held at their starting values for the whole assignment |
| `AsgnOuterIters_FinAsgn` | 1: a single assignment | Up to that many outer-loop rounds (at most 10), prices updated between rounds |
| `AsgnOuterTolToll_FinAsgn` | 5 cents | Outer loop stops when no toll changes by more than this |
| `AsgnOuterTolRamp_FinAsgn` | 0.1 minute | Outer loop stops when no ramp penalty changes by more than this |
| `AsgnHOTTollFix_FinAsgn` | 0: zone volume accumulated across iterations, period volume vs hourly thresholds | 1: zone volume counted fresh each iteration, as hourly volume per lane |

Files in this folder:

- `_build_from_tdm.py` — regenerates the two Cube files below from the pinned `tdm/` copies. Edit this, not the generated files, and re-run it if `tdm_ref` moves.
- `02_Assign_AM_MD_PM_EV_ConsistentCost.s` — the period assignments, each wrapped in the outer loop.
- `4pd_mainbody_managedlanes_ConsistentCost.block` — the assignment block with the step-cost, freeze and toll-fix switches.

Two outputs come with the changes:

- **Applied tolls.** Curation exports the toll each HOT charge link actually carried at the end of the final assignment, by period, as `_HOT_Tolls - Final Assign.csv` (`src/tdmcalib/hot_tolls.py`), and the assignment report shows it under Final HOT Lane Tolls. `tdmcalib collect-hot-tolls --run <id>` backfills runs whose working networks are still on disk (C80 to C96).
- **Convergence history.** With the outer loop, each round's gap history and the largest price change per round are written for the Model Convergence report page.

## Results so far

Freezing prices and running the outer loop (C96) left MD and EV stalled at nearly the same gaps as stock (C94). C96 is a copy of C94 with only the final assignment rerun, so the two differ only in the assignment settings.

| Period | Target | C94 stock: final gap | C96 frozen prices + outer loop: final gap (round 2) | Met in C96? |
| --- | --- | --- | --- | --- |
| AM | 0.0001 | 0.000053 | 0.000109 | Just misses |
| MD | 0.0001 | 0.000631 | 0.000488 | No: step size 0 from iteration 8 |
| PM | 0.0001 | 0.000083 | 0.000082 | Yes |
| EV | 0.00001 | 0.001442 | 0.001442 | No: step size 0 from iteration 3 |

Neither the generalized-cost step size (problem 1) nor the toll fix (problem 3) has completed a run yet.

## Next steps

All of these wait on Cube's license server.

1. **Test problem 1 alone (C96).** Rerun C94's final assignment with the generalized-cost step size in all four periods, prices frozen at the network's input tolls, and no outer loop. Success: MD and EV reach their gap targets, and AM and PM still do.
2. **Test problem 3 (C97).** C96's settings plus the toll fix and the outer loop (up to 5 rounds), so the corrected tolls are updated between equilibria. Check the applied tolls against the estimates above.
3. **Backfill applied tolls** for C80 to C96 with `tdmcalib collect-hot-tolls`, so the assignment report shows what each run actually charged.
4. **Take the toll fix to the TDM repo.** Problem 3 is TDM code; once tested here, the change belongs on a branch there.
