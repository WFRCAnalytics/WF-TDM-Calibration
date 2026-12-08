"""Build custom-tdm-scripts/assignhwy/ (consistent-cost final assignment) from the
pinned tdm/ copies, plus a driver variant. CRLF preserved."""
import re
from pathlib import Path

R = Path(r"M:\GitHub\WF-TDM-Calibration")
TDM = R / "tdm/2_ModelScripts/5_AssignHwy"
OUT = R / "custom-tdm-scripts/assignhwy"
OUT.mkdir(exist_ok=True)


def rd(p):
    b = p.read_bytes().decode("utf-8")
    assert "\r\n" in b
    return b.replace("\r\n", "\n")


def wr(p, s):
    p.write_bytes(s.replace("\n", "\r\n").encode("utf-8"))


def sub(s, old, new):
    assert s.count(old) == 1, old[:80]
    return s.replace(old, new)


# ---- block ----------------------------------------------------------------
blk = rd(TDM / "block/4pd_mainbody_managedlanes.block")

# 1. save the starting (feedback-loop) toll and ramp penalty at end of LINKREAD
old = """                lw.COST_Truck_HV      =  (T1  +  li.DISTANCE * @AOC_HV@   / @VOT_HV@       +  (lw.RPen + lw.CountyTrkRampAdd) * @RampPenWeight@  +  lw.TPen / @VOT_Toll@  +  lw.TrkPen_HV) * lw.CountyTrkCostFac
"""
blk = sub(blk, old, old + """
                ;CUSTOM (AsgnFreezeCtrl_FinAsgn): starting HOT toll & ramp penalty, restored each iteration when frozen
                lw.TPen_Init = lw.TPen
                lw.RPen_Init = lw.RPen
                lw.TPen_Upd  = lw.TPen
                lw.RPen_Upd  = lw.RPen

                ;CUSTOM (AsgnFreezeTrk_FinAsgn): starting (feedback-loop) time and truck speed penalties,
                ;held for the whole assignment when frozen
                lw.Time_Init      = T1
                lw.TrkPen_MD_Init = lw.TrkPen_MD
                lw.TrkPen_HV_Init = lw.TrkPen_HV
""")

# 1b. trucks see the same congested time as autos (AsgnFreezeTrk_FinAsgn=1): the truck speed
#     penalty and the county factor's share of time held at their starting values, so every class's
#     cost is the shared congested time plus terms fixed within the assignment (Dafermos 1972).
#     At the starting times the truck costs equal stock's: f*T1 = T1 + (f-1)*T1.
old = """                    lw.COST_Truck_MD      =  (lw.Time_Auto  +  li.DISTANCE * @AOC_MD@   / @VOT_MD@       +  (lw.RPen + lw.CountyTrkRampAdd) * @RampPenWeight@  +  lw.TPen / @VOT_Toll@  +  lw.TrkPen_MD) * lw.CountyTrkCostFac
                    lw.COST_Truck_HV      =  (lw.Time_Auto  +  li.DISTANCE * @AOC_HV@   / @VOT_HV@       +  (lw.RPen + lw.CountyTrkRampAdd) * @RampPenWeight@  +  lw.TPen / @VOT_Toll@  +  lw.TrkPen_HV) * lw.CountyTrkCostFac
"""
blk = sub(blk, old, """                    ;CUSTOM (AsgnFreezeTrk_FinAsgn=1): truck speed penalty and the county factor's share of
                    ;time held at their starting values; trucks see the same congested time as autos
                    if (@AsgnFreezeTrk_FinAsgn@=1)
                        lw.TrkPen_MD = lw.TrkPen_MD_Init
                        lw.TrkPen_HV = lw.TrkPen_HV_Init
                        lw.COST_Truck_MD  =  lw.Time_Auto  +  (li.DISTANCE * @AOC_MD@ / @VOT_MD@  +  (lw.RPen + lw.CountyTrkRampAdd) * @RampPenWeight@  +  lw.TPen / @VOT_Toll@  +  lw.TrkPen_MD) * lw.CountyTrkCostFac  +  (lw.CountyTrkCostFac - 1) * lw.Time_Init
                        lw.COST_Truck_HV  =  lw.Time_Auto  +  (li.DISTANCE * @AOC_HV@ / @VOT_HV@  +  (lw.RPen + lw.CountyTrkRampAdd) * @RampPenWeight@  +  lw.TPen / @VOT_Toll@  +  lw.TrkPen_HV) * lw.CountyTrkCostFac  +  (lw.CountyTrkCostFac - 1) * lw.Time_Init
                    else
""" + "\n".join("    " + l for l in old.splitlines()) + """
                    endif
""")

