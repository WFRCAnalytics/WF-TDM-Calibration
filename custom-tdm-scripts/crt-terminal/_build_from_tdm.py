"""Build custom-tdm-scripts/crt-terminal/ (CRT end-of-line boarding benefit, investigation
I02-crt-terminal-boarding) from the pinned tdm/ copies, plus a driver variant. CRLF preserved.

Writes:
  04_Create_drive_access_links_CRTTerminal.s  drive-access credit at terminal lots (option B)
  05_Skim_Tran_CRTTerminal.s                  CRT skims read factor files with a terminal wait
                                              weight (option A), written at run time by
                                              write_terminal_fac.py
  ../hail-mary/__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics_CRTTerminal.s

Transit assignment (15_AsnTran.s) loads the routes 05 enumerated (ROUTEI), so it needs no copy.
Every switch defaults to stock (custom-tdm-scripts/CustomGeneralParameters.block).
Re-run after tdm_ref moves to a TDM version where 04, 05, the CRT factor files, or the driver
changed; each substitution asserts it matched exactly once."""
import re
from pathlib import Path

R = Path(__file__).resolve().parents[2]
TDM = R / "tdm"
MC = TDM / "2_ModelScripts/4_ModeChoice"
OUT = R / "custom-tdm-scripts/crt-terminal"


def rd(p):
    b = p.read_bytes().decode("utf-8")
    assert "\r\n" in b, p
    return b.replace("\r\n", "\n")


def wr(p, s):
    p.write_bytes(s.replace("\n", "\r\n").encode("utf-8"))


def sub(s, old, new):
    assert s.count(old) == 1, (s.count(old), old[:90])
    return s.replace(old, new)


# ---- checks on the factor files the switches assume ----------------------------------------
for lin in sorted((TDM / "1_Inputs/4_Transit").glob("Lin_*")):
    for name in ["FAC_8_CRT_walk.FAC", "FAC_8_CRT_walk_flag.FAC", "FAC_8_CRT_drive.FAC"]:
        fac = (lin / "PT_Parameter" / name).read_text(encoding="utf-8")
        # option A layers its line on this one, as the stock files layer XWAITCURVE
        assert re.search(r"^\s*WAITFACTOR\s*=\s*2\.0,\s*NODES=10000-89999", fac, re.M), (lin.name, name)
    drive = (lin / "PT_Parameter/FAC_8_CRT_drive.FAC").read_text(encoding="utf-8")
    # option B converts its credit (IVT minutes) to drive minutes with this weight
    assert re.search(r"^\s*RUNFACTOR\[80\]\s*=\s*2\.7\b", drive, re.M), lin.name

# ---- 04: drive-access credit at terminal lots (option B) ------------------------------------
s04 = rd(MC / "04_Create_drive_access_links.s")
start = s04.index("RUN PGM=MATRIX  MSG='Mode Choice 4: calculate commuter rail (mode 80) drive access links'")
end = s04.index("\nENDRUN\n", start) + len("\nENDRUN\n")
crt = s04[start:end]

