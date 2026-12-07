;==============================================================================
;  CUSTOM VARIANT of tdm/2_ModelScripts/5_AssignHwy/02_Assign_AM_MD_PM_EV.s (pinned TDM
;  copy, tdm_ref calib/C89). Differences:
;   1. The non-select-link period assignments READ
;      custom-tdm-scripts/assignhwy/4pd_mainbody_managedlanes_ConsistentCost.block instead of
;      the stock block (select-link runs, Use_SelLinkGrp=1, still use the stock one).
;   2. The AM, MD, PM and EV assignments each run inside an outer loop that updates the HOT
;      tolls and managed motorway ramp penalties between equilibrium runs
;      (AsgnOuterIters_FinAsgn; default 1 = one assignment, as stock). Per-round max changes:
;      5_AssignHwy\0_ConvergeReports\_OuterLoop - Final Assign.csv; per-round gap history:
;      Temp\5_AssignHwy\_Convergence - <period> - outer <round>.csv. The PM 1-hour
;      assignment is not looped. With AsgnOuterGapEarly_FinAsgn > 0, rounds before the prices
;      settle run to that looser gap target and the final round to the full one.
;   3. EV's relative gap target is RGAPCriteria_FinAsgn, as for the other periods (stock: / 10,
;      0.00001, which EV never reaches; not yet changed in the TDM repo).
;==============================================================================


;System
    ;In case TP+ crashes during batch, this will halt process & help identify error.
    *(ECHO model crashed > 02_Assign_AM_MD_PM_EV.txt)


;get start time
ScriptStartTime = currenttime()



;print timestamp
RUN PGM=MATRIX
    
    ZONES = 1
    
    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n',
             '\n    Begin Period Assignment            ', formatdatetime(@ScriptStartTime@, 40, 0, 'yyyy-mm-dd,  hh:nn:ss')
    
ENDRUN



