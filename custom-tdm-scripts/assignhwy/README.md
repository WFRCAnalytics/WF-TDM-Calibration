# Final Highway Assignment: Convergence Findings and Fixes

> Investigation **I01-final-assignment** (`investigation-configs/I01-final-assignment/`). Runs I01.01–I01.04 were numbered C96–C99 until 2026-12-07, then I01–I04 until 2026-12-08; commits before then use the old IDs. Charts: the report's [Final Assignment Convergence](https://wfrcanalytics.github.io/WF-TDM-Calibration/report/investigations/I01-final-assignment.html) page.

WF-TDM calibration · December 7, 2026 (updated as tests finish)

## Summary

The midday (MD) and evening (EV) final highway assignments stall above their relative gap targets, and every HOT lane toll in the final assignment ends at the $2.00 maximum. This folder holds a custom copy of the final assignment with a fix for each problem found, each behind a switch that defaults to stock behavior. Test runs I01.01 and I01.02 rerun C94's final assignment only, so they differ from C94 and from each other only in these switches.

| # | Problem | Effect | Fix (switch) | Status |
| --- | --- | --- | --- | --- |
| 1 | Step size and gap measured on travel time; paths built on generalized cost | MD and EV stall; Cube's reported gap is not a true gap (see "What the gap is telling us") | Step-size cost = the paths' volume-weighted generalized cost (`AsgnGenCost_FinAsgn_<period>`) | Tested (I01.01, I01.03): removes MD's stall; Cube's gap is still not a true gap, so convergence is judged with the independent check |
| 2 | HOT tolls and ramp penalties recalculated inside every equilibrium iteration | Prices move under the assignment as it converges | Prices held fixed within an assignment (`AsgnFreezeCtrl_FinAsgn`); outer loop updates them between assignments (`AsgnOuterIters_FinAsgn`) | Tested: works, but doesn't remove the stalls |
| 3 | HOT toll calculation | Every toll goes to the $2.00 maximum in every period | Zone volume counted fresh each iteration, as hourly per-lane volume (`AsgnHOTTollFix_FinAsgn`) | Tested: tolls settle in 2 to 4 outer rounds |
| 4 | Trucks have their own congestion curve | The equilibrium problem stops being well posed; a likely cause of the stalls | Trucks see the autos' congested time (`AsgnFreezeTrk_FinAsgn`) | Tested (I01.01, I01.02): part of the documented setup; truck VMT within about 1% |
| 5 | EV's gap target is 10 times tighter than the other periods' | EV never reaches 0.00001 | EV uses 0.0001, as the other periods do (no switch: always on in the custom script) | Done here; to be applied in the TDM repo |
| 6 | County truck cost factors (`*_FwyTruckCostFac`, `*_NonFwyTruckCostFac`) | With them, MD's true gap is 8 times Cube's and EV stalls at step size 0, even with the truck fix | Not chosen yet: the mechanism is still to be found | Found (I01.05, 2026-12-08): with the factors at 1, the true gap matches Cube's |

Problems 1, 3, 4, and 5 are TDM code. Once a combination is settled here, it belongs on a branch in the TDM repo; nothing under `tdm/` is edited from this repo.

## How the stock final assignment works

Each period (AM, MD, PM, EV) is assigned on its own with Cube's equilibrium method (`COMBINE=EQUI`, `ENHANCE=2`: bi-conjugate Frank-Wolfe). It starts from the feedback loop's congested times (`FromScenario=0` reads them from `Distrib_Network__Summary.net`), not free flow, and repeats one cycle:

1. Build each vehicle class's shortest paths on the current link costs and load all of that class's trips onto them (an all-or-nothing load).
2. Choose a step size, LAMBDA, between 0 and 1: how far to move the current volumes toward that new load. Cube picks the step that most reduces an objective computed from each link's `COST`.
3. Average: new volume = old volume + LAMBDA × (all-or-nothing volume − old volume). Update congested travel times from the new volumes.
4. Recalculate HOT lane tolls and managed-motorway ramp penalties from the new volumes, and rebuild each class's path cost.

It stops when the relative gap reaches the target, when LAMBDA reaches 0 (`ALLOWLAMBDA0`, on by default), or at the iteration limit (stock 100).

The path cost each class uses is a generalized cost in minutes:

- congested travel time;
- distance × operating cost per mile ÷ value of time (different for work, personal, external, and each truck class);
- ramp penalty × ramp penalty weight;
- toll ÷ value of time for tolls, on toll-eligible classes;
- for medium and heavy trucks: a truck speed penalty, all multiplied by a county truck cost factor.

The step size and the gap use only travel time (`COST = TIME`, the stock setting).

**Gap targets.** `GeneralParameters.block` has had the same targets since v9.0 Beta (December 2022): 0.01 for feedback loops 1 and 2, 0.001 for loop 3, and 0.0001 from loop 4 and for the final assignment. The stock script divides EV's target by 10 (0.00001) in both the feedback loop and the final assignment. 0.0001 is the level Boyce, Ralevic-Dekic, and Bar-Gera (2004) found needed for stable link flows.

## What the gap is telling us

### The stock gap often "converges" through one sudden drop

The I01.02 AM assignment (round 1) shows the pattern:

| Iteration | Step size | Gap |
| --- | --- | --- |
| 12 | 0.152 | 0.00120 |
| 13 | 0.028 | 0.00096 |
| 14 | 0.029 | 0.00061 |
| 15 | 0 | **0.0000049** (target met) |

A step of about 3% of the volume, the same size as the step before it that cut the gap by 20%, is followed by a 125-fold drop.

This is not specific to I01.02. Across the stock final assignments in C80 to C95 (67 period runs):

- 41 met their target. In 29 of them the last step was under 1% of the volume, and in 24 the gap fell more than 5-fold at the last iteration (median 6.6-fold, up to 194-fold).
- The same kind of drop happens mid-run, and then the gap bounces back. C94 PM went 0.0021 → 0.0003 → 0.0010 at iterations 11 to 13, and 0.0015 → 0.0002 → 0.0016 at iterations 17 to 19, on steps of about 2%. A run that happens to dip below the target on such an iteration stops there.
- Away from those dips, the gap moves between 0.8 and 1.6 times its previous value at most iterations (interquartile range of the change, 1,036 non-final iterations).

**Timing.** With a step of 0 the volumes don't change, so the gap at the next iteration is the same (MD in C94 and I01.02 sits at one value for three iterations). When a step-0 iteration shows a different gap from the one before it (C89 AM, iteration 21), the new value then holds. So the gap reported at an iteration describes the volumes left by the previous iteration's step. The I01.02 AM drop therefore belongs to iteration 14's 3% step, not to a step of 0.

**What we take from it.** A gap that swings 5- to 10-fold on steps of 2% to 3%, and then swings back, is not a stable measure of distance from equilibrium. The independent check below shows why.

### The true gap (independent check)

`src/tdmcalib/gap_check.py` computes the user-equilibrium gap directly from a finished assignment:

    gap = sum over classes k and links a of c_ka × (v_ka − aon_ka) / sum of c_ka × v_ka

where c_ka is class k's own generalized cost on link a at the final congested times and applied tolls and ramp penalties, v_ka the final class volume, and aon_ka the class's all-or-nothing load on its cheapest paths at those costs. The cheapest paths come from Cube itself: a copy of the assignment block runs one iteration in a work folder with every class cost set from the loaded network. One period takes about 2 minutes. `gap_check.rerun()` reruns a period's last round stopped at a chosen iteration; the reruns reproduce the original iteration log to every digit, so the check can be lined up with Cube's numbers iteration by iteration.

**What Cube's gap is.** With the stock (time) step-size cost, Cube's gap is link travel time × (total PCE volume − all-or-nothing PCE volume), over travel time × volume, where the all-or-nothing loads are on each class's generalized-cost paths. Computed that way on the same volumes, it reproduces Cube's value exactly (I01.02 AM, volumes after 13 iterations: 0.000579 both). Cube calculates it correctly, but it is a mixed measure: paths chosen on generalized cost and valued at time alone can sum to near zero, or below, while the classes are still well off their cheapest paths. That is the drop. With the generalized step-size cost (I01.01, I01.03) Cube's gap uses one volume-weighted average cost per link; it still drops (I01.01 PM 0.00083 → 0.000041, true gap 0.00089 → 0.00080), and our version of it falls the same way, though not to Cube's exact values.

**True gaps at the end of each run:**

| Run, period | Cube's final gap | True gap |
| --- | --- | --- |
| C94 AM (stock) | 0.000053 (drop) | 0.00047 |
| I01.02 AM | 0.000013 (drop) | 0.00063 |
| I01.01 PM | 0.000041 (drop) | 0.00063 |
| I01.01 EV | 0.00049 (stalled) | 0.00012 |
| I01.03 AM | 0.000012 (drop) | 0.00022 |
| I01.03 MD | 0.000032 (drop) | 0.00026 |
| I01.03 PM | 0.000095 | 0.00098 |
| I01.03 EV | 0.00049 (stalled) | 0.00012 |

So: every drop below the target is an artifact; runs that "met" 0.0001 that way ended between 0.0002 and 0.0006. EV's "stall" is the reverse: Cube overstates it, and EV is close to the target. We judge convergence by the true gap from here on, not by Cube's.

**More iterations, I01.03 PM.** Rerunning I01.03's last PM round from the same starting volumes and tolls (`gap_check.rerun`, Cube's own target set out of reach):

| Iterations | Cube's gap | True gap |
| --- | --- | --- |
| 16 (as run) | 0.000095 | 0.00098 |
| 40 | 0.00023 | 0.00038 |
| 65 (cap 100; Cube stopped when its step size reached zero) | 0.000056 | 0.00019 |

The true gap keeps falling with more iterations but is still about twice the 0.0001 target after 65. Iterations alone will not reach 0.0001 in PM at a practical cost; the choices (a minimum iteration count, a stricter Cube target, the true gap in the stopping test, or a looser target) are still open.

### Others' experience

