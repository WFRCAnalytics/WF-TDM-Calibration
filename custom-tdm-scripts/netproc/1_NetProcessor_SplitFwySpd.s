;==============================================================================
; CUSTOM COPY of tdm/2_ModelScripts/0_InputProcessing/c_NetworkProcessing/1_NetProcessor.s
; (pinned TDM copy). Changes (search 'SPLIT'): writes calibFac_ff_spd_Expwy / _Fwy to the
; python globals file and runs custom-tdm-scripts/netproc/ip_UpdateNetwork_WalkBuffers_SplitFwySpd.py.
;==============================================================================

;=============================================================================================================
; General Setup
;=============================================================================================================

;System
;In case TP+ crashes during batch, this will halt process & help identify error.
*(ECHO model crashed > 1_NetProcessor.txt)


;get start time
ScriptStartTime = currenttime()



;=============================================================================================================
; Update Master Network, create Transit shapefiles, and run Python Script
;=============================================================================================================

;-----------------------------------------------------------------------------------------
; initialize variables
;-----------------------------------------------------------------------------------------

;if not using speed and capacity override, supply a valid/dummy field name to prevent
;script from crashing
if (SpeedOverride<>1)     SpeedOverrideField    = 'A'
if (CapacityOverride<>1)  CapacityOverrideField = 'A'

;-----------------------------------------------------------------------------------------
; export temp master network node & link shapefiles
;-----------------------------------------------------------------------------------------

RUN PGM=NETWORK MSG='Network Processing 1: export temp Master Network link and node shapefiles'
FILEI NETI[1]  = '@ModelDir@\1_Inputs\3_Highway\@MasterPrefix@.net'

FILEO NODEO = '@ScenarioDir@\Temp\0_InputProcessing\Master_Node_tmp0.dbf',
    INCLUDE=N         ,
            X         ,
            Y         ,
            NODENAME  ,
            TAZID     ,
            HOT_ZONEID,
            PNR       ,
            CRTFAREZN  @AddNodeFields@

FILEO LINKO = '@ScenarioDir@\Temp\0_InputProcessing\Master_Link_tmp0.dbf',
    INCLUDE=A            ,
            B            ,
            DISTANCE     ,
            LINKID       ,
            STREET       ,
            TAZID        ,
            HOT_ZONEID   ,
            LANES        ,
            FT           ,
            SEGID        ,
            SGX          ,
            SFAC         ,
            CFAC         ,
            TRK_RSTRCT   ,
            HOV_LYEAR    ,
            Op_Proj      ,
            Rel_LN       ,
            TURN_PEN     ,
            FF_SPD_OV    ,
            CAP_OV        @AddLinkFields@

    ;set parameters
    ZONES = @Usedzones@


    PHASE=NODEMERGE

        ;initialize field
        TAZID      = 0
        HOT_ZONEID = 0

        ;set PNR and FARZN
        PNR        = ni.1.@pnr_field@
        CRTFAREZN  = ni.1.@CRT_Fare_Zone@

    ENDPHASE


    PHASE=LINKMERGE

        ;update LINKID
        _ANode = LTRIM(STR(li.1.A, 10, 0))
        _BNode = LTRIM(STR(li.1.B, 10, 0))
        LINKID = _ANode + '_' + _BNode

        ;initialize fields
        DISTANCE   = 0
        TAZID      = 0
        HOT_ZONEID = 0

        ;assign variables from master network
        LANES      = li.1.@LNfield@
        FT         = li.1.@FTfield@
        SGX        = li.1.@SEGIDExField@
        SFAC       = li.1.@SpdFactor@
        CFAC       = li.1.@CapFactor@
        TRK_RSTRCT = li.1.@TruckRestrict@
        HOV_LYEAR  = li.1.@HOVmarker@
        Op_Proj    = li.1.@OpProj_Field@
        Rel_LN     = li.1.@Rel_LN@

        ;ff speed override
        FF_SPD_OV  = 0
        if (@SpeedOverride@=1 & @SpeedOverrideField@>0)  FF_SPD_OV  = li.1.@SpeedOverrideField@

        ;capacity override
        CAP_OV  = 0
        if (@CapacityOverride@=1 & @CapacityOverrideField@>0)  CAP_OV  = li.1.@CapacityOverrideField@

    ENDPHASE