# per-outer-round convergence history
old = """            if (RGAP<=RGAPCUTOFF)  BALANCE = 1
"""
blk = sub(blk, old, old + """
            ;CUSTOM: per-outer-loop-round copy of the gap history (AsgnOL = round; 0 outside the outer loop)
            PRINT FILE='@ScenarioDir@\\Temp\\5_AssignHwy\\_Convergence - @PrdTag@ - outer @AsgnOL@.csv',
                CSV=T, FORM=10.7, LIST=ITERATION(10.0), LAMBDA(10.4), BALANCE(10.0), RGAP, RGAPCUTOFF
""")

# 2. restore them just before the per-iteration path cost rebuild
old = """                    ;update generalized cost paths for various volume groups ---------------------------------------------------
"""
blk = sub(blk, old, """                    ;CUSTOM: the HOT tolls & ramp penalties the control logic would set from the previous
                    ;iteration's volumes, written to the loaded network (LW_TPEN_UPD_1 / LW_RPEN_UPD_1) for the
                    ;outer loop in custom-tdm-scripts/assignhwy/02_Assign_AM_MD_PM_EV_ConsistentCost.s
                    lw.TPen_Upd = lw.TPen
                    lw.RPen_Upd = lw.RPen

                    ;CUSTOM (AsgnFreezeCtrl_FinAsgn=1): hold HOT tolls & managed motorway ramp penalties at their
                    ;starting values (from the network: feedback loop, or the previous outer loop round), so path
                    ;costs do not shift between iterations
                    if (@AsgnFreezeCtrl_FinAsgn@=1)
                        lw.TPen = lw.TPen_Init
                        lw.RPen = lw.RPen_Init
                    endif


""" + old)

# 3. step-size COST = volume-weighted generalized cost of the paths (AsgnGenCost_FinAsgn=1)
old = """                COST = TIME
"""
G = lambda aoc, vot, extra="": (f"(TIME + li.DISTANCE * @{aoc}@ / @{vot}@ + lw.RPen * @RampPenWeight@{extra})")
TOL = " + lw.TPen / @VOT_Toll@"
pen = lambda c: (f"MAX(0, li.DISTANCE * 60 / MAX(@TrkSpdMin_{c}@, li.DISTANCE * 60 / TIME - @TrkSpdRedux_{c}@) - TIME)")
_fix = lambda c: f"li.DISTANCE * @AOC_{c}@ / @VOT_{c}@ + (lw.RPen + lw.CountyTrkRampAdd) * @RampPenWeight@{TOL}"
# stock truck cost, or with AsgnFreezeTrk_FinAsgn=1 the shared time plus terms held at their starting values
trk = lambda c: (f"((1 - @AsgnFreezeTrk_FinAsgn@) * (TIME + {_fix(c)} + {pen(c)}) * lw.CountyTrkCostFac +\n"
                 f"                         @AsgnFreezeTrk_FinAsgn@ * (TIME + ({_fix(c)} + lw.TrkPen_{c}_Init) * lw.CountyTrkCostFac +\n"
                 f"                         (lw.CountyTrkCostFac - 1) * lw.Time_Init))")