crt = sub(crt, """          Closest_Time   = 1000,
""", """          Closest_Time   = 1000,
          Closest_RealTime = 1000,   ;CUSTOM: drive time without the terminal credit
""")
crt = sub(crt, """            SET VAL=9999, VARS=Closest_Time    ;sets all elements in array to 9999 so 0 values in array are sorted to back in the array
""", """            SET VAL=9999, VARS=Closest_Time    ;sets all elements in array to 9999 so 0 values in array are sorted to back in the array
            SET VAL=9999, VARS=Closest_RealTime   ;CUSTOM
""")
crt = sub(crt, """                    Closest_Time[PNR_recnum]   = TotalTime
""", """                    Closest_Time[PNR_recnum]   = TotalTime
                    Closest_RealTime[PNR_recnum] = TotalTime   ;CUSTOM

                    ;CUSTOM (CRT_TermDriveCredit > 0): a terminal lot is ranked and costed as if the drive
                    ;were shorter by the credit, given in CRT in-vehicle minutes and converted to drive
                    ;minutes with the drive-access weight (RUNFACTOR[80], CRT_DriveRunFactor). Its distance,
                    ;speed, and the max-time test keep the real drive time.
                    if (@CRT_TermDriveCredit@>0 & PNR_Node=@CRT_TermNodes@ & TotalTime<9999)
                        Closest_Time[PNR_recnum] = MAX(TotalTime - @CRT_TermDriveCredit@ / @CRT_DriveRunFactor@, 0.1)
                    endif
""")
crt = sub(crt, """            SORT ARRAY='+Closest_Time','+Closest_Dist','+Closest_XYDist','+Closest_PNR'
""", """            SORT ARRAY='+Closest_Time','+Closest_Dist','+Closest_XYDist','+Closest_PNR','+Closest_RealTime'   ;CUSTOM: real time sorted along
""")
crt = sub(crt, """                PNR_Time = Closest_Time[Conct_num]
""", """                PNR_Time = Closest_Time[Conct_num]           ;CUSTOM: path-building cost (credited at terminals)
                PNR_RealTime = Closest_RealTime[Conct_num]   ;CUSTOM: real drive time
""")
crt = sub(crt, """                OverNetSpeed = 60 * PNR_Dist / PNR_Time      ;in mph
""", """                OverNetSpeed = 60 * PNR_Dist / PNR_RealTime      ;in mph   CUSTOM: real time (stock PNR_Time; the same without a credit)
""")
n = crt.count("if (PNR_Time<=@Mode80_MaxTime")
assert n == 3, n
crt = crt.replace("if (PNR_Time<=@Mode80_MaxTime", "if (PNR_RealTime<=@Mode80_MaxTime")   # CUSTOM: catchment on real time
s04 = s04[:start] + crt + s04[end:]

wr(OUT / "04_Create_drive_access_links_CRTTerminal.s", """;==============================================================================
;  CUSTOM VARIANT of tdm/2_ModelScripts/4_ModeChoice/04_Create_drive_access_links.s
;  (pinned TDM copy; built by custom-tdm-scripts/crt-terminal/_build_from_tdm.py).
;  Commuter rail (mode 80) drive-access links only:
;   CRT_TermDriveCredit (default 0 = stock): CRT in-vehicle minutes credited to driving to a
;     terminal lot (CRT_TermNodes). Each zone links to its Mode80_NumCon (2) closest lots by
;     drive time; a terminal lot is ranked, and its link COST set, at the drive time less
;     CRT_TermDriveCredit / CRT_DriveRunFactor (the drive-access weight, RUNFACTOR[80] = 2.7;
;     the build checks it), at least 0.1 minute. The link's DIST and SPEED, and the
;     Mode80_MaxTime catchment test, keep the real drive time.
;  Investigation I02-crt-terminal-boarding (custom-tdm-scripts/crt-terminal/README.md).
;==============================================================================

""" + s04)

# ---- 05: CRT skims read factor files with the terminal wait weight (option A) ----------------
s05 = rd(MC / "05_Skim_Tran.s")
for kind in ["walk", "walk_flag", "drive"]:
    s05 = sub(s05, f"FILEI FACTORI[{ {'walk': 1, 'walk_flag': 2, 'drive': 3}[kind] }] = '@ModelDir@\\1_Inputs\\4_Transit\\@Mlin@PT_Parameter\\FAC_8_CRT_{kind}.FAC'",
              f"FILEI FACTORI[{ {'walk': 1, 'walk_flag': 2, 'drive': 3}[kind] }] = '@ScenarioDir@\\Temp\\4_ModeChoice\\FAC_8_CRT_{kind}.FAC'")