ENDRUN



;-----------------------------------------------------------------------------------------
; export temp transit link dbf
;-----------------------------------------------------------------------------------------

RUN PGM=PUBLIC TRANSPORT  MSG='Network Processing 1: export transit link dbf'
FILEI NETI    = '@ModelDir@\1_Inputs\3_Highway\@MasterPrefix@.net'
FILEI SYSTEMI = '@ModelDir@\1_Inputs\4_Transit\@Mlin@PT_Parameter\GENERAL_System.PTS'
FILEI FAREI   = '@ModelDir@\1_Inputs\4_Transit\@Mlin@PT_Parameter\GENERAL_Fare.FAR'
FILEI FACTORI = '@ModelDir@\1_Inputs\4_Transit\@Mlin@PT_Parameter\FAC_WalkAllModes.FAC'

;read in transit lines
READ FILE     = '@ModelDir@\1_Inputs\4_Transit\@Mlin@Readlines.block'

FILEI NTLEGI[1] = '@ModelDir@\1_Inputs\4_Transit\_General Hand-Coded Support Links\General_hand_coded_walk_links.NTL'


;export links with stops
FILEO LINKO  = '@ScenarioDir@\Temp\0_InputProcessing\TransitLinks_tmp0.dbf',
    ONOFFS=Y


    ;set parameters
    ;  note: TRANTIME is a reqired parameter to make PT work but is not used in this script
    ZONEMSG  = @ZoneMsgRate@
    TRANTIME = 25


    PHASE=DATAPREP

        ;this is a required step to make PT work but is not used in this script
        GENERATE READNTLEGI=1

    ENDPHASE

ENDRUN



;-----------------------------------------------------------------------------------------
; run python script
;-----------------------------------------------------------------------------------------

;create globabl variable input file for python ---------------------------------
RUN PGM=MATRIX MSG='Network Processing 1: (python) update Master Network and create Walk Buffer file'