terms = [
    (G("AOC_Auto", "VOT_Auto_Wrk"), "VOL[01] + VOL[02] + VOL[03]"),
    (G("AOC_Auto", "VOT_Auto_Wrk", TOL), "VOL[04] + VOL[05]"),
    (G("AOC_Auto", "VOT_Auto_Per"), "VOL[06] + VOL[07] + VOL[08] + VOL[11] + VOL[12] + VOL[13] + VOL[16] + VOL[17] + VOL[18] + VOL[21] + VOL[22]"),
    (G("AOC_Auto", "VOT_Auto_Per", TOL), "VOL[09] + VOL[10] + VOL[14] + VOL[15] + VOL[19] + VOL[20]"),
    (G("AOC_Auto", "VOT_Auto_Ext"), "VOL[23] + VOL[24] + VOL[25]"),
    (G("AOC_LT", "VOT_LT", TOL), "VOL[26]"),
    (trk("MD"), "(VOL[27] + VOL[29]) * @PCE_MD@"),
    (trk("HV"), "(VOL[28] + VOL[30]) * @PCE_HV@"),
]
pos = lambda v: re.sub(r"VOL\[(\d+)\]", r"MAX(VOL[\1],0)", v)
gen = " +\n".join(f"                        {c} * ({pos(v)})" for c, v in terms)
# the weights' total (PCE), counting only non-negative class volumes, like V without the negatives
vpos = ("(" + " + ".join(f"MAX(VOL[{i:02d}],0)" for i in range(1, 27)) +
        " + (MAX(VOL[27],0) + MAX(VOL[29],0)) * @PCE_MD@ + (MAX(VOL[28],0) + MAX(VOL[30],0)) * @PCE_HV@)")
# the stock "COST = TIME" line is replaced, not kept: two COST definitions draw Cube's
# W(619) "Duplicate FUNCTION COST[1]" (the later one is the one used)
blk = sub(blk, old, f"""
                ;CUSTOM (AsgnGenCostPrd=1, set per period by the 02 script from AsgnGenCost_FinAsgn_<period>):
                ;step-size COST = volume-weighted (PCE) average of the classes'
                ;generalized path costs (lw.COST_* in ILOOP), so the line search minimizes what paths are built on.
                ;Truck speed penalty computed here from TIME (as ADJUST does after equilibrium). lw.RPen/lw.TPen
                ;are constant within an iteration; with AsgnFreezeCtrl_FinAsgn=1 they are constant throughout.
                ;0 = stock (COST = TIME).
                ;Only non-negative class volumes are weighted, so COST is a true average, between the lowest
                ;and highest class cost. The equilibrium combination can leave a class slightly negative on a
                ;nearly unused link; with those counted, a weighted sum divided by a total of ~0.003 gave
                ;step-size costs of 680,000 minutes on six EV ramps, and the iteration-4 restart loaded them
                ;(I01.01 2026-12-06, EV gap 447). Under 0.01 PCE in all, the link takes the auto work
                ;generalized cost (time + distance cost + ramp penalty).
                COST = TIME + @AsgnGenCostPrd@ * CmpNumRetNum({vpos},'<',0.01,
                       li.DISTANCE * @AOC_Auto@ / @VOT_Auto_Wrk@ + lw.RPen * @RampPenWeight@,
                       (
{gen}
                       ) / MAX({vpos},0.01) - TIME)
""")