;CUSTOM: outer loop round (0 outside the outer loop, e.g. the PM 1-hour assignment)
AsgnOL = 0
;CUSTOM: step-size cost switch the block reads; each period sets it from AsgnGenCost_FinAsgn_<period>
;before its assignment (the PM 1-hour assignment uses PM's, set below)
AsgnGenCostPrd = 0


;set controls for which block file to read
if (Use_SelLinkGrp=1)
    SGRPY = ' '
    SGRPN = ';'

    RUN PGM=NETWORK   MSG='Final Assign: prepare initial network'
        FILEI NETI[1] = '@ModelDir@\1_Inputs\3_Highway\@MasterPrefix@.net'

        FILEO NETO = '@ScenarioDir@\Temp\5_AssignHwy\sel_link.net', INCLUDE=A,B,SEL_LINK

        ;parameters
        ZONES = @Usedzones@
        MERGE RECORD=T

        PHASE = LINKMERGE

            ;pull select link group directly from the master network so a select-link
            ;edit doesn't require rerunning network processing/distribution/mode choice
            if (SEL_LINK=0)  ;delete anything that's not HOV
                delete
            else
                SEL_LINK = li.1.@SelLinkGrp_Field@
            endif

        ENDPHASE

    ENDRUN

else
    SGRPY = ';'
    SGRPN = ' '
endif


;set controls for assignment starting from scenario network or distribution network
if (FromScenario=1)
    ScenarioY = ' '
    ScenarioN = ';'
    MSGtag    = 'Scenario'
else
    ScenarioY = ';'
    ScenarioN = ' '
    MSGtag    = 'Distribution'
endif


;set controls for running PM 1-hour assignment
PM1hY = ';'
if (RunPM1hr=1)  PM1hY = ' '



RUN PGM=NETWORK   MSG='Final Assign: prepare initial network'
FILEI NETI[1] = '@ScenarioDir@\3_Distribute\Distrib_Network__Summary.net'
@SGRPY@ FILEI NETI[2] = '@ScenarioDir@\Temp\5_AssignHwy\sel_link.net'

FILEO NETO = '@ScenarioDir@\Temp\5_AssignHwy\StartNetwork4Assignment_tmp.net'


    ;parameters
    ZONES = @Usedzones@
    MERGE RECORD=T


    PHASE = LINKMERGE

        ;pull select link group directly from the master network so a select-link
        ;edit doesn't require rerunning network processing/distribution/mode choice
        @SGRPY@ SEL_LINK = li.2.@SelLinkGrp_Field@

        ;calculate fields if running from scenario network
        if (@FromScenario@=1)
            
            FF_RAMPPEN = li.1.FF_RampPen
            AM_RAMPPEN = li.1.FF_RampPen
            MD_RAMPPEN = li.1.FF_RampPen
            PM_RAMPPEN = li.1.FF_RampPen
            EV_RAMPPEN = li.1.FF_RampPen
            DY_RAMPPEN = li.1.FF_RampPen
            
            AM_VOL     = 0
            MD_VOL     = 0
            PM_VOL     = 0
            EV_VOL     = 0
            DY_VOL     = 0
            DY_VOL2WY  = 0
            DY_1k      = 0
            DY_1k_2wy  = 0
            
            AM_VC      = 0
            MD_VC      = 0
            PM_VC      = 0
            EV_VC      = 0
            
            FF_SPD     = li.1.FF_SPD
            AM_SPD     = li.1.FF_SPD
            MD_SPD     = li.1.FF_SPD
            PM_SPD     = li.1.FF_SPD
            EV_SPD     = li.1.FF_SPD
            DY_SPD     = li.1.FF_SPD
                
            FF_TkSpd_M = MAX(4, (FF_SPD - 3))
            AM_TkSpd_M = MAX(4, (AM_SPD - 3))
            MD_TkSpd_M = MAX(4, (MD_SPD - 3))
            PM_TkSpd_M = MAX(4, (PM_SPD - 3))
            EV_TkSpd_M = MAX(4, (EV_SPD - 3))
            DY_TkSpd_M = MAX(4, (DY_SPD - 3))
            
            FF_TkSpd_H = MAX(3, (FF_SPD - 5))
            AM_TkSpd_H = MAX(3, (AM_SPD - 5))
            MD_TkSpd_H = MAX(3, (MD_SPD - 5))
            PM_TkSpd_H = MAX(3, (PM_SPD - 5))
            EV_TkSpd_H = MAX(3, (EV_SPD - 5))
            DY_TkSpd_H = MAX(3, (DY_SPD - 5))
            
            FF_TIME    = li.1.FF_TIME
            AM_TIME    = li.1.FF_TIME
            MD_TIME    = li.1.FF_TIME
            PM_TIME    = li.1.FF_TIME
            EV_TIME    = li.1.FF_TIME
            DY_TIME    = li.1.FF_TIME
            
            FF_TkTme_M = li.1.DISTANCE * 60 / FF_TkSpd_M
            AM_TkTme_M = li.1.DISTANCE * 60 / AM_TkSpd_M
            MD_TkTme_M = li.1.DISTANCE * 60 / MD_TkSpd_M
            PM_TkTme_M = li.1.DISTANCE * 60 / PM_TkSpd_M
            EV_TkTme_M = li.1.DISTANCE * 60 / EV_TkSpd_M
            DY_TkTme_M = li.1.DISTANCE * 60 / DY_TkSpd_M
            
            FF_TkTme_H = li.1.DISTANCE * 60 / FF_TkSpd_H
            AM_TkTme_H = li.1.DISTANCE * 60 / AM_TkSpd_H
            MD_TkTme_H = li.1.DISTANCE * 60 / MD_TkSpd_H
            PM_TkTme_H = li.1.DISTANCE * 60 / PM_TkSpd_H
            EV_TkTme_H = li.1.DISTANCE * 60 / EV_TkSpd_H
            DY_TkTme_H = li.1.DISTANCE * 60 / DY_TkSpd_H
            
            AM_VMT     = 0
            MD_VMT     = 0
            PM_VMT     = 0
            EV_VMT     = 0
            DY_VMT     = 0
            
            FF_VHT     = 0
            AM_VHT     = 0
            MD_VHT     = 0
            PM_VHT     = 0
            EV_VHT     = 0
            DY_VHT     = 0
            
            AM_DELAY   = 0
            MD_DELAY   = 0
            PM_DELAY   = 0
            EV_DELAY   = 0
            DY_DELAY   = 0
            
            FF_BTI_TME = 0
            AM_BTI_TME = 0
            MD_BTI_TME = 0
            PM_BTI_TME = 0
            EV_BTI_TME = 0
            DY_BTI_TME = 0
            
        endif  ;(@FromScenario@=1)
        
    ENDPHASE

ENDRUN



;print time stamp
RUN PGM=MATRIX
    
    SubScriptEndTime_IN = currenttime()
    SubScriptRunTime_IN = SubScriptEndTime_IN - @ScriptStartTime@

    ZONES = 1
    
    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n        Initialize highway network  ', formatdatetime(SubScriptRunTime_IN, 40, 0, 'hhh:nn:ss')
    
ENDRUN



;**************************************************************************
;Purpose:    Assign AM trip table to loaded network
;**************************************************************************

;get start time
SubScriptStartTime_AM = currenttime()

;set period tag
PrdTag = 'AM'

;assignment convergence criteria
RelGapCriteria = RGAPCriteria_FinAsgn


;CUSTOM: outer loop (AsgnOuterIters_FinAsgn rounds, at most 10; 1 = a single assignment as in the stock script).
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
AsgnNetIn = ScenarioDir + 'Temp\5_AssignHwy\StartNetwork4Assignment_tmp.net'
AsgnGenCostPrd = AsgnGenCost_FinAsgn_AM   ;step-size cost switch the block reads, for this period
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

    RUN PGM=HIGHWAY   MSG='Final Assign: AM period trip assignment'

        FILEI NETI     = '@AsgnNetIn@'
              TURNPENI = '@ScenarioDir@\0_InputProcessing\turnpenalties.txt'
          
              MATI[1]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\pa_am3hr_managed.mtx'
              MATI[2]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\ap_am3hr_managed.mtx'
          
              LOOKUPI[1] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Ramp_Penalty_Lookup.csv'
              LOOKUPI[2] = '@ScenarioDir@\0_InputProcessing\RampGP_Connection.csv'
              LOOKUPI[3] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Max_Ramp_Penalty.csv'
    
    
        FILEO NETO    = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net',
            INCLUDE=lw.RPen       , 
                    lw.TPen       ,
                    lw.Spd_Auto   ,
                    lw.TrkSpd_MD  ,
                    lw.TrkSpd_HV  ,
                    lw.Time_Auto  ,
                    lw.TrkTime_MD ,
                    lw.TrkTime_HV ,
                    lw.TPen_Upd   ,
                    lw.RPen_Upd   
    
    
        FILEO MATO[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_@PrdTag@.mtx',
               mo=31-60,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
          
        FILEO MATO[2] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_@PrdTag@.mtx',
              mo=61-90,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[3] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_@PrdTag@.mtx',
              mo=91-120,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[4] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_@PrdTag@.mtx',
              mo=121-150,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
          
        ;Cluster: distribute intrastep processing
        DistributeIntrastep MaxProcesses=@CoresAvailable@
    
    
        ;parameters
        ZONES   = @UsedZones@
        ZONEMSG = 10
        
            ;period specific variables
            whatperiod = 1
        
            @SGRPN@ READ FILE = '@ModelDir@\..\custom-tdm-scripts\assignhwy\4pd_mainbody_managedlanes_ConsistentCost.block'
            @SGRPY@ READ FILE = '@ModelDir@\2_ModelScripts\5_AssignHwy\block\4pd_mainbody_managedlanes_selectlink.block'
        
    ENDRUN

    if (AsgnOL<AsgnOuterIters_FinAsgn)

        ;alternate between two files so a round never reads and writes the same network
        if (AsgnOL - 2*INT(AsgnOL/2) = 1)
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_AM_A.net'
        else
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_AM_B.net'
        endif

        RUN PGM=NETWORK  MSG='Final Assign: AM outer loop @AsgnOL@ - extract control-logic HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net'
            FILEO LINKO    = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf',
                INCLUDE=A, B, TPENUPD, RPENUPD

            ;short names: a DBF field name is cut to 11 characters (LW_TPEN_UPD_1 -> LW_TPEN_UPD)
            PHASE=LINKMERGE
                TPENUPD = LW_TPEN_UPD_1
                RPENUPD = LW_RPEN_UPD_1
            ENDPHASE
        ENDRUN

        RUN PGM=NETWORK  MSG='Final Assign: AM outer loop @AsgnOL@ - average into next round HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@AsgnNetIn@'
            FILEI LINKI[2] = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf'
            FILEO NETO     = '@AsgnNetOut@',
                EXCLUDE=TPENUPD, RPENUPD

            PHASE=LINKMERGE
                ;method of successive averages, weight 1/round: round 1 takes the full new value (the
                ;starting tolls are not an iterate), later rounds average it in
                _w = 1 / @AsgnOL@

                if (HOT_ZONEID>0 & HOT_CHRGPT>0)
                    _d = TPENUPD - HOT_CHRGAM
                    _maxdToll = MAX(_maxdToll, ABS(_d))
                    _usedT = HOT_CHRGAM
                    HOT_CHRGAM = HOT_CHRGAM + _w * _d

                    ;each HOT charge link's toll this round (cents): used, what its volumes call for,
                    ;carried into the next round
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_HOTTolls - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='AM', @AsgnOL@(3.0), A(8.0), B(8.0), HOT_ZONEID(6.0), _usedT(8.2), TPENUPD(8.2), HOT_CHRGAM(8.2)
                endif

                ;ramp penalties sit on the ramp links (the managed-motorway logic on MANFWYID mainline
                ;links writes them by link index), so check every link: unchanged links give _d = 0
                _d = RPENUPD - AM_RAMPPEN
                _maxdRamp = MAX(_maxdRamp, ABS(_d))
                if (ABS(_d)>@AsgnOuterTolRamp_FinAsgn@) _nRampOff = _nRampOff + 1
                _used = AM_RAMPPEN
                AM_RAMPPEN = AM_RAMPPEN + _w * _d

                ;each ramp's penalty this round: used, what its volumes call for, carried into the next round
                if (RMPGPID>0 | MANFWYID>0 | _used>0 | RPENUPD>0)
                    _nRamp = _nRamp + 1   ;ramps counted for AsgnOuterPctRamp_FinAsgn
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_RampPen - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='AM', @AsgnOL@(3.0), A(8.0), B(8.0), RMPGPID(6.0), MANFWYID(6.0), _used(8.3), RPENUPD(8.3), AM_RAMPPEN(8.3)
                endif
            ENDPHASE

            PHASE=SUMMARY
                PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop - Final Assign.csv', APPEND=T, CSV=T,
                    LIST='AM', @AsgnOL@(3.0), _maxdToll(10.2), _maxdRamp(10.3), _nRampOff(8.0), _nRamp(8.0)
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



;print time stamp
RUN PGM=MATRIX

    ZONES = 1
    
    SubScriptEndTime_AM = currenttime()
    SubScriptRunTime_AM = SubScriptEndTime_AM - @SubScriptStartTime_AM@
    
    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n',
             '\n        AM assignment               ', formatdatetime(SubScriptRunTime_AM, 40, 0, 'hhh:nn:ss')
    
ENDRUN



;**************************************************************************
;Purpose:    Assign Mid-day trip table to loaded network
;**************************************************************************

;get start time
SubScriptStartTime_MD = currenttime()

;set period tag
PrdTag = 'MD'

;assignment convergence criteria
RelGapCriteria = RGAPCriteria_FinAsgn


;CUSTOM: outer loop (AsgnOuterIters_FinAsgn rounds, at most 10; 1 = a single assignment as in the stock script).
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
AsgnNetIn = ScenarioDir + 'Temp\5_AssignHwy\StartNetwork4Assignment_tmp.net'
AsgnGenCostPrd = AsgnGenCost_FinAsgn_MD   ;step-size cost switch the block reads, for this period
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

    RUN PGM=HIGHWAY   MSG='Final Assign: MD period trip assignment'

        FILEI NETI     = '@AsgnNetIn@'
              TURNPENI = '@ScenarioDir@\0_InputProcessing\turnpenalties.txt'
          
              MATI[1]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\pa_md6hr_managed.mtx'
              MATI[2]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\ap_md6hr_managed.mtx'
          
              LOOKUPI[1] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Ramp_Penalty_Lookup.csv'
              LOOKUPI[2] = '@ScenarioDir@\0_InputProcessing\RampGP_Connection.csv'
              LOOKUPI[3] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Max_Ramp_Penalty.csv'
    
    
        FILEO NETO    = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net',
            INCLUDE=lw.RPen       , 
                    lw.TPen       ,
                    lw.Spd_Auto   ,
                    lw.TrkSpd_MD  ,
                    lw.TrkSpd_HV  ,
                    lw.Time_Auto  ,
                    lw.TrkTime_MD ,
                    lw.TrkTime_HV ,
                    lw.TPen_Upd   ,
                    lw.RPen_Upd   
    
    
        FILEO MATO[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_@PrdTag@.mtx',
               mo=31-60,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
          
        FILEO MATO[2] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_@PrdTag@.mtx',
              mo=61-90,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[3] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_@PrdTag@.mtx',
              mo=91-120,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[4] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_@PrdTag@.mtx',
              mo=121-150,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        ;Cluster: distribute intrastep processing
        DistributeIntrastep MaxProcesses=@CoresAvailable@
    
    
        ;parameters
        ZONES   = @UsedZones@
        ZONEMSG = 10
        
            ;period specific variables
            whatperiod = 2
        
            @SGRPN@ READ FILE = '@ModelDir@\..\custom-tdm-scripts\assignhwy\4pd_mainbody_managedlanes_ConsistentCost.block'
            @SGRPY@ READ FILE = '@ModelDir@\2_ModelScripts\5_AssignHwy\block\4pd_mainbody_managedlanes_selectlink.block'
        
    ENDRUN

    if (AsgnOL<AsgnOuterIters_FinAsgn)

        ;alternate between two files so a round never reads and writes the same network
        if (AsgnOL - 2*INT(AsgnOL/2) = 1)
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_MD_A.net'
        else
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_MD_B.net'
        endif

        RUN PGM=NETWORK  MSG='Final Assign: MD outer loop @AsgnOL@ - extract control-logic HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net'
            FILEO LINKO    = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf',
                INCLUDE=A, B, TPENUPD, RPENUPD

            ;short names: a DBF field name is cut to 11 characters (LW_TPEN_UPD_1 -> LW_TPEN_UPD)
            PHASE=LINKMERGE
                TPENUPD = LW_TPEN_UPD_1
                RPENUPD = LW_RPEN_UPD_1
            ENDPHASE
        ENDRUN

        RUN PGM=NETWORK  MSG='Final Assign: MD outer loop @AsgnOL@ - average into next round HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@AsgnNetIn@'
            FILEI LINKI[2] = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf'
            FILEO NETO     = '@AsgnNetOut@',
                EXCLUDE=TPENUPD, RPENUPD

            PHASE=LINKMERGE
                ;method of successive averages, weight 1/round: round 1 takes the full new value (the
                ;starting tolls are not an iterate), later rounds average it in
                _w = 1 / @AsgnOL@

                if (HOT_ZONEID>0 & HOT_CHRGPT>0)
                    _d = TPENUPD - HOT_CHRGMD
                    _maxdToll = MAX(_maxdToll, ABS(_d))
                    _usedT = HOT_CHRGMD
                    HOT_CHRGMD = HOT_CHRGMD + _w * _d

                    ;each HOT charge link's toll this round (cents): used, what its volumes call for,
                    ;carried into the next round
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_HOTTolls - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='MD', @AsgnOL@(3.0), A(8.0), B(8.0), HOT_ZONEID(6.0), _usedT(8.2), TPENUPD(8.2), HOT_CHRGMD(8.2)
                endif

                ;ramp penalties sit on the ramp links (the managed-motorway logic on MANFWYID mainline
                ;links writes them by link index), so check every link: unchanged links give _d = 0
                _d = RPENUPD - MD_RAMPPEN
                _maxdRamp = MAX(_maxdRamp, ABS(_d))
                if (ABS(_d)>@AsgnOuterTolRamp_FinAsgn@) _nRampOff = _nRampOff + 1
                _used = MD_RAMPPEN
                MD_RAMPPEN = MD_RAMPPEN + _w * _d

                ;each ramp's penalty this round: used, what its volumes call for, carried into the next round
                if (RMPGPID>0 | MANFWYID>0 | _used>0 | RPENUPD>0)
                    _nRamp = _nRamp + 1   ;ramps counted for AsgnOuterPctRamp_FinAsgn
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_RampPen - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='MD', @AsgnOL@(3.0), A(8.0), B(8.0), RMPGPID(6.0), MANFWYID(6.0), _used(8.3), RPENUPD(8.3), MD_RAMPPEN(8.3)
                endif
            ENDPHASE

            PHASE=SUMMARY
                PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop - Final Assign.csv', APPEND=T, CSV=T,
                    LIST='MD', @AsgnOL@(3.0), _maxdToll(10.2), _maxdRamp(10.3), _nRampOff(8.0), _nRamp(8.0)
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



;print time stamp
RUN PGM=MATRIX

    ZONES = 1
    
    SubScriptEndTime_MD = currenttime()
    SubScriptRunTime_MD = SubScriptEndTime_MD - @SubScriptStartTime_MD@
    
    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n        MD assignment               ', formatdatetime(SubScriptRunTime_MD, 40, 0, 'hhh:nn:ss')
    
ENDRUN



;**************************************************************************
;Purpose:    Assign PM trip table to loaded network
;**************************************************************************

;get start time
SubScriptStartTime_PM = currenttime()

;set period tag
PrdTag = 'PM'

;assignment convergence criteria
RelGapCriteria = RGAPCriteria_FinAsgn


;CUSTOM: outer loop (AsgnOuterIters_FinAsgn rounds, at most 10; 1 = a single assignment as in the stock script).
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
AsgnNetIn = ScenarioDir + 'Temp\5_AssignHwy\StartNetwork4Assignment_tmp.net'
AsgnGenCostPrd = AsgnGenCost_FinAsgn_PM   ;step-size cost switch the block reads, for this period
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

    RUN PGM=HIGHWAY   MSG='Final Assign: PM period trip assignment'

        FILEI NETI     = '@AsgnNetIn@'
              TURNPENI = '@ScenarioDir@\0_InputProcessing\turnpenalties.txt'
          
              MATI[1]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\pa_pm3hr_managed.mtx'
              MATI[2]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\ap_pm3hr_managed.mtx'
          
              LOOKUPI[1] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Ramp_Penalty_Lookup.csv'
              LOOKUPI[2] = '@ScenarioDir@\0_InputProcessing\RampGP_Connection.csv'
              LOOKUPI[3] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Max_Ramp_Penalty.csv'
    
    
        FILEO NETO    = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net',
            INCLUDE=lw.RPen       , 
                    lw.TPen       ,
                    lw.Spd_Auto   ,
                    lw.TrkSpd_MD  ,
                    lw.TrkSpd_HV  ,
                    lw.Time_Auto  ,
                    lw.TrkTime_MD ,
                    lw.TrkTime_HV ,
                    lw.TPen_Upd   ,
                    lw.RPen_Upd   
    
    
        FILEO MATO[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_@PrdTag@.mtx',
               mo=31-60,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
          
        FILEO MATO[2] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_@PrdTag@.mtx',
              mo=61-90,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[3] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_@PrdTag@.mtx',
              mo=91-120,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[4] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_@PrdTag@.mtx',
              mo=121-150,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        ;Cluster: distribute intrastep processing
        DistributeIntrastep MaxProcesses=@CoresAvailable@
    
    
        ;parameters
        ZONES   = @UsedZones@
        ZONEMSG = 10
        
            ;period specific variables
            whatperiod = 3
        
            @SGRPN@ READ FILE = '@ModelDir@\..\custom-tdm-scripts\assignhwy\4pd_mainbody_managedlanes_ConsistentCost.block'
            @SGRPY@ READ FILE = '@ModelDir@\2_ModelScripts\5_AssignHwy\block\4pd_mainbody_managedlanes_selectlink.block'
        
    ENDRUN

    if (AsgnOL<AsgnOuterIters_FinAsgn)

        ;alternate between two files so a round never reads and writes the same network
        if (AsgnOL - 2*INT(AsgnOL/2) = 1)
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_PM_A.net'
        else
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_PM_B.net'
        endif

        RUN PGM=NETWORK  MSG='Final Assign: PM outer loop @AsgnOL@ - extract control-logic HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net'
            FILEO LINKO    = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf',
                INCLUDE=A, B, TPENUPD, RPENUPD

            ;short names: a DBF field name is cut to 11 characters (LW_TPEN_UPD_1 -> LW_TPEN_UPD)
            PHASE=LINKMERGE
                TPENUPD = LW_TPEN_UPD_1
                RPENUPD = LW_RPEN_UPD_1
            ENDPHASE
        ENDRUN

        RUN PGM=NETWORK  MSG='Final Assign: PM outer loop @AsgnOL@ - average into next round HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@AsgnNetIn@'
            FILEI LINKI[2] = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf'
            FILEO NETO     = '@AsgnNetOut@',
                EXCLUDE=TPENUPD, RPENUPD

            PHASE=LINKMERGE
                ;method of successive averages, weight 1/round: round 1 takes the full new value (the
                ;starting tolls are not an iterate), later rounds average it in
                _w = 1 / @AsgnOL@

                if (HOT_ZONEID>0 & HOT_CHRGPT>0)
                    _d = TPENUPD - HOT_CHRGPM
                    _maxdToll = MAX(_maxdToll, ABS(_d))
                    _usedT = HOT_CHRGPM
                    HOT_CHRGPM = HOT_CHRGPM + _w * _d

                    ;each HOT charge link's toll this round (cents): used, what its volumes call for,
                    ;carried into the next round
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_HOTTolls - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='PM', @AsgnOL@(3.0), A(8.0), B(8.0), HOT_ZONEID(6.0), _usedT(8.2), TPENUPD(8.2), HOT_CHRGPM(8.2)
                endif

                ;ramp penalties sit on the ramp links (the managed-motorway logic on MANFWYID mainline
                ;links writes them by link index), so check every link: unchanged links give _d = 0
                _d = RPENUPD - PM_RAMPPEN
                _maxdRamp = MAX(_maxdRamp, ABS(_d))
                if (ABS(_d)>@AsgnOuterTolRamp_FinAsgn@) _nRampOff = _nRampOff + 1
                _used = PM_RAMPPEN
                PM_RAMPPEN = PM_RAMPPEN + _w * _d

                ;each ramp's penalty this round: used, what its volumes call for, carried into the next round
                if (RMPGPID>0 | MANFWYID>0 | _used>0 | RPENUPD>0)
                    _nRamp = _nRamp + 1   ;ramps counted for AsgnOuterPctRamp_FinAsgn
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_RampPen - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='PM', @AsgnOL@(3.0), A(8.0), B(8.0), RMPGPID(6.0), MANFWYID(6.0), _used(8.3), RPENUPD(8.3), PM_RAMPPEN(8.3)
                endif
            ENDPHASE

            PHASE=SUMMARY
                PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop - Final Assign.csv', APPEND=T, CSV=T,
                    LIST='PM', @AsgnOL@(3.0), _maxdToll(10.2), _maxdRamp(10.3), _nRampOff(8.0), _nRamp(8.0)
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



;print time stamp
RUN PGM=MATRIX

    ZONES = 1
    
    SubScriptEndTime_PM = currenttime()
    SubScriptRunTime_PM = SubScriptEndTime_PM - @SubScriptStartTime_PM@
    
    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n        PM assignment               ', formatdatetime(SubScriptRunTime_PM, 40, 0, 'hhh:nn:ss')
    
ENDRUN



;**************************************************************************
;Purpose:    Assign evening trip table loaded network
;**************************************************************************

;get start time
SubScriptStartTime_EV = currenttime()

;set period tag
PrdTag = 'EV'

;assignment convergence criteria
RelGapCriteria = RGAPCriteria_FinAsgn   ;CUSTOM: same target as the other periods (stock: / 10)


;CUSTOM: outer loop (AsgnOuterIters_FinAsgn rounds, at most 10; 1 = a single assignment as in the stock script).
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
AsgnNetIn = ScenarioDir + 'Temp\5_AssignHwy\StartNetwork4Assignment_tmp.net'
AsgnGenCostPrd = AsgnGenCost_FinAsgn_EV   ;step-size cost switch the block reads, for this period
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

    RUN PGM=HIGHWAY   MSG='Final Assign: EV period trip assignment'

        FILEI NETI     = '@AsgnNetIn@'
              TURNPENI = '@ScenarioDir@\0_InputProcessing\turnpenalties.txt'
          
              MATI[1]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\pa_ev12hr_managed.mtx'
              MATI[2]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\ap_ev12hr_managed.mtx'
          
              LOOKUPI[1] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Ramp_Penalty_Lookup.csv'
              LOOKUPI[2] = '@ScenarioDir@\0_InputProcessing\RampGP_Connection.csv'
              LOOKUPI[3] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Max_Ramp_Penalty.csv'

    
        FILEO NETO    = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net',
            INCLUDE=lw.RPen       , 
                    lw.TPen       ,
                    lw.Spd_Auto   ,
                    lw.TrkSpd_MD  ,
                    lw.TrkSpd_HV  ,
                    lw.Time_Auto  ,
                    lw.TrkTime_MD ,
                    lw.TrkTime_HV ,
                    lw.TPen_Upd   ,
                    lw.RPen_Upd   
    
    
        FILEO MATO[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_@PrdTag@.mtx',
               mo=31-60,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
    
    
        FILEO MATO[2] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_@PrdTag@.mtx',
              mo=61-90,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                
                    IX        ,
                    XI        ,
                    XX        ,
                
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[3] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_@PrdTag@.mtx',
              mo=91-120,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    

        FILEO MATO[4] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_@PrdTag@.mtx',
              mo=121-150,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
          

        ;Cluster: distribute intrastep processing
        DistributeIntrastep MaxProcesses=@CoresAvailable@
    
    
        ;parameters
        ZONES   = @UsedZones@
        ZONEMSG = 10
        
            ;period specific variables
            whatperiod = 4
        
            @SGRPN@ READ FILE = '@ModelDir@\..\custom-tdm-scripts\assignhwy\4pd_mainbody_managedlanes_ConsistentCost.block'
            @SGRPY@ READ FILE = '@ModelDir@\2_ModelScripts\5_AssignHwy\block\4pd_mainbody_managedlanes_selectlink.block'
        
    ENDRUN

    if (AsgnOL<AsgnOuterIters_FinAsgn)

        ;alternate between two files so a round never reads and writes the same network
        if (AsgnOL - 2*INT(AsgnOL/2) = 1)
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_EV_A.net'
        else
            AsgnNetOut = ScenarioDir + 'Temp\5_AssignHwy\OuterLoop_EV_B.net'
        endif

        RUN PGM=NETWORK  MSG='Final Assign: EV outer loop @AsgnOL@ - extract control-logic HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net'
            FILEO LINKO    = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf',
                INCLUDE=A, B, TPENUPD, RPENUPD

            ;short names: a DBF field name is cut to 11 characters (LW_TPEN_UPD_1 -> LW_TPEN_UPD)
            PHASE=LINKMERGE
                TPENUPD = LW_TPEN_UPD_1
                RPENUPD = LW_RPEN_UPD_1
            ENDPHASE
        ENDRUN

        RUN PGM=NETWORK  MSG='Final Assign: EV outer loop @AsgnOL@ - average into next round HOT tolls and ramp penalties'
            FILEI LINKI[1] = '@AsgnNetIn@'
            FILEI LINKI[2] = '@ScenarioDir@\Temp\5_AssignHwy\OuterLoop_@PrdTag@_upd.dbf'
            FILEO NETO     = '@AsgnNetOut@',
                EXCLUDE=TPENUPD, RPENUPD

            PHASE=LINKMERGE
                ;method of successive averages, weight 1/round: round 1 takes the full new value (the
                ;starting tolls are not an iterate), later rounds average it in
                _w = 1 / @AsgnOL@

                if (HOT_ZONEID>0 & HOT_CHRGPT>0)
                    _d = TPENUPD - HOT_CHRGEV
                    _maxdToll = MAX(_maxdToll, ABS(_d))
                    _usedT = HOT_CHRGEV
                    HOT_CHRGEV = HOT_CHRGEV + _w * _d

                    ;each HOT charge link's toll this round (cents): used, what its volumes call for,
                    ;carried into the next round
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_HOTTolls - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='EV', @AsgnOL@(3.0), A(8.0), B(8.0), HOT_ZONEID(6.0), _usedT(8.2), TPENUPD(8.2), HOT_CHRGEV(8.2)
                endif

                ;ramp penalties sit on the ramp links (the managed-motorway logic on MANFWYID mainline
                ;links writes them by link index), so check every link: unchanged links give _d = 0
                _d = RPENUPD - EV_RAMPPEN
                _maxdRamp = MAX(_maxdRamp, ABS(_d))
                if (ABS(_d)>@AsgnOuterTolRamp_FinAsgn@) _nRampOff = _nRampOff + 1
                _used = EV_RAMPPEN
                EV_RAMPPEN = EV_RAMPPEN + _w * _d

                ;each ramp's penalty this round: used, what its volumes call for, carried into the next round
                if (RMPGPID>0 | MANFWYID>0 | _used>0 | RPENUPD>0)
                    _nRamp = _nRamp + 1   ;ramps counted for AsgnOuterPctRamp_FinAsgn
                    PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop_RampPen - Final Assign.csv', APPEND=T, CSV=T,
                        LIST='EV', @AsgnOL@(3.0), A(8.0), B(8.0), RMPGPID(6.0), MANFWYID(6.0), _used(8.3), RPENUPD(8.3), EV_RAMPPEN(8.3)
                endif
            ENDPHASE

            PHASE=SUMMARY
                PRINT FILE='@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_OuterLoop - Final Assign.csv', APPEND=T, CSV=T,
                    LIST='EV', @AsgnOL@(3.0), _maxdToll(10.2), _maxdRamp(10.3), _nRampOff(8.0), _nRamp(8.0)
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



;print time stamp
RUN PGM=MATRIX

    ZONES = 1
    
    SubScriptEndTime_EV = currenttime()
    SubScriptRunTime_EV = SubScriptEndTime_EV - @SubScriptStartTime_EV@
    
    ScriptEndTime = currenttime()
    ScriptRunTime = ScriptEndTime - @ScriptStartTime@
    
    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n        EV assignment               ', formatdatetime(SubScriptRunTime_EV, 40, 0, 'hhh:nn:ss'),
             '\n',
             '\n        Total 4-prd assignment      ', formatdatetime(ScriptRunTime, 40, 0, 'hhh:nn:ss')
    
ENDRUN


    
;**************************************************************************
;Purpose:	Assign PM 1 hour trip table loaded network
;**************************************************************************

;get start time
SubScriptStartTime_PM1hr = currenttime()

;set period tag
PrdTag = 'PM1hr'
AsgnGenCostPrd = AsgnGenCost_FinAsgn_PM   ;CUSTOM: PM's step-size cost switch

;assignment convergence criteria
RelGapCriteria = RGAPCriteria_FinAsgn


if (RunPM1hr=1)
    
    ;assignment convergence criteria
    RelGapCriteria = RGAPCriteria_FinAsgn
    
    
    RUN PGM=HIGHWAY   MSG='Final Assign: PM 1-hour period trip assignment'
    
        FILEI NETI     = '@ScenarioDir@\Temp\5_AssignHwy\StartNetwork4Assignment_tmp.net'
              TURNPENI = '@ScenarioDir@\0_InputProcessing\turnpenalties.txt'
              
              MATI[1]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\pa_pm1hr_managed.mtx'
              MATI[2]  = '@ScenarioDir@\5_AssignHwy\1_ODTables\ap_pm1hr_managed.mtx'
              
              LOOKUPI[1] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Ramp_Penalty_Lookup.csv'
              LOOKUPI[2] = '@ScenarioDir@\0_InputProcessing\RampGP_Connection.csv'
              LOOKUPI[3] = '@ModelDir@\1_Inputs\0_GlobalData\5_Assignment\MM_Max_Ramp_Penalty.csv'
              
        
        FILEO NETO    = '@ScenarioDir@\Temp\5_AssignHwy\tmp_@PrdTag@.net', 
            INCLUDE=lw.RPen       , 
                    lw.TPen       ,
                    lw.Spd_Auto   ,
                    lw.TrkSpd_MD  ,
                    lw.TrkSpd_HV  ,
                    lw.Time_Auto  ,
                    lw.TrkTime_MD ,
                    lw.TrkTime_HV 
        
        
        ;Cluster: distribute intrastep processing
        DistributeIntrastep MaxProcesses=@CoresAvailable@
        
        
        ;parameters
        ZONES   = @UsedZones@
        ZONEMSG = 10
            
        ;period specific variables
        whatperiod = 5
        
        READ FILE = '@ModelDir@\..\custom-tdm-scripts\assignhwy\4pd_mainbody_managedlanes_ConsistentCost.block'
        
    ENDRUN
    
    
    
    ;print time stamp
    RUN PGM=MATRIX
    
        ZONES = 1
        
        SubScriptEndTime_PM1hr = currenttime()
        SubScriptRunTime_PM1hr = SubScriptEndTime_PM1hr - @SubScriptStartTime_PM1hr@
        
        PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
            APPEND=T,
            LIST='\n',
                 '\n    Assign PM1Hr Trips          ', formatdatetime(@SubScriptRunTime_PM1hr@, 40, 0, 'hh:nn:ss')
        
    ENDRUN
    
endif  ;(RunPM1hr=1)



;**************************************************************************
;compile convergence reports
;**************************************************************************

RUN PGM=MATRIX  MSG='Final Assign: Compiling Assignment Convergence Reports'
    
    FILEI DBI[1] = '@ScenarioDir@\Temp\5_AssignHwy\_Convergence - AM.csv',
        DELIMITER =',',
        ITERATION   = #01,
        LAMBDA      =  02,
        BALANCE     =  03,
        RGAP        =  04,
        RGAPCUTOFF  =  05,
        GAP         =  06,
        GAPCUTOFF   =  07,
        RMSE        =  08,
        RMSECUTOFF  =  09,
        AAD         =  10,
        AADCUTOFF   =  11,
        RAAD        =  12,
        RAADCUTOFF  =  13,
        PDIFF       =  14,
        PDIFFCUTOFF =  15,
        AUTOARRAY=ALLFIELDS
    
    FILEI DBI[2] = '@ScenarioDir@\Temp\5_AssignHwy\_Convergence - MD.csv',
        DELIMITER =',',
        ITERATION   = #01,
        LAMBDA      =  02,
        BALANCE     =  03,
        RGAP        =  04,
        RGAPCUTOFF  =  05,
        GAP         =  06,
        GAPCUTOFF   =  07,
        RMSE        =  08,
        RMSECUTOFF  =  09,
        AAD         =  10,
        AADCUTOFF   =  11,
        RAAD        =  12,
        RAADCUTOFF  =  13,
        PDIFF       =  14,
        PDIFFCUTOFF =  15,
        AUTOARRAY=ALLFIELDS
        
    FILEI DBI[3] = '@ScenarioDir@\Temp\5_AssignHwy\_Convergence - PM.csv',
        DELIMITER =',',
        ITERATION   = #01,
        LAMBDA      =  02,
        BALANCE     =  03,
        RGAP        =  04,
        RGAPCUTOFF  =  05,
        GAP         =  06,
        GAPCUTOFF   =  07,
        RMSE        =  08,
        RMSECUTOFF  =  09,
        AAD         =  10,
        AADCUTOFF   =  11,
        RAAD        =  12,
        RAADCUTOFF  =  13,
        PDIFF       =  14,
        PDIFFCUTOFF =  15,
        AUTOARRAY=ALLFIELDS
        
    FILEI DBI[4] = '@ScenarioDir@\Temp\5_AssignHwy\_Convergence - EV.csv',
        DELIMITER =',',
        ITERATION   = #01,
        LAMBDA      =  02,
        BALANCE     =  03,
        RGAP        =  04,
        RGAPCUTOFF  =  05,
        GAP         =  06,
        GAPCUTOFF   =  07,
        RMSE        =  08,
        RMSECUTOFF  =  09,
        AAD         =  10,
        AADCUTOFF   =  11,
        RAAD        =  12,
        RAADCUTOFF  =  13,
        PDIFF       =  14,
        PDIFFCUTOFF =  15,
        AUTOARRAY=ALLFIELDS
        
    @PM1hY@FILEI DBI[5] = '@ScenarioDir@\Temp\5_AssignHwy\_Convergence - PM1hr.csv',
    @PM1hY@    DELIMITER =',',
    @PM1hY@    ITERATION   = #01,
    @PM1hY@    LAMBDA      =  02,
    @PM1hY@    BALANCE     =  03,
    @PM1hY@    RGAP        =  04,
    @PM1hY@    RGAPCUTOFF  =  05,
    @PM1hY@    GAP         =  06,
    @PM1hY@    GAPCUTOFF   =  07,
    @PM1hY@    RMSE        =  08,
    @PM1hY@    RMSECUTOFF  =  09,
    @PM1hY@    AAD         =  10,
    @PM1hY@    AADCUTOFF   =  11,
    @PM1hY@    RAAD        =  12,
    @PM1hY@    RAADCUTOFF  =  13,
    @PM1hY@    PDIFF       =  14,
    @PM1hY@    PDIFFCUTOFF =  15,
    @PM1hY@    AUTOARRAY=ALLFIELDS\
    

    ZONES = 1
    
    
    
    ;print header for assignment convergence report
    PRINT FILE = '@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_Stats - Final Assign.csv',
        CSV=T,
        FORM=15.0,
        LIST='PERIOD'     ,
             'ITERATION'  ,
             'LAMBDA'     ,
             'BALANCE'    ,
             'RGAP'       ,
             'RGAPCUTOFF' ,
             'GAP'        ,
             'GAPCUTOFF'  ,
             'RMSE'       ,
             'RMSECUTOFF' ,
             'AAD'        ,
             'AADCUTOFF'  ,
             'RAAD'       ,
             'RAADCUTOFF' ,
             'PDIFF'      ,
             'PDIFFCUTOFF'
    
    
    
    ;get data from temp file convergence reports
    ;AM
    LOOP lp=1, DBI.1.NUMRECORDS
        
        if (dba.1.ITERATION[lp]>0)
            
            ;print data assignment convergence summary to csv file
            PRINT FILE = '@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_Stats - Final Assign.csv',
                APPEND=T,
                CSV=T,
                FORM=10.7,
                LIST='AM',
                     dba.1.ITERATION[lp](10.0),
                     dba.1.LAMBDA[lp](10.4)   ,
                     dba.1.BALANCE[lp](10.0)  ,
                     dba.1.RGAP[lp]           ,
                     dba.1.RGAPCUTOFF[lp]     ,
                     dba.1.GAP[lp]            ,
                     dba.1.GAPCUTOFF[lp]      ,
                     dba.1.RMSE[lp](10.2)     ,
                     dba.1.RMSECUTOFF[lp]     ,
                     dba.1.AAD[lp](10.2)      ,
                     dba.1.AADCUTOFF[lp]      ,
                     dba.1.RAAD[lp]           ,
                     dba.1.RAADCUTOFF[lp]     ,
                     dba.1.PDIFF[lp]          ,
                     dba.1.PDIFFCUTOFF[lp]    
            
        endif  ;dba.1.ITERATION[lp]>0
        
    ENDLOOP  ;1, DBI.1.NUMRECORDS
    
    
    ;MD
    LOOP lp=1, DBI.2.NUMRECORDS
        
        if (dba.2.ITERATION[lp]>0)
            
            ;print data assignment convergence summary to csv file
            PRINT FILE = '@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_Stats - Final Assign.csv',
                APPEND=T,
                CSV=T,
                FORM=10.7,
                LIST='MD',
                     dba.2.ITERATION[lp](10.0),
                     dba.2.LAMBDA[lp](10.4)   ,
                     dba.2.BALANCE[lp](10.0)  ,
                     dba.2.RGAP[lp]           ,
                     dba.2.RGAPCUTOFF[lp]     ,
                     dba.2.GAP[lp]            ,
                     dba.2.GAPCUTOFF[lp]      ,
                     dba.2.RMSE[lp](10.2)     ,
                     dba.2.RMSECUTOFF[lp]     ,
                     dba.2.AAD[lp](10.2)      ,
                     dba.2.AADCUTOFF[lp]      ,
                     dba.2.RAAD[lp]           ,
                     dba.2.RAADCUTOFF[lp]     ,
                     dba.2.PDIFF[lp]          ,
                     dba.2.PDIFFCUTOFF[lp]    
            
        endif  ;dba.2.ITERATION[lp]>0
        
    ENDLOOP  ;1, DBI.2.NUMRECORDS
    
    
    ;PM
    LOOP lp=1, DBI.3.NUMRECORDS
        
        if (dba.3.ITERATION[lp]>0)
            
            ;print data assignment convergence summary to csv file
            PRINT FILE = '@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_Stats - Final Assign.csv',
                APPEND=T,
                CSV=T,
                FORM=10.7,
                LIST='PM',
                     dba.3.ITERATION[lp](10.0),
                     dba.3.LAMBDA[lp](10.4)   ,
                     dba.3.BALANCE[lp](10.0)  ,
                     dba.3.RGAP[lp]           ,
                     dba.3.RGAPCUTOFF[lp]     ,
                     dba.3.GAP[lp]            ,
                     dba.3.GAPCUTOFF[lp]      ,
                     dba.3.RMSE[lp](10.2)     ,
                     dba.3.RMSECUTOFF[lp]     ,
                     dba.3.AAD[lp](10.2)      ,
                     dba.3.AADCUTOFF[lp]      ,
                     dba.3.RAAD[lp]           ,
                     dba.3.RAADCUTOFF[lp]     ,
                     dba.3.PDIFF[lp]          ,
                     dba.3.PDIFFCUTOFF[lp]    
            
        endif  ;dba.3.ITERATION[lp]>0
        
    ENDLOOP  ;1, DBI.3.NUMRECORDS
    
    
    ;EV
    LOOP lp=1, DBI.4.NUMRECORDS
        
        if (dba.4.ITERATION[lp]>0)
            
            ;print data assignment convergence summary to csv file
            PRINT FILE = '@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_Stats - Final Assign.csv',
                APPEND=T,
                CSV=T,
                FORM=10.7,
                LIST='EV',
                     dba.4.ITERATION[lp](10.0),
                     dba.4.LAMBDA[lp](10.4)   ,
                     dba.4.BALANCE[lp](10.0)  ,
                     dba.4.RGAP[lp]           ,
                     dba.4.RGAPCUTOFF[lp]     ,
                     dba.4.GAP[lp]            ,
                     dba.4.GAPCUTOFF[lp]      ,
                     dba.4.RMSE[lp](10.2)     ,
                     dba.4.RMSECUTOFF[lp]     ,
                     dba.4.AAD[lp](10.2)      ,
                     dba.4.AADCUTOFF[lp]      ,
                     dba.4.RAAD[lp]           ,
                     dba.4.RAADCUTOFF[lp]     ,
                     dba.4.PDIFF[lp]          ,
                     dba.4.PDIFFCUTOFF[lp]    
            
        endif  ;dba.4.ITERATION[lp]>0
        
    ENDLOOP  ;1, DBI.4.NUMRECORDS
    
    
    ;PM1Hr
    @PM1hY@LOOP lp=1, DBI.5.NUMRECORDS
    @PM1hY@    
    @PM1hY@    if (dba.5.ITERATION[lp]>0)
    @PM1hY@        
    @PM1hY@        ;print data assignment convergence summary to csv file
    @PM1hY@        PRINT FILE = '@ScenarioDir@\5_AssignHwy\0_ConvergeReports\_Stats - Final Assign.csv',
    @PM1hY@            APPEND=T,
    @PM1hY@            CSV=T,
    @PM1hY@            FORM=10.7,
    @PM1hY@            LIST='PM1hr',
    @PM1hY@                 dba.5.ITERATION[lp](10.0),
    @PM1hY@                 dba.5.LAMBDA[lp](10.4)   ,
    @PM1hY@                 dba.5.BALANCE[lp](10.0)  ,
    @PM1hY@                 dba.5.RGAP[lp]           ,
    @PM1hY@                 dba.5.RGAPCUTOFF[lp]     ,
    @PM1hY@                 dba.5.GAP[lp]            ,
    @PM1hY@                 dba.5.GAPCUTOFF[lp]      ,
    @PM1hY@                 dba.5.RMSE[lp](10.2)     ,
    @PM1hY@                 dba.5.RMSECUTOFF[lp]     ,
    @PM1hY@                 dba.5.AAD[lp](10.2)      ,
    @PM1hY@                 dba.5.AADCUTOFF[lp]      ,
    @PM1hY@                 dba.5.RAAD[lp]           ,
    @PM1hY@                 dba.5.RAADCUTOFF[lp]     ,
    @PM1hY@                 dba.5.PDIFF[lp]          ,
    @PM1hY@                 dba.5.PDIFFCUTOFF[lp]    
    @PM1hY@        
    @PM1hY@    endif  ;dba.5.ITERATION[lp]>0
    @PM1hY@    
    @PM1hY@ENDLOOP  ;1, DBI.5.NUMRECORDS
    
ENDRUN


;**************************************************************************
;Purpose:    Calculate RowSums & ColSums for Select Link Matrices
;**************************************************************************

if (Use_SelLinkGrp=1)
    
    ;create select link summary csv 
    RUN PGM=MATRIX   MSG='Final Assign: Summarize Select Link Matrices'
        
        FILEI MATI[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_AM.mtx'
        FILEI MATI[2] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_MD.mtx'
        FILEI MATI[3] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_PM.mtx'
        FILEI MATI[4] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_EV.mtx'
        FILEI MATI[5] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_AM.mtx'
        FILEI MATI[6] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_MD.mtx'
        FILEI MATI[7] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_PM.mtx'
        FILEI MATI[8] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_EV.mtx'
        FILEI MATI[9]  = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_AM.mtx'
        FILEI MATI[10] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_MD.mtx'
        FILEI MATI[11] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_PM.mtx'
        FILEI MATI[12] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_EV.mtx'
        FILEI MATI[13] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_AM.mtx'
        FILEI MATI[14] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_MD.mtx'
        FILEI MATI[15] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_PM.mtx'
        FILEI MATI[16] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_EV.mtx'

        FILEO MATO[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL1_DY.mtx',
               mo=01-30,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                    
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                    
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                    
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                    
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                    
                    IX        ,
                    XI        ,
                    XX        ,
                    
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV    
        
        FILEO MATO[2] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL2_DY.mtx',
               mo=31-60,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,
                    
                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,
                    
                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,
                    
                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,
                    
                    HBSch_Pr  ,
                    HBSch_Sc  ,
                    
                    IX        ,
                    XI        ,
                    XX        ,
                    
                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV

        FILEO MATO[3] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL3_DY.mtx',
               mo=61-90,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV

        FILEO MATO[4] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL4_DY.mtx',
               mo=91-120,
               name=HBW_DA_NON,
                    HBW_SR_NON,
                    HBW_SR_HOV,
                    HBW_DA_TOL,
                    HBW_SR_TOL,

                    HBO_DA_NON,
                    HBO_SR_NON,
                    HBO_SR_HOV,
                    HBO_DA_TOL,
                    HBO_SR_TOL,

                    NHB_DA_NON,
                    NHB_SR_NON,
                    NHB_SR_HOV,
                    NHB_DA_TOL,
                    NHB_SR_TOL,

                    HBC_DA_NON,
                    HBC_SR_NON,
                    HBC_SR_HOV,
                    HBC_DA_TOL,
                    HBC_SR_TOL,

                    HBSch_Pr  ,
                    HBSch_Sc  ,

                    IX        ,
                    XI        ,
                    XX        ,

                    II_LT     ,
                    II_MD     ,
                    II_HV     ,
                    Ext_MD    ,
                    Ext_HV


        ZONES = @UsedZones@

        
        ;calculate dailys for select link group 1
        mw[01] = mi.1.HBW_DA_NON + mi.2.HBW_DA_NON + mi.3.HBW_DA_NON + mi.4.HBW_DA_NON
        mw[02] = mi.1.HBW_SR_NON + mi.2.HBW_SR_NON + mi.3.HBW_SR_NON + mi.4.HBW_SR_NON
        mw[03] = mi.1.HBW_SR_HOV + mi.2.HBW_SR_HOV + mi.3.HBW_SR_HOV + mi.4.HBW_SR_HOV
        mw[04] = mi.1.HBW_DA_TOL + mi.2.HBW_DA_TOL + mi.3.HBW_DA_TOL + mi.4.HBW_DA_TOL
        mw[05] = mi.1.HBW_SR_TOL + mi.2.HBW_SR_TOL + mi.3.HBW_SR_TOL + mi.4.HBW_SR_TOL
        
        mw[06] = mi.1.HBO_DA_NON + mi.2.HBO_DA_NON + mi.3.HBO_DA_NON + mi.4.HBO_DA_NON
        mw[07] = mi.1.HBO_SR_NON + mi.2.HBO_SR_NON + mi.3.HBO_SR_NON + mi.4.HBO_SR_NON
        mw[08] = mi.1.HBO_SR_HOV + mi.2.HBO_SR_HOV + mi.3.HBO_SR_HOV + mi.4.HBO_SR_HOV
        mw[09] = mi.1.HBO_DA_TOL + mi.2.HBO_DA_TOL + mi.3.HBO_DA_TOL + mi.4.HBO_DA_TOL
        mw[10] = mi.1.HBO_SR_TOL + mi.2.HBO_SR_TOL + mi.3.HBO_SR_TOL + mi.4.HBO_SR_TOL
        
        mw[11] = mi.1.NHB_DA_NON + mi.2.NHB_DA_NON + mi.3.NHB_DA_NON + mi.4.NHB_DA_NON
        mw[12] = mi.1.NHB_SR_NON + mi.2.NHB_SR_NON + mi.3.NHB_SR_NON + mi.4.NHB_SR_NON
        mw[13] = mi.1.NHB_SR_HOV + mi.2.NHB_SR_HOV + mi.3.NHB_SR_HOV + mi.4.NHB_SR_HOV
        mw[14] = mi.1.NHB_DA_TOL + mi.2.NHB_DA_TOL + mi.3.NHB_DA_TOL + mi.4.NHB_DA_TOL
        mw[15] = mi.1.NHB_SR_TOL + mi.2.NHB_SR_TOL + mi.3.NHB_SR_TOL + mi.4.NHB_SR_TOL
        
        mw[16] = mi.1.HBC_DA_NON + mi.2.HBC_DA_NON + mi.3.HBC_DA_NON + mi.4.HBC_DA_NON
        mw[17] = mi.1.HBC_SR_NON + mi.2.HBC_SR_NON + mi.3.HBC_SR_NON + mi.4.HBC_SR_NON
        mw[18] = mi.1.HBC_SR_HOV + mi.2.HBC_SR_HOV + mi.3.HBC_SR_HOV + mi.4.HBC_SR_HOV
        mw[19] = mi.1.HBC_DA_TOL + mi.2.HBC_DA_TOL + mi.3.HBC_DA_TOL + mi.4.HBC_DA_TOL
        mw[20] = mi.1.HBC_SR_TOL + mi.2.HBC_SR_TOL + mi.3.HBC_SR_TOL + mi.4.HBC_SR_TOL
        
        mw[21] = mi.1.HBSch_Pr   + mi.2.HBSch_Pr   + mi.3.HBSch_Pr   + mi.4.HBSch_Pr
        mw[22] = mi.1.HBSch_Sc   + mi.2.HBSch_Sc   + mi.3.HBSch_Sc   + mi.4.HBSch_Sc
        
        mw[23] = mi.1.IX         + mi.2.IX         + mi.3.IX         + mi.4.IX
        mw[24] = mi.1.XI         + mi.2.XI         + mi.3.XI         + mi.4.XI
        mw[25] = mi.1.XX         + mi.2.XX         + mi.3.XX         + mi.4.XX
        
        mw[26] = mi.1.II_LT      + mi.2.II_LT      + mi.3.II_LT      + mi.4.II_LT
        mw[27] = mi.1.II_MD      + mi.2.II_MD      + mi.3.II_MD      + mi.4.II_MD
        mw[28] = mi.1.II_HV      + mi.2.II_HV      + mi.3.II_HV      + mi.4.II_HV
        mw[29] = mi.1.Ext_MD     + mi.2.Ext_MD     + mi.3.Ext_MD     + mi.4.Ext_MD
        mw[30] = mi.1.Ext_HV     + mi.2.Ext_HV     + mi.3.Ext_HV     + mi.4.Ext_HV
        
        ;calculate dailys for select link group 2
        mw[31] = mi.5.HBW_DA_NON + mi.6.HBW_DA_NON + mi.7.HBW_DA_NON + mi.8.HBW_DA_NON
        mw[32] = mi.5.HBW_SR_NON + mi.6.HBW_SR_NON + mi.7.HBW_SR_NON + mi.8.HBW_SR_NON
        mw[33] = mi.5.HBW_SR_HOV + mi.6.HBW_SR_HOV + mi.7.HBW_SR_HOV + mi.8.HBW_SR_HOV
        mw[34] = mi.5.HBW_DA_TOL + mi.6.HBW_DA_TOL + mi.7.HBW_DA_TOL + mi.8.HBW_DA_TOL
        mw[35] = mi.5.HBW_SR_TOL + mi.6.HBW_SR_TOL + mi.7.HBW_SR_TOL + mi.8.HBW_SR_TOL
        
        mw[36] = mi.5.HBO_DA_NON + mi.6.HBO_DA_NON + mi.7.HBO_DA_NON + mi.8.HBO_DA_NON
        mw[37] = mi.5.HBO_SR_NON + mi.6.HBO_SR_NON + mi.7.HBO_SR_NON + mi.8.HBO_SR_NON
        mw[38] = mi.5.HBO_SR_HOV + mi.6.HBO_SR_HOV + mi.7.HBO_SR_HOV + mi.8.HBO_SR_HOV
        mw[39] = mi.5.HBO_DA_TOL + mi.6.HBO_DA_TOL + mi.7.HBO_DA_TOL + mi.8.HBO_DA_TOL
        mw[40] = mi.5.HBO_SR_TOL + mi.6.HBO_SR_TOL + mi.7.HBO_SR_TOL + mi.8.HBO_SR_TOL
        
        mw[41] = mi.5.NHB_DA_NON + mi.6.NHB_DA_NON + mi.7.NHB_DA_NON + mi.8.NHB_DA_NON
        mw[42] = mi.5.NHB_SR_NON + mi.6.NHB_SR_NON + mi.7.NHB_SR_NON + mi.8.NHB_SR_NON
        mw[43] = mi.5.NHB_SR_HOV + mi.6.NHB_SR_HOV + mi.7.NHB_SR_HOV + mi.8.NHB_SR_HOV
        mw[44] = mi.5.NHB_DA_TOL + mi.6.NHB_DA_TOL + mi.7.NHB_DA_TOL + mi.8.NHB_DA_TOL
        mw[45] = mi.5.NHB_SR_TOL + mi.6.NHB_SR_TOL + mi.7.NHB_SR_TOL + mi.8.NHB_SR_TOL
        
        mw[46] = mi.5.HBC_DA_NON + mi.6.HBC_DA_NON + mi.7.HBC_DA_NON + mi.8.HBC_DA_NON
        mw[47] = mi.5.HBC_SR_NON + mi.6.HBC_SR_NON + mi.7.HBC_SR_NON + mi.8.HBC_SR_NON
        mw[48] = mi.5.HBC_SR_HOV + mi.6.HBC_SR_HOV + mi.7.HBC_SR_HOV + mi.8.HBC_SR_HOV
        mw[49] = mi.5.HBC_DA_TOL + mi.6.HBC_DA_TOL + mi.7.HBC_DA_TOL + mi.8.HBC_DA_TOL
        mw[50] = mi.5.HBC_SR_TOL + mi.6.HBC_SR_TOL + mi.7.HBC_SR_TOL + mi.8.HBC_SR_TOL
        
        mw[51] = mi.5.HBSch_Pr   + mi.6.HBSch_Pr   + mi.7.HBSch_Pr   + mi.8.HBSch_Pr
        mw[52] = mi.5.HBSch_Sc   + mi.6.HBSch_Sc   + mi.7.HBSch_Sc   + mi.8.HBSch_Sc
        
        mw[53] = mi.5.IX         + mi.6.IX         + mi.7.IX         + mi.8.IX
        mw[54] = mi.5.XI         + mi.6.XI         + mi.7.XI         + mi.8.XI
        mw[55] = mi.5.XX         + mi.6.XX         + mi.7.XX         + mi.8.XX
        
        mw[56] = mi.5.II_LT      + mi.6.II_LT      + mi.7.II_LT      + mi.8.II_LT
        mw[57] = mi.5.II_MD      + mi.6.II_MD      + mi.7.II_MD      + mi.8.II_MD
        mw[58] = mi.5.II_HV      + mi.6.II_HV      + mi.7.II_HV      + mi.8.II_HV
        mw[59] = mi.5.Ext_MD     + mi.6.Ext_MD     + mi.7.Ext_MD     + mi.8.Ext_MD
        mw[60] = mi.5.Ext_HV     + mi.6.Ext_HV     + mi.7.Ext_HV     + mi.8.Ext_HV


        ;calculate dailys for select link group 3
        mw[61] = mi.9.HBW_DA_NON + mi.10.HBW_DA_NON + mi.11.HBW_DA_NON + mi.12.HBW_DA_NON
        mw[62] = mi.9.HBW_SR_NON + mi.10.HBW_SR_NON + mi.11.HBW_SR_NON + mi.12.HBW_SR_NON
        mw[63] = mi.9.HBW_SR_HOV + mi.10.HBW_SR_HOV + mi.11.HBW_SR_HOV + mi.12.HBW_SR_HOV
        mw[64] = mi.9.HBW_DA_TOL + mi.10.HBW_DA_TOL + mi.11.HBW_DA_TOL + mi.12.HBW_DA_TOL
        mw[65] = mi.9.HBW_SR_TOL + mi.10.HBW_SR_TOL + mi.11.HBW_SR_TOL + mi.12.HBW_SR_TOL

        mw[66] = mi.9.HBO_DA_NON + mi.10.HBO_DA_NON + mi.11.HBO_DA_NON + mi.12.HBO_DA_NON
        mw[67] = mi.9.HBO_SR_NON + mi.10.HBO_SR_NON + mi.11.HBO_SR_NON + mi.12.HBO_SR_NON
        mw[68] = mi.9.HBO_SR_HOV + mi.10.HBO_SR_HOV + mi.11.HBO_SR_HOV + mi.12.HBO_SR_HOV
        mw[69] = mi.9.HBO_DA_TOL + mi.10.HBO_DA_TOL + mi.11.HBO_DA_TOL + mi.12.HBO_DA_TOL
        mw[70] = mi.9.HBO_SR_TOL + mi.10.HBO_SR_TOL + mi.11.HBO_SR_TOL + mi.12.HBO_SR_TOL

        mw[71] = mi.9.NHB_DA_NON + mi.10.NHB_DA_NON + mi.11.NHB_DA_NON + mi.12.NHB_DA_NON
        mw[72] = mi.9.NHB_SR_NON + mi.10.NHB_SR_NON + mi.11.NHB_SR_NON + mi.12.NHB_SR_NON
        mw[73] = mi.9.NHB_SR_HOV + mi.10.NHB_SR_HOV + mi.11.NHB_SR_HOV + mi.12.NHB_SR_HOV
        mw[74] = mi.9.NHB_DA_TOL + mi.10.NHB_DA_TOL + mi.11.NHB_DA_TOL + mi.12.NHB_DA_TOL
        mw[75] = mi.9.NHB_SR_TOL + mi.10.NHB_SR_TOL + mi.11.NHB_SR_TOL + mi.12.NHB_SR_TOL

        mw[76] = mi.9.HBC_DA_NON + mi.10.HBC_DA_NON + mi.11.HBC_DA_NON + mi.12.HBC_DA_NON
        mw[77] = mi.9.HBC_SR_NON + mi.10.HBC_SR_NON + mi.11.HBC_SR_NON + mi.12.HBC_SR_NON
        mw[78] = mi.9.HBC_SR_HOV + mi.10.HBC_SR_HOV + mi.11.HBC_SR_HOV + mi.12.HBC_SR_HOV
        mw[79] = mi.9.HBC_DA_TOL + mi.10.HBC_DA_TOL + mi.11.HBC_DA_TOL + mi.12.HBC_DA_TOL
        mw[80] = mi.9.HBC_SR_TOL + mi.10.HBC_SR_TOL + mi.11.HBC_SR_TOL + mi.12.HBC_SR_TOL

        mw[81] = mi.9.HBSch_Pr   + mi.10.HBSch_Pr   + mi.11.HBSch_Pr   + mi.12.HBSch_Pr
        mw[82] = mi.9.HBSch_Sc   + mi.10.HBSch_Sc   + mi.11.HBSch_Sc   + mi.12.HBSch_Sc

        mw[83] = mi.9.IX         + mi.10.IX         + mi.11.IX         + mi.12.IX
        mw[84] = mi.9.XI         + mi.10.XI         + mi.11.XI         + mi.12.XI
        mw[85] = mi.9.XX         + mi.10.XX         + mi.11.XX         + mi.12.XX

        mw[86] = mi.9.II_LT      + mi.10.II_LT      + mi.11.II_LT      + mi.12.II_LT
        mw[87] = mi.9.II_MD      + mi.10.II_MD      + mi.11.II_MD      + mi.12.II_MD
        mw[88] = mi.9.II_HV      + mi.10.II_HV      + mi.11.II_HV      + mi.12.II_HV
        mw[89] = mi.9.Ext_MD     + mi.10.Ext_MD     + mi.11.Ext_MD     + mi.12.Ext_MD
        mw[90] = mi.9.Ext_HV     + mi.10.Ext_HV     + mi.11.Ext_HV     + mi.12.Ext_HV


        ;calculate dailys for select link group 4
        mw[91]  = mi.13.HBW_DA_NON + mi.14.HBW_DA_NON + mi.15.HBW_DA_NON + mi.16.HBW_DA_NON
        mw[92]  = mi.13.HBW_SR_NON + mi.14.HBW_SR_NON + mi.15.HBW_SR_NON + mi.16.HBW_SR_NON
        mw[93]  = mi.13.HBW_SR_HOV + mi.14.HBW_SR_HOV + mi.15.HBW_SR_HOV + mi.16.HBW_SR_HOV
        mw[94]  = mi.13.HBW_DA_TOL + mi.14.HBW_DA_TOL + mi.15.HBW_DA_TOL + mi.16.HBW_DA_TOL
        mw[95]  = mi.13.HBW_SR_TOL + mi.14.HBW_SR_TOL + mi.15.HBW_SR_TOL + mi.16.HBW_SR_TOL

        mw[96]  = mi.13.HBO_DA_NON + mi.14.HBO_DA_NON + mi.15.HBO_DA_NON + mi.16.HBO_DA_NON
        mw[97]  = mi.13.HBO_SR_NON + mi.14.HBO_SR_NON + mi.15.HBO_SR_NON + mi.16.HBO_SR_NON
        mw[98]  = mi.13.HBO_SR_HOV + mi.14.HBO_SR_HOV + mi.15.HBO_SR_HOV + mi.16.HBO_SR_HOV
        mw[99]  = mi.13.HBO_DA_TOL + mi.14.HBO_DA_TOL + mi.15.HBO_DA_TOL + mi.16.HBO_DA_TOL
        mw[100] = mi.13.HBO_SR_TOL + mi.14.HBO_SR_TOL + mi.15.HBO_SR_TOL + mi.16.HBO_SR_TOL

        mw[101] = mi.13.NHB_DA_NON + mi.14.NHB_DA_NON + mi.15.NHB_DA_NON + mi.16.NHB_DA_NON
        mw[102] = mi.13.NHB_SR_NON + mi.14.NHB_SR_NON + mi.15.NHB_SR_NON + mi.16.NHB_SR_NON
        mw[103] = mi.13.NHB_SR_HOV + mi.14.NHB_SR_HOV + mi.15.NHB_SR_HOV + mi.16.NHB_SR_HOV
        mw[104] = mi.13.NHB_DA_TOL + mi.14.NHB_DA_TOL + mi.15.NHB_DA_TOL + mi.16.NHB_DA_TOL
        mw[105] = mi.13.NHB_SR_TOL + mi.14.NHB_SR_TOL + mi.15.NHB_SR_TOL + mi.16.NHB_SR_TOL

        mw[106] = mi.13.HBC_DA_NON + mi.14.HBC_DA_NON + mi.15.HBC_DA_NON + mi.16.HBC_DA_NON
        mw[107] = mi.13.HBC_SR_NON + mi.14.HBC_SR_NON + mi.15.HBC_SR_NON + mi.16.HBC_SR_NON
        mw[108] = mi.13.HBC_SR_HOV + mi.14.HBC_SR_HOV + mi.15.HBC_SR_HOV + mi.16.HBC_SR_HOV
        mw[109] = mi.13.HBC_DA_TOL + mi.14.HBC_DA_TOL + mi.15.HBC_DA_TOL + mi.16.HBC_DA_TOL
        mw[110] = mi.13.HBC_SR_TOL + mi.14.HBC_SR_TOL + mi.15.HBC_SR_TOL + mi.16.HBC_SR_TOL

        mw[111] = mi.13.HBSch_Pr   + mi.14.HBSch_Pr   + mi.15.HBSch_Pr   + mi.16.HBSch_Pr
        mw[112] = mi.13.HBSch_Sc   + mi.14.HBSch_Sc   + mi.15.HBSch_Sc   + mi.16.HBSch_Sc

        mw[113] = mi.13.IX         + mi.14.IX         + mi.15.IX         + mi.16.IX
        mw[114] = mi.13.XI         + mi.14.XI         + mi.15.XI         + mi.16.XI
        mw[115] = mi.13.XX         + mi.14.XX         + mi.15.XX         + mi.16.XX

        mw[116] = mi.13.II_LT      + mi.14.II_LT      + mi.15.II_LT      + mi.16.II_LT
        mw[117] = mi.13.II_MD      + mi.14.II_MD      + mi.15.II_MD      + mi.16.II_MD
        mw[118] = mi.13.II_HV      + mi.14.II_HV      + mi.15.II_HV      + mi.16.II_HV
        mw[119] = mi.13.Ext_MD     + mi.14.Ext_MD     + mi.15.Ext_MD     + mi.16.Ext_MD
        mw[120] = mi.13.Ext_HV     + mi.14.Ext_HV     + mi.15.Ext_HV     + mi.16.Ext_HV


        ;print out sl summary csv headers
        if (i=1)
            
            PRINT FILE='@ScenarioDir@\5_AssignHwy\3_SelectLink\SL_Summary.csv',
                    CSV=T,
                    LIST='Tazid'             ,
                         'SelectLinkGroup'   ,
                         'Period'            ,
                         'rowsum_HBW_DA_NON' ,
                         'rowsum_HBW_SR_NON' ,
                         'rowsum_HBW_SR_HOV' ,
                         'rowsum_HBW_DA_TOL' ,
                         'rowsum_HBW_SR_TOL' ,
                         'rowsum_HBO_DA_NON' ,
                         'rowsum_HBO_SR_NON' ,
                         'rowsum_HBO_SR_HOV' ,
                         'rowsum_HBO_DA_TOL' ,
                         'rowsum_HBO_SR_TOL' ,
                         'rowsum_NHB_DA_NON' ,
                         'rowsum_NHB_SR_NON' ,
                         'rowsum_NHB_SR_HOV' ,
                         'rowsum_NHB_DA_TOL' ,
                         'rowsum_NHB_SR_TOL' ,
                         'rowsum_HBC_DA_NON' ,
                         'rowsum_HBC_SR_NON' ,
                         'rowsum_HBC_SR_HOV' ,
                         'rowsum_HBC_DA_TOL' ,
                         'rowsum_HBC_SR_TOL' ,
                         'rowsum_HBSch_Pr'   ,
                         'rowsum_HBSch_Sc'   ,
                         'rowsum_IX'         ,
                         'rowsum_XI'         ,
                         'rowsum_XX'         ,
                         'rowsum_II_LT'      ,
                         'rowsum_II_MD'      ,
                         'rowsum_II_HV'      ,
                         'rowsum_Ext_MD'     ,
                         'rowsum_Ext_HV'     ,
                         'colsum_HBW_DA_NON' ,
                         'colsum_HBW_SR_NON' ,
                         'colsum_HBW_SR_HOV' ,
                         'colsum_HBW_DA_TOL' ,
                         'colsum_HBW_SR_TOL' ,
                         'colsum_HBO_DA_NON' ,
                         'colsum_HBO_SR_NON' ,
                         'colsum_HBO_SR_HOV' ,
                         'colsum_HBO_DA_TOL' ,
                         'colsum_HBO_SR_TOL' ,
                         'colsum_NHB_DA_NON' ,
                         'colsum_NHB_SR_NON' ,
                         'colsum_NHB_SR_HOV' ,
                         'colsum_NHB_DA_TOL' ,
                         'colsum_NHB_SR_TOL' ,
                         'colsum_HBC_DA_NON' ,
                         'colsum_HBC_SR_NON' ,
                         'colsum_HBC_SR_HOV' ,
                         'colsum_HBC_DA_TOL' ,
                         'colsum_HBC_SR_TOL' ,
                         'colsum_HBSch_Pr'   ,
                         'colsum_HBSch_Sc'   ,
                         'colsum_IX'         ,
                         'colsum_XI'         ,
                         'colsum_XX'         ,
                         'colsum_II_LT'      ,
                         'colsum_II_MD'      ,
                         'colsum_II_HV'      ,
                         'colsum_Ext_MD'     ,
                         'colsum_Ext_HV'     
            
        endif  ;i=1
        
    ENDRUN


    ;loop through select link groups
    LOOP lp_SLNUM = 1, 4

        if (lp_SLNUM=1) SLNUM = 1
        if (lp_SLNUM=2) SLNUM = 2
        if (lp_SLNUM=3) SLNUM = 3
        if (lp_SLNUM=4) SLNUM = 4

        ;loop through four periods
        LOOP lp_SLPRD = 1, 5
            
            if (lp_SLPRD=1) SLPRD = 'AM'
            if (lp_SLPRD=2) SLPRD = 'MD'
            if (lp_SLPRD=3) SLPRD = 'PM'
            if (lp_SLPRD=4) SLPRD = 'EV'
            if (lp_SLPRD=5) SLPRD = 'DY'
            
            
            RUN PGM=MATRIX   MSG='Final Assign: Summarize Select Link Matrices'
                
                FILEI MATI[1] = '@ScenarioDir@\5_AssignHwy\3_SelectLink\SL@SLNUM@_@SLPRD@.mtx'
                
                ZONES = @Usedzones@
                
                
                ;calculate for row sums--------------------------------------------------------------------
                mw[101] = mi.1.HBW_DA_NON
                mw[102] = mi.1.HBW_SR_NON
                mw[103] = mi.1.HBW_SR_HOV
                mw[104] = mi.1.HBW_DA_TOL
                mw[105] = mi.1.HBW_SR_TOL
                
                mw[106] = mi.1.HBO_DA_NON
                mw[107] = mi.1.HBO_SR_NON
                mw[108] = mi.1.HBO_SR_HOV
                mw[109] = mi.1.HBO_DA_TOL
                mw[110] = mi.1.HBO_SR_TOL
                
                mw[111] = mi.1.NHB_DA_NON
                mw[112] = mi.1.NHB_SR_NON
                mw[113] = mi.1.NHB_SR_HOV
                mw[114] = mi.1.NHB_DA_TOL
                mw[115] = mi.1.NHB_SR_TOL
                
                mw[116] = mi.1.HBC_DA_NON
                mw[117] = mi.1.HBC_SR_NON
                mw[118] = mi.1.HBC_SR_HOV
                mw[119] = mi.1.HBC_DA_TOL
                mw[120] = mi.1.HBC_SR_TOL
                
                mw[121] = mi.1.HBSch_Pr
                mw[122] = mi.1.HBSch_Sc
                
                mw[123] = mi.1.IX
                mw[124] = mi.1.XI
                mw[125] = mi.1.XX
                
                mw[126] = mi.1.II_LT
                mw[127] = mi.1.II_MD
                mw[128] = mi.1.II_HV
                mw[129] = mi.1.Ext_MD
                mw[130] = mi.1.Ext_HV
                
                rowsum_HBW_DA_NON = ROWSUM(101)
                rowsum_HBW_SR_NON = ROWSUM(102)
                rowsum_HBW_SR_HOV = ROWSUM(103)
                rowsum_HBW_DA_TOL = ROWSUM(104)
                rowsum_HBW_SR_TOL = ROWSUM(105)
                
                rowsum_HBO_DA_NON = ROWSUM(106)
                rowsum_HBO_SR_NON = ROWSUM(107)
                rowsum_HBO_SR_HOV = ROWSUM(108)
                rowsum_HBO_DA_TOL = ROWSUM(109)
                rowsum_HBO_SR_TOL = ROWSUM(110)
                
                rowsum_NHB_DA_NON = ROWSUM(111)
                rowsum_NHB_SR_NON = ROWSUM(112)
                rowsum_NHB_SR_HOV = ROWSUM(113)
                rowsum_NHB_DA_TOL = ROWSUM(114)
                rowsum_NHB_SR_TOL = ROWSUM(115)
                
                rowsum_HBC_DA_NON = ROWSUM(116)
                rowsum_HBC_SR_NON = ROWSUM(117)
                rowsum_HBC_SR_HOV = ROWSUM(118)
                rowsum_HBC_DA_TOL = ROWSUM(119)
                rowsum_HBC_SR_TOL = ROWSUM(120)
                
                rowsum_HBSch_Pr   = ROWSUM(121)
                rowsum_HBSch_Sc   = ROWSUM(122)
                
                rowsum_IX         = ROWSUM(123)
                rowsum_XI         = ROWSUM(124)
                rowsum_XX         = ROWSUM(125)
                
                rowsum_II_LT      = ROWSUM(126)
                rowsum_II_MD      = ROWSUM(127)
                rowsum_II_HV      = ROWSUM(128)
                rowsum_Ext_MD     = ROWSUM(129)
                rowsum_Ext_HV     = ROWSUM(130)
                
                
                ;calculate for col sums--------------------------------------------------------------------
                mw[201] = mi.1.HBW_DA_NON.T
                mw[202] = mi.1.HBW_SR_NON.T
                mw[203] = mi.1.HBW_SR_HOV.T
                mw[204] = mi.1.HBW_DA_TOL.T
                mw[205] = mi.1.HBW_SR_TOL.T
                
                mw[206] = mi.1.HBO_DA_NON.T
                mw[207] = mi.1.HBO_SR_NON.T
                mw[208] = mi.1.HBO_SR_HOV.T
                mw[209] = mi.1.HBO_DA_TOL.T
                mw[210] = mi.1.HBO_SR_TOL.T
                
                mw[211] = mi.1.NHB_DA_NON.T
                mw[212] = mi.1.NHB_SR_NON.T
                mw[213] = mi.1.NHB_SR_HOV.T
                mw[214] = mi.1.NHB_DA_TOL.T
                mw[215] = mi.1.NHB_SR_TOL.T
                
                mw[216] = mi.1.HBC_DA_NON.T
                mw[217] = mi.1.HBC_SR_NON.T
                mw[218] = mi.1.HBC_SR_HOV.T
                mw[219] = mi.1.HBC_DA_TOL.T
                mw[220] = mi.1.HBC_SR_TOL.T
                
                mw[221] = mi.1.HBSch_Pr.T
                mw[222] = mi.1.HBSch_Sc.T
                
                mw[223] = mi.1.IX.T
                mw[224] = mi.1.XI.T
                mw[225] = mi.1.XX.T
                
                mw[226] = mi.1.II_LT.T
                mw[227] = mi.1.II_MD.T
                mw[228] = mi.1.II_HV.T
                mw[229] = mi.1.Ext_MD.T
                mw[230] = mi.1.Ext_HV.T
                
                colsum_HBW_DA_NON = ROWSUM(201)
                colsum_HBW_SR_NON = ROWSUM(202)
                colsum_HBW_SR_HOV = ROWSUM(203)
                colsum_HBW_DA_TOL = ROWSUM(204)
                colsum_HBW_SR_TOL = ROWSUM(205)
                
                colsum_HBO_DA_NON = ROWSUM(206)
                colsum_HBO_SR_NON = ROWSUM(207)
                colsum_HBO_SR_HOV = ROWSUM(208)
                colsum_HBO_DA_TOL = ROWSUM(209)
                colsum_HBO_SR_TOL = ROWSUM(210)
                
                colsum_NHB_DA_NON = ROWSUM(211)
                colsum_NHB_SR_NON = ROWSUM(212)
                colsum_NHB_SR_HOV = ROWSUM(213)
                colsum_NHB_DA_TOL = ROWSUM(214)
                colsum_NHB_SR_TOL = ROWSUM(215)
                
                colsum_HBC_DA_NON = ROWSUM(216)
                colsum_HBC_SR_NON = ROWSUM(217)
                colsum_HBC_SR_HOV = ROWSUM(218)
                colsum_HBC_DA_TOL = ROWSUM(219)
                colsum_HBC_SR_TOL = ROWSUM(220)
                
                colsum_HBSch_Pr   = ROWSUM(221)
                colsum_HBSch_Sc   = ROWSUM(222)
                
                colsum_IX         = ROWSUM(223)
                colsum_XI         = ROWSUM(224)
                colsum_XX         = ROWSUM(225)
                
                colsum_II_LT      = ROWSUM(226)
                colsum_II_MD      = ROWSUM(227)
                colsum_II_HV      = ROWSUM(228)
                colsum_Ext_MD     = ROWSUM(229)
                colsum_Ext_HV     = ROWSUM(230)
                
                
                ;print results
                PRINT FILE='@ScenarioDir@\5_AssignHwy\3_SelectLink\SL_Summary.csv',
                        APPEND=T,
                        CSV=T,
                        LIST=i                 ,
                             @SLNUM@           ,
                             '@SLPRD@'         ,
                             rowsum_HBW_DA_NON ,
                             rowsum_HBW_SR_NON ,
                             rowsum_HBW_SR_HOV ,
                             rowsum_HBW_DA_TOL ,
                             rowsum_HBW_SR_TOL ,
                             rowsum_HBO_DA_NON ,
                             rowsum_HBO_SR_NON ,
                             rowsum_HBO_SR_HOV ,
                             rowsum_HBO_DA_TOL ,
                             rowsum_HBO_SR_TOL ,
                             rowsum_NHB_DA_NON ,
                             rowsum_NHB_SR_NON ,
                             rowsum_NHB_SR_HOV ,
                             rowsum_NHB_DA_TOL ,
                             rowsum_NHB_SR_TOL ,
                             rowsum_HBC_DA_NON ,
                             rowsum_HBC_SR_NON ,
                             rowsum_HBC_SR_HOV ,
                             rowsum_HBC_DA_TOL ,
                             rowsum_HBC_SR_TOL ,
                             rowsum_HBSch_Pr   ,
                             rowsum_HBSch_Sc   ,
                             rowsum_IX         ,
                             rowsum_XI         ,
                             rowsum_XX         ,
                             rowsum_II_LT      ,
                             rowsum_II_MD      ,
                             rowsum_II_HV      ,
                             rowsum_Ext_MD     ,
                             rowsum_Ext_HV     ,
                             colsum_HBW_DA_NON ,
                             colsum_HBW_SR_NON ,
                             colsum_HBW_SR_HOV ,
                             colsum_HBW_DA_TOL ,
                             colsum_HBW_SR_TOL ,
                             colsum_HBO_DA_NON ,
                             colsum_HBO_SR_NON ,
                             colsum_HBO_SR_HOV ,
                             colsum_HBO_DA_TOL ,
                             colsum_HBO_SR_TOL ,
                             colsum_NHB_DA_NON ,
                             colsum_NHB_SR_NON ,
                             colsum_NHB_SR_HOV ,
                             colsum_NHB_DA_TOL ,
                             colsum_NHB_SR_TOL ,
                             colsum_HBC_DA_NON ,
                             colsum_HBC_SR_NON ,
                             colsum_HBC_SR_HOV ,
                             colsum_HBC_DA_TOL ,
                             colsum_HBC_SR_TOL ,
                             colsum_HBSch_Pr   ,
                             colsum_HBSch_Sc   ,
                             colsum_IX         ,
                             colsum_XI         ,
                             colsum_XX         ,
                             colsum_II_LT      ,
                             colsum_II_MD      ,
                             colsum_II_HV      ,
                             colsum_Ext_MD     ,
                             colsum_Ext_HV     
                
            ENDRUN
            
        ENDLOOP  ;lp_SLPRD = 1,4
        
    ENDLOOP  ;lp_SLNUM = 1,4
    
endif  ;Use_SelLinkGrp=1



*(del 02_Assign_AM_MD_PM_EV.txt)