No Cube user reports of this pattern turned up. Bentley's documentation covers the stopping rule (`ALLOWLAMBDA0`) and says that under equilibrium assignment "it is not easy to identify the last iteration," but doesn't define when in an iteration the gap is calculated. AequilibraE had a related, smaller problem: its reported gap described the flows before the final step, about 30% off on a test network (issue #885, fixed in version 2.0).

### Cube's documented method for multiclass assignment

Bentley's "Using the Highway Program" and Examples 8 and 9 describe this case, classes building paths on their own costs:

- `COST` should be the volume-weighted average of the class costs: "This allows HIGHWAY to compute the total cost and convergence measures based on the variable COST."
- Under equilibrium assignment, `COST` "cannot contain LW variables that are function of volume changes."

The stock script follows neither. Problem 1's fix is the first rule; problems 2 and 4's fixes make the second true (tolls, ramp penalties, and truck terms fixed within an assignment). I01.01's current run is the first with all three on.

## Problem 1: step size and path cost disagree

The paths are chosen on generalized cost, but the step size (and the gap) are chosen on travel time alone. Near equilibrium, a new all-or-nothing load can be cheaper in generalized cost without being faster. Cube then finds no step that lowers the time-based objective, sets LAMBDA to 0, and stops with the gap above target.

This bites in MD and EV more than AM and PM. Off-peak, most links are well under capacity and travel time barely moves with volume, so route choice turns mostly on distance cost and penalties, which the step size never sees.

The stalls began with changes that make time-cheapest and cost-cheapest routes disagree more often:

| Run | Change | MD final gap (target 0.0001) | EV final gap (target 0.00001) |
| --- | --- | --- | --- |
| C87 | — | 0.000096 | 0.000003 |
| C88 | Freeway free-flow speed factor 0.95 → 0.90 | 0.003860, step 0 from iteration 2 | 0.000003 |
| C92 | — | 0.001349 | 0.000003 |
| C93 | Frontage-road network | 0.006438 | 0.001385 |
| C94 | Back to the earlier network | 0.000631 | 0.001442 |

The C88 and C93 links are inferences from timing, not tested causes.

**Fix.** With `AsgnGenCost_FinAsgn_<period> = 1`, that period's step-size `COST` is the volume-weighted average of the classes' generalized costs. Only non-negative class volumes are counted: the equilibrium combination leaves slightly negative class volumes on a few nearly unused links, and the first I01.01 attempt divided by totals near 0 on six EV ramps, giving costs of about 680,000 minutes and an EV gap of 447. With the fix, an EV-only test in I01.01's folder stalled at 0.00048, with no sudden drop.

**Result (I01.01, with the truck fix, no outer loop or toll fix, 20-iteration cap).**

| Period | I01.01: generalized step | I01.02: time step (same truck fix) | C94: stock |
| --- | --- | --- | --- |
| AM | 0.00025 at the cap; steady decline, no drop | Drop at iteration 15 (0.0006 → 0.000005) | Drop at iteration 20 |
| MD | **Met target**, iteration 9 (0.000051); no step 0 | Step 0, stalled at 0.00023–0.00041 | Stalled at 0.00063 |
| PM | Met target through a drop, iteration 19 | Cap, 0.0013 | Met through a drop |
| EV | Step 0 from iteration 3, stalled at **0.00048** | Stalled at 0.00142 | Stalled at 0.00144 |

The generalized step size removed MD's stall and cut EV's to a third; the truck fix alone (I01.02) did neither. This is Cube's documented setup, and the step-size cost the TDM should use. EV is the one period that still stalls.

**First I01.01 attempt (before that fix).** Every period was well above the time-based gaps: AM 0.0036 at best (0.0057 at iteration 20), MD 0.0031 at best (stalled at 0.0138), and PM 0.0014 at best (0.0138 at iteration 20). These used the faulty weighting, so they are not a clean result, but they suggest that on the cost the paths actually use, the assignment is further from equilibrium than the stock gap says.

## Problem 2: prices change inside the equilibrium

Equilibrium assignment converges only if each link's cost depends on volume in a fixed, consistent way. The stock script recalculates two prices every iteration (step 4 above):

- **HOT tolls** are set from the average volume across a whole HOT zone, then rounded to 5 cents, so they move in jumps.
- **Managed-motorway ramp penalties** depend on the volume on the freeway links downstream of the ramp.

The base year has no managed-motorway links, so in practice only the HOT tolls move; ramp penalties have not changed in any test.

**Fix.** `AsgnFreezeCtrl_FinAsgn = 1` holds tolls and ramp penalties at their starting values for the whole assignment. `AsgnOuterIters_FinAsgn` wraps each period in an outer loop (Sheffi 1985, ch. 8, diagonalization), the standard way to handle prices that respond to volume:

1. Inner loop: assign with prices fixed.
2. Recalculate the tolls and penalties that loop's volumes call for.
3. Average them into the current prices with weight 1/round: round 1 takes the new values in full, later rounds blend them in.
4. Stop when every toll is within 5 cents of what the round's volumes call for, and every ramp penalty within the ramp tolerance, or at the round limit. The test compares the called-for value with the one the round used, before averaging, so a small averaging weight can't make it pass early.

Each round starts from the feedback loop's congested times, as the stock assignment does; only the prices carry over between rounds.

**Stepped gap targets.** As the feedback loop steps its own targets (0.01, 0.01, 0.001, then 0.0001), the outer loop can run its early rounds to a looser gap (`AsgnOuterGapEarly_FinAsgn`, e.g. 0.001): they only need volumes good enough to update the prices, which will change again. Once a round leaves the prices within tolerance, one more round runs to the full target and the loop stops after it if the prices still hold; the last allowed round also uses the full target. This saves run time; it does not address the stalls, which happen at a step size of 0 whatever the target. Because each round restarts from the feedback-loop times, the final round still converges from the start.

**PM tolls in I01.03.** The largest difference between the toll a round used and what its volumes called for was 65¢, 0, 10¢, then 6.7¢ (`_OuterLoop - Final Assign.csv`). Round 2, at the loose 0.001 target, called for the tolls it used, so round 3 ran to the full target, and its volumes called for tolls up to 10¢ different. The volumes of a loosely converged round are not a reliable test that prices have settled: PM's HOT zones sit near the steep top of the toll curve (zones 145, 150, 155, 250, and 260 near 1,430 vehicles per lane-hour, zone 255 at the maximum), where small volume differences move the toll a lot. By the last round the tolls had settled: each zone's toll was within 5¢ of what its volumes called for, and only zone 260 differed at all (175¢ used, 180¢ called for). That meets the 5¢ tolerance, so a higher round limit would have stopped PM at round 5 anyway. I01.04 (round limit 10) confirmed it: PM ran a fifth round, which changed only zone 260 (173¢ to 175¢), called for no toll more than 5¢ off, and stopped. AM, MD, and EV stopped at round 3 as in I01.03. I01.04's final networks, assignment statistics, and true gaps match I01.03's to full precision, so the round limit was not holding back convergence. (Oddly, the fifth round's gap history ends slightly differently from the fourth's, 0.0000954 against 0.0000972, though the saved PM network matches I01.03's byte for byte apart from its header; not yet explained.) PM's poor true gap (0.00098) is therefore not the tolls: its final round stopped after 16 iterations, at one of Cube's false drops below the target.

**Result.** Freezing prices (first I01.01 attempt, stock step) left MD and EV stalled at nearly C94's gaps (MD 0.00049, EV 0.00144), so moving prices are not the cause of the stalls. It is still the documented way to price HOT lanes in an equilibrium.

## Problem 3: every HOT toll ends at the $2.00 maximum

The toll calculation works from each HOT zone's average volume (zone vehicle-miles ÷ zone lane-miles). It charges the $0.25 minimum up to 725 vehicles, follows two fitted curves from UDOT data between 725 and 1,430, and charges the $2.00 maximum above 1,430. Those thresholds are hourly volumes per lane. Two mistakes push every zone past 1,430:

1. **The zone volume is never reset.** Each iteration adds its vehicle-miles to the previous total, so by iteration 10 the "average volume" is roughly 10 times the real one.
2. **Period volumes are compared with hourly thresholds.** AM and PM are 3-hour periods, MD 6 hours, and EV 12 hours.

Either alone is enough to reach the cap. The problem has been in the TDM since v9.0 Beta (December 2022).

**Fix.** With `AsgnHOTTollFix_FinAsgn = 1`, the zone total starts from 0 each iteration, and the volume is divided by the period's hours and the HOT lanes per link before the curve is applied.

Estimated from C94's final volumes before the run (16 HOT zones):

| Period | Median zone volume, per hour | Input toll (network) | Stock final toll | Fixed toll (estimate) |
| --- | --- | --- | --- | --- |
| AM | 459 | $0.30–$1.30 | $2.00 | $0.25–$1.20 |
| MD | 568 | $0.30–$0.85 | $2.00 | $0.25–$0.45 |
| PM | 924 | $0.30–$1.80 | $2.00 | $0.25–$2.00 (one zone at the cap) |
| EV | 230 | $0.30–$0.50 | $2.00 | $0.25 |

**Result (first I01.02 attempt: toll fix, outer loop, stock step).** Tolls settled within the 5-cent tolerance in 2 rounds in AM, MD, and EV. PM was still moving 8.3 cents after round 4 and stopped at the 5-round limit. The largest change per round:

| Period | Round 1 | Round 2 | Round 3 | Round 4 | Round 5 |
| --- | --- | --- | --- | --- | --- |
| AM | 100¢ | 5¢ | | | |
| MD | 55¢ | 0 | | | |
| PM | 65¢ | 35¢ | 12.5¢ | 8.3¢ | (limit) |
| EV | 25¢ | 0 | | | |

Gaps were the same as C94's: MD stalled at 0.00061 and EV at 0.00144. Curation exports the tolls each HOT link carried at the end (`_HOT_Tolls - Final Assign.csv`, shown on the assignment report page).

## Problem 4: trucks have their own congestion curve

Medium and heavy truck path costs add a truck speed penalty computed from distance ÷ (congested speed − a speed reduction), and the county truck cost factor multiplies the whole cost, travel time included. Both are recalculated from congested speed every iteration, so trucks respond to congestion on a different curve from autos.

Multiclass equilibrium is a well-posed (convex) problem when every class sees the same congested time plus terms that don't depend on volume (Dafermos 1972). PCEs are fine; class-specific congestion curves are not. Without that, the equilibrium may not be unique, and Frank-Wolfe has no guarantee of converging.

**Fix.** With `AsgnFreezeTrk_FinAsgn = 1`, the truck speed penalty is held at its starting (feedback-loop) value, and the county factor applies in full to the fixed terms but only to the starting time, not to changes in time:

truck cost = congested time + (fixed terms + truck penalty at start) × county factor + (county factor − 1) × starting time

At the starting times this equals the stock truck cost exactly, so trucks start where they always have; only their response to congestion during the assignment changes. A later step could update the truck terms between outer rounds, as the tolls are.

**Result (I01.02: toll fix, outer loop, stock step, truck fix).**

| Period | Round | Gap where it ended | How it ended |
| --- | --- | --- | --- |
| AM | 1 | 0.0000049 | Sudden drop at iteration 15; 0.00061 at iteration 14 |
| AM | 2 | 0.000013 | Sudden drop at iteration 15; 0.00058 at iteration 14 |
| MD | 1 | 0.00023 | Step 0 from iteration 6 |
| MD | 2 | 0.00041 | Step 0 from iteration 5 |
| PM | 1 | 0.0014 | Iteration cap |
| PM | 2 | 0.0013 | Iteration cap |
| EV | 1 | 0.00142 | Step 0 from iteration 3 |
| EV | 2 | 0.00142 | Step 0 from iteration 3 |

Tolls settled in 2 rounds in every period (the first I01.02 attempt needed 5 in PM). On its own, with the time-based step, the truck fix lowers MD's stall but doesn't remove it, and leaves EV's unchanged. Truck VMT stays within about 1% of C94: medium trucks on freeways +1.1%, heavy trucks on freeways +0.1%, and every class total within 0.1%. So the fix doesn't call for retuning the county truck factors.

## Problem 5: EV's gap target

The stock script asks EV for 0.00001, ten times tighter than the other periods, in both the feedback loop and the final assignment. EV has not reached it in the final assignment since C93. The custom final assignment uses 0.0001 for EV (`RelGapCriteria = RGAPCriteria_FinAsgn`); the feedback loop still uses the stock target. The scorecard and convergence pages use 0.0001 for every period.

## HOT lanes are not used in the feedback loop, by design

The feedback loop's highway assignments do not use HOT lanes. Mode choice has not run yet at that point, so the model does not know which trips are carpools and which are drive-alone trips that would pay a toll. The TDM accounts for the HOT lanes with added capacity on the freeway mainline lanes instead. After the feedback loop, `3_Distribute/2_EstimateHOTspeedtoll.s` sets each HOT zone's toll from the average general-purpose lane speed in the zone, a logistic curve fitted to UDOT data: toll = `HOT_Toll_Min` + (`HOT_Toll_Max` − `HOT_Toll_Min`) / (1 + e^(−0.15 × (48 − speed))), rounded to 5¢ (half the range at 48 mph; near the maximum below about 30 mph, near the minimum above about 65 mph). `HOT_Toll_Min`/`HOT_Toll_Max` are 25/200¢ in the base year and 25/300¢ in the Needs years. The tolls go into `HOT_CHRG<period>` on `Distrib_Network__Summary.net`. Mode choice's auto skims price HOT lanes at them (`03_Skim_auto.s`), and the final assignment starts from them (`start_toll` in `_HOT_Tolls - Final Assign.csv`), then sets its own from HOT-lane volumes (problem 3). So the model uses two toll rules: speed-based for mode choice, volume-based in the final assignment. The general-purpose speeds come from feedback-loop assignments without HOT lanes.

## Test runs

I01.01 and I01.02 cap each final assignment (each outer round) at 20 iterations (`AsgnMaxIters_FinAsgn: 20`; stock 100) to show the direction and size of a change quickly; I01.03 on use the stock 100. Compare runs at the same iteration, not against the target, when a period reaches the cap. I01.01 and I01.02 are reused until a method is settled; every attempt's record stays in `runs/<id>/run_info/`.

| Run (attempt) | Step-size cost | Prices | Outer loop | Toll fix | Truck fix | Result |
| --- | --- | --- | --- | --- | --- | --- |
| C94 | Time | Recalculated each iteration | — | — | — | AM and PM meet target through last-iteration drops; MD 0.00063 and EV 0.00144 stall |
| I01.01 (1st) | Time | Frozen | Up to 5 | — | — | MD and EV stall as C94 |
| I01.01 (2nd) | Generalized, faulty weighting | Frozen | — | — | — | Gaps 0.0014–0.0138; EV 447 from the weighting bug |
| I01.02 (1st) | Time | Frozen | Up to 5 | On | — | Tolls settle; gaps as C94 |
| I01.02 (2nd) | Time | Frozen | Up to 5 | On | On | Tolls settle in 2 rounds everywhere; AM drops at iteration 15; MD stalls lower (0.00023–0.00041); PM at the cap (0.0013); EV stalls (0.00142) |
| I01.01 (3rd) | Generalized | Frozen | — | — | On | MD meets target (0.000051, no step 0); AM 0.00025 at the cap, steady; PM meets target through a drop; EV stalls at 0.00048 |
| I01.03 | Generalized | Frozen | Up to 5 | On | On | Every fix, stepped targets (0.001, then 0.0001), stock 100-iteration limit. Stepped targets work. AM and MD tolls settle in 2 rounds (3 with the full-target round); PM hits the 5-round limit, but its final round's tolls are settled (see "PM tolls in I01.03"); EV identical to I01.01. True gaps: AM 0.00022, MD 0.00026, PM 0.00098, EV 0.00012 (Cube: three met the target through drops, EV stalled) |

### I01.05: class ladder (MD and EV)

With every fix on (I01.04), EV's step size still drops to 0 at iteration 3, and MD and EV end above 0.0001 by the true gap. I01.05 asks which part of the multiclass setup brings that on. It reruns I01.04's last MD and EV round with the demand merged into a single class, then puts the model's pieces back one step at a time. The first step that breaks points to the cause. The truck cost term tests (7a–7c) then find which of that step's terms does it.

**What every step keeps the same:**
- The same total demand in PCEs, so congestion is the same in every step.
- I01.04's starting network and congested times.
- The HOT tolls and ramp penalties I01.04 settled on, held fixed.
- I01.04's other settings: the generalized-cost step size, trucks on the autos' congested time (the truck fix), and a gap target of 0.0001.
- An iteration limit of 50 (100 for step 1 MD).

A step **breaks** if Cube's step size drops to 0 above the target, or if its true gap is far above Cube's (8 times in step 7, against 1.2–1.5 times in a clean step). A clean step stops when Cube's gap meets 0.0001, so its true gap ends near 0.0001, slightly above it in MD.

| Step | What the assignment is | Change from the step before | What it tests |
| --- | --- | --- | --- |
| 1 | One class: every trip, with trucks at their PCE, on the general-purpose lanes only (no HOV or HOT lanes). Path cost is travel time alone (`AOC_Auto` and `RampPenWeight` set to 0). | Starting point | Whether a plain single-class equilibrium converges on this network and demand. If it doesn't, the cause is the network or congestion, not the classes. |
| 2 | One class. Path cost is time + distance cost (operating cost per mile ÷ value of time). | Distance cost added (`AOC_Auto` restored) | Whether a fixed per-mile cost, which the generalized-cost step size now has to account for, upsets convergence. |
| 3 | One class. Path cost is time + distance cost + ramp penalties. | Ramp penalties added (`RampPenWeight` restored) | Whether the ramp penalties upset it. In the base year they are a constant 0.25 minutes on 318 ramps. |
| 4 | Three classes on their own values of time: work, personal, and external (every truck merged into external at its PCE). Still no HOV or HOT lanes. | The single class split into three | Whether classes that value time differently, and so disagree on the cheapest path, break the step size, which sees only one volume-weighted average cost per link. |
| 5 | Every auto class as stock: the HOV, HOT, and toll classes join, with their lane exclusions and the fixed tolls. Trucks still merged into external. | Managed lanes and tolls added | Whether lane restrictions and tolls break it. |
| 6 | As step 5, plus light trucks as their own class on their own cost. Medium and heavy trucks still merged into external. | Light trucks split out | Whether a truck class on its own cost, without the medium and heavy truck terms, breaks it. |
| 7 | Every stock class, which is I01.04's setup: step 6 plus medium and heavy trucks as their own classes with their lane restrictions, and both of their cost terms: the truck speed penalty, and the county truck cost factor (freeway and non-freeway, by county) multiplying their cost. | Medium and heavy trucks split out, with both terms | Whether the full setup reproduces I01.04's problem. If step 7 breaks and step 6 doesn't, the cause is in the medium and heavy truck cost terms. |

In steps 1–6 the merged trucks may use truck-restricted lanes, a small difference from stock.

#### Which truck cost term: 7a–7c

These don't build on step 7. Each is its own alternative to it: step 6 plus medium and heavy trucks with a different combination of their two cost terms. Compare each with step 7, which has both.

| Test | Medium and heavy trucks with | What it tests |
| --- | --- | --- |
| 7 | The truck speed penalty and the county truck cost factors (I01.04's setup) | (The ladder's last step, for comparison) |
| 7a | The truck speed penalty only (all ten county truck cost factors, `*_FwyTruckCostFac` and `*_NonFwyTruckCostFac`, set to 1) | Whether the speed penalty alone breaks it. |
| 7b | The county truck cost factors only (`TrkSpdRedux_MD` and `_HV` 0: trucks at auto speed) | Whether the county factors alone break it. |
| 7c | The speed penalty and the county factors, each county's freeway and non-freeway factors set equal (their average: BE 1, DA 1.025, SL 1.05, UT 0.997, WE 1.125) | Whether the county factors still break it when each keeps its county's level but has no freeway vs non-freeway difference. |

`class_ladder.py` runs it: the demand merge is the block's `AsgnClassStep_FinAsgn` switch (0 = stock), steps 1–2 also zero `AOC_Auto` and `RampPenWeight`, and the reruns and true gaps are `gap_check.rerun()` and `check()` in work folders under `tdm/Scenarios/I01.05/` (I01.04's folder is only read). It is not a `tdmcalib run`: results (`class_ladder_steps.csv`, `class_ladder_iterations.csv`, `class_ladder_meta.json`) go to `investigations/I01-final-assignment/I01.05/`, with no `run_info`.

**Results (2026-12-08).** Steps 2 on ran with a 50-iteration cap and 16 processes (`DistributeIntrastep`, which changes the speed only: step 2 MD's gaps were identical on 1 and 16 processes); step 1 MD had a 100 cap and one process. 7c ran alongside a v931 model run, so its times are slower.

| Step | MD iterations | MD Cube gap | MD true gap | True ÷ Cube | EV |
| --- | --- | --- | --- | --- | --- |
| 1 | 50 | 0.000093 | 0.000135 | 1.45 | Target met in 3; true 0.000024 |
| 2 | 30 | 0.000090 | 0.000108 | 1.21 | Target met in 3; true 0.000033 |
| 3 | 26 | 0.000096 | 0.000136 | 1.42 | Target met in 2; true 0.000023 |
| 4 | 21 | 0.000080 | 0.000112 | 1.39 | Target met in 2; true 0.000028 |
| 5 | 15 | 0.000092 | 0.000119 | 1.29 | Target met in 2; true 0.000026 |
| 6 | 11 | 0.000084 | 0.000129 | 1.54 | Target met in 2; true 0.000028 |
| **7** | 9 | **0.000032** | **0.000262** | **8.15** | **Step size 0 from iteration 3; Cube 0.00048, true 0.000115** |
| **7a** | 16 | 0.000091 | 0.000096 | **1.05** | Target met in 2; true 0.000035 |
| 7b | 10 (step size 0 from 8) | 0.00031 | 0.0017 | 5.5 | Step size 1.0, then 0 from iteration 3; Cube 0.00023, true 0.00025 |
| **7c** | 12 | 0.000076 | 0.000110 | **1.44** | Target met in 2; true 0.000039 |

- **Steps 1–6 converge cleanly.** Each converges in fewer iterations than the one before, because every step starts from I01.04's times, which come from the full model: the closer a step is to it, the nearer it starts. Ramp penalties are fixed in the base year (318 ramps at 0.25 minutes), so step 3 adds a constant cost.
- **Step 7 reproduces I01.04.** Adding medium and heavy trucks drops Cube's gap to a third of the target while the true gap doubles. In EV the step size goes to 0 at iteration 3, and Cube's gap still changes afterward, though neither volumes nor costs should.
- **The county truck cost factors cause it.** Medium and heavy trucks with the speed penalty only converge cleanly (7a); with the county factors only, they break (7b). With the truck fix, the factors scale only the fixed terms and the starting time, and the path cost (`lw.COST_Truck_MD`, `_HV`, ILOOP) and the step-size cost (`COST`, ADJUST) are written to match.
- **It is the factors' freeway vs non-freeway contrast, not their county level (7c).** With each county's two factors set equal, MD's true gap is 1.44 times Cube's, in the range of steps 1–6, and EV meets the target in 2 iterations. The county factors differ between freeways and other roads (Davis County 1.30 on freeways, 0.75 off them), so medium and heavy trucks have their own reason to trade between freeways and arterials that autos don't. Cube's step size sees only one cost per link, the volume-weighted average of the classes' costs, and a move that is mostly trucks trading roads barely changes that average, so the line search finds no improvement and sets the step size to 0. In every run that stalled, Cube's gap formula on the generalized cost is negative (the all-or-nothing load looks costlier than the current one); in every run that met the target, it is positive. Fixing it changes how the model assigns trucks (options: calibrate the truck split by county some other way than route-choice factors; or assign medium and heavy trucks in their own equilibrium), so it needs approval.

## The switches

All changes live in this folder, generated from the pinned TDM files by `_build_from_tdm.py`. A run uses them only through the `_ConsistentAsgn` driver script, and every switch defaults to stock behavior (`custom-tdm-scripts/CustomGeneralParameters.block`).

| Switch | Default (stock) | When on |
| --- | --- | --- |
| `AsgnGenCost_FinAsgn_AM`, `_MD`, `_PM`, `_EV` | 0: step size on travel time | 1: step size on the volume-weighted generalized cost the paths use, for that period (PM also covers the PM 1-hour assignment) |
| `AsgnFreezeCtrl_FinAsgn` | 0: tolls and ramp penalties recalculated every iteration | 1: held at their starting values for the whole assignment |
| `AsgnFreezeTrk_FinAsgn` | 0: truck penalty and county factor follow congested time every iteration | 1: trucks see the autos' congested time; truck terms held at their starting values |
| `AsgnHOTTollFix_FinAsgn` | 0: zone volume accumulated across iterations, period volume vs hourly thresholds | 1: zone volume counted fresh each iteration, as hourly volume per lane |
| `AsgnOuterIters_FinAsgn` | 1: a single assignment | Up to that many outer-loop rounds (at most 10), prices updated between rounds |
| `AsgnOuterTolToll_FinAsgn` | 5 cents | Outer loop stops when no toll is further than this from what its round's volumes call for |
| `AsgnOuterTolRamp_FinAsgn` | 0.1 minute | A ramp whose penalty is further than this from what its round's volumes call for counts as off |
| `AsgnOuterPctRamp_FinAsgn` | 1 percent | Outer loop stops only when at most this share of ramps is off |
| `AsgnOuterMaxRamp_FinAsgn` | 0.5 minute | ... and no ramp is further off than this |
| `AsgnOuterGapEarly_FinAsgn` | 0: every round to the full gap target | Rounds before the prices settle run to this looser gap (e.g. 0.001); once a round leaves the prices within tolerance, one more round runs to the full target, as does the last allowed round |
| `AsgnMaxIters_FinAsgn` | 100 | Most equilibrium iterations per assignment (per outer round) |
| `AsgnClassStep_FinAsgn` | 0: stock classes | 1–6: the I01.05 class ladder's demand merge (set only by `class_ladder.py`) |

Files in this folder:

- `_build_from_tdm.py`: regenerates the two Cube files below from the pinned `tdm/` copies. Edit this, not the generated files, and re-run it if `tdm_ref` moves.
- `02_Assign_AM_MD_PM_EV_ConsistentCost.s`: the period assignments, each wrapped in the outer loop.
- `4pd_mainbody_managedlanes_ConsistentCost.block`: the assignment block with the step-cost, freeze, truck, and toll-fix switches.

Outputs that come with the changes: the applied tolls per HOT link (`src/tdmcalib/hot_tolls.py`; `tdmcalib collect-hot-tolls` backfills older runs), and, with the outer loop, each round's gap history and largest price change for the Model Convergence report page. Ramp penalties are exported per ramp link and period, after each feedback loop and in the final assignment (`src/tdmcalib/ramp_penalties.py`; `tdmcalib collect-ramp-penalties` backfills older runs), and, with the outer loop, per round (`_OuterLoop_RampPen - Final Assign.csv`, from I01.04); the Model Convergence page shows them by ramp. Likewise each HOT zone's toll per round (`_OuterLoop_HOTTolls - Final Assign.csv`, from I01.04; earlier runs show round 1 and the last round), on the same page. In the base year every ramp stays at 0 or `MinRampPen` (0.25 minutes): only ramps feeding a managed motorway rise above it. Each HOT zone's speed-based toll after every feedback loop is exported too (`src/tdmcalib/feedback_tolls.py`, `_HOT_Tolls - Feedback Loop.csv`; `tdmcalib collect-hot-tolls` backfills older runs): the TDM's own rule, applied to each loop's speeds, matching the TDM's tolls after the last loop exactly. The Model Convergence page shows each zone's toll from feedback loop 1 through the final assignment's last round.

## Next steps

1. **Judge convergence by the true gap.** Kept to this investigation (decided 2026-12-10): curation runs `gap_check` after an investigation run's final assignment (`_TrueGap - Final Assign.csv`; `tdmcalib collect-true-gap` backfills older runs), and the I01 page shows it beside Cube's gap. Calibration runs are scored on Cube's gap: the scorecard and the Model Convergence page don't use the true gap, and curation no longer computes it for them. The outer loop's own stopping test still uses Cube's gap: running the check inside the model would change how runs compute and is a separate decision.
2. **PM tolls.** Answered for I01.03: the final round's tolls are settled (see "PM tolls in I01.03" under problem 2). What a loose-target round tells the stop test is the open part. I01.04 records every round's tolls and ramp penalties, so the round-by-round movement can be checked directly.
3. **What true gap to ask for, and how to stop at it.** No period reached 0.0001 by the true measure; the runs that "met" it stopped at Cube's false drops, after as few as 16 iterations (I01.03 PM). A rerun of I01.03 PM's last round to 40 and 100 iterations, with Cube's target set out of reach, shows whether more iterations get the true gap down. Options to decide between afterward: a minimum iteration count, a stricter Cube target, or the true gap in the stopping test. Each changes how runs compute, so none is adopted without a decision.
4. **Warm start (proposed, not adopted).** Seeding a calibration run's final assignment with the previous run's converged tolls and ramp penalties would save outer rounds (about 2 instead of 3–5), but makes the run depend on another run's output, so the seed would have to be declared in its YAML and recorded in `run_info`. For forecasts, the payoff is in the feedback loops (a TDM change), and scenarios compared with each other should share a seed, since stopping within 5¢ makes the end point depend slightly on the start. It saves run time; it doesn't improve the true gap.

## Sources

- Bentley Systems. CUBE 7 documentation: [Using the Highway Program](https://docs.bentley.com/LiveContent/web/CUBE%207-v1/en/GUID-9E90B1D4-2B6B-44CC-8032-9B52DFBAF4B7.html); [Examples and FAQ](https://docs.bentley.com/LiveContent/web/CUBE%207-v1/en/GUID-C8382F43-8630-429D-961A-28BCBFDC1528.html); [FAQ – Highway](https://docs.bentley.com/LiveContent/web/CUBE%207-v1/en/GUID-CE844CB4-CF66-4B6C-9FE7-263502408621.html); [Highway control statements](https://docs.bentley.com/LiveContent/web/CUBE%207-v1/en/GUID-1F8E5B4E-DEE6-4191-8966-6D4D4BB43F07.html).
- Boyce, D., B. Ralevic-Dekic, and H. Bar-Gera (2004). [Convergence of Traffic Assignments: How Much is Enough?](http://www.civil.northwestern.edu/docs/Boyce/convergence.pdf) *Journal of Transportation Engineering* 130(1).
- Dafermos, S. (1972). The Traffic Assignment Problem for Multiclass-User Transportation Networks. *Transportation Science* 6(1).
- Sheffi, Y. (1985). *Urban Transportation Networks*, ch. 8. Prentice-Hall.
- Bar-Gera, H., D. Boyce, and Y. Nie (2012). User-equilibrium route flows and the condition of proportionality. *Transportation Research Part B* 46(3).
- AequilibraE [issue #885](https://github.com/AequilibraE/aequilibrae/issues/885): reported gap describes the flows before the final step.