# 4. HOT toll volumes in the toll curve's units (AsgnHOTTollFix_FinAsgn=1). Stock (since v9.0 Beta)
#    sends every HOT toll to HOT_Toll_Max: the zone VMT array is never cleared, so each iteration's
#    VMT is added to the last, and the period volume (AM 3 h, MD 6 h, PM 3 h, EV 12 h) is compared
#    with hourly thresholds (725 / 1180 / 1430).
old = """                ;summarize HOT lane VMT by HOT Zone --------------------------------------
                LINKLOOP
                    
                    ;calculate HOT lane VMT
                    lw.HOTLn_VMT = lw.TotVol_PCE * li.DISTANCE
                    
                    if (li.HOT_ZONEID>0 & li.FT=38)  _HOTZone_VMT[li.HOT_ZONEID] = _HOTZone_VMT[li.HOT_ZONEID] + lw.HOTLn_VMT
"""
blk = sub(blk, old, """                ;CUSTOM (AsgnHOTTollFix_FinAsgn=1): start this iteration's HOT zone VMT from 0 (stock never
                ;clears it, so every iteration's VMT is added to the last and zone volumes grow with the
                ;iteration count)
                if (@AsgnHOTTollFix_FinAsgn@=1)
                    LOOP _z=1, 10000
                        _HOTZone_VMT[_z] = 0
                    ENDLOOP
                endif

                ;summarize HOT lane VMT by HOT Zone --------------------------------------
                LINKLOOP

                    ;calculate HOT lane VMT
                    lw.HOTLn_VMT = lw.TotVol_PCE * li.DISTANCE

                    ;CUSTOM (AsgnHOTTollFix_FinAsgn=1): per HOT lane
                    if (li.HOT_ZONEID>0 & li.FT=38)
                        if (@AsgnHOTTollFix_FinAsgn@=1)
                            _HOTZone_VMT[li.HOT_ZONEID] = _HOTZone_VMT[li.HOT_ZONEID] + lw.HOTLn_VMT / MAX(1, li.LANES)
                        else
                            _HOTZone_VMT[li.HOT_ZONEID] = _HOTZone_VMT[li.HOT_ZONEID] + lw.HOTLn_VMT
                        endif
                    endif
""")
old = """                        _HOTZone_Vol[_HOTZoneIdx] = _HOTZone_VMT[_HOTZoneIdx] / _HOTZone_Dist[_HOTZoneIdx]
"""
blk = sub(blk, old, old + """
                        ;CUSTOM (AsgnHOTTollFix_FinAsgn=1): hourly volume, the units of the toll curve's thresholds
                        ;(725 / 1180 / 1430 vehicles per hour per lane): the period volume over the period's hours,
                        ;the multipliers the period capacities are built with (ip_UpdateNetwork_WalkBuffers.py:
                        ;AM 3, MD 6, PM 3, EV 12; the PM 1-hour assignment 1)
                        if (@AsgnHOTTollFix_FinAsgn@=1)
                            if (whatperiod=1,3)
                                _HOTZone_Vol[_HOTZoneIdx] = _HOTZone_Vol[_HOTZoneIdx] / 3
                            elseif (whatperiod=2)
                                _HOTZone_Vol[_HOTZoneIdx] = _HOTZone_Vol[_HOTZoneIdx] / 6
                            elseif (whatperiod=4)
                                _HOTZone_Vol[_HOTZoneIdx] = _HOTZone_Vol[_HOTZoneIdx] / 12
                            endif
                        endif
""")

# 5. iteration cap from a switch (AsgnMaxIters_FinAsgn; default 100 = stock)
old = """        MAXITERS    = 100           ;used as fail safe in case cannot achieve convergence
"""
blk = sub(blk, old, """        MAXITERS    = @AsgnMaxIters_FinAsgn@   ;CUSTOM: stock 100, a fail safe in case cannot achieve convergence
""")