s05 = sub(s05, """;get start time
ScriptStartTime = currenttime()
""", """;get start time
ScriptStartTime = currenttime()


;CUSTOM (CRT_TermWaitFactor): the CRT skims' factor files, copied from the stock ones into
;Temp\\4_ModeChoice\\; with CRT_TermWaitFactor > 0 each gets one more line,
;WAITFACTOR = CRT_TermWaitFactor at the terminal stations (CRT_TermNodes), after the stock
;all-node WAITFACTOR = 2.0 (the same layering the stock files use for XWAITCURVE).
;0 = stock (the copies are unchanged).
**"@ModelDir@\\2_ModelScripts\\_Python\\py-tdm-env\\python.exe" "@ModelDir@\\..\\custom-tdm-scripts\\crt-terminal\\write_terminal_fac.py" "@ModelDir@\\1_Inputs\\4_Transit\\@Mlin@PT_Parameter" "@ScenarioDir@\\Temp\\4_ModeChoice" "@CRT_TermWaitFactor@" "@CRT_TermNodes@" 1>&2

;handle python script errors (as stock, without the PROMPT, which would wait on an unattended run)
if (ReturnCode<>0)
    GOTO :ONERROR
    ABORT
endif
""")
wr(OUT / "05_Skim_Tran_CRTTerminal.s", """;==============================================================================
;  CUSTOM VARIANT of tdm/2_ModelScripts/4_ModeChoice/05_Skim_Tran.s (pinned TDM copy; built
;  by custom-tdm-scripts/crt-terminal/_build_from_tdm.py). One difference: the walk & drive to
;  CRT skim reads its three factor files (FAC_8_CRT_walk / _walk_flag / _drive) from
;  Temp\\4_ModeChoice\\, where write_terminal_fac.py copies them first and, with
;  CRT_TermWaitFactor > 0 (default 0 = stock), adds a lower wait weight at the terminal
;  stations (CRT_TermNodes). Transit assignment (15_AsnTran.s) reuses these skims' routes.
;  Investigation I02-crt-terminal-boarding (custom-tdm-scripts/crt-terminal/README.md).
;==============================================================================

""" + s05)

# ---- driver -----------------------------------------------------------------------------------
src = R / "custom-tdm-scripts/hail-mary/__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics.s"
d = rd(src)
d = sub(d, "    READ FILE = '..\\..\\2_ModelScripts\\4_ModeChoice\\04_Create_drive_access_links.s'\n",
        "    READ FILE = '..\\..\\..\\custom-tdm-scripts\\crt-terminal\\04_Create_drive_access_links_CRTTerminal.s'\n")
d = sub(d, "    READ FILE = '..\\..\\2_ModelScripts\\4_ModeChoice\\05_Skim_Tran.s'\n",
        "    READ FILE = '..\\..\\..\\custom-tdm-scripts\\crt-terminal\\05_Skim_Tran_CRTTerminal.s'\n")
d = sub(d, "    READ FILE = '..\\..\\2_ModelScripts\\4_ModeChoice\\_TimeStamp_MC.block' ;report model step run time\n",
        """    READ FILE = '..\\..\\2_ModelScripts\\4_ModeChoice\\_TimeStamp_MC.block' ;report model step run time

    ;CUSTOM (StopAfterModeChoice=1): end the run here, after transit assignment and the mode
    ;choice reports, as a successful run (no final highway assignment, REMM, or post-processing)
    if (StopAfterModeChoice=1) GOTO ENDMODEL
""")
d = sub(d, ";  Paths below are relative to", """;   5. (this _CRTTerminal copy of __HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics.s
;      only) STEP4_04 and STEP4_05 run custom-tdm-scripts/crt-terminal/'s copies of
;      04_Create_drive_access_links.s and 05_Skim_Tran.s (CRT terminal boarding switches), and
;      with StopAfterModeChoice=1 the run ends after STEP4 (mode choice).
;  Paths below are relative to""")
wr(src.parent / "__HailMary_resumable_CountyTripGen_SplitFwySpd_NoTAZMetrics_CRTTerminal.s", d)
print("ok")
