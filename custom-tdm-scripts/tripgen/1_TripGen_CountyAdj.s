;==============================================================================
; CUSTOM COPY of tdm/2_ModelScripts/2_TripGen/1_TripGen.s (pinned TDM copy,
; bb06f236). Only change: the 'COUNTY-LEVEL adjustment factors' block added
; right after the global calibFac_tg_prod_* adjustments. Driven by
; calibFac_tg_prod_WE_* (see custom-tdm-scripts/CustomGeneralParameters.block).
; Never edit tdm/ itself; re-copy and re-apply this block if tdm_ref moves to
; a version that changes 1_TripGen.s.
;==============================================================================


;System
    ;In case TP+ crashes during batch, this will halt process & help identify error.
    *(ECHO model crashed > 1_TripGen.txt)



;get start time
ScriptStartTime = currenttime()




;calculate trip ends
RUN PGM=MATRIX  MSG='Trip Generation - calculate trip ends'

FILEI ZDATI[1] = '@ScenarioDir@\0_InputProcessing\SE_File.dbf'
FILEI ZDATI[2] = '@ScenarioDir@\1_HHDisag_AutoOwn\Marginal_HHSize_by_LifeCycle.dbf'
FILEI ZDATI[3] = '@ScenarioDir@\1_HHDisag_AutoOwn\Marginal_Worker.dbf'
FILEI ZDATI[4] = '@ModelDir@\1_Inputs\1_TAZ\@TAZ_DBF@', Z=TAZID
FILEI ZDATI[5] = '@ScenarioDir@\0_InputProcessing\External_TripEnds_@DemographicYear@.dbf', Z=TAZID
FILEI ZDATI[6] = '@ScenarioDir@\0_InputProcessing\Urbanization.dbf'
FILEI ZDATI[7] = '@ScenarioDir@\0_InputProcessing\SpecialTripTable_PA.csv', Z=#1,HBC_P=2,HBC_A=3,TTUnique_P=4,TTUnique_A=5

FILEI LOOKUPI[1] = '@ModelDir@\1_Inputs\0_GlobalData\0_TripTables\College_Factors.csv'
FILEI LOOKUPI[2] = '@ModelDir@\1_Inputs\2_SEData\_ControlTotals\ControlTotal_WorkAtHome.csv'