# 6. class ladder (AsgnClassStep_FinAsgn; default 0 = stock): merges the demand into fewer
#    classes, for the I01.05 test of which class first breaks MD / EV convergence
#    (class_ladder.py). The total PCE demand is unchanged; trucks go in at their PCE.
old = """            mw[30] = mi.1.Ext_HV + mi.2.Ext_HV
"""
blk = sub(blk, old, old + """
            ;CUSTOM (AsgnClassStep_FinAsgn, I01.05 class ladder, custom-tdm-scripts/assignhwy/class_ladder.py):
            ;merge the demand into fewer classes; total PCE demand unchanged, trucks in at their PCE.
            ;  1-3: one class (HBW non-managed: no HOV / HOT lanes); class_ladder.py zeroes AOC_Auto
            ;       (step 1) and RampPenWeight (steps 1-2), so its path cost is time, then + distance
            ;       cost, then + ramp penalties
            ;  4:   three classes on their own values of time, no managed lanes: work (mw 1),
            ;       personal (mw 6), external plus every truck (mw 23)
            ;  5:   every auto class as stock (HOV / HOT / toll); trucks still in mw 23
            ;  6:   + light trucks on their own cost (mw 26); medium / heavy still in mw 23
            ;  0 or 7: stock classes
            if (@AsgnClassStep_FinAsgn@=1-3)
                mw[01] = mw[01] + mw[02] + mw[03] + mw[04] + mw[05] + mw[06] + mw[07] + mw[08] + mw[09] + mw[10] +
                         mw[11] + mw[12] + mw[13] + mw[14] + mw[15] + mw[16] + mw[17] + mw[18] + mw[19] + mw[20] +
                         mw[21] + mw[22] + mw[23] + mw[24] + mw[25] + mw[26] +
                         (mw[27] + mw[29]) * @PCE_MD@ + (mw[28] + mw[30]) * @PCE_HV@
                mw[02]=0
                mw[03]=0
                mw[04]=0
                mw[05]=0
                mw[06]=0
                mw[07]=0
                mw[08]=0
                mw[09]=0
                mw[10]=0
                mw[11]=0
                mw[12]=0
                mw[13]=0
                mw[14]=0
                mw[15]=0
                mw[16]=0
                mw[17]=0
                mw[18]=0
                mw[19]=0
                mw[20]=0
                mw[21]=0
                mw[22]=0
                mw[23]=0
                mw[24]=0
                mw[25]=0
                mw[26]=0
                mw[27]=0
                mw[28]=0
                mw[29]=0
                mw[30]=0
            elseif (@AsgnClassStep_FinAsgn@=4)
                mw[01] = mw[01] + mw[02] + mw[03] + mw[04] + mw[05]
                mw[06] = mw[06] + mw[07] + mw[08] + mw[09] + mw[10] + mw[11] + mw[12] + mw[13] + mw[14] + mw[15] +
                         mw[16] + mw[17] + mw[18] + mw[19] + mw[20] + mw[21] + mw[22]
                mw[23] = mw[23] + mw[24] + mw[25] + mw[26] + (mw[27] + mw[29]) * @PCE_MD@ + (mw[28] + mw[30]) * @PCE_HV@
                mw[02]=0
                mw[03]=0
                mw[04]=0
                mw[05]=0
                mw[07]=0
                mw[08]=0
                mw[09]=0
                mw[10]=0
                mw[11]=0
                mw[12]=0
                mw[13]=0
                mw[14]=0
                mw[15]=0
                mw[16]=0
                mw[17]=0
                mw[18]=0
                mw[19]=0
                mw[20]=0
                mw[21]=0
                mw[22]=0
                mw[24]=0
                mw[25]=0
                mw[26]=0
                mw[27]=0
                mw[28]=0
                mw[29]=0
                mw[30]=0
            elseif (@AsgnClassStep_FinAsgn@=5)
                mw[23] = mw[23] + mw[26] + (mw[27] + mw[29]) * @PCE_MD@ + (mw[28] + mw[30]) * @PCE_HV@
                mw[26]=0
                mw[27]=0
                mw[28]=0
                mw[29]=0
                mw[30]=0
            elseif (@AsgnClassStep_FinAsgn@=6)
                mw[23] = mw[23] + (mw[27] + mw[29]) * @PCE_MD@ + (mw[28] + mw[30]) * @PCE_HV@
                mw[27]=0
                mw[28]=0
                mw[29]=0
                mw[30]=0
            endif
""")

hdr = """;==============================================================================
;  CUSTOM VARIANT of tdm/2_ModelScripts/5_AssignHwy/block/4pd_mainbody_managedlanes.block
;  (pinned TDM copy, tdm_ref calib/C89). Switches (custom-tdm-scripts/
;  CustomGeneralParameters.block), all default 0 = stock behavior:
;   AsgnGenCost_FinAsgn_AM/_MD/_PM/_EV = 1: that period's equilibrium step-size COST is
;                            the volume-weighted generalized cost the paths are built on, not
;                            TIME alone (the 02 script passes it in as AsgnGenCostPrd).
;   AsgnFreezeCtrl_FinAsgn = 1: HOT tolls and managed motorway ramp penalties held at
;                            their starting (feedback-loop) values instead of being
;                            recalculated from volumes every iteration.
;   AsgnFreezeTrk_FinAsgn = 1: medium and heavy trucks see the same congested time as autos:
;                            their speed penalty and the county factor's share of time are held
;                            at the starting (feedback-loop) values, so every class's cost is the
;                            shared time plus terms fixed within the assignment.
;   AsgnHOTTollFix_FinAsgn = 1: HOT tolls from hourly per-lane zone volumes, recounted
;                            each iteration (stock accumulates zone VMT over iterations and
;                            compares period volumes with hourly thresholds, so every toll
;                            goes to HOT_Toll_Max).
;   AsgnMaxIters_FinAsgn (default 100, as stock): the most equilibrium iterations per
;                            assignment (per outer-loop round).
;   AsgnClassStep_FinAsgn = 1-6: the I01.05 class ladder (class_ladder.py): demand merged
;                            into fewer classes, total PCE demand unchanged. 0 or 7 = stock.
;  Also writes the tolls/penalties the control logic would set (LW_TPEN_UPD_1, LW_RPEN_UPD_1)
;  to the loaded network, for the outer loop in 02_Assign_AM_MD_PM_EV_ConsistentCost.s, and a
;  per-round gap history (Temp\\5_AssignHwy\\_Convergence - <period> - outer <round>.csv).
;  Re-copy from the new TDM version if tdm_ref moves to one where this block changed.
;==============================================================================

"""
wr(OUT / "4pd_mainbody_managedlanes_ConsistentCost.block", hdr + blk)