FILEO PRINTO = '@ScenarioDir@\_Log\py_Variables - ip_GlobalVars.txt'


    ;set parameters
    ZONES = 1


    ;create control input file for this Python script
    PRINT PRINTO=1,
        LIST='# ------------------------------------------------------------------------------',
             '\n# Python input file variables and paths',
             '\n# ------------------------------------------------------------------------------',
             '\n',
             '\n# global parameters ------------------------------------------------------------',
             '\nUsedZones       = @Usedzones@',
             '\nNetworkYear     = @NetworkYear@',
             '\n',
             '\nModelDir        = @ModelDir@',
             '\nScenarioDir     = @ScenarioDir@',
             '\nModelDir_Py     = @ModelDir_Py@',
             '\nScenarioDir_Py  = @ScenarioDir_Py@',
             '\nvizToolDir      = @vizToolDir@',
             '\nModelVersion    = @ModelVersion@',
             '\nScenarioName    = @ScenarioName@',
             '\nRunYear         = @RunYear@',
             '\n',
             '\nexternalzones   = @externalzones@',
             '\n',
             '\nOg_Cor_Y        = @Og_Cor_Y@',
             '\nOg_Y            = @Og_Y@',
             '\nOg_X            = @Og_X@',
             '\nPr_Cor_Y        = @Pr_Cor_Y@',
             '\nPr_Y            = @Pr_Y@',
             '\nPr_X            = @Pr_X@',
             '\nSL_Y            = @SL_Y@',
             '\nSL_X            = @SL_X@',
             '\n',
             '\nFT_Ramp         = @FT_Ramp@',
             '\nFT_Sys          = @FT_Sys@',
             '\nFT_GP           = @FT_GP@',
             '\nFT_Fwy          = @FT_Fwy@',
             '\nMF_FT_Ramp      = @MF_FT_Ramp@',
             '\nMF_FT_Sys       = @MF_FT_Sys@',
             '\nMF_FT_GP        = @MF_FT_GP@',
             '\n',
             '\nWalkSpeed       = @walkspeed@',
             '\nBikeSpeed       = @bikespeed@',
             '\n',
             '\nSpeedOverride   = @SpeedOverride@',
             '\nOneWayBump_Spd  = @OneWayBump_Spd@',
             '\n',
             '\nCapacityOverride= @CapacityOverride@',
             '\nOneWayBump_Cap  = @OneWayBump_Cap@',
             '\n',
             '\ncalibFac_ff_spd_ArtColLoc = @calibFac_ff_spd_ArtColLoc@',
             '\ncalibFac_ff_spd_Expwy    = @calibFac_ff_spd_Expwy@',     ;SPLIT
             '\ncalibFac_ff_spd_Fwy       = @calibFac_ff_spd_Fwy@',       ;SPLIT
             '\ncalibFac_cap_ArtColLoc    = @calibFac_cap_ArtColLoc@',
             '\ncalibFac_cap_ExpwyFwy     = @calibFac_cap_ExpwyFwy@',
             '\n',
             '\nRun_Op_Proj     = @Run_Op_Proj@',
             '\nOpProj_Fac      = @OpProj_Fac@',
             '\nCAV_MPR         = @CAV_MPR@',
             '\nRel_LN_Toggle   = @Rel_LN_Toggle@',
             '\nMinRampPen      = @MinRampPen@',
             '\n',
             '\nAddNodeFields   = @AddNodeFields@',
             '\nAddLinkFields   = @AddLinkFields@',
             '\n',
             '\n',
             '\n# input files ------------------------------------------------------------------',
             '\nMaster_Link_shp = @MasterLinkShp@',
             '\nTAZ_shp         = @TAZ_DBF@',
             '\nUTA_IMZ_shp     = UTA_IMZ_Existing_Five_Year.shp',
             '\n',
             '\nTollZoneID_shp  = @tollz_shp@',
             '\nTollZoneField   = @TollZoneID@',
             '\n',
             '\nSE_dbf          = SE_File.dbf',
             '\n',
             '\nMaster_Link_dbf = Master_Link_tmp0.dbf',
             '\nMaster_Node_dbf = Master_Node_tmp0.dbf',
             '\n',
             '\nTransit_dbf     = TransitLinks_tmp0.dbf',
             '\n',
             '\nSegment_dbf     = @Segments_DBF@',
             '\n',
             '\nSpeedCapLookupFile = @SpeedCapLookupFile@',
             '\n',
             '\nScreenline_shp  = "@Screenline_shp@"',
             '\n'

ENDRUN


;run python script -------------------------------------------------------------
;  note: one asterix minimizes the command window, two asterix executes the command window non-minimized
;  note: the 1>&2 echos the command window output from pyton to the one started by Cube
**"@ModelDir@\2_ModelScripts\_Python\py-tdm-env\python.exe" "@ScenarioDir@\..\..\..\custom-tdm-scripts\netproc\ip_UpdateNetwork_WalkBuffers_SplitFwySpd.py" 1>&2


;handle python script errors
if (ReturnCode<>0)

    PROMPT QUESTION='Python failed to run correctly',
        ANSWER="Please check the py log file in '@ScenarioDir@_Log' for error messages."

    GOTO :ONERROR

    ABORT

endif  ;ReturnCode<>0


;DOS command to delete '__pycache__' folder
;  note: '/s' removes folder & contents of folder includling any subfolders
;  note: '/q' denotes quite mode, meaning doesn't ask for confirmation to delete
*(rmdir /s /q "_Log\__pycache__")