FILEO RECO[1] = '@ScenarioDir@\2_TripGen\pa_initial.dbf',
    FORM=10.1,
    FIELDS= Z(6.0)        ,
            CO_TAZID(10.0),
            CO_FIPS(6.0)  ,
            SUBAREAID(6.0),
            AREATYPE(6.0) ,
            
           Total_P,      Total_A,
          TotPer_P,     TotPer_A,
          TotExt_P,     TotExt_A,

             HBW_P,        HBW_A,
           HBShp_P,      HBShp_A,
           HBOth_P,      HBOth_A,
         HBSchPr_P,    HBSchPr_A,    ;primary education (k to 6)
         HBSchSc_P,    HBSchSc_A,    ;secondary education (7 to 12)
            NHBW_P,       NHBW_A,
           NHBNW_P,      NHBNW_A,
             HBC_P,        HBC_A,
        TTUnique_P,   TTUnique_A,
       
              IX_P,         IX_A,
              XI_P,         XI_A

    FILEO RECO[2] = '@ScenarioDir@\2_TripGen\telecommute.dbf',
    FORM=10.1,
    FIELDS= Z(6.0),
            
            TelHBW_A            ,
            TelNHBW_A           ,
            PctTelHBW(10.3)     ,
            PctTelNHBW(10.3)    ,
            
            BYTelHBWA           ,
            BYTelNHBWA          ,
            BYPTelHBW(10.3)     ,
            BYPTelNHBW(10.3)    ,
            
            FacTelHBW(10.3)     ,
            FacTelNHBW(10.3)    ,
            
            CoPctTel(10.3)      ,
            BYCoPctTel(10.3)    
    
    
    ;set MATRIX parameters
    ZONES = @UsedZones@
    
    
    ;print status to task monitor window
    PrintProgress = INT((i-FIRSTZONE) / (LASTZONE-FIRSTZONE) * 100)
    PrintProgInc = 1
    
    if (i=FIRSTZONE)
        PRINT PRINTO=0, LIST='Processing: ', PrintProgress(5.0), '%'
        CheckProgress = PrintProgInc
    elseif (PrintProgress=CheckProgress)
        PRINT PRINTO=0, LIST='Processing: ', PrintProgress(5.0), '%'
        CheckProgress = CheckProgress + PrintProgInc
    endif  ;PrintProgress=CheckProgressress
    
    
    
    ;define arrays
    ARRAY HBWp        = @UsedZones@,    ;production arrays
          HBShpp      = @UsedZones@,
          HBOthp      = @UsedZones@,
          HBSchPrp    = @UsedZones@,
          HBSchScp    = @UsedZones@,
          HH_NHBWp    = @UsedZones@,
          HH_NHBNWp   = @UsedZones@,
          NHBWp       = @UsedZones@,
          NHBNWp      = @UsedZones@,
          HBCp        = @UsedZones@,
          TTUniquep   = @UsedZones@,
          IXp         = @UsedZones@,
          XIp         = @UsedZones@,
          
          HBWa        = @UsedZones@,    ;attraction arrays
          HBShpa      = @UsedZones@,
          HBOtha      = @UsedZones@,
          HBSchPra    = @UsedZones@,
          HBSchSca    = @UsedZones@,
          NHBWa       = @UsedZones@,
          NHBNWa      = @UsedZones@,
          HBCa        = @UsedZones@,
          TTUniquea   = @UsedZones@,
          IXa         = @UsedZones@,
          XIa         = @UsedZones@,
          
          Telecom_HBWa        = @UsedZones@,
          Telecom_NHBWa       = @UsedZones@,
          Base_Telecom_HBWa   = @UsedZones@,
          Base_Telecom_NHBWa  = @UsedZones@,
          PctTelHBW           = @UsedZones@,
          PctTelNHBW          = @UsedZones@,
          BasePctTelHBW       = @UsedZones@,
          BasePctTelNHBW      = @UsedZones@,
          FacTelHBW           = @UsedZones@,
          FacTelNHBW          = @UsedZones@
    
    
    
    ;define lookup functions
        
    ;Lookup College Factors
    ;note: index 1 = Pct_Remove
    ;      index 2 = HBCRates  
    ;      index 3 = ColEmpToEnrolFactor
    LOOKUP LOOKUPI=1,
        LIST=F,
        INTERPOLATE=F,
        NAME=lu_CollegeFactors,
        Lookup[01]=01,  RESULT=02,    ;Ensign   
        Lookup[02]=01,  RESULT=03,    ;Westmin  
        Lookup[03]=01,  RESULT=04,    ;UofU_Main
        Lookup[04]=01,  RESULT=05,    ;WSU_Main 
        Lookup[05]=01,  RESULT=06,    ;WSU_Davis
        Lookup[06]=01,  RESULT=07,    ;SLCC_Main
        Lookup[07]=01,  RESULT=08,    ;SLCC_SC   
        Lookup[08]=01,  RESULT=09,    ;SLCC_JD   
        Lookup[09]=01,  RESULT=10,    ;SLCC_ML   
        Lookup[10]=01,  RESULT=11,    ;SLCC_HM   
        Lookup[11]=01,  RESULT=12,    ;BYU       
        Lookup[12]=01,  RESULT=13,    ;UVU_Main  
        Lookup[13]=01,  RESULT=14,    ;UVU_Geneva
        Lookup[14]=01,  RESULT=15,    ;UVU_Lehi  
        Lookup[15]=01,  RESULT=16,    ;UVU_Vine  
        Lookup[16]=01,  RESULT=17     ;UVU_Payson
    
    
    ;Lookup telecommuting rates by employmnet type
    LOOKUP LOOKUPI=2,
        LIST=F,
        INTERPOLATE=F,
        NAME=lu_WAH_Rate,
        Lookup[01]=01,  RESULT=04,    ;Tel_RETL
        Lookup[02]=01,  RESULT=05,    ;Tel_FOOD
        Lookup[03]=01,  RESULT=06,    ;Tel_MANU
        Lookup[04]=01,  RESULT=07,    ;Tel_WSLE
        Lookup[05]=01,  RESULT=08,    ;Tel_OFFI
        Lookup[06]=01,  RESULT=09,    ;Tel_GVED
        Lookup[07]=01,  RESULT=10,    ;Tel_HLTH
        Lookup[08]=01,  RESULT=11,    ;Tel_OTHR
        Lookup[09]=01,  RESULT=12,    ;Tel_AGRI
        Lookup[10]=01,  RESULT=13,    ;Tel_MING
        Lookup[11]=01,  RESULT=14,    ;Tel_CONS
        Lookup[12]=01,  RESULT=15,    ;HBJ_RETL
        Lookup[13]=01,  RESULT=16,    ;HBJ_FOOD
        Lookup[14]=01,  RESULT=17,    ;HBJ_MANU
        Lookup[15]=01,  RESULT=18,    ;HBJ_WSLE
        Lookup[16]=01,  RESULT=19,    ;HBJ_OFFI
        Lookup[17]=01,  RESULT=20,    ;HBJ_GVED
        Lookup[18]=01,  RESULT=21,    ;HBJ_HLTH
        Lookup[19]=01,  RESULT=22,    ;HBJ_OTHR
        Lookup[20]=01,  RESULT=23,    ;HBJ_AGRI
        Lookup[21]=01,  RESULT=24,    ;HBJ_MING
        Lookup[22]=01,  RESULT=25,    ;HBJ_CONS
        Lookup[23]=01,  RESULT=26,    ;Tot_HBJ
        Lookup[24]=01,  RESULT=27,    ;Tot_Tel
        Lookup[25]=01,  RESULT=28     ;Tot_WAH

    ;process school and college special attraction zones=================================
    if (i=1)
        
        ;calc HBSch & College Enrollment processing variables
        LOOP iter=1,ZONES
            
            ;sum primary and secondary education enrollment totals
            tot_PrimaryEd   = tot_PrimaryEd   + zi.1.ENROL_ELEM[iter]
            tot_SecondaryEd = tot_SecondaryEd + zi.1.ENROL_MIDL[iter] + zi.1.ENROL_HIGH[iter]
            
        ENDLOOP
        
        
        ;calculate elementary and secondary education ratio
        totEnroll  = tot_PrimaryEd + tot_SecondaryEd
        Elem_Share = tot_PrimaryEd / totEnroll
        
        ;assign forecast year
        Year = @demographicyear@
        
        ;lookukp ColEmpToEnrolFactors
        ;placed here, so only lookup once and store value for later
        ColEmpToEnrolFactor_Ensign     = lu_CollegeFactors(01, 3)    ;Ensign    
        ColEmpToEnrolFactor_Westmin    = lu_CollegeFactors(02, 3)    ;Westmin   
        ColEmpToEnrolFactor_UOFU_Main  = lu_CollegeFactors(03, 3)    ;UofU_Main 
        ColEmpToEnrolFactor_WSU_Main   = lu_CollegeFactors(04, 3)    ;WSU_Main  
        ColEmpToEnrolFactor_WSU_Davis  = lu_CollegeFactors(05, 3)    ;WSU_Davis 
        ColEmpToEnrolFactor_SLCC_Main  = lu_CollegeFactors(06, 3)    ;SLCC_Main 
        ColEmpToEnrolFactor_SLCC_SC    = lu_CollegeFactors(07, 3)    ;SLCC_SC   
        ColEmpToEnrolFactor_SLCC_JD    = lu_CollegeFactors(08, 3)    ;SLCC_JD   
        ColEmpToEnrolFactor_SLCC_ML    = lu_CollegeFactors(09, 3)    ;SLCC_ML   
        ColEmpToEnrolFactor_SLCC_HM    = lu_CollegeFactors(10, 3)    ;SLCC_HM   
        ColEmpToEnrolFactor_BYU        = lu_CollegeFactors(11, 3)    ;BYU       
        ColEmpToEnrolFactor_UVU_Main   = lu_CollegeFactors(12, 3)    ;UVU_Main  
        ColEmpToEnrolFactor_UVU_Geneva = lu_CollegeFactors(13, 3)    ;UVU_Geneva
        ColEmpToEnrolFactor_UVU_Lehi   = lu_CollegeFactors(14, 3)    ;UVU_Lehi  
        ColEmpToEnrolFactor_UVU_Vine   = lu_CollegeFactors(15, 3)    ;UVU_Vine  
        ColEmpToEnrolFactor_UVU_Payson = lu_CollegeFactors(16, 3)    ;UVU_Payson
        
    endif  ;i=1
    
    
    
    
    ;cacluate SE totals ======================================================================================
    TOTHH = zi.1.TOTHH[i]
    RETL  = zi.1.RETL[i]
    FOOD  = zi.1.FOOD[i]
    MANU  = zi.1.MANU[i]
    WSLE  = zi.1.WSLE[i]
    OFFI  = zi.1.OFFI[i]
    GVED  = zi.1.GVED[i]
    HLTH  = zi.1.HLTH[i]
    OTHR  = zi.1.OTHR[i]
    AGRI  = zi.1.AGRI[i]
    MING  = zi.1.MING[i]
    CONS  = zi.1.CONS[i]
    
    
    RETEMP = RETL + 
             FOOD
    
    INDEMP = MANU + 
             WSLE
    
    OTHEMP = OFFI + 
             GVED + 
             HLTH + 
             OTHR
    
    TOTEMP = RETEMP + 
             INDEMP + 
             OTHEMP
    
    ALLEMP = TOTEMP + 
             AGRI   + 
             MING   + 
             CONS
    
    TotalHH  = TotalHH  + TOTHH
    TotalEMP = TotalEmp + TOTEMP
    
    
    
    
    ;calculate trip PRODUCTIONS ==============================================================================
    ;calculate total household productions (II + IX)
    ;person trips
    HBWp[i]      =  @HBWp_Wrk0@      * zi.3.Wrk0[i]    + 
                    @HBWp_Wrk1@      * zi.3.Wrk1[i]    +
                    @HBWp_Wrk2@      * zi.3.Wrk2[i]    +
                    @HBWp_Wrk3@      * zi.3.Wrk3[i]    
                        
    HBShpp[i]    =  @HBShpp_HH1_LC1@ * zi.2.HH1_LC1[i] +
                    @HBShpp_HH2_LC1@ * zi.2.HH2_LC1[i] +
                    @HBShpp_HH3_LC1@ * zi.2.HH3_LC1[i] +
                    @HBShpp_HH4_LC1@ * zi.2.HH4_LC1[i] +
                    @HBShpp_HH5_LC1@ * zi.2.HH5_LC1[i] +
                    @HBShpp_HH6_LC1@ * zi.2.HH6_LC1[i] +
                    @HBShpp_HH1_LC2@ * zi.2.HH1_LC2[i] +
                    @HBShpp_HH2_LC2@ * zi.2.HH2_LC2[i] +
                    @HBShpp_HH3_LC2@ * zi.2.HH3_LC2[i] +
                    @HBShpp_HH4_LC2@ * zi.2.HH4_LC2[i] +
                    @HBShpp_HH5_LC2@ * zi.2.HH5_LC2[i] +
                    @HBShpp_HH6_LC2@ * zi.2.HH6_LC2[i] +
                    @HBShpp_HH1_LC3@ * zi.2.HH1_LC3[i] +  
                    @HBShpp_HH2_LC3@ * zi.2.HH2_LC3[i] +
                    @HBShpp_HH3_LC3@ * zi.2.HH3_LC3[i] +
                    @HBShpp_HH4_LC3@ * zi.2.HH4_LC3[i] +
                    @HBShpp_HH5_LC3@ * zi.2.HH5_LC3[i] +
                    @HBShpp_HH6_LC3@ * zi.2.HH6_LC3[i]  
                        
    HBOthp[i]    =  @HBOthp_HH1_LC1@ * zi.2.HH1_LC1[i] +
                    @HBOthp_HH2_LC1@ * zi.2.HH2_LC1[i] +
                    @HBOthp_HH3_LC1@ * zi.2.HH3_LC1[i] +
                    @HBOthp_HH4_LC1@ * zi.2.HH4_LC1[i] +
                    @HBOthp_HH5_LC1@ * zi.2.HH5_LC1[i] +
                    @HBOthp_HH6_LC1@ * zi.2.HH6_LC1[i] +
                    @HBOthp_HH1_LC2@ * zi.2.HH1_LC2[i] +
                    @HBOthp_HH2_LC2@ * zi.2.HH2_LC2[i] +
                    @HBOthp_HH3_LC2@ * zi.2.HH3_LC2[i] +
                    @HBOthp_HH4_LC2@ * zi.2.HH4_LC2[i] +
                    @HBOthp_HH5_LC2@ * zi.2.HH5_LC2[i] +
                    @HBOthp_HH6_LC2@ * zi.2.HH6_LC2[i] +
                    @HBOthp_HH1_LC3@ * zi.2.HH1_LC3[i] +  
                    @HBOthp_HH2_LC3@ * zi.2.HH2_LC3[i] +
                    @HBOthp_HH3_LC3@ * zi.2.HH3_LC3[i] +
                    @HBOthp_HH4_LC3@ * zi.2.HH4_LC3[i] +
                    @HBOthp_HH5_LC3@ * zi.2.HH5_LC3[i] +
                    @HBOthp_HH6_LC3@ * zi.2.HH6_LC3[i]  
                        
    TAZHBSchp    =  @HBSchp_HH1_LC1@ * zi.2.HH1_LC1[i] +
                    @HBSchp_HH2_LC1@ * zi.2.HH2_LC1[i] +
                    @HBSchp_HH3_LC1@ * zi.2.HH3_LC1[i] +
                    @HBSchp_HH4_LC1@ * zi.2.HH4_LC1[i] +
                    @HBSchp_HH5_LC1@ * zi.2.HH5_LC1[i] +
                    @HBSchp_HH6_LC1@ * zi.2.HH6_LC1[i] +
                    @HBSchp_HH1_LC2@ * zi.2.HH1_LC2[i] +
                    @HBSchp_HH2_LC2@ * zi.2.HH2_LC2[i] +
                    @HBSchp_HH3_LC2@ * zi.2.HH3_LC2[i] +
                    @HBSchp_HH4_LC2@ * zi.2.HH4_LC2[i] +
                    @HBSchp_HH5_LC2@ * zi.2.HH5_LC2[i] +
                    @HBSchp_HH6_LC2@ * zi.2.HH6_LC2[i] +
                    @HBSchp_HH1_LC3@ * zi.2.HH1_LC3[i] +
                    @HBSchp_HH2_LC3@ * zi.2.HH2_LC3[i] +
                    @HBSchp_HH3_LC3@ * zi.2.HH3_LC3[i] +
                    @HBSchp_HH4_LC3@ * zi.2.HH4_LC3[i] +
                    @HBSchp_HH5_LC3@ * zi.2.HH5_LC3[i] +
                    @HBSchp_HH6_LC3@ * zi.2.HH6_LC3[i] 
                        
    HH_NHBWp[i]  =  @NHBWp_Wrk0@     * zi.3.Wrk0[i]    +               ;NHB production regional totals are used to scale the magnitude of NHB trip ends 
                    @NHBWp_Wrk1@     * zi.3.Wrk1[i]    +               ;NHB productions at the TAZ level are set based on the attraction equations     
                    @NHBWp_Wrk2@     * zi.3.Wrk2[i]    +
                    @NHBWp_Wrk3@     * zi.3.Wrk3[i]     
                        
    HH_NHBNWp[i] =  @NHBNWp_HH1_LC1@ * zi.2.HH1_LC1[i] +
                    @NHBNWp_HH2_LC1@ * zi.2.HH2_LC1[i] +
                    @NHBNWp_HH3_LC1@ * zi.2.HH3_LC1[i] +
                    @NHBNWp_HH4_LC1@ * zi.2.HH4_LC1[i] +
                    @NHBNWp_HH5_LC1@ * zi.2.HH5_LC1[i] +
                    @NHBNWp_HH6_LC1@ * zi.2.HH6_LC1[i] +
                    @NHBNWp_HH1_LC2@ * zi.2.HH1_LC2[i] +
                    @NHBNWp_HH2_LC2@ * zi.2.HH2_LC2[i] +
                    @NHBNWp_HH3_LC2@ * zi.2.HH3_LC2[i] +
                    @NHBNWp_HH4_LC2@ * zi.2.HH4_LC2[i] +
                    @NHBNWp_HH5_LC2@ * zi.2.HH5_LC2[i] +
                    @NHBNWp_HH6_LC2@ * zi.2.HH6_LC2[i] +
                    @NHBNWp_HH1_LC3@ * zi.2.HH1_LC3[i] +  
                    @NHBNWp_HH2_LC3@ * zi.2.HH2_LC3[i] +
                    @NHBNWp_HH3_LC3@ * zi.2.HH3_LC3[i] +
                    @NHBNWp_HH4_LC3@ * zi.2.HH4_LC3[i] +
                    @NHBNWp_HH5_LC3@ * zi.2.HH5_LC3[i] +
                    @NHBNWp_HH6_LC3@ * zi.2.HH6_LC3[i]  
    
    HBSchPrp[i]  = TAZHBSchp * Elem_Share
    HBSchScp[i] = TAZHBSchp * (1 - Elem_Share)
    
    ;from special trip tables
    HBCp[i] = zi.7.HBC_P
    TTUniquep[i]  = zi.7.TTUnique_P
    
    ;separate IX and II from total household production ------------------------------------------------------
    
    ;determine IX share factors (from HH Survey)
    if (zi.4.CO_FIPS[i]=@BeCoFips@)  Share_IX_Wrk = @Share_IX_Wrk_BE@
    if (zi.4.CO_FIPS[i]=@DaCoFips@)  Share_IX_Wrk = @Share_IX_Wrk_DA@
    if (zi.4.CO_FIPS[i]=@SlCoFips@)  Share_IX_Wrk = @Share_IX_Wrk_SL@
    if (zi.4.CO_FIPS[i]=@UtCoFips@)  Share_IX_Wrk = @Share_IX_Wrk_UT@
    if (zi.4.CO_FIPS[i]=@WeCoFips@)  Share_IX_Wrk = @Share_IX_Wrk_WE@
    
    if (zi.4.CO_FIPS[i]=@BeCoFips@)  Share_IX_NWk = @Share_IX_NWk_BE@
    if (zi.4.CO_FIPS[i]=@DaCoFips@)  Share_IX_NWk = @Share_IX_NWk_DA@
    if (zi.4.CO_FIPS[i]=@SlCoFips@)  Share_IX_NWk = @Share_IX_NWk_SL@
    if (zi.4.CO_FIPS[i]=@UtCoFips@)  Share_IX_NWk = @Share_IX_NWk_UT@
    if (zi.4.CO_FIPS[i]=@WeCoFips@)  Share_IX_NWk = @Share_IX_NWk_WE@
    
    
    ;calculate share of household productions - IX
    IX_HBW   = HBWp[i]      * Share_IX_Wrk
    
    IX_HBShp = HBShpp[i]    * Share_IX_NWk
    IX_HBOth = HBOthp[i]    * Share_IX_NWk
    IX_NHBW  = HH_NHBWp[i]  * Share_IX_NWk
    IX_NHBNW = HH_NHBNWp[i] * Share_IX_NWk
    
    ;assume all HBSch trips stay internal
    
    
    ;determine II productions
    HBWp[i]      = HBWp[i]      - IX_HBW
    HBShpp[i]    = HBShpp[i]    - IX_HBShp
    HBOthp[i]    = HBOthp[i]    - IX_HBOth
    HH_NHBWp[i]  = HH_NHBWp[i]  - IX_NHBW 
    HH_NHBNWp[i] = HH_NHBNWp[i] - IX_NHBNW
    
    
    ;bump up NHB trips to account for visitor NHB trips (from HH Survey)
    HH_NHBWp[i]  = HH_NHBWp[i]  * @Visitor_NHBW@
    HH_NHBNWp[i] = HH_NHBNWp[i] * @Visitor_NHBNW@
    
    
    
    ;calculate IX productions --------------------------------------------------------------------------------
    ; note: IX attractions are in vehicle trips
    IXp[i] = (IX_HBW   +
              IX_HBShp +
              IX_HBOth +
              IX_NHBW  +
              IX_NHBNW  ) / @IX_VehOcc@
    
    
    
    ;read in XI productions ----------------------------------------------------------------------------------
    XIp[i]    = zi.5.P_XI_PL[i]
    

    ;calculate trip ATTRACTIONS ==============================================================================
    ;person trips
    HBWa[i] =   @HBWa_RETL@    * RETL  +
                @HBWa_FOOD@    * FOOD  +
                @HBWa_MANU@    * MANU  +
                @HBWa_WSLE@    * WSLE  +
                @HBWa_OFFI@    * OFFI  +
                @HBWa_GVED@    * GVED  +
                @HBWa_HLTH@    * HLTH  +
                @HBWa_OTHR@    * OTHR  +
                @HBWa_AGRI@    * AGRI  +    ;note: added agriculture, mining & construction jobs to HBW attractions, set rate = OTHR
                @HBWa_MING@    * MING  +
                @HBWa_CONS@    * CONS  +
                @HBWa_TOTHH@   * TOTHH 
    
    HBShpa[i] = @HBShpa_RETL@  * RETL  +
                @HBShpa_FOOD@  * FOOD  +
                @HBShpa_MANU@  * MANU  +
                @HBShpa_WSLE@  * WSLE  +
                @HBShpa_OFFI@  * OFFI  +
                @HBShpa_GVED@  * GVED  +
                @HBShpa_HLTH@  * HLTH  +
                @HBShpa_OTHR@  * OTHR  +
                @HBShpa_TOTHH@ * TOTHH 
    
    HBOtha[i] = @HBOtha_RETL@  * RETL  +
                @HBOtha_FOOD@  * FOOD  +
                @HBOtha_MANU@  * MANU  +
                @HBOtha_WSLE@  * WSLE  +
                @HBOtha_OFFI@  * OFFI  +
                @HBOtha_GVED@  * GVED  +
                @HBOtha_HLTH@  * HLTH  +
                @HBOtha_OTHR@  * OTHR  +
                @HBOtha_TOTHH@ * TOTHH 
    
    NHBWa[i] =  @NHBWa_RETL@   * RETL  +
                @NHBWa_FOOD@   * FOOD  +
                @NHBWa_MANU@   * MANU  +
                @NHBWa_WSLE@   * WSLE  +
                @NHBWa_OFFI@   * OFFI  +
                @NHBWa_GVED@   * GVED  +
                @NHBWa_HLTH@   * HLTH  +
                @NHBWa_OTHR@   * OTHR  +
                @NHBWa_AGRI@   * AGRI  +    ;note: added agriculture, mining & construction jobs to NHBW attractions, set rate = OTHR
                @NHBWa_MING@   * MING  +
                @NHBWa_CONS@   * CONS  +
                @NHBWa_TOTHH@  * TOTHH 
    
    NHBNWa[i] = @NHBNWa_RETL@  * RETL  +
                @NHBNWa_FOOD@  * FOOD  +
                @NHBNWa_MANU@  * MANU  +
                @NHBNWa_WSLE@  * WSLE  +
                @NHBNWa_OFFI@  * OFFI  +
                @NHBNWa_GVED@  * GVED  +
                @NHBNWa_HLTH@  * HLTH  +
                @NHBNWa_OTHR@  * OTHR  +
                @NHBNWa_TOTHH@ * TOTHH 
    
    HBSchPra[i] = @HBScha_ELEM@ * zi.1.ENROL_ELEM[i]
    
    HBSchSca[i] = @HBScha_MIDL@ * zi.1.ENROL_MIDL[i] +
                  @HBScha_HIGH@ * zi.1.ENROL_HIGH[i]
    
    ;from Special Trip Table
    HBCa[i] = zi.7.HBC_A
    TTUniquea[i]  = zi.7.TTUnique_A
    
    
    ;calculate share of attractions that are telecommute -----------------------------------------------------
    ; Note: Trip rates are derived from the 2023 Household Travel Survey. As a result,
    ;       HBW and NHBW productions and attractions already reflect observed telecommuting
    ;       behavior. Applying an explicit telecommuting reduction would therefore double-count 
    ;       telecommuting effects. Instead, a telecommuting adjustment factor is used to scale 
    ;       trips relative to the base-year telecommuting rate.
    
    ;lookup Telecommute & HBJ share of employment & multiply by telecommute scenario factor, or multiplier, from Control Center
    lu_index = zi.4.CO_FIPS[i] * 10000 + @DemographicYear@
    lu_baseyear_index = zi.4.CO_FIPS[i] * 10000 + @WorkAtHomeBaseYear@
    
    ;model year rates
    Rate_Tel_RETL = lu_WAH_Rate(01, lu_index) * @Factor_Telecommute@
    Rate_Tel_FOOD = lu_WAH_Rate(02, lu_index) * @Factor_Telecommute@
    Rate_Tel_MANU = lu_WAH_Rate(03, lu_index) * @Factor_Telecommute@
    Rate_Tel_WSLE = lu_WAH_Rate(04, lu_index) * @Factor_Telecommute@
    Rate_Tel_OFFI = lu_WAH_Rate(05, lu_index) * @Factor_Telecommute@
    Rate_Tel_GVED = lu_WAH_Rate(06, lu_index) * @Factor_Telecommute@
    Rate_Tel_HLTH = lu_WAH_Rate(07, lu_index) * @Factor_Telecommute@
    Rate_Tel_OTHR = lu_WAH_Rate(08, lu_index) * @Factor_Telecommute@
    Rate_Tel_AGRI = lu_WAH_Rate(09, lu_index) * @Factor_Telecommute@
    Rate_Tel_MING = lu_WAH_Rate(10, lu_index) * @Factor_Telecommute@
    Rate_Tel_CONS = lu_WAH_Rate(11, lu_index) * @Factor_Telecommute@
    
    Rate_HBJ_RETL = lu_WAH_Rate(12, lu_index) * @Factor_Telecommute@
    Rate_HBJ_FOOD = lu_WAH_Rate(13, lu_index) * @Factor_Telecommute@
    Rate_HBJ_MANU = lu_WAH_Rate(14, lu_index) * @Factor_Telecommute@
    Rate_HBJ_WSLE = lu_WAH_Rate(15, lu_index) * @Factor_Telecommute@
    Rate_HBJ_OFFI = lu_WAH_Rate(16, lu_index) * @Factor_Telecommute@
    Rate_HBJ_GVED = lu_WAH_Rate(17, lu_index) * @Factor_Telecommute@
    Rate_HBJ_HLTH = lu_WAH_Rate(18, lu_index) * @Factor_Telecommute@
    Rate_HBJ_OTHR = lu_WAH_Rate(19, lu_index) * @Factor_Telecommute@
    Rate_HBJ_AGRI = lu_WAH_Rate(20, lu_index) * @Factor_Telecommute@
    Rate_HBJ_MING = lu_WAH_Rate(21, lu_index) * @Factor_Telecommute@
    Rate_HBJ_CONS = lu_WAH_Rate(22, lu_index) * @Factor_Telecommute@
    
    ;base year rates
    Base_Rate_Tel_RETL = lu_WAH_Rate(01, lu_baseyear_index)
    Base_Rate_Tel_FOOD = lu_WAH_Rate(02, lu_baseyear_index)
    Base_Rate_Tel_MANU = lu_WAH_Rate(03, lu_baseyear_index)
    Base_Rate_Tel_WSLE = lu_WAH_Rate(04, lu_baseyear_index)
    Base_Rate_Tel_OFFI = lu_WAH_Rate(05, lu_baseyear_index)
    Base_Rate_Tel_GVED = lu_WAH_Rate(06, lu_baseyear_index)
    Base_Rate_Tel_HLTH = lu_WAH_Rate(07, lu_baseyear_index)
    Base_Rate_Tel_OTHR = lu_WAH_Rate(08, lu_baseyear_index)
    Base_Rate_Tel_AGRI = lu_WAH_Rate(09, lu_baseyear_index)
    Base_Rate_Tel_MING = lu_WAH_Rate(10, lu_baseyear_index)
    Base_Rate_Tel_CONS = lu_WAH_Rate(11, lu_baseyear_index)
    
    Base_Rate_HBJ_RETL = lu_WAH_Rate(12, lu_baseyear_index)
    Base_Rate_HBJ_FOOD = lu_WAH_Rate(13, lu_baseyear_index)
    Base_Rate_HBJ_MANU = lu_WAH_Rate(14, lu_baseyear_index)
    Base_Rate_HBJ_WSLE = lu_WAH_Rate(15, lu_baseyear_index)
    Base_Rate_HBJ_OFFI = lu_WAH_Rate(16, lu_baseyear_index)
    Base_Rate_HBJ_GVED = lu_WAH_Rate(17, lu_baseyear_index)
    Base_Rate_HBJ_HLTH = lu_WAH_Rate(18, lu_baseyear_index)
    Base_Rate_HBJ_OTHR = lu_WAH_Rate(19, lu_baseyear_index)
    Base_Rate_HBJ_AGRI = lu_WAH_Rate(20, lu_baseyear_index)
    Base_Rate_HBJ_MING = lu_WAH_Rate(21, lu_baseyear_index)
    Base_Rate_HBJ_CONS = lu_WAH_Rate(22, lu_baseyear_index)
    
    ;calculate telecommute attractions (use same rates HBW & NHBW attractions above)
    ; note: Telecommute rates are based off All Employment (before HBJ are removed), so TAZ  
    ;       employment is factored by the HBJ rate to add HBJ employment back in for this calculation
    
    ;model year telecommute attractions
    Telecom_HBWa[i]  = @HBWa_RETL@  *  RETL / (1 - Rate_HBJ_RETL)  *  Rate_Tel_RETL +
                       @HBWa_FOOD@  *  FOOD / (1 - Rate_HBJ_FOOD)  *  Rate_Tel_FOOD +
                       @HBWa_MANU@  *  MANU / (1 - Rate_HBJ_MANU)  *  Rate_Tel_MANU +
                       @HBWa_WSLE@  *  WSLE / (1 - Rate_HBJ_WSLE)  *  Rate_Tel_WSLE +
                       @HBWa_OFFI@  *  OFFI / (1 - Rate_HBJ_OFFI)  *  Rate_Tel_OFFI +
                       @HBWa_GVED@  *  GVED / (1 - Rate_HBJ_GVED)  *  Rate_Tel_GVED +
                       @HBWa_HLTH@  *  HLTH / (1 - Rate_HBJ_HLTH)  *  Rate_Tel_HLTH +
                       @HBWa_OTHR@  *  OTHR / (1 - Rate_HBJ_OTHR)  *  Rate_Tel_OTHR +
                       @HBWa_AGRI@  *  AGRI / (1 - Rate_HBJ_AGRI)  *  Rate_Tel_AGRI +
                       @HBWa_MING@  *  MING / (1 - Rate_HBJ_MING)  *  Rate_Tel_MING +
                       @HBWa_CONS@  *  CONS / (1 - Rate_HBJ_CONS)  *  Rate_Tel_CONS 
    
    Telecom_NHBWa[i] = @NHBWa_RETL@ *  RETL / (1 - Rate_HBJ_RETL)  *  Rate_Tel_RETL +
                       @NHBWa_FOOD@ *  FOOD / (1 - Rate_HBJ_FOOD)  *  Rate_Tel_FOOD +
                       @NHBWa_MANU@ *  MANU / (1 - Rate_HBJ_MANU)  *  Rate_Tel_MANU +
                       @NHBWa_WSLE@ *  WSLE / (1 - Rate_HBJ_WSLE)  *  Rate_Tel_WSLE +
                       @NHBWa_OFFI@ *  OFFI / (1 - Rate_HBJ_OFFI)  *  Rate_Tel_OFFI +
                       @NHBWa_GVED@ *  GVED / (1 - Rate_HBJ_GVED)  *  Rate_Tel_GVED +
                       @NHBWa_HLTH@ *  HLTH / (1 - Rate_HBJ_HLTH)  *  Rate_Tel_HLTH +
                       @NHBWa_OTHR@ *  OTHR / (1 - Rate_HBJ_OTHR)  *  Rate_Tel_OTHR +
                       @NHBWa_AGRI@ *  AGRI / (1 - Rate_HBJ_AGRI)  *  Rate_Tel_AGRI +
                       @NHBWa_MING@ *  MING / (1 - Rate_HBJ_MING)  *  Rate_Tel_MING +
                       @NHBWa_CONS@ *  CONS / (1 - Rate_HBJ_CONS)  *  Rate_Tel_CONS 
    
    ;base year telecommute attractions (note that these are calculated with model year se data)
    Base_Telecom_HBWa[i]  = @HBWa_RETL@  *  RETL / (1 - Base_Rate_HBJ_RETL)  *  Base_Rate_Tel_RETL +
                            @HBWa_FOOD@  *  FOOD / (1 - Base_Rate_HBJ_FOOD)  *  Base_Rate_Tel_FOOD +
                            @HBWa_MANU@  *  MANU / (1 - Base_Rate_HBJ_MANU)  *  Base_Rate_Tel_MANU +
                            @HBWa_WSLE@  *  WSLE / (1 - Base_Rate_HBJ_WSLE)  *  Base_Rate_Tel_WSLE +
                            @HBWa_OFFI@  *  OFFI / (1 - Base_Rate_HBJ_OFFI)  *  Base_Rate_Tel_OFFI +
                            @HBWa_GVED@  *  GVED / (1 - Base_Rate_HBJ_GVED)  *  Base_Rate_Tel_GVED +
                            @HBWa_HLTH@  *  HLTH / (1 - Base_Rate_HBJ_HLTH)  *  Base_Rate_Tel_HLTH +
                            @HBWa_OTHR@  *  OTHR / (1 - Base_Rate_HBJ_OTHR)  *  Base_Rate_Tel_OTHR +
                            @HBWa_AGRI@  *  AGRI / (1 - Base_Rate_HBJ_AGRI)  *  Base_Rate_Tel_AGRI +
                            @HBWa_MING@  *  MING / (1 - Base_Rate_HBJ_MING)  *  Base_Rate_Tel_MING +
                            @HBWa_CONS@  *  CONS / (1 - Base_Rate_HBJ_CONS)  *  Base_Rate_Tel_CONS 
    
    Base_Telecom_NHBWa[i] = @NHBWa_RETL@ *  RETL / (1 - Base_Rate_HBJ_RETL)  *  Base_Rate_Tel_RETL +
                            @NHBWa_FOOD@ *  FOOD / (1 - Base_Rate_HBJ_FOOD)  *  Base_Rate_Tel_FOOD +
                            @NHBWa_MANU@ *  MANU / (1 - Base_Rate_HBJ_MANU)  *  Base_Rate_Tel_MANU +
                            @NHBWa_WSLE@ *  WSLE / (1 - Base_Rate_HBJ_WSLE)  *  Base_Rate_Tel_WSLE +
                            @NHBWa_OFFI@ *  OFFI / (1 - Base_Rate_HBJ_OFFI)  *  Base_Rate_Tel_OFFI +
                            @NHBWa_GVED@ *  GVED / (1 - Base_Rate_HBJ_GVED)  *  Base_Rate_Tel_GVED +
                            @NHBWa_HLTH@ *  HLTH / (1 - Base_Rate_HBJ_HLTH)  *  Base_Rate_Tel_HLTH +
                            @NHBWa_OTHR@ *  OTHR / (1 - Base_Rate_HBJ_OTHR)  *  Base_Rate_Tel_OTHR +
                            @NHBWa_AGRI@ *  AGRI / (1 - Base_Rate_HBJ_AGRI)  *  Base_Rate_Tel_AGRI +
                            @NHBWa_MING@ *  MING / (1 - Base_Rate_HBJ_MING)  *  Base_Rate_Tel_MING +
                            @NHBWa_CONS@ *  CONS / (1 - Base_Rate_HBJ_CONS)  *  Base_Rate_Tel_CONS 
    
    
    ;apply hybrid work adjustment factor to account for hybrid work & apply calibration factor
    Telecom_HBWa[i]       = Telecom_HBWa[i]       * @hybrid_adj_factor@ * @calibFac_tg_telecom@
    Telecom_NHBWa[i]      = Telecom_NHBWa[i]      * @hybrid_adj_factor@ * @calibFac_tg_telecom@
    
    Base_Telecom_HBWa[i]  = Base_Telecom_HBWa[i]  * @hybrid_adj_factor@ * @calibFac_tg_telecom@
    Base_Telecom_NHBWa[i] = Base_Telecom_NHBWa[i] * @hybrid_adj_factor@ * @calibFac_tg_telecom@
    
    ;calculate percent telecommute as a function of initial hbw & nhbw attractions
    if (HBWa[i] >0)  PctTelHBW[i]  = Telecom_HBWa[i]  / HBWa[i]
    if (NHBWa[i]>0)  PctTelNHBW[i] = Telecom_NHBWa[i] / NHBWa[i]
    
    if (HBWa[i] >0)  BasePctTelHBW[i]  = (Base_Telecom_HBWa[i]  / HBWa[i])
    if (NHBWa[i]>0)  BasePctTelNHBW[i] = (Base_Telecom_NHBWa[i] / NHBWa[i])
    
    ;calculate telecommute adjustment factor used to scale trips up/down relative to base year (use in distribution)
    if (HBWa[i] >0)  FacTelHBW[i]  = PctTelHBW[i]  - BasePctTelHBW[i]
    if (NHBWa[i]>0)  FacTelNHBW[i] = PctTelNHBW[i] - BasePctTelNHBW[i]
    
    
    ;read in IX attractions ----------------------------------------------------------------------------------
    IXa[i]    = zi.5.A_IX_PL[i]
    
    
    
    ;calculate XI attractions --------------------------------------------------------------------------------
    ;sum total attractions & scale to XI productions
    totAttractions = (HBWa[i]   +
                      HBShpa[i] +
                      HBOtha[i] +
                      NHBWa[i]  +
                      NHBNWa[i]  ) * @XIa_ScaleFac@
    
    if (zi.4.CO_FIPS[i]=@BeCoFips@)  XIa[i] = totAttractions * @AdjFac_XIa_BE@
    if (zi.4.CO_FIPS[i]=@DaCoFips@)  XIa[i] = totAttractions * @AdjFac_XIa_DA@
    if (zi.4.CO_FIPS[i]=@SlCoFips@)  XIa[i] = totAttractions * @AdjFac_XIa_SL@
    if (zi.4.CO_FIPS[i]=@UtCoFips@)  XIa[i] = totAttractions * @AdjFac_XIa_UT@
    if (zi.4.CO_FIPS[i]=@WeCoFips@)  XIa[i] = totAttractions * @AdjFac_XIa_WE@
    
    
    
    ;adjust PRODUCTIONS & ATTRACTIONS  =======================================================================
    
    ;area specific -----------------------------------------------------------------------
    
    ;Salt Lake
    if (zi.4.CO_FIPS[i]=@SlCoFips@)
        
        if (zi.4.CBD[i]=1)
            HBShpa[i] = HBShpa[i] * @calibFac_tg_attr_SLCo_CBD_HBShp@
        
        elseif (zi.6.ATYPE[i]=5)
            HBWa[i]   = HBWa[i]   * @calibFac_tg_attr_SLCo_AT5_HBW@
        
        elseif (zi.6.ATYPE[i]=4)
            HBShpa[i] = HBShpa[i] * @calibFac_tg_attr_SLCo_AT4_HBShp@
            HBOtha[i] = HBOtha[i] * @calibFac_tg_attr_SLCo_AT4_HBOth@
            NHBNWa[i] = NHBNWa[i] * @calibFac_tg_attr_SLCo_AT4_NHBNW@
        
        endif  ;zi.4.CBD[i]=1 or zi.6.ATYPE[i]=5-6
        
    endif  ;zi.4.CO_FIPS[i]=@SlCoFips@
    
    
    ;global adjustment factors -------------------------------------------------------------------------------
    HBWp[i]      = HBWp[i]      * @calibFac_tg_prod_HBW@
    HBShpp[i]    = HBShpp[i]    * @calibFac_tg_prod_HBShp@
    HBOthp[i]    = HBOthp[i]    * @calibFac_tg_prod_HBOth@
    HBSchPrp[i]  = HBSchPrp[i]  * @calibFac_tg_prod_HBSchPr@
    HBSchScp[i]  = HBSchScp[i]  * @calibFac_tg_prod_HBSchSc@
    HH_NHBWp[i]  = HH_NHBWp[i]  * @calibFac_tg_prod_HH_NHBW@
    HH_NHBNWp[i] = HH_NHBNWp[i] * @calibFac_tg_prod_HH_NHBNW@
    
    IXa[i]       = IXa[i]       * @calibFac_tg_attr_IX@
    XIp[i]       = XIp[i]       * @calibFac_tg_prod_XI@

    ;COUNTY-LEVEL adjustment factors (custom, not in the stock TDM) -----------------------------------------
    ; Weber County only. Applied on top of the global factors above. Based on comparing the model with
    ; Household Travel Survey trip rates; small, targeted adjustments only (avoid overfitting).
    ; HBW/HBShp/HBOth: II productions (the same quantity the global calibFac_tg_prod_* factors scale).
    ; NHBW/NHBNW: NHB productions are set equal to NHB attractions below (NHBWp = NHBWa), so the
    ;   factor is applied to the attractions (the trip ends that actually drive NHB trips) and to the
    ;   HH_NHB productions (reporting totals only), keeping the two consistent.
    if (zi.4.CO_FIPS[i]=@WeCoFips@)
        HBWp[i]      = HBWp[i]      * @calibFac_tg_prod_WE_HBW@
        HBShpp[i]    = HBShpp[i]    * @calibFac_tg_prod_WE_HBShp@
        HBOthp[i]    = HBOthp[i]    * @calibFac_tg_prod_WE_HBOth@
        HH_NHBWp[i]  = HH_NHBWp[i]  * @calibFac_tg_prod_WE_NHBW@
        HH_NHBNWp[i] = HH_NHBNWp[i] * @calibFac_tg_prod_WE_NHBNW@
        NHBWa[i]     = NHBWa[i]     * @calibFac_tg_prod_WE_NHBW@
        NHBNWa[i]    = NHBNWa[i]    * @calibFac_tg_prod_WE_NHBNW@
    endif  ;zi.4.CO_FIPS[i]=@WeCoFips@

    
    
    
    ;scale trip end to align with base year non-balanced trip end --------------------------------------------
    HBWa[i]     = HBWa[i]     * @scaleFac_attr_HBW@
    HBShpa[i]   = HBShpa[i]   * @scaleFac_attr_HBShp@
    HBOtha[i]   = HBOtha[i]   * @scaleFac_attr_HBOth@
    HBSchPra[i] = HBSchPra[i] * @scaleFac_attr_HBSchPr@
    HBSchSca[i] = HBSchSca[i] * @scaleFac_attr_HBSchSc@
    NHBWa[i]    = NHBWa[i]    * @scaleFac_attr_NHBW@
    NHBNWa[i]   = NHBNWa[i]   * @scaleFac_attr_NHBNW@

    IXp[i]      = IXp[i]      / @scaleFac_prod_IX@
    XIa[i]      = XIa[i]      * @scaleFac_attr_XI@
    
    
    
    ;set NHB trip productions to attractions -----------------------------------------------------------------
    NHBWp[i]  = NHBWa[i]
    NHBNWp[i] = NHBNWa[i]
    
    
    
    
    ;summarize unbalanced PA totals and report to log file ===================================================
    ;production ----------------------------------------------------------------------------------------------
    ;work
    totHBWp     = totHBWp + HBWp[i]
    
    
    ;non-work
    totHBShpp   = totHBShpp   + HBShpp[i]
    totHBOthp   = totHBOthp   + HBOthp[i]
    totHBSchPrp = totHBSchPrp + HBSchPrp[i]
    totHBSchScp = totHBSchScp + HBSchScp[i]
    
    totHBOp     = totHBShpp   +
                  totHBOthp   +
                  totHBSchPrp +
                  totHBSchScp 
    
    
    ;NHB
    totHHNHBWp  = totHHNHBWp  + HH_NHBWp[i]
    totHHNHBNWp = totHHNHBNWp + HH_NHBNWp[i]
    
    totHHNHBp   = totHHNHBWp +
                  totHHNHBNWp 
    
    
    totNHBWp    = totNHBWp  + NHBWp[i] 
    totNHBNWp   = totNHBNWp + NHBNWp[i]
    
    totNHBp     = totNHBWp +
                  totNHBNWp

    ;Special
    totHBCp      = totHBCp      + HBCp[i]
    totTTUniquep = totTTUniquep + TTUniquep[i]

    totSpecp     = totHBCp +
                   totTTUniquep
    
    
    ;total person trips
    TotPerp = totHBWp + totHBOp + totHHNHBp + totSpecp ;totNHBp
    
    
    ;external
    totIXp      = totIXp + IXp[i]
    totXIp      = totXIp + XIp[i]
    
    totExtp     = totIXp + 
                  totXIp 
    
    
    ;attraction ----------------------------------------------------------------------------------------------
    ;work
    totHBWa     = totHBWa + HBWa[i]
    
    
    ;non-work
    totHBShpa   = totHBShpa   + HBShpa[i]
    totHBOtha   = totHBOtha   + HBOtha[i]
    totHBSchPra = totHBSchPra + HBSchPra[i]
    totHBSchSca = totHBSchSca + HBSchSca[i]
    
    totHBOa     = totHBShpa   +
                  totHBOtha   +
                  totHBSchPra +
                  totHBSchSca
                  
    
    ;NHB
    totNHBWa    = totNHBWa  + NHBWa[i]
    totNHBNWa   = totNHBNWa + NHBNWa[i]
    
    totNHBa     = totNHBWa +
                  totNHBNWa 

    ;Special
    totHBCa      = totHBCa      + HBCa[i]
    totTTUniquea = totTTUniquea + TTUniquea[i]

    totSpeca     = totHBCa +
                   totTTUniquea
    
    
    ;total person trips
    TotPera = totHBWa + totHBOa + totNHBa + totSpeca
    
    
    ;external
    totIXa      = totIXa + IXa[i]
    totXIa      = totXIa + XIa[i]
    
    totExta     = totIXa +
                  totXIa
    
    
    ;telecommute
    totTelecom_HBWa  = totTelecom_HBWa  + Telecom_HBWa[i]
    totTelecom_NHBWa = totTelecom_NHBWa + Telecom_NHBWa[i]
    
    
    
    ;print to LOG file ---------------------------------------------------------------------------------------
    if (i=ZONES)
        
        PRINT FORM=12.0C FILE = '@ScenarioDir@\_Log\_LogFile.txt',
            APPEND=T, 
            LIST=
            ';*********************************************************************',
            '\n',
            '\nTRIP GENERATION',
            '\n',
            '\nUnadjusted Productions & Attractions (no special attraction zoness, no balancing)',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n',
            '\n     Total Person    ', TotPerp,      TotPera,     TotPerp/TotPera(10.2),
            '\n',
            '\n       HBW           ', totHBWp,      totHBWa,     totHBWp/totHBWa(10.2),
            '\n',
            '\n       HBO           ', totHBOp,      totHBOa,     totHBOp/totHBOa(10.2),
            '\n         HBShp       ', totHBShpp  ,  totHBShpa  , totHBShpp/totHBShpa(10.2),
            '\n         HBOth       ', totHBOthp  ,  totHBOtha  , totHBOthp/totHBOtha(10.2),
            '\n         HBSchPr     ', totHBSchPrp,  totHBSchPra, totHBSchPrp/totHBSchPra(10.2),
            '\n         HBSchSc     ', totHBSchScp,  totHBSchSca, totHBSchScp/totHBSchSca(10.2),
            '\n',
            '\n       HH Prod NHB   ', totHHNHBp  ,  totNHBa,     totHHNHBp/totNHBa(10.2),
            '\n         NHBW        ', totHHNHBWp ,  totNHBWa ,   totHHNHBWp/totNHBWa(10.2),
            '\n         NHBNW       ', totHHNHBNWp,  totNHBNWa,   totHHNHBNWp/totNHBNWa(10.2),
            '\n',
            '\n       (Reposit. NHB for informational purposes only... not in final pa_initial.dbf)',
            '\n       Reposit. NHB  ', totNHBp,      totNHBa,     totNHBp/totNHBa(10.2),
            '\n         NHBW        ', totNHBWp ,    totNHBWa ,   totNHBWp/totNHBWa(10.2),
            '\n         NHBNW       ', totNHBNWp,    totNHBNWa,   totNHBNWp/totNHBNWa(10.2),
            '\n',
            '\n       Special Exog  ', totSpecp ,    totSpeca,    totSpecp/totSpeca(10.2),
            '\n         HBC         ', totHBCp  ,    totHBCa,     totHBCp/totHBCa(10.2),
            '\n         TTUnique    ', totTTUniquep, totTTUniquea,totTTUniquep/totTTUniquea(10.2),
            '\n',
            '\n     Total External  ', totExtp,      totExta,     totExtp/totExta(10.2),
            '\n         IX          ', totIXp,       totIXa,      totIXp/totIXa(10.2),
            '\n         XI          ', totXIp,       totXIa,      totXIp/totXIa(10.2),
            '\n'
    endif
    
    
    
    ;print unadjusted PA to temp file ------------------------------------------------------------------------
    TAZ_Per_P = HBWp[i]     +
                HBShpp[i]   +
                HBOthp[i]   +
                HBSchPrp[i] +
                HBSchScp[i] +
                NHBWp[i]    +
                NHBNWp[i]   +
                HBCp[i]     +
                TTUniquep[i]
    
    TAZ_Ext_P = IXp[i] +
                XIp[i]

    TAZ_Tot_P = TAZ_Per_P + TAZ_Ext_P
    
    TAZ_Per_A = HBWa[i]     +
                HBShpa[i]   +
                HBOtha[i]   +
                HBSchPra[i] +
                HBSchSca[i] +
                NHBWa[i]    +
                NHBNWa[i]   +
                HBCa[i]     +
                TTUniquea[i]
    
    TAZ_Ext_A = IXa[i] +
                XIa[i]
    
    TAZ_Tot_A = TAZ_Per_A + TAZ_Ext_A
    
    if (i=1)
        PRINT FORM=12.0, CSV=T, FILE = '@ScenarioDir@\2_TripGen\pa_noSAZAdj_noBalancing.csv',
            LIST='Z', 
                 'Total_P'   ,  'Total_A'   ,
                 'TotPer_P'  ,  'TotPer_A'  ,
                 'TotExt_P'  ,  'TotExt_A'  ,
                 'TotTrk_P'  ,  'TotTrk_A'  ,
                 'TotTrkIX_P',  'TotTrkIX_A',
                 'TotTrkXI_P',  'TotTrkXI_A',
                 'HBW_P'     ,  'HBW_A'     ,
                 'HBShp_P'   ,  'HBShp_A'   ,
                 'HBOth_P'   ,  'HBOth_A'   ,
                 'HBSchPr_P' ,  'HBSchPr_A' ,
                 'HBSchSc_P' ,  'HBSchSc_A' ,
                 'HH_NHBW_P' ,  'NHBW_P'    ,  'NHBW_A' ,
                 'HH_NHBNW_P',  'NHBNW_P'   ,  'NHBNW_A',
                 'HBC_P'     ,  'HBC_A'     ,
                 'TTUnique_P',  'TTUnique_A',
                 'IX_P'      ,  'IX_A'      ,
                 'XI_P'      ,  'XI_A'      
    endif
    
    
    PRINT FORM=12.1, CSV=T, FILE = '@ScenarioDir@\2_TripGen\pa_noSAZAdj_noBalancing.csv',
        LIST=Z(6.0), 
             TAZ_Tot_P   ,  TAZ_Tot_A   ,
             TAZ_Per_P   ,  TAZ_Per_A   ,
             TAZ_Ext_P   ,  TAZ_Ext_A   ,
             TAZ_Trk_P   ,  TAZ_Trk_A   ,
             TAZ_TrkIX_P ,  TAZ_TrkIX_A ,
             TAZ_TrkXI_P ,  TAZ_TrkXI_A ,
             HBWp[i]     ,  HBWa[i]     ,
             HBShpp[i]   ,  HBShpa[i]   ,
             HBOthp[i]   ,  HBOtha[i]   ,
             HBSchPrp[i] ,  HBSchPra[i] ,
             HBSchScp[i] ,  HBSchSca[i],
             HH_NHBWp[i] ,  NHBWp[i]    ,  NHBWa[i] ,
             HH_NHBNWp[i],  NHBNWp[i]   ,  NHBNWa[i],
             HBCp[i]     ,  HBCa[i]     ,
             TTUniquep[i],  TTUniquea[i],
             IXp[i]      ,  IXa[i]      ,
             XIp[i]      ,  XIa[i]      
    
    ;special attraction zones adjustments ===========================================================================

    ;assign special attraction zones print variables
    PrintSAZFlag    = 0
    
    ;original values for TAZ
    SAZOrigHBWa      = HBWa[i]
    SAZOrigHBSchPra  = HBSchPra[i]
    SAZOrigHBSchSca  = HBSchSca[i]
    SAZOrigHBShpa    = HBShpa[i]
    SAZOrigHBOtha    = HBOtha[i]
    SAZOrigNHBWa     = NHBWa[i]
    SAZOrigNHBNWa    = NHBNWa[i]
    SAZOrigHBCa      = HBCa[i]
    SAZOrigTTUniquea = TTUniquea[i]
    SAZOrigPera      = TAZ_Per_A
    
    ;keep running total
    TotSAZOrigHBWa      = TotSAZOrigHBWa      + SAZOrigHBWa
    TotSAZOrigHBSchPra  = TotSAZOrigHBSchPra  + SAZOrigHBSchPra
    TotSAZOrigHBSchSca  = TotSAZOrigHBSchSca  + SAZOrigHBSchSca
    TotSAZOrigHBShpa    = TotSAZOrigHBShpa    + SAZOrigHBShpa
    TotSAZOrigHBOtha    = TotSAZOrigHBOtha    + SAZOrigHBOtha
    TotSAZOrigNHBWa     = TotSAZOrigNHBWa     + SAZOrigNHBWa
    TotSAZOrigNHBNWa    = TotSAZOrigNHBNWa    + SAZOrigNHBNWa
    TotSAZOrigHBCa      = TotSAZOrigHBCa      + SAZOrigHBCa
    TotSAZOrigTTUniquea = TotSAZOrigTTUniquea + SAZOrigTTUniquea
    TotSAZOrigPera      = TotSAZOrigPera      + SAZOrigPera
        
    ;initialize variables
    ColEmpToEnrolFactor  = 0
    ColEmpEnrolEstimated = 0
    ColEmpToTotempRatio  = 0
    NonCol_HBWa          = 0
    NonCol_HBOtha        = 0
    NonCol_NHBWa         = 0
    NonCol_NHBNWa        = 0
    Col_HBWa             = 0
    Col_HBOtha           = 0
    Col_NHBWa            = 0
    Col_NHBNWa           = 0
    
    ;adjust special attraction zones attractions --------------------------------------------------------------------
    if (i=@TempleSquare@)
        
        TS_Visitors = @TS_Visitors_BaseYear@ * ((1 + @TS_AnnualGrowthRate@)^(@demographicyear@-@TS_BaseYear@)) * @calibFac_tg_saz_TS@
        
        ;add visitors to HBOth & NHBNW categoreis
        denominator  = HBOtha[i] + NHBNWa[i]
        
        add_TS_HBOth = TS_Visitors * HBOtha[i] / denominator
        add_TS_NHBNW = TS_Visitors * NHBNWa[i] / denominator
        
        HBOtha[i] = HBOtha[i] + add_TS_HBOth
        NHBNWa[i] = NHBNWa[i] + add_TS_NHBNW
        
        ;variables for printing
        PrintSAZFlag = 1
        SAZName      = 'TempleSquare'
    
    elseif (i=@SLC_Library@)

        Lib_Visitors = @Lib_Visitors_BaseYear@ * ((1 + @Lib_AnnualGrowthRate@)^(@demographicyear@-@Lib_BaseYear@)) * @calibFac_tg_saz_Lib@
        
        ;add visitors to HBO & NHB categoreis
        denominator  = HBOtha[i] + NHBWa[i]+ NHBNWa[i]
        
        add_Lib_HBOth = Lib_Visitors * HBOtha[i] / denominator
        add_Lib_NHBW  = Lib_Visitors *  NHBWa[i] / denominator
        add_Lib_NHBNW = Lib_Visitors * NHBNWa[i] / denominator
        
        HBOtha[i] = HBOtha[i] + add_Lib_HBOth
         NHBWa[i] =  NHBWa[i] + add_Lib_NHBW 
        NHBNWa[i] = NHBNWa[i] + add_Lib_NHBNW

        ;variables for printing
        PrintSAZFlag = 1
        SAZName      = 'SLC_Library'
    
    elseif (i=@Ensign@,@Westmin@,@UOFU_Main@,@WSU_Main@,@WSU_Davis@,@SLCC_Main@,@SLCC_SC@,@SLCC_JD@,@SLCC_ML@,@SLCC_HM@,@BYU@,@UVU_Main@,@UVU_Geneva@,@UVU_Lehi@,@UVU_Vine@,@UVU_Payson@)

        ; Total trips attracted to college TAZ is from ITE Calculation
        ; HBC is from special trip college model (control total = (Forecast Enrollment - Remove Concurrent)  * HBC Rate )
        ; HBW is from HTS trip rates (traditional model)
        ; Difference between ITE Total - (HBC + HBW) is distributed to college associated HBOth, NHBW, NHBNW (proportionally by orig distribution amongst the 3)
        
        ;Get ColEmpToEnrolFactor attraction at each campus from previously looked up values
        if (i=@Ensign@    )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_Ensign    
        if (i=@Westmin@   )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_Westmin   
        if (i=@UOFU_Main@ )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_UofU_Main 
        if (i=@WSU_Main@  )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_WSU_Main  
        if (i=@WSU_Davis@ )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_WSU_Davis 
        if (i=@SLCC_Main@ )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_SLCC_Main 
        if (i=@SLCC_SC@   )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_SLCC_SC   
        if (i=@SLCC_JD@   )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_SLCC_JD   
        if (i=@SLCC_ML@   )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_SLCC_ML   
        if (i=@SLCC_HM@   )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_SLCC_HM   
        if (i=@BYU@       )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_BYU       
        if (i=@UVU_Main@  )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_UVU_Main  
        if (i=@UVU_Geneva@)  ColEmpToEnrolFactor = ColEmpToEnrolFactor_UVU_Geneva
        if (i=@UVU_Lehi@  )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_UVU_Lehi  
        if (i=@UVU_Vine@  )  ColEmpToEnrolFactor = ColEmpToEnrolFactor_UVU_Vine  
        if (i=@UVU_Payson@)  ColEmpToEnrolFactor = ColEmpToEnrolFactor_UVU_Payson
        
        ;calculate ratio of employment associated with students to OTHEMP for zone
        ;this ratio will be used to establish the attractions associated with the students
        ;vs. attractions from employment not associated with students
        ColEmpEnrolEstimated = ColEmpToEnrolFactor * HBCa[i]
        
        if (TOTEMP>0)  ColEmpToTotempRatio = ColEmpEnrolEstimated / TOTEMP
        
        ;if employment derived from enrollment is more than the real jobs, cap ratio to 1
        if (ColEmpToTotempRatio>1)  ColEmpToTotempRatio=1.00
         
        ;calc proportion of attractions not associated with college
        NonCol_HBWa   = (1-ColEmpToTotempRatio) *  HBWa[i] 
        NonCol_HBOtha = (1-ColEmpToTotempRatio) *  HBOtha[i]
        NonCol_NHBWa  = (1-ColEmpToTotempRatio) *  NHBWa[i]
        NonCol_NHBNWa = (1-ColEmpToTotempRatio) *  NHBNWa[i]
        
        ;calculate new attraction total for college zone based on (headcount - removed) students
        TotColA = HBCa[i] * @ite_daily_veh_trip_rate@ * @ite_person_per_vehicle@
        
        ;add adjutment factor (some colleges too attractive)
        if (i=@Ensign@    ) _calibFac_tg_saz = @calibFac_tg_saz_Ensign@
        if (i=@Westmin@   ) _calibFac_tg_saz = @calibFac_tg_saz_Westmin@
        if (i=@UOFU_Main@ ) _calibFac_tg_saz = @calibFac_tg_saz_UOFU_Main@
        if (i=@WSU_Main@  ) _calibFac_tg_saz = @calibFac_tg_saz_WSU_Main@
        if (i=@WSU_Davis@ ) _calibFac_tg_saz = @calibFac_tg_saz_WSU_Davis@
        if (i=@SLCC_Main@ ) _calibFac_tg_saz = @calibFac_tg_saz_SLCC_Main@
        if (i=@SLCC_SC@   ) _calibFac_tg_saz = @calibFac_tg_saz_SLCC_SC@
        if (i=@SLCC_JD@   ) _calibFac_tg_saz = @calibFac_tg_saz_SLCC_JD@
        if (i=@SLCC_ML@   ) _calibFac_tg_saz = @calibFac_tg_saz_SLCC_ML@
        if (i=@SLCC_HM@   ) _calibFac_tg_saz = @calibFac_tg_saz_SLCC_HM@
        if (i=@BYU@       ) _calibFac_tg_saz = @calibFac_tg_saz_BYU@
        if (i=@UVU_Main@  ) _calibFac_tg_saz = @calibFac_tg_saz_UVU_Main@
        if (i=@UVU_Geneva@) _calibFac_tg_saz = @calibFac_tg_saz_UVU_Geneva@
        if (i=@UVU_Lehi@  ) _calibFac_tg_saz = @calibFac_tg_saz_UVU_Lehi@
        if (i=@UVU_Vine@  ) _calibFac_tg_saz = @calibFac_tg_saz_UVU_Vine@
        if (i=@UVU_Payson@) _calibFac_tg_saz = @calibFac_tg_saz_UVU_Payson@
        
        TotColA = TotColA * _calibFac_tg_saz

        ;calc HBW attractions associated with college
        Col_HBWa = ColEmpToTotempRatio * HBWa[i]
        
        ;calc HBO, NHB & COMM attractions from college
        Col_HBOth_NHBW_NHBNWa = TotColA - Col_HBWa - HBCa[i]
        
        Col_HBOtha = Col_HBOth_NHBW_NHBNWa * HBOtha[i]/(HBOtha[i]+NHBWa[i]+NHBNWa[i])
        Col_NHBWa  = Col_HBOth_NHBW_NHBNWa * NHBWa[i] /(HBOtha[i]+NHBWa[i]+NHBNWa[i])
        Col_NHBNWa = Col_HBOth_NHBW_NHBNWa * NHBNWa[i]/(HBOtha[i]+NHBWa[i]+NHBNWa[i])
        
        ;add back attractions not associated with college
        HBWa[i]  = Col_HBWa   + NonCol_HBWa
        HBOtha[i]= Col_HBOtha + NonCol_HBOtha
        NHBWa[i] = Col_NHBWa  + NonCol_NHBWa
        NHBNWa[i]= Col_NHBNWa + NonCol_NHBNWa

        ;variables for printing
        PrintSAZFlag = 1
        
        ;get special attraction zone name as college code
        if (i=@Ensign@    )  SAZName = 'Ensign'
        if (i=@Westmin@   )  SAZName = 'Westmin'
        if (i=@UOFU_Main@ )  SAZName = 'UOFU_Main'
        if (i=@WSU_Main@  )  SAZName = 'WSU_Main'
        if (i=@WSU_Davis@ )  SAZName = 'WSU_Davis'
        if (i=@SLCC_Main@ )  SAZName = 'SLCC_Main'
        if (i=@SLCC_SC@   )  SAZName = 'SLCC_SC'
        if (i=@SLCC_JD@   )  SAZName = 'SLCC_JD'
        if (i=@SLCC_ML@   )  SAZName = 'SLCC_ML'
        if (i=@SLCC_HM@   )  SAZName = 'SLCC_HM'
        if (i=@BYU@       )  SAZName = 'BYU'
        if (i=@UVU_Main@  )  SAZName = 'UVU_Main'
        if (i=@UVU_Geneva@)  SAZName = 'UVU_Geneva'
        if (i=@UVU_Lehi@  )  SAZName = 'UVU_Lehi'
        if (i=@UVU_Vine@  )  SAZName = 'UVU_Vine'
        if (i=@UVU_Payson@)  SAZName = 'UVU_Payson'
    
    endif  ;special attraction zoness


    ;recalc attraction totals
    if (i=@TempleSquare@,@SLC_Library@,@Ensign@,@Westmin@,@UOFU_Main@,@WSU_Main@,@WSU_Davis@,@SLCC_Main@,@SLCC_SC@,@SLCC_JD@,@SLCC_ML@,@SLCC_HM@,@BYU@,@UVU_Main@,@UVU_Geneva@,@UVU_Lehi@,@UVU_Vine@,@UVU_Payson@)
        TAZ_Per_A = HBWa[i]     +
                    HBSchPra[i] +
                    HBSchSca[i] +
                    HBShpa[i]   +
                    HBOtha[i]   +  ;has adjusted value
                    NHBWa[i]    +  ;has adjusted value 
                    NHBNWa[i]   +  ;has adjusted value
                    HBCa[i]     +
                    TTUniquea[i]
    endif

    ;calculate total special attraction zones adjustment for reporting ----------------------------------------------
    ;adjusted attractions
    SAZAdjHBWa      = HBWa[i]      ; should have no adjustment
    SAZAdjHBSchPra  = HBSchPra[i]  ; should have no adjustment
    SAZAdjHBSchSca  = HBSchSca[i]  ; should have no adjustment
    SAZAdjHBShpa    = HBShpa[i]    ; should have no adjustment
    SAZAdjHBOtha    = HBOtha[i]
    SAZAdjNHBWa     = NHBWa[i]
    SAZAdjNHBNWa    = NHBNWa[i]
    SAZAdjHBCa      = HBCa[i]      ; should have no adjustment
    SAZAdjTTUniquea = TTUniquea[i] ; should have no adjustment
    SAZAdjPera      = TAZ_Per_A
    
    ;difference between adjusted and original
    SAZDiffHBWa      = SAZAdjHBWa      - SAZOrigHBWa      ; should have no adjustment
    SAZDiffHBSchPra  = SAZAdjHBSchPra  - SAZOrigHBSchPra  ; should have no adjustment
    SAZDiffHBSchSca  = SAZAdjHBSchSca  - SAZOrigHBSchSca  ; should have no adjustment
    SAZDiffHBShpa    = SAZAdjHBShpa    - SAZOrigHBShpa    ; should have no adjustment
    SAZDiffHBOtha    = SAZAdjHBOtha    - SAZOrigHBOtha    
    SAZDiffNHBWa     = SAZAdjNHBWa     - SAZOrigNHBWa     
    SAZDiffNHBNWa    = SAZAdjNHBNWa    - SAZOrigNHBNWa    
    SAZDiffHBCa      = SAZAdjHBCa      - SAZOrigHBCa      ; should have no adjustment
    SAZDiffTTUniquea = SAZAdjTTUniquea - SAZOrigTTUniquea ; should have no adjustment
    SAZDiffPera      = SAZAdjPera      - SAZOrigPera
    
    ;keep running totals for reporting
    TotSAZHBWa      = TotSAZHBWa      + SAZAdjHBWa      
    TotSAZHBSchPra  = TotSAZHBSchPra  + SAZAdjHBSchPra  
    TotSAZHBSchSca  = TotSAZHBSchSca  + SAZAdjHBSchSca  
    TotSAZHBShpa    = TotSAZHBShpa    + SAZAdjHBShpa    
    TotSAZHBOtha    = TotSAZHBOtha    + SAZAdjHBOtha    
    TotSAZNHBWa     = TotSAZNHBWa     + SAZAdjNHBWa     
    TotSAZNHBNWa    = TotSAZNHBNWa    + SAZAdjNHBNWa    
    TotSAZHBCa      = TotSAZHBCa      + SAZAdjHBCa      
    TotSAZTTUniquea = TotSAZTTUniquea + SAZAdjTTUniquea 
    TotSAZPera      = TotSAZPera      + SAZAdjPera      
    
    TotSAZDiffHBWa      = TotSAZDiffHBWa      + SAZDiffHBWa      
    TotSAZDiffHBSchPra  = TotSAZDiffHBSchPra  + SAZDiffHBSchPra  
    TotSAZDiffHBSchSca  = TotSAZDiffHBSchSca  + SAZDiffHBSchSca  
    TotSAZDiffHBShpa    = TotSAZDiffHBShpa    + SAZDiffHBShpa    
    TotSAZDiffHBOtha    = TotSAZDiffHBOtha    + SAZDiffHBOtha    
    TotSAZDiffNHBWa     = TotSAZDiffNHBWa     + SAZDiffNHBWa     
    TotSAZDiffNHBNWa    = TotSAZDiffNHBNWa    + SAZDiffNHBNWa    
    TotSAZDiffHBCa      = TotSAZDiffHBCa      + SAZDiffHBCa      
    TotSAZDiffTTUniquea = TotSAZDiffTTUniquea + SAZDiffTTUniquea 
    TotSAZDiffPera      = TotSAZDiffPera      + SAZDiffPera      

    ;initialize adjustment ratios
    SAZAdjRatioHBWa      = 1
    SAZAdjRatioHBSchPra  = 1
    SAZAdjRatioHBSchSca  = 1
    SAZAdjRatioHBShpa    = 1
    SAZAdjRatioHBOtha    = 1
    SAZAdjRatioNHBWa     = 1
    SAZAdjRatioNHBNWa    = 1
    SAZAdjRatioHBCa      = 1
    SAZAdjRatioTTUniquea = 1
    SAZAdjRatioPera      = 1
    
    ;adjustment ratios
    if(SAZOrigHBWa      > 0) SAZAdjRatioHBWa      = SAZAdjHBWa      / SAZOrigHBWa     
    if(SAZOrigHBSchPra  > 0) SAZAdjRatioHBSchPra  = SAZAdjHBSchPra  / SAZOrigHBSchPra 
    if(SAZOrigHBSchSca  > 0) SAZAdjRatioHBSchSca  = SAZAdjHBSchSca  / SAZOrigHBSchSca 
    if(SAZOrigHBShpa    > 0) SAZAdjRatioHBShpa    = SAZAdjHBShpa    / SAZOrigHBShpa   
    if(SAZOrigHBOtha    > 0) SAZAdjRatioHBOtha    = SAZAdjHBOtha    / SAZOrigHBOtha   
    if(SAZOrigNHBWa     > 0) SAZAdjRatioNHBWa     = SAZAdjNHBWa     / SAZOrigNHBWa    
    if(SAZOrigNHBNWa    > 0) SAZAdjRatioNHBNWa    = SAZAdjNHBNWa    / SAZOrigNHBNWa   
    if(SAZOrigHBCa      > 0) SAZAdjRatioHBCa      = SAZAdjHBCa      / SAZOrigHBCa     
    if(SAZOrigTTUniquea > 0) SAZAdjRatioTTUniquea = SAZAdjTTUniquea / SAZOrigTTUniquea
    if(SAZOrigPera      > 0) SAZAdjRatioPera      = SAZAdjPera      / SAZOrigPera     

    ;print special attraction zone data
    if (i=1)
        ;pring special attraction zone to file after balancing
        PRINT FILE = '@ScenarioDir@\2_TripGen\SpecialAttractionZones.csv', CSV=T,
            LIST='TAZID'              ,
                 'SAZName'             ,
                 'Adjusted_HBW_A'      ,
                 'Adjusted_HBSchPr_A'  ,
                 'Adjusted_HBSchSc_A'  ,
                 'Adjusted_HBShp_A'    ,
                 'Adjusted_HBOth_A'    ,
                 'Adjusted_NHBW_A'     ,
                 'Adjusted_NHBNW_A'    ,
                 'Adjusted_HBC_A'      ,
                 'Adjusted_TTUnique_A' ,
                 'Adjusted_PERSONAL_A' ,
                 'Orig_HBW_A'          ,
                 'Orig_HBSchPr_A'      ,
                 'Orig_HBSchSc_A'      ,
                 'Orig_HBShp_A'        ,
                 'Orig_HBOth_A'        ,
                 'Orig_NHBW_A'         ,
                 'Orig_NHBNW_A'        ,
                 'Orig_HBC_A'          ,
                 'Orig_TTUnique_A'     ,
                 'Orig_PERSONAL_A'     ,
                 'Diff_HBW_A'          ,
                 'Diff_HBSchPr_A'      ,
                 'Diff_HBSchSc_A'      ,
                 'Diff_HBShp_A'        ,
                 'Diff_HBOth_A'        ,
                 'Diff_NHBW_A'         ,
                 'Diff_NHBNW_A'        ,
                 'Diff_HBC_A'          ,
                 'Diff_TTUnique_A'     ,
                 'Diff_PERSONAL_A'     ,
                 'AdjRatio_HBW_A'      ,
                 'AdjRatio_HBSchPr_A'  ,
                 'AdjRatio_HBSchSc_A'  ,
                 'AdjRatio_HBShp_A'    ,
                 'AdjRatio_HBOth_A'    ,
                 'AdjRatio_NHBW_A'     ,
                 'AdjRatio_NHBNW_A'    ,
                 'AdjRatio_HBC_A'      ,
                 'AdjRatio_TTUnique_A' ,
                 'AdjRatio_PERSONAL_A' ,
                 'TOTEMP'              ,
                 'ColEnrolPhysical'    ,
                 'ColEmpToEnrolFactor' ,
                 'ColEmpEnrolEstimated',
                 'ColEmpToTotempRatio' ,
                 'SAZCalibrationFactor',
                 'NonCol_HBWa'         ,
                 'NonCol_HBOtha'       ,
                 'NonCol_NHBWa'        ,
                 'NonCol_NHBNWa'       ,
                 'Col_HBWa'            ,
                 'Col_HBOtha'          ,
                 'Col_NHBWa'           ,
                 'Col_NHBNWa'          
    endif
    
    if (PrintSAZFlag=1)
        ;print special attraction zone to file after balancing
        PRINT FORM=10.0 FILE = '@ScenarioDir@\2_TripGen\SpecialAttractionZones.csv', CSV=T,
            LIST=I                           ,
                 SAZName                     ,
                 SAZAdjHBWa                  ,
                 SAZAdjHBSchPra              ,
                 SAZAdjHBSchSca              ,
                 SAZAdjHBShpa                ,
                 SAZAdjHBOtha                ,
                 SAZAdjNHBWa                 ,
                 SAZAdjNHBNWa                ,
                 SAZAdjHBCa                  ,
                 SAZAdjTTUniquea             ,
                 SAZAdjPera                  ,
                 SAZOrigHBWa                 ,
                 SAZOrigHBSchPra             ,
                 SAZOrigHBSchSca             ,
                 SAZOrigHBShpa               ,
                 SAZOrigHBOtha               ,
                 SAZOrigNHBWa                ,
                 SAZOrigNHBNWa               ,
                 SAZOrigHBCa                 ,
                 SAZOrigTTUniquea            ,
                 SAZOrigPera                 ,
                 SAZDiffHBWa                 ,
                 SAZDiffHBSchPra             ,
                 SAZDiffHBSchSca             ,
                 SAZDiffHBShpa               ,
                 SAZDiffHBOtha               ,
                 SAZDiffNHBWa                ,
                 SAZDiffNHBNWa               ,
                 SAZDiffHBCa                 ,
                 SAZDiffTTUniquea            ,
                 SAZDiffPera                 ,
                 SAZAdjRatioHBWa(10.2)       ,
                 SAZAdjRatioHBSchPra(10.2)   ,
                 SAZAdjRatioHBSchSca(10.2)   ,
                 SAZAdjRatioHBShpa(10.2)     ,
                 SAZAdjRatioHBOtha(10.2)     ,
                 SAZAdjRatioNHBWa(10.2)      ,
                 SAZAdjRatioNHBNWa(10.2)     ,
                 SAZAdjRatioHBCa(10.2)       ,
                 SAZAdjRatioTTUniquea(10.2)  ,
                 SAZAdjRatioPera(10.2)       ,
                 TOTEMP                      ,
                 TotSAZOrigHBCa              ,
                 ColEmpToEnrolFactor(10.2)   ,
                 ColEmpEnrolEstimated        ,
                 ColEmpToTotempRatio(10.2)   ,
                 _calibFac_tg_saz(10.2)      ,
                 NonCol_HBWa                 ,
                 NonCol_HBOtha               ,
                 NonCol_NHBWa                ,
                 NonCol_NHBNWa               ,
                 Col_HBWa                    ,
                 Col_HBOtha                  ,
                 Col_NHBWa                   ,
                 Col_NHBNWa             
    endif
    
    
    if(i=ZONES)
        PRINT FORM=12.0C FILE = '@ScenarioDir@\_Log\_LogFile.txt', 
            APPEND=T, 
            LIST=   '\n',
                    '\n',
                    '\nTotal Special Attraction Zone Adjustment',
                    '\n                     ',      '  Unadjusted',  '    Adjusted',      '        Diff',
                    '\n        HBW          ', TotSAZOrigHBWa     , TotSAZHBWa     , TotSAZDiffHBWa     ,
                    '\n        HBSchPr      ', TotSAZOrigHBSchPra , TotSAZHBSchPra , TotSAZDiffHBSchPra ,
                    '\n        HBSchSc      ', TotSAZOrigHBSchSca , TotSAZHBSchSca , TotSAZDiffHBSchSca ,
                    '\n        HBShp        ', TotSAZOrigHBShpa   , TotSAZHBShpa   , TotSAZDiffHBShpa   ,
                    '\n        HBOth        ', TotSAZOrigHBOtha   , TotSAZHBOtha   , TotSAZDiffHBOtha   ,
                    '\n        NHBW         ', TotSAZOrigNHBWa    , TotSAZNHBWa    , TotSAZDiffNHBWa    ,
                    '\n        NHBNW        ', TotSAZOrigNHBNWa   , TotSAZNHBNWa   , TotSAZDiffNHBNWa   ,
                    '\n        HBC          ', TotSAZOrigHBCa     , TotSAZHBCa     , TotSAZDiffHBCa     ,
                    '\n        TTUnique     ', TotSAZOrigTTUniquea, TotSAZTTUniquea, TotSAZDiffTTUniquea,
                    '\n',
                    '\n'
    ENDIF

    
    ;recalculate totals for adjusted purposes ----------------------------------------------------------------
    TotAdjHBOtha = TotAdjHBOtha + HBOtha[i]
    TotAdjNHBWa  = TotAdjNHBWa  + NHBWa[i]
    TotAdjNHBNWa = TotAdjNHBNWa + NHBNWa[i]
    
    
    
    
    ;balance productions and attractions =====================================================================
    if (i=ZONES)
        
        LOOP lp=1,ZONES
            
            ;balance PA --------------------------------------------------------------------------------------
            
            ;balance HBW, HBShp & HBSch A's to P's
            if (totHBWa    <>0)  HBWa[lp]     = HBWa[lp]     * totHBWp     / totHBWa
            if (totHBShpa  <>0)  HBShpa[lp]   = HBShpa[lp]   * totHBShpp   / totHBShpa
            if (totHBSchPra<>0)  HBSchPra[lp] = HBSchPra[lp] * totHBSchPrp / totHBSchPra
            if (totHBSchSca<>0)  HBSchSca[lp] = HBSchSca[lp] * totHBSchScp / totHBSchSca
            
            
            ;balance HBOth A's to P's using adjusted HBO attraction total
            if (TotAdjHBOtha<>0)  HBOtha[lp] = HBOtha[lp] * totHBOthp / TotAdjHBOtha                          ;use adjusted HBOth A total
            
            
            ;balance NHB A's to P's using original household NHB production totals & adjusted attraction totals
            if (TotAdjNHBWa <>0)  NHBWa[lp]  = NHBWa[lp]  * totHHNHBWp  / TotAdjNHBWa         ;use adjusted NHBW A total
            if (TotAdjNHBNWa<>0)  NHBNWa[lp] = NHBNWa[lp] * totHHNHBNWp / TotAdjNHBNWa        ;use adjusted NHBNW A total
            
            NHBWp[lp]  = NHBWa[lp]
            NHBNWp[lp] = NHBNWa[lp]
            
            
            ;balance IX P's to A's and XI A's to P's
            if (totIXp<>0)  IXp[lp] = IXp[lp] * totIXa / totIXp
            if (totXIa<>0)  XIa[lp] = XIa[lp] * totXIp / totXIa

            ;region-wide IX factor (custom, not in the stock TDM): applied AFTER balancing, to both
            ; ends, so it changes the number of IX trips (a factor on IX productions before this point
            ; would be scaled back to the external stations' IX total above). Raises the external
            ; stations' IX volume by the same amount. Default 1.00 (CustomGeneralParameters.block).
            IXp[lp] = IXp[lp] * @calibFac_tg_prod_IX@
            IXa[lp] = IXa[lp] * @calibFac_tg_prod_IX@

            
            ;summarize data ----------------------------------------------------------------------------------
            ;productions
            TAZ_Per_P = HBWp[lp]     +
                        HBSchPrp[lp] +
                        HBSchScp[lp] +
                        HBShpp[lp]   +
                        HBOthp[lp]   +
                        NHBWp[lp]    +
                        NHBNWp[lp]   +
                        HBCp[lp]     +
                        TTUniquep[lp]
            
            TAZ_Ext_P = IXp[lp] + 
                        XIp[lp]

            TAZ_Tot_P = TAZ_Per_P + TAZ_Ext_P

            ;attractions
            TAZ_Per_A = HBWa[lp]     +
                        HBSchPra[lp] +
                        HBSchSca[lp] +
                        HBShpa[lp]   +
                        HBOtha[lp]   +
                        NHBWa[lp]    +
                        NHBNWa[lp]   +
                        HBCa[lp]     +
                        TTUniquea[lp]
            
            TAZ_Ext_A = IXa[lp] + 
                        XIa[lp]
            
            TAZ_Tot_A = TAZ_Per_A + TAZ_Ext_A
            
            
            ;telecommute values
            lu_index = zi.4.CO_FIPS[lp] * 10000 + @DemographicYear@
            Run_Year_Co_Rate_Tel = lu_WAH_Rate(24, lu_index) * @Factor_Telecommute@
            
            lu_baseyear_index = zi.4.CO_FIPS[lp] * 10000 + @WorkAtHomeBaseYear@
            Base_Year_Co_Rate_Tel = lu_WAH_Rate(24, lu_baseyear_index)
            
            ;write PA output table ---------------------------------------------------------------------------
            RO.Z           = lp
            RO.CO_TAZID    = zi.4.CO_TAZID[lp]
            RO.CO_FIPS     = zi.4.CO_FIPS[lp]
            RO.SUBAREAID   = zi.4.SUBAREAID[lp]
            RO.AREATYPE    = zi.6.ATYPE[lp]
            
            RO.Total_P     = TAZ_Tot_P
            RO.TotPer_P    = TAZ_Per_P
            RO.TotExt_P    = TAZ_Ext_P
            
            RO.Total_A     = TAZ_Tot_A
            RO.TotPer_A    = TAZ_Per_A
            RO.TotExt_A    = TAZ_Ext_A
            
            RO.HBW_P       = HBWp[lp]
            RO.HBSchPr_P   = HBSchPrp[lp]
            RO.HBSchSc_P   = HBSchScp[lp]
            RO.HBShp_P     = HBShpp[lp]
            RO.HBOth_P     = HBOthp[lp]
            RO.NHBW_P      = NHBWp[lp]
            RO.NHBNW_P     = NHBNWp[lp]
            RO.HBC_P       = HBCp[lp]
            RO.TTUnique_P  = TTUniquep[lp]
            
            RO.HBW_A       = HBWa[lp]
            RO.HBSchPr_A   = HBSchPra[lp]
            RO.HBSchSc_A   = HBSchSca[lp]
            RO.HBShp_A     = HBShpa[lp]
            RO.HBOth_A     = HBOtha[lp]
            RO.NHBW_A      = NHBWa[lp]
            RO.NHBNW_A     = NHBNWa[lp]
            RO.HBC_A       = HBCa[lp]
            RO.TTUnique_A  = TTUniquea[lp]
            
            RO.IX_A        = IXa[lp]
            RO.XI_A        = XIa[lp]
            
            RO.IX_P        = IXp[lp]
            RO.XI_P        = XIp[lp]
            
            
            RO.TelHBW_A    = Telecom_HBWa[lp] 
            RO.TelNHBW_A   = Telecom_NHBWa[lp]
            RO.PctTelHBW   = PctTelHBW[lp]
            RO.PctTelNHBW  = PctTelNHBW[lp]
            
            RO.BYTelHBWA   = Base_Telecom_HBWa[lp] 
            RO.BYTelNHBWA  = Base_Telecom_NHBWa[lp]
            RO.BYPTelHBW   = BasePctTelHBW[lp]
            RO.BYPTelNHBW  = BasePctTelNHBW[lp]
            
            RO.FacTelHBW   = FacTelHBW[lp]
            RO.FacTelNHBW  = FacTelNHBW[lp]
            
            RO.CoPctTel    = Run_Year_Co_Rate_Tel
            RO.BYCoPctTel  = Base_Year_Co_Rate_Tel
            
            WRITE RECO=1
            WRITE RECO=2
            
            
            
            ;calculate total balanced productions and attractions --------------------------------------------
            ;production
            balHBWp      = balHBWp + HBWp[lp]
            
            balHBSchPrp  = balHBSchPrp + HBSchPrp[lp]
            balHBSchScp  = balHBSchScp + HBSchScp[lp]
            balHBShpp    = balHBShpp   + HBShpp[lp]
            balHBOthp    = balHBOthp   + HBOthp[lp]
            
            balHBOp      = balHBSchPrp +
                           balHBSchScp +
                           balHBShpp   +
                           balHBOthp 
            
            balNHBWp     = balNHBWp  + NHBWp[lp]
            balNHBNWp    = balNHBNWp + NHBNWp[lp]
            
            balNHBp      = balNHBWp +
                           balNHBNWp 
            
            balHBCp      = balHBCp + HBCp[lp]
            balTTUniquep = balTTUniquep + TTUniquep[lp]

            balSpecp     = balHBCp + balTTUniquep
            
            balPerp      = balHBWp + balHBOp + balNHBp + balSpecp
            
            balIXp       = balIXp + IXp[lp]
            balXIp       = balXIp + XIp[lp]
            
            balExtp      = balIXp +
                           balXIp 
            
            balTotp = balPerp + balExtp
            
            ;attraction
            balHBWa     = balHBWa + HBWa[lp]
            
            balHBSchPra = balHBSchPra + HBSchPra[lp]
            balHBSchSca = balHBSchSca + HBSchSca[lp]
            balHBShpa   = balHBShpa   + HBShpa[lp]
            balHBOtha   = balHBOtha   + HBOtha[lp]
            
            balHBOa     = balHBSchPra +
                          balHBSchSca +
                          balHBShpa   +
                          balHBOtha 
            
            balNHBWa    = balNHBWa  + NHBWa[lp]
            balNHBNWa   = balNHBNWa + NHBNWa[lp]
            
            balNHBa     = balNHBWa +
                          balNHBNWa 
            
            balHBCa      = balHBCa + HBCa[lp]
            balTTUniquea = balTTUniquea + TTUniquea[lp]

            balSpeca     = balHBCa + balTTUniquea
            
            balPera = balHBWa + balHBOa + balNHBa + balSpeca
            
            balIXa      = balIXa + IXa[lp]
            balXIa      = balXIa + XIa[lp]
            
            balExta     = balIXa +
                          balXIa
            
            balTota = balPera + balExta
            
            
            
            ;calcualte area totals (used to check area balance) ----------------------------------------------
            if (lp=@BoxElderRange@)
                BE_HBWp = BE_HBWp + HBWp[lp]
                BE_HBOp = BE_HBOp + HBSchPrp[lp] + HBSchScp[lp] + HBShpp[lp] + HBOthp[lp]
                BE_NHBp = BE_NHBp + NHBWp[lp] + NHBNWp[lp]
                BE_IXp  = BE_IXp  + IXp[lp]
                BE_XIp  = BE_XIp  + XIp[lp]
                
                BE_HBWa = BE_HBWa + HBWa[lp] 
                BE_HBOa = BE_HBOa + HBSchPra[lp] + HBSchSca[lp] + HBShpa[lp] + HBOtha[lp] 
                BE_NHBa = BE_NHBa + NHBWa[lp] + NHBNWa[lp] 
                BE_IXa  = BE_IXa  + IXa[lp]
                BE_XIa  = BE_XIa  + XIa[lp]
                
                BE_NHBWa = BE_NHBWa + NHBWa[lp]
                BE_Telecom_HBWa  = BE_Telecom_HBWa  + Telecom_HBWa[lp] 
                BE_Telecom_NHBWa = BE_Telecom_NHBWa + Telecom_NHBWa[lp]

            
            elseif (lp=@WeberRange@)
                WE_HBWp = WE_HBWp + HBWp[lp]
                WE_HBOp = WE_HBOp + HBSchPrp[lp] + HBSchScp[lp] + HBShpp[lp] + HBOthp[lp]
                WE_NHBp = WE_NHBp + NHBWp[lp] + NHBNWp[lp]
                WE_IXp  = WE_IXp  + IXp[lp]
                WE_XIp  = WE_XIp  + XIp[lp]
                
                WE_HBWa = WE_HBWa + HBWa[lp] 
                WE_HBOa = WE_HBOa + HBSchPra[lp] + HBSchSca[lp] + HBShpa[lp] + HBOtha[lp] 
                WE_NHBa = WE_NHBa + NHBWa[lp] + NHBNWa[lp] 
                WE_IXa  = WE_IXa  + IXa[lp]
                WE_XIa  = WE_XIa  + XIa[lp]
                
                WE_NHBWa = WE_NHBWa + NHBWa[lp]
                WE_Telecom_HBWa  = WE_Telecom_HBWa  + Telecom_HBWa[lp] 
                WE_Telecom_NHBWa = WE_Telecom_NHBWa + Telecom_NHBWa[lp]
            
            elseif (lp=@DavisRange@)
                DA_HBWp = DA_HBWp + HBWp[lp]
                DA_HBOp = DA_HBOp + HBSchPrp[lp] + HBSchScp[lp] + HBShpp[lp] + HBOthp[lp] 
                DA_NHBp = DA_NHBp + NHBWp[lp] + NHBNWp[lp]
                DA_IXp  = DA_IXp  + IXp[lp]
                DA_XIp  = DA_XIp  + XIp[lp]

                DA_HBWa = DA_HBWa + HBWa[lp]
                DA_HBOa = DA_HBOa + HBSchPra[lp] + HBSchSca[lp] + HBShpa[lp] + HBOtha[lp]
                DA_NHBa = DA_NHBa + NHBWa[lp] + NHBNWa[lp]
                DA_IXa  = DA_IXa  + IXa[lp]
                DA_XIa  = DA_XIa  + XIa[lp]
                
                DA_NHBWa = DA_NHBWa + NHBWa[lp]
                DA_Telecom_HBWa  = DA_Telecom_HBWa  + Telecom_HBWa[lp] 
                DA_Telecom_NHBWa = DA_Telecom_NHBWa + Telecom_NHBWa[lp]
            
            elseif (lp=@SLRange@)
                SL_HBWp = SL_HBWp + HBWp[lp]
                SL_HBOp = SL_HBOp + HBSchPrp[lp] + HBSchScp[lp] + HBShpp[lp] + HBOthp[lp] 
                SL_NHBp = SL_NHBp + NHBWp[lp] + NHBNWp[lp]
                SL_IXp  = SL_IXp  + IXp[lp]
                SL_XIp  = SL_XIp  + XIp[lp]

                SL_HBWa = SL_HBWa + HBWa[lp]
                SL_HBOa = SL_HBOa + HBSchPra[lp] + HBSchSca[lp] + HBShpa[lp] + HBOtha[lp]
                SL_NHBa = SL_NHBa + NHBWa[lp] + NHBNWa[lp]
                SL_IXa  = SL_IXa  + IXa[lp]
                SL_XIa  = SL_XIa  + XIa[lp]
                
                SL_NHBWa = SL_NHBWa + NHBWa[lp]
                SL_Telecom_HBWa  = SL_Telecom_HBWa  + Telecom_HBWa[lp] 
                SL_Telecom_NHBWa = SL_Telecom_NHBWa + Telecom_NHBWa[lp]
            
            elseif (lp=@UtahRange@)
                UT_HBWp = UT_HBWp + HBWp[lp]
                UT_HBOp = UT_HBOp + HBSchPrp[lp] + HBSchScp[lp] + HBShpp[lp] + HBOthp[lp] 
                UT_NHBp = UT_NHBp + NHBWp[lp] + NHBNWp[lp]
                UT_IXp  = UT_IXp  + IXp[lp]
                UT_XIp  = UT_XIp  + XIp[lp]

                UT_HBWa = UT_HBWa + HBWa[lp]
                UT_HBOa = UT_HBOa + HBSchPra[lp] + HBSchSca[lp] + HBShpa[lp] + HBOtha[lp]
                UT_NHBa = UT_NHBa + NHBWa[lp] + NHBNWa[lp]
                UT_IXa  = UT_IXa  + IXa[lp]
                UT_XIa  = UT_XIa  + XIa[lp]
                
                UT_NHBWa = UT_NHBWa + NHBWa[lp]
                UT_Telecom_HBWa  = UT_Telecom_HBWa  + Telecom_HBWa[lp] 
                UT_Telecom_NHBWa = UT_Telecom_NHBWa + Telecom_NHBWa[lp]
            endif
            
        ENDLOOP
        
        
        
        ;print final adjusted production and attraction totals to LOG file -----------------------------------
        ;calculate regional average telecommute attraction share
        AvgPctTelecom_HBWa  = totTelecom_HBWa  / balHBWa  * 100
        AvgPctTelecom_NHBWa = totTelecom_NHBWa / balNHBWa * 100
        
        
        BE_PctTelecom_HBWa  = BE_Telecom_HBWa  / BE_HBWa  * 100
        BE_PctTelecom_NHBWa = BE_Telecom_NHBWa / BE_NHBWa * 100
        
        WE_PctTelecom_HBWa  = WE_Telecom_HBWa  / WE_HBWa  * 100
        WE_PctTelecom_NHBWa = WE_Telecom_NHBWa / WE_NHBWa * 100
        
        DA_PctTelecom_HBWa  = DA_Telecom_HBWa  / DA_HBWa  * 100
        DA_PctTelecom_NHBWa = DA_Telecom_NHBWa / DA_NHBWa * 100
        
        SL_PctTelecom_HBWa  = SL_Telecom_HBWa  / SL_HBWa  * 100
        SL_PctTelecom_NHBWa = SL_Telecom_NHBWa / SL_NHBWa * 100
        
        UT_PctTelecom_HBWa  = UT_Telecom_HBWa  / UT_HBWa  * 100
        UT_PctTelecom_NHBWa = UT_Telecom_NHBWa / UT_NHBWa * 100
        
        
        PRINT FORM=12.0C FILE = '@ScenarioDir@\_Log\_LogFile.txt', 
            APPEND=T, 
            LIST=
            '\nAdjusted & Balanced Productions & Attractions',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n',
            '\n     Total           ', balPerp      ,balPera     , balPerp/balPera(10.2),
            '\n',
            '\n     Total Person    ', balPerp     , balPera     , balPerp/balPera(10.2),
            '\n         HBW         ', balHBWp     , balHBWa     , balHBWp/balHBWa(10.2),
            '\n         HBO         ', balHBOp     , balHBOa     , balHBOp/balHBOa(10.2),
            '\n             HBShp   ', balHBShpp   , balHBShpa   , balHBShpp/balHBShpa(10.2),
            '\n             HBOth   ', balHBOthp   , balHBOtha   , balHBOthp/balHBOtha(10.2),
            '\n             HBSchPr ', balHBSchPrp , balHBSchPra , balHBSchPrp/balHBSchPra(10.2),
            '\n             HBSchSc ', balHBSchScp , balHBSchSca , balHBSchScp/balHBSchSca(10.2),
            '\n         NHB         ', balNHBp     , balNHBa     , balNHBp/balNHBa(10.2),
            '\n             NHBW    ', balNHBWp    , balNHBWa    , balNHBWp/balNHBWa(10.2),
            '\n             NHBNW   ', balNHBNWp   , balNHBNWa   , balNHBNWp/balNHBNWa(10.2),
            '\n         Special Exog', balSpecp    , balSpeca    , balSpecp/balSpeca(10.2),
            '\n             HBC     ', balHBCp     , balHBCa     , balHBCp/balHBCa(10.2),
            '\n             TTUnique', balTTUniquep, balTTUniquea, balTTUniquep/balTTUniquea(10.2),
            '\n',
            '\n     Total External  ', balExtp,      balExta,     balExtp/balExta(10.2),
            '\n         IX          ', balIXp,       balIXa,      balIXp/balIXa(10.2),
            '\n         XI          ', balXIp,       balXIa,      balXIp/balXIa(10.2),
            '\n',
            '\n     Telecommute Share of HBW & NHBW Trips',
            '\n                     ', ' Telecommute', '  Attraction', ' % Telecommute',
            '\n       Region',
            '\n         HBW         ', totTelecom_HBWa ,   balHBWa ,   AvgPctTelecom_HBWa(10.1), '%',
            '\n         NHBW        ', totTelecom_NHBWa,   balNHBWa,   AvgPctTelecom_NHBWa(10.1),'%',
            '\n',               
            '\n       Box Elder',
            '\n         HBW         ', BE_Telecom_HBWa ,   BE_HBWa  ,   BE_PctTelecom_HBWa(10.1), '%',
            '\n         NHBW        ', BE_Telecom_NHBWa,   BE_NHBWa ,   BE_PctTelecom_NHBWa(10.1),'%',
            '\n',
            '\n       Weber',
            '\n         HBW         ', WE_Telecom_HBWa ,   WE_HBWa  ,   WE_PctTelecom_HBWa(10.1), '%',
            '\n         NHBW        ', WE_Telecom_NHBWa,   WE_NHBWa ,   WE_PctTelecom_NHBWa(10.1),'%',
            '\n',
            '\n       Davis',
            '\n         HBW         ', DA_Telecom_HBWa ,   DA_HBWa  ,   DA_PctTelecom_HBWa(10.1), '%',
            '\n         NHBW        ', DA_Telecom_NHBWa,   DA_NHBWa ,   DA_PctTelecom_NHBWa(10.1),'%',
            '\n',
            '\n       Salt Lake',
            '\n         HBW         ', SL_Telecom_HBWa ,   SL_HBWa  ,   SL_PctTelecom_HBWa(10.1), '%',
            '\n         NHBW        ', SL_Telecom_NHBWa,   SL_NHBWa ,   SL_PctTelecom_NHBWa(10.1),'%',
            '\n',
            '\n       Utah',
            '\n         HBW         ', UT_Telecom_HBWa ,   UT_HBWa  ,   UT_PctTelecom_HBWa(10.1), '%',
            '\n         NHBW        ', UT_Telecom_NHBWa,   UT_NHBWa ,   UT_PctTelecom_NHBWa(10.1),'%',
            '\n',
            '\n',
            '\nArea Balance (from Adjusted Totals)',
            '\n  Box Elder County (TAZ @BoxElderRange@)',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n     HBW             ', BE_HBWp, BE_HBWa, BE_HBWp/BE_HBWa(10.2), 
            '\n     HBO             ', BE_HBOp, BE_HBOa, BE_HBOp/BE_HBOa(10.2), 
            '\n     NHB             ', BE_NHBp, BE_NHBa, BE_NHBp/BE_NHBa(10.2), 
            '\n     IX              ', BE_IXp,  BE_IXa,  BE_IXp/BE_IXa(10.2),
            '\n     XI              ', BE_XIp,  BE_XIa,  BE_XIp/BE_XIa(10.2),
            '\n',
            '\n  Weber County (TAZ @WeberRange@)',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n     HBW             ', WE_HBWp, WE_HBWa, WE_HBWp/WE_HBWa(10.2), 
            '\n     HBO             ', WE_HBOp, WE_HBOa, WE_HBOp/WE_HBOa(10.2), 
            '\n     NHB             ', WE_NHBp, WE_NHBa, WE_NHBp/WE_NHBa(10.2), 
            '\n     IX              ', WE_IXp,  WE_IXa,  WE_IXp/WE_IXa(10.2),
            '\n     XI              ', WE_XIp,  WE_XIa,  WE_XIp/WE_XIa(10.2),
            '\n',
            '\n  Davis County (TAZ @DavisRange@)',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n     HBW             ', DA_HBWp, DA_HBWa, DA_HBWp/DA_HBWa(10.2), 
            '\n     HBO             ', DA_HBOp, DA_HBOa, DA_HBOp/DA_HBOa(10.2), 
            '\n     NHB             ', DA_NHBp, DA_NHBa, DA_NHBp/DA_NHBa(10.2), 
            '\n     IX              ', DA_IXp,  DA_IXa,  DA_IXp/DA_IXa(10.2),
            '\n     XI              ', DA_XIp,  DA_XIa,  DA_XIp/DA_XIa(10.2),
            '\n',
            '\n  Salt Lake County (TAZ @SLRange@)',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n     HBW             ', SL_HBWp, SL_HBWa, SL_HBWp/SL_HBWa(10.2), 
            '\n     HBO             ', SL_HBOp, SL_HBOa, SL_HBOp/SL_HBOa(10.2), 
            '\n     NHB             ', SL_NHBp, SL_NHBa, SL_NHBp/SL_NHBa(10.2), 
            '\n     IX              ', SL_IXp,  SL_IXa,  SL_IXp/SL_IXa(10.2),
            '\n     XI              ', SL_XIp,  SL_XIa,  SL_XIp/SL_XIa(10.2),
            '\n',
            '\n  Utah County (TAZ @UtahRange@)',
            '\n                     ', '  Production', '  Attraction', '   Balance P/A',
            '\n     HBW             ', UT_HBWp, UT_HBWa, UT_HBWp/UT_HBWa(10.2), 
            '\n     HBO             ', UT_HBOp, UT_HBOa, UT_HBOp/UT_HBOa(10.2), 
            '\n     NHB             ', UT_NHBp, UT_NHBa, UT_NHBp/UT_NHBa(10.2), 
            '\n     IX              ', UT_IXp,  UT_IXa,  UT_IXp/UT_IXa(10.2),
            '\n     XI              ', UT_XIp,  UT_XIa,  UT_XIp/UT_XIa(10.2),
            '\n'
        
    endif  ;z=ZONES
    
ENDRUN


RUN PGM=MATRIX MSG='0: Run Python Script to Convert pa_intial.dbf to pa_intial.csv'

    ZONES = 1
    
    ;create control input file for this Python script
    PRINT FILE = '@ScenarioDir@\_Log\py_Variables - dbf_to_csv.txt',
        LIST='#Python input file variables and paths',
            '\nModelDir_Py    = @ModelDir_Py@',
            '\nScenarioDir_Py = @ScenarioDir_Py@',
            '\nFileName       = 2_TripGen//pa_initial',
            '\n',
            '\n'
ENDRUN

;Python script: create json for transit routes
;  note using single asterix minimizes the command window when executed, double asterix executes the command window non-minimized
;  note: the 1>&2 echos the python window output to the one started by Cube
**"@ModelDir@\2_ModelScripts\_Python\py-tdm-env\python.exe" "@ModelDir@\2_ModelScripts\_Python\_dbf_to_csv.py" 1>&2


;handle python script errors
if (ReturnCode<>0)
    
    PROMPT QUESTION='Python failed to run correctly',
        ANSWER="Please check the py log file in '@ScenarioDir@\_Log' for error messages."
    
    GOTO :ONERROR
    
    ABORT
    
endif  ;ReturnCode<>0


RUN PGM=MATRIX MSG='0: Run Python Script to Convert telecommute.dbf to telecommute.csv'

    ZONES = 1
    
    ;create control input file for this Python script
    PRINT FILE = '@ScenarioDir@\_Log\py_Variables - dbf_to_csv.txt',
        LIST='#Python input file variables and paths',
            '\nModelDir_Py    = @ModelDir_Py@',
            '\nScenarioDir_Py = @ScenarioDir_Py@',
            '\nFileName       = 2_TripGen//telecommute',
            '\n',
            '\n'
ENDRUN

;Python script: create json for transit routes
;  note using single asterix minimizes the command window when executed, double asterix executes the command window non-minimized
;  note: the 1>&2 echos the python window output to the one started by Cube
**"@ModelDir@\2_ModelScripts\_Python\py-tdm-env\python.exe" "@ModelDir@\2_ModelScripts\_Python\_dbf_to_csv.py" 1>&2


;handle python script errors
if (ReturnCode<>0)
    
    PROMPT QUESTION='Python failed to run correctly',
        ANSWER="Please check the py log file in '@ScenarioDir@\_Log' for error messages."
    
    GOTO :ONERROR
    
    ABORT
    
endif  ;ReturnCode<>0


;print timestamp
RUN PGM=MATRIX

    ZONES = 1

    ScriptEndTime = currenttime()
    ScriptRunTime = ScriptEndTime - @ScriptStartTime@

    PRINT FILE='@ScenarioDir@\_Log\_RunTime.txt',
        APPEND=T,
        LIST='\n',
             '\n----------------------------------------------------------------------',
             '\nTRIP GENERATION',
             '\n    Trip Gen                           ', formatdatetime(@ScriptStartTime@, 40, 0, 'yyyy-mm-dd,  hh:nn:ss'),
                 ',  ', formatdatetime(ScriptRunTime, 40, 0, 'hhh:nn:ss')

ENDRUN




*(DEL 1_TripGen.txt)