# ---- assignment script ------------------------------------------------------
asg = rd(TDM / "02_Assign_AM_MD_PM_EV.s")
old = "READ FILE = '@ModelDir@\\2_ModelScripts\\5_AssignHwy\\block\\4pd_mainbody_managedlanes.block'"
n = asg.count(old)
assert n == 5, n
asg = asg.replace(old, "READ FILE = '@ModelDir@\\..\\custom-tdm-scripts\\assignhwy\\4pd_mainbody_managedlanes_ConsistentCost.block'")


def outer(period):
    """Wrap one period's HIGHWAY run in the outer loop."""
    global asg
    start = asg.index(f"RUN PGM=HIGHWAY   MSG='Final Assign: {period} period trip assignment'")
    end = asg.index("\nENDRUN\n", start) + len("\nENDRUN\n")
    run = asg[start:end]
    neti = run[run.index("    FILEI NETI"):run.index("\n", run.index("    FILEI NETI"))]
    run = run.replace(neti, "    FILEI NETI     = '@AsgnNetIn@'")
    run = sub(run, "                lw.TrkTime_HV \n", "                lw.TrkTime_HV ,\n                lw.TPen_Upd   ,\n                lw.RPen_Upd   \n")
    body = "\n".join(("    " + l) if l.strip() else l for l in run.rstrip("\n").split("\n"))
    wrapped = f""";CUSTOM: outer loop (AsgnOuterIters_FinAsgn rounds, at most 10; 1 = a single assignment as in the stock script).
;HOT tolls & managed motorway ramp penalties are held fixed within each round's equilibrium
;(AsgnFreezeCtrl_FinAsgn=1), then set for the next round from what the control logic gives at that
;round's converged volumes, averaged with the current values (weight 1/round). Stops early once
;every toll is within AsgnOuterTolToll_FinAsgn cents of what its volumes call for, at most
;AsgnOuterPctRamp_FinAsgn percent of ramps are more than AsgnOuterTolRamp_FinAsgn minutes off, and no
;ramp is more than AsgnOuterMaxRamp_FinAsgn minutes off.
;Stepped gap targets (AsgnOuterGapEarly_FinAsgn > 0): rounds run to that looser target while the prices
;are still moving; once a round leaves them within tolerance, one more round runs to the full target
;(RelGapCriteria) and the loop stops after it if the prices still hold. Every round from then on, and the
;last allowed round, use the full target. 0 = every round uses the full target.
AsgnNetIn = ScenarioDir + 'Temp\\5_AssignHwy\\StartNetwork4Assignment_tmp.net'
AsgnGenCostPrd = AsgnGenCost_FinAsgn_{period}   ;step-size cost switch the block reads, for this period
AsgnRelGapFull = RelGapCriteria
AsgnTight = 0
if (AsgnOuterGapEarly_FinAsgn<=AsgnRelGapFull)
    AsgnTight = 1
endif
LOOP AsgnOL=1, 10   ;Cube needs a literal bound: 10 rounds at most, AsgnOuterIters_FinAsgn below

    if (AsgnOL>AsgnOuterIters_FinAsgn)
        BREAK
    endif

    ;this round's gap target (the block reads RelGapCriteria)
    if (AsgnTight=1 | AsgnOL>=AsgnOuterIters_FinAsgn)
        RelGapCriteria = AsgnRelGapFull
    else
        RelGapCriteria = AsgnOuterGapEarly_FinAsgn
    endif

{body}

    if (AsgnOL<AsgnOuterIters_FinAsgn)

        ;alternate between two files so a round never reads and writes the same network
        if (AsgnOL - 2*INT(AsgnOL/2) = 1)
            AsgnNetOut = ScenarioDir + 'Temp\\5_AssignHwy\\OuterLoop_{period}_A.net'
        else
            AsgnNetOut = ScenarioDir + 'Temp\\5_AssignHwy\\OuterLoop_{period}_B.net'
        endif

        RUN PGM=NETWORK  MSG='Final Assign: {period} outer loop @AsgnOL@ - extract control-logic HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@ScenarioDir@\\Temp\\5_AssignHwy\\tmp_@PrdTag@.net'
            FILEO LINKO    = '@ScenarioDir@\\Temp\\5_AssignHwy\\OuterLoop_@PrdTag@_upd.dbf',
                INCLUDE=A, B, TPENUPD, RPENUPD

            ;short names: a DBF field name is cut to 11 characters (LW_TPEN_UPD_1 -> LW_TPEN_UPD)
            PHASE=LINKMERGE
                TPENUPD = LW_TPEN_UPD_1
                RPENUPD = LW_RPEN_UPD_1
            ENDPHASE
        ENDRUN

        RUN PGM=NETWORK  MSG='Final Assign: {period} outer loop @AsgnOL@ - average into next round HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@AsgnNetIn@'
            FILEI LINKI[2] = '@ScenarioDir@\\Temp\\5_AssignHwy\\OuterLoop_@PrdTag@_upd.dbf'
            FILEO NETO     = '@AsgnNetOut@',
                EXCLUDE=TPENUPD, RPENUPD

            PHASE=LINKMERGE
                ;method of successive averages, weight 1/round: round 1 takes the full new value (the
                ;starting tolls are not an iterate), later rounds average it in
                _w = 1 / @AsgnOL@

                if (HOT_ZONEID>0 & HOT_CHRGPT>0)
                    _d = TPENUPD - HOT_CHRG{period}
                    _maxdToll = MAX(_maxdToll, ABS(_d))
                    _usedT = HOT_CHRG{period}
                    HOT_CHRG{period} = HOT_CHRG{period} + _w * _d

                    ;each HOT charge link's toll this round (cents): used, what its volumes call for,
                    ;carried into the next round
                    PRINT FILE='@ScenarioDir@\\5_AssignHwy\\0_ConvergeReports\\_OuterLoop_HOTTolls - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='{period}', @AsgnOL@(3.0), A(8.0), B(8.0), HOT_ZONEID(6.0), _usedT(8.2), TPENUPD(8.2), HOT_CHRG{period}(8.2)
                endif

                ;ramp penalties sit on the ramp links (the managed-motorway logic on MANFWYID mainline
                ;links writes them by link index), so check every link: unchanged links give _d = 0
                _d = RPENUPD - {period}_RAMPPEN
                _maxdRamp = MAX(_maxdRamp, ABS(_d))
                if (ABS(_d)>@AsgnOuterTolRamp_FinAsgn@) _nRampOff = _nRampOff + 1
                _used = {period}_RAMPPEN
                {period}_RAMPPEN = {period}_RAMPPEN + _w * _d

                ;each ramp's penalty this round: used, what its volumes call for, carried into the next round
                if (RMPGPID>0 | MANFWYID>0 | _used>0 | RPENUPD>0)
                    _nRamp = _nRamp + 1   ;ramps counted for AsgnOuterPctRamp_FinAsgn
                    PRINT FILE='@ScenarioDir@\\5_AssignHwy\\0_ConvergeReports\\_OuterLoop_RampPen - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='{period}', @AsgnOL@(3.0), A(8.0), B(8.0), RMPGPID(6.0), MANFWYID(6.0), _used(8.3), RPENUPD(8.3), {period}_RAMPPEN(8.3)
                endif
            ENDPHASE

            PHASE=SUMMARY
                PRINT FILE='@ScenarioDir@\\5_AssignHwy\\0_ConvergeReports\\_OuterLoop - Final Assign.csv', APPEND=T, CSV=T,
                    LIST='{period}', @AsgnOL@(3.0), _maxdToll(10.2), _maxdRamp(10.3), _nRampOff(8.0), _nRamp(8.0)
                LOG VAR=_maxdToll
                LOG VAR=_maxdRamp
                LOG VAR=_nRampOff
                LOG VAR=_nRamp
            ENDPHASE
        ENDRUN

        AsgnNetIn = AsgnNetOut

        ;this round's assignment already used (near) fixed-point values: keep it as the final one if it
        ;ran to the full target; otherwise run one more round to the full target
        ;tolls: every one within the tolerance; ramps: at most AsgnOuterPctRamp_FinAsgn percent more than
        ;AsgnOuterTolRamp_FinAsgn off, and none more than AsgnOuterMaxRamp_FinAsgn off
        if (NETWORK._maxdToll<=AsgnOuterTolToll_FinAsgn & NETWORK._maxdRamp<=AsgnOuterMaxRamp_FinAsgn & NETWORK._nRampOff<=AsgnOuterPctRamp_FinAsgn/100*NETWORK._nRamp)
            if (AsgnTight=1)
                BREAK
            endif
            AsgnTight = 1
        endif

    endif

ENDLOOP
AsgnOL = 0
RelGapCriteria = AsgnRelGapFull
"""
    asg = asg[:start] + wrapped + asg[end:]