;=============================================================================================================
; Create Final Master Network and Scenario Network
;=============================================================================================================

;-----------------------------------------------------------------------------------------
; final master network
;-----------------------------------------------------------------------------------------

;create Master Network from updated Link & Node shapefiles
RUN PGM=NETWORK MSG='Network Processing 1: write out updated Master Network to scenario folder'
FILEI NETI[1]  = '@ModelDir@\1_Inputs\3_Highway\@MasterPrefix@.net'

FILEI NODEI[2] = '@ScenarioDir@\Temp\0_InputProcessing\Updated_Master_Node.csv',
    VAR = N         ,
          X         ,
          Y         ,
          TAZID     ,
          EXTERNAL  ,
          SUBAREAID

FILEI LINKI[2] = '@ScenarioDir@\Temp\0_InputProcessing\Updated_Master_Link.csv',
    VAR = A         ,
          B         ,
          DISTANCE  ,
          LINKID(C) ,
          TAZID     ,
          EXTERNAL  ,
          ONEWAY    ,
          SUBAREAID


FILEO NETO  = '@ScenarioDir@\0_InputProcessing\UpdatedMasterNet\master.net'

    ;set parameters
    ZONES = @Usedzones@
    MERGE RECORD=F


    PHASE=NODEMERGE

        ;update node fields
        TAZID     = ni.2.TAZID
        EXTERNAL  = ni.2.EXTERNAL
        SUBAREAID = ni.2.SUBAREAID

    ENDPHASE


    PHASE=LINKMERGE

        ;update LINKID
        _ANode = LTRIM(STR(li.1.A, 10, 0))
        _BNode = LTRIM(STR(li.1.B, 10, 0))
        LINKID = _ANode + '_' + _BNode

        ;update link fields
        DISTANCE  = li.2.DISTANCE
        TAZID     = li.2.TAZID
        EXTERNAL  = li.2.EXTERNAL
        ONEWAY    = li.2.ONEWAY
        SUBAREAID = li.2.SUBAREAID

    ENDPHASE

ENDRUN



;-----------------------------------------------------------------------------------------
; output final scenario network
;-----------------------------------------------------------------------------------------

;create scenario network from dbf files and load SE data onto centroids
RUN PGM=NETWORK  MSG='Network Processing 1: write out Scenario Network'
;initialized scenario net
FILEI NODEI[1] = '@ScenarioDir@\0_InputProcessing\ScenarioNet\scenario - Node.dbf'
FILEI LINKI[1] = '@ScenarioDir@\0_InputProcessing\ScenarioNet\scenario - Link.dbf'

FILEO NETO  = '@ScenarioDir@\0_InputProcessing\ScenarioNet\scenario.net'

    ;set parameters
    ZONES = @Usedzones@
    MERGE RECORD=F


    PHASE=SUMMARY

        ;print net processing header in the LOG file
        PRINT FILE='@ScenarioDir@\_Log\_LogFile.txt', APPEND=T, LIST=
        ';*********************************************************************\n',
        '\n',
        'Network Processing\n',
        '\n',
        '  Scenario network file created:\n',
        '    0_InputProcessing\ScenarioNet\scenario.net\n'

    ENDPHASE

ENDRUN



;print timestamp
RUN PGM=MATRIX

    ;set MATRIX parameters
    ZONES = 1

    ScriptEndTime = currenttime()
    ScriptRunTime = ScriptEndTime - @ScriptStartTime@

    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n    Create Scenario Network            ', formatdatetime(@ScriptStartTime@, 40, 0, 'yyyy-mm-dd,  hh:nn:ss'),
                 ',  ', formatdatetime(ScriptRunTime, 40, 0, 'hhh:nn:ss')

ENDRUN




;System cleanup
    *(DEL 1_NetProcessor.txt)
