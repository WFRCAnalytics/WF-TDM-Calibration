# Consistent gap targets and cost equations (feedback loops and final assignment)

Custom copies of three TDM scripts (copied 2026-12-09 from tdm `7552535f`; each change is marked `CUSTOM`), run by the driver variant `hail-mary/__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics_ConsistentGapCost.s`. A run uses them by setting `driver_script` to that variant.

| Change | Stock | Custom | File |
|---|---|---|---|
| EV relative gap target, feedback loops | other periods' target ÷ 10 | the same as the other periods' | `1_Distribution_ConsistentGapCost.s` |
| EV relative gap target, final assignment | `RGAPCriteria_FinAsgn` ÷ 10 | `RGAPCriteria_FinAsgn` | `02_Assign_AM_MD_PM_EV_ConsistentGap.s` |
| Truck speeds in the feedback loops' cost block | hard-coded `MAX(4, speed − 3)` MD, `MAX(3, speed − 5)` HV | `TrkSpdMin_*` / `TrkSpdRedux_*` parameters, as the final assignment's block | `4pd_mainbody_distribution_TrkSpdParams.block` |

Why: with EV's target 10 times tighter, EV stops at step size 0 above its target while meeting the other periods' (C99, loop 4: gap 0.00003, normal target 0.0001, met at iteration 3). MD's `/ 10` in the feedback loops was already commented out in the TDM.

The two cost calculations were otherwise already the same: every vehicle class's cost equation, the truck speed penalty, and the county truck factors. With the default parameters (4, 3, 3, 5) the truck speed change gives identical results; it makes a run that changes those parameters change them in the feedback loops too, not only the final assignment. The final assignment's block hard-codes the county FIPS (35, 49, 57) where the feedback loops read `SlCoFips` / `UtCoFips` / `WeCoFips`; the values match, so it is left as is.

Only the EV gap target changes results: EV's assignments stop sooner. Re-copy and re-apply the `CUSTOM` changes if `tdm_ref` moves to a version that changes `1_Distribution.s`, `4pd_mainbody_distribution.block`, or `02_Assign_AM_MD_PM_EV.s`.