for p in ["AM", "MD", "PM", "EV"]:
    outer(p)
asg = sub(asg, ";set controls for which block file to read\n", """;CUSTOM: outer loop round (0 outside the outer loop, e.g. the PM 1-hour assignment)
AsgnOL = 0
;CUSTOM: step-size cost switch the block reads; each period sets it from AsgnGenCost_FinAsgn_<period>
;before its assignment (the PM 1-hour assignment uses PM's, set below)
AsgnGenCostPrd = 0


;set controls for which block file to read
""")
# EV gap target as the other periods (stock: RGAPCriteria_FinAsgn / 10 since Feb 2023, never reached;
# here only for now; to be applied in the TDM repo later)
asg = sub(asg, "RelGapCriteria = RGAPCriteria_FinAsgn / 10\n",
          "RelGapCriteria = RGAPCriteria_FinAsgn   ;CUSTOM: same target as the other periods (stock: / 10)\n")
asg = sub(asg, "PrdTag = 'PM1hr'\n", "PrdTag = 'PM1hr'\nAsgnGenCostPrd = AsgnGenCost_FinAsgn_PM   ;CUSTOM: PM's step-size cost switch\n")
wr(OUT / "02_Assign_AM_MD_PM_EV_ConsistentCost.s", """;==============================================================================
;  CUSTOM VARIANT of tdm/2_ModelScripts/5_AssignHwy/02_Assign_AM_MD_PM_EV.s (pinned TDM
;  copy, tdm_ref calib/C89). Differences:
;   1. The non-select-link period assignments READ
;      custom-tdm-scripts/assignhwy/4pd_mainbody_managedlanes_ConsistentCost.block instead of
;      the stock block (select-link runs, Use_SelLinkGrp=1, still use the stock one).
;   2. The AM, MD, PM and EV assignments each run inside an outer loop that updates the HOT
;      tolls and managed motorway ramp penalties between equilibrium runs
;      (AsgnOuterIters_FinAsgn; default 1 = one assignment, as stock). Per-round max changes:
;      5_AssignHwy\\0_ConvergeReports\\_OuterLoop - Final Assign.csv; per-round gap history:
;      Temp\\5_AssignHwy\\_Convergence - <period> - outer <round>.csv. The PM 1-hour
;      assignment is not looped. With AsgnOuterGapEarly_FinAsgn > 0, rounds before the prices
;      settle run to that looser gap target and the final round to the full one.
;   3. EV's relative gap target is RGAPCriteria_FinAsgn, as for the other periods (stock: / 10,
;      0.00001, which EV never reaches; not yet changed in the TDM repo).
;==============================================================================

""" + asg)

# ---- driver -----------------------------------------------------------------
src = R / "custom-tdm-scripts/hail-mary/__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics.s"
d = rd(src)
d = sub(d, "        READ FILE = '..\\..\\2_ModelScripts\\5_AssignHwy\\02_Assign_AM_MD_PM_EV.s'\n",
        "        READ FILE = '..\\..\\..\\custom-tdm-scripts\\assignhwy\\02_Assign_AM_MD_PM_EV_ConsistentCost.s'\n")
d = sub(d, ";  Paths below are relative to", """;   5. (this _ConsistentAsgn copy of __HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics.s
;      only) STEP5_02 runs custom-tdm-scripts/assignhwy/02_Assign_AM_MD_PM_EV_ConsistentCost.s
;      (final assignment step cost / control switches) instead of 02_Assign_AM_MD_PM_EV.s.
;  Paths below are relative to""")
wr(src.parent / "__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics_ConsistentAsgn.s", d)
print("ok")
