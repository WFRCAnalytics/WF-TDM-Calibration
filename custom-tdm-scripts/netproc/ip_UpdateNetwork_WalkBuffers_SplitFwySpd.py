# CUSTOM COPY of tdm/2_ModelScripts/_Python/ip_UpdateNetwork_WalkBuffers.py (pinned TDM copy).
# Changes (search 'SPLIT'): (1) _Python/ is added to sys.path so the stock helper modules
# still import from the tdm/ submodule; (2) the shared calibFac_ff_spd_ExpwyFwy is split into
# calibFac_ff_spd_Expwy (FT 12-15) and calibFac_ff_spd_Fwy (FT 20-42), read from GlobalVars
# (written by custom-tdm-scripts/netproc/1_NetProcessor_SplitFwySpd.s).

# Description
#
# This script:
#     1. Updates Master network
#     2. Creates Scenario network
#     3. Creates Transit shapefiles
#     4. Creates Walk Buffer files
#     5. Create Intersection Density file
#     6. Innovative Mobility Zones - IMZ
#     7. Create Households/Jobs Intersection Density and Intersection Score with Decay Function file
#     8. Create Screenline Segment Lookup Table

# Date Updated: 02/25/2026 (Use pathlib and datetime)


# ============================================================================================================
# System Setup
# ============================================================================================================
print("Running Python Script: 'ip_UpdateNetwork_WalkBuffers.py'\n\n")
print("System Setup...")


# ----------------------------------------------------------------------------------------
# load local functions
# ----------------------------------------------------------------------------------------
from pathlib import Path
import sys
import traceback

# SPLIT: this script lives outside tdm/, so make the stock helper modules importable
# (repo root = two levels up from custom-tdm-scripts/netproc/)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tdm' / '2_ModelScripts' / '_Python'))

from datetime import datetime
from pathlib import Path

import _global_scripts as gs

gs.print_to_console("load local functions", 2, False)
gs.print_to_console("import global functions ('_global_scripts.py')", 3, False)


# ------------------------------------------------------------------------------
gs.print_to_console("import network processing functions ('_updatenet_scripts.py')", 3, False)
import _updatenet_scripts as us

# ----------------------------------------------------------------------------------------
# import libraries
# ----------------------------------------------------------------------------------------
# print()
# print("    load python libraries")
gs.print_to_console("load python libraries", 2, False)


# ------------------------------------------------------------------------------
# print("        import system libraries")
gs.print_to_console("import system libraries", 3, False)

# get time (in seconds)
time_begin = datetime.now()
time_begin_SysSetup = datetime.now()

# ============================================================================================================
# Debug Setup and Launch Location (LAUNCH LOCATION SHOULD BE MOVED TO ARGUMENT OF PYTHON CALL)
# ============================================================================================================
# 1. Set your Flag
debug = False  # Toggle this to False for production

# 2. Define your Logic
if debug:
    # In debug mode, runs script from the scenario directory
    dir_ScriptLaunch = Path.cwd() / "Scenarios" / "BY_2023-Test"
else:
    # In production, script runs from the current working directory
    dir_ScriptLaunch = Path.cwd()


# ------------------------------------------------------------------------------
# print("        import DBFRead")
gs.print_to_console("import DBFRead", 3, False)
from dbfread import DBF

# ------------------------------------------------------------------------------
# print("        import numpy")
gs.print_to_console("import numpy", 3, False)
import numpy as np

# ------------------------------------------------------------------------------
# print("        import Pandas")
gs.print_to_console("import Pandas", 3, False)
import pandas as pd

# ------------------------------------------------------------------------------
# print("        import pairwise_distances")
gs.print_to_console("import pairwise_distances", 3, False)
from sklearn.metrics import pairwise_distances

# ------------------------------------------------------------------------------
# print("        import GeoPandas")
gs.print_to_console("import GeoPandas", 3, False)
import geopandas as gpd

# ------------------------------------------------------------------------------
# print("        import shapely.ops")
gs.print_to_console("import shapely.ops", 3, False)
from shapely.ops import unary_union

# ----------------------------------------------------------------------------------------
# calculate elapsed time
# ----------------------------------------------------------------------------------------
time_end_SysSetup = datetime.now()

gs.print_to_console("elapsed time: " + str(time_end_SysSetup - time_begin_SysSetup), 2, False)

try:
    # ============================================================================================================
    # Identify Global Parameters
    # ============================================================================================================
    gs.print_to_console("Identify Global Parameters...", 1, False)

    # get time (in seconds)
    time_begin_GlobalParam = datetime.now()

    # ----------------------------------------------------------------------------------------
    # specify global parameters file & output files
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("specify input/output files & global parameters", 2, False)

    # ------------------------------------------------------------------------------
    gs.print_to_console("specify input & output files", 3, False)

    in_GlobalVar_txt = "py_Variables - ip_GlobalVars.txt"

    out_Log_txt = "py_LogFile - ip_UpdateNetwork_WalkBuffers.txt"

    out_Master_Link_csv = "Updated_Master_Link.csv"
    out_Master_Node_csv = "Updated_Master_Node.csv"

    out_Toll_Link_csv = "Toll_Link.csv"
    out_Toll_Node_csv = "Toll_Node.csv"

    out_Transit_Link_shp = "Transit_Link.shp"
    out_Transit_Node_shp = "Transit_Node.shp"

    out_WalkBuffer_shp = "WalkBuffer.shp"

    out_Scenario_Link_csv = "Scenario_Link_Direction.csv"
    out_report1_csv = "py_Debug - ip_duplicated-segments.csv"
    out_report2_csv = "py_Debug - ip_mismatched-segments.csv"
    out_report3_csv = "py_Debug - ip_mismatched-direction.csv"
    out_report4_csv = "py_Debug - ip_multiple-rmpgpids.csv"
    out_screenline_csv = "Screenline_Segment_Lookup.csv"

    # set buffer distance in miles
    BuffDist_local = 0.4
    BuffDist_premium = 0.4

    # set buffer distance (meters) & number of looping iteration parameters for distance by segment calculaitons
    # note: max number of looping iterations used if convergence isn't reached
    BuffDist_segments = 50
    MaxIters = 12

    # specify Intersection Density variables
    in_IntDen_StreetConHex = "StreetConnectHexagon.shp"
    StreetConHex_BaseYear = 2024

    in_IntDen_GreenPct = "GreenPct.csv"

    out_IntDensity = "IntersectionDensity"  # note: add .shp & .csv extension later

    # specify Intersection Density/Design variables
    out_DensityDesign = "taz_walk_density"

    # specify IMZ variables
    in_imz_d2d_share = "imz_d2d_share.csv"

    # set IMZ buffer distance (meters) - for capturing additional transit nodes
    buffer_crt_m = 1609.34 * 0.5
    buffer_lrt_m = 1609.34 * 0.1

    # set demand model variable
    coef_demand = 0.48208585

    # ------------------------------------------------------------------------------
    gs.print_to_console("create global variables from input file", 3, False)

    # create path to global variables input file
    # note: if running in jupyter notebooks
    #       1) uncomment 2nd line
    #       2) copy input global variables file to .ipynb location
    path_in_GlobalVar_txt = dir_ScriptLaunch / "_Log" / in_GlobalVar_txt

    if not path_in_GlobalVar_txt.exists():
        raise FileNotFoundError(f"Configuration file not found at: {path_in_GlobalVar_txt}")

    # create variables from input file global variables
    GlobalVars = gs.load_voyager_config(path_in_GlobalVar_txt)

    UsedZones = int(GlobalVars["UsedZones"])
    NetworkYear = int(GlobalVars["NetworkYear"])
    ModelDir_Py = Path(GlobalVars["ModelDir_Py"])
    ScenarioDir_Py = Path(GlobalVars["ScenarioDir_Py"])

    externalzones = GlobalVars["externalzones"]

    Og_Cor_Y = int(GlobalVars["Og_Cor_Y"])
    Og_Y = int(GlobalVars["Og_Y"])
    Og_X = int(GlobalVars["Og_X"])
    Pr_Cor_Y = int(GlobalVars["Pr_Cor_Y"])
    Pr_Y = int(GlobalVars["Pr_Y"])
    Pr_X = int(GlobalVars["Pr_X"])
    SL_Y = int(GlobalVars["SL_Y"])
    SL_X = int(GlobalVars["SL_X"])

    FT_Ramp = GlobalVars["FT_Ramp"]
    FT_Sys = GlobalVars["FT_Sys"]
    FT_GP = GlobalVars["FT_GP"]
    FT_Fwy = GlobalVars["FT_Fwy"]
    MF_FT_Ramp = GlobalVars["MF_FT_Ramp"]
    MF_FT_Sys = GlobalVars["MF_FT_Sys"]
    MF_FT_GP = GlobalVars["MF_FT_GP"]

    WalkSpeed = float(GlobalVars["WalkSpeed"])
    BikeSpeed = float(GlobalVars["BikeSpeed"])

    SpeedOverride = int(GlobalVars["SpeedOverride"])
    OneWayBump_Cap = float(GlobalVars["OneWayBump_Cap"])

    CapacityOverride = int(GlobalVars["CapacityOverride"])
    OneWayBump_Spd = float(GlobalVars["OneWayBump_Spd"])

    calibFac_ff_spd_ArtColLoc = float(GlobalVars["calibFac_ff_spd_ArtColLoc"])
    # SPLIT: separate expressway / freeway factors (replaces calibFac_ff_spd_ExpwyFwy)
    calibFac_ff_spd_Expwy = float(GlobalVars["calibFac_ff_spd_Expwy"])
    calibFac_ff_spd_Fwy = float(GlobalVars["calibFac_ff_spd_Fwy"])

    calibFac_cap_ArtColLoc = float(GlobalVars["calibFac_cap_ArtColLoc"])
    calibFac_cap_ExpwyFwy = float(GlobalVars["calibFac_cap_ExpwyFwy"])

    Run_Op_Proj = int(GlobalVars["Run_Op_Proj"])
    OpProj_Fac = float(GlobalVars["OpProj_Fac"])
    CAV_MPR = int(GlobalVars["CAV_MPR"])
    Rel_LN_Toggle = int(GlobalVars["Rel_LN_Toggle"])
    MinRampPen = float(GlobalVars["MinRampPen"])

    AddNodeFields = GlobalVars["AddNodeFields"]
    AddLinkFields = GlobalVars["AddLinkFields"]

    in_MasterLink_shp = GlobalVars["Master_Link_shp"]
    in_TAZ_shp = GlobalVars["TAZ_shp"]
    in_IMZ_shp = GlobalVars["UTA_IMZ_shp"]
    in_Toll_shp = Path(GlobalVars["TollZoneID_shp"])
    TollZnField = GlobalVars["TollZoneField"]
    in_SE_dbf = GlobalVars["SE_dbf"]
    in_Link_dbf = GlobalVars["Master_Link_dbf"]
    in_Node_dbf = GlobalVars["Master_Node_dbf"]
    in_Tran_dbf = GlobalVars["Transit_dbf"]
    in_Segs_shp = GlobalVars["Segment_dbf"].replace(".dbf", ".shp")
    in_SpdCap_csv = GlobalVars["SpeedCapLookupFile"]
    in_ScrnLne_shp = GlobalVars["Screenline_shp"]

    # specify input ranges
    UsedZones_range = range(1, UsedZones + 1)
    externalzones_range = list(
        range(int(externalzones.split("-")[0]), int(externalzones.split("-")[1]) + 1)
    )
    FT_Ramp_range = [int(FT_Ramp)]
    FT_Sys_range = list(range(int(FT_Sys.split("-")[0]), int(FT_Sys.split("-")[1]) + 1))
    FT_GP_range = list(range(int(FT_GP.split("-")[0]), int(FT_GP.split("-")[1]) + 1))
    FT_Fwy_range = list(range(int(FT_Fwy.split("-")[0]), int(FT_Fwy.split("-")[1]) + 1))
    MF_FT_Ramp_range = [int(MF_FT_Ramp)]
    MF_FT_Sys_range = list(range(int(MF_FT_Sys.split("-")[0]), int(MF_FT_Sys.split("-")[1]) + 1))
    MF_FT_GP_range = list(range(int(MF_FT_GP.split("-")[0]), int(MF_FT_GP.split("-")[1]) + 1))

    # specify remaining out file names
    out_imz_tot_csv = "IMZ_TripTotals.csv"
    out_imz_taz_csv = "_lookup_taz-to-imz.csv"

    # convert add link/node fields to list
    if AddLinkFields.strip() == ";":
        AddLinkFields_list = []
    else:
        AddLinkFields_list = [col.strip() for col in AddLinkFields.split(",") if col.strip()]

    if AddNodeFields.strip() == ";":
        AddNodeFields_list = []
    else:
        AddNodeFields_list = [col.strip() for col in AddNodeFields.split(",") if col.strip()]

    # ------------------------------------------------------------------------------
    gs.print_to_console("create output folders", 3, False)

    # create path to folders
    path_outfolder_MasterNet = ScenarioDir_Py / "0_InputProcessing" / "UpdatedMasterNet"
    path_outfolder_MasterNet_GIS = ScenarioDir_Py / "0_InputProcessing" / "UpdatedMasterNet" / "GIS"
    path_outfolder_Transit = ScenarioDir_Py / "0_InputProcessing" / "Transit"
    path_outfolder_WalkBuffer = ScenarioDir_Py / "0_InputProcessing" / "WalkBuffer"
    path_outfolder_ScenarioNet = ScenarioDir_Py / "0_InputProcessing" / "ScenarioNet"
    path_outfolder_IntDensity = ScenarioDir_Py / "0_InputProcessing" / "IntersectionDensity"
    path_outfolder_IMZ = ScenarioDir_Py / "4_ModeChoice" / "2_DetailedTripMatrices"
    path_outfolder_IMZ_Temp = ScenarioDir_Py / "Temp" / "4_ModeChoice" / "IMZ"

    path_outfolder_ScrnLne_Temp = ScenarioDir_Py / "Temp" / "5_AssignHwy"

    # create folders
    path_outfolder_MasterNet.mkdir(parents=True, exist_ok=True)
    path_outfolder_MasterNet_GIS.mkdir(parents=True, exist_ok=True)
    path_outfolder_Transit.mkdir(parents=True, exist_ok=True)
    path_outfolder_WalkBuffer.mkdir(parents=True, exist_ok=True)
    path_outfolder_ScenarioNet.mkdir(parents=True, exist_ok=True)
    path_outfolder_IntDensity.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------------------
    gs.print_to_console("open log file", 3, False)

    path_out_Log_txt = ScenarioDir_Py / "_Log" / out_Log_txt

    logFile = open(path_out_Log_txt, "w")

    # ------------------------------------------------------------------------------

    # after log file has been created, re-print previous console statements to log file
    gs.print_to_log("Running Python Script: 'ip_UpdateNetwork_WalkBuffers.py'", 0, logFile)

    gs.print_to_log("System Setup...", 1, logFile)
    gs.print_to_log("load local functions", 2, logFile)
    gs.print_to_log("import global functions ('_global_scripts.py')", 3, logFile)
    gs.print_to_log("import network processing functions ('_updatenet_scripts.py')", 3, logFile)

    gs.print_to_log("load python libraries", 2, logFile)
    gs.print_to_log("import system libraries", 3, logFile)
    gs.print_to_log("import DBFRead", 3, logFile)
    gs.print_to_log("import Pandas", 3, logFile)
    gs.print_to_log("import GeoPandas", 3, logFile)
    gs.print_to_log("import shapely.ops", 3, logFile)

    gs.print_to_log("elapsed time: " + str(time_end_SysSetup - time_begin_SysSetup), 2, logFile)

    gs.print_to_log("Identify Global Parameters...", 1, logFile)
    gs.print_to_log("specify input/output files & global parameters", 2, logFile)
    gs.print_to_log("specify input & output files", 3, logFile)
    gs.print_to_log("create global variables from input file", 3, logFile)
    gs.print_to_log("create output folders", 3, logFile)
    gs.print_to_log("open log file", 3, logFile)

    # ------------------------------------------------------------------------------
    # parameter summary
    # ------------------------------------------------------------------------------

    # print info for this section to console & log file
    gs.print_to_console("parameter summary", 2, True, logFile)
    gs.print_to_console("hard coded global parameters", 3, True, logFile)
    gs.print_to_console("BuffDist_local    = " + str(BuffDist_local) + " miles", 4, True, logFile)
    gs.print_to_console("BuffDist_premium  = " + str(BuffDist_premium) + " miles", 4, True, logFile)
    gs.print_to_console(
        "BuffDist_segments = " + str(BuffDist_segments) + " meters", 4, True, logFile
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "from '" + str(ScenarioDir_Py) + "\\_Log\\" + in_GlobalVar_txt + "'", 3, True, logFile
    )
    gs.print_to_console("global parameters", 4, True, logFile)
    gs.print_to_console("UsedZones   = " + str(UsedZones), 5, True, logFile)
    gs.print_to_console("NetworkYear   = " + str(NetworkYear), 5, True, logFile)
    gs.print_to_console("ModelDir_Py   = '" + str(ModelDir_Py) + "'", 5, True, logFile)
    gs.print_to_console("ScenarioDir_Py = '" + str(ScenarioDir_Py) + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("externalzones = '" + externalzones + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("Og_Cor_Y = '" + str(Og_Cor_Y) + "'", 5, True, logFile)
    gs.print_to_console("Og_Y = '" + str(Og_Y) + "'", 5, True, logFile)
    gs.print_to_console("Og_X = '" + str(Og_X) + "'", 5, True, logFile)
    gs.print_to_console("Pr_Cor_Y = '" + str(Pr_Cor_Y) + "'", 5, True, logFile)
    gs.print_to_console("Pr_Y = '" + str(Pr_Y) + "'", 5, True, logFile)
    gs.print_to_console("Pr_X = '" + str(Pr_X) + "'", 5, True, logFile)
    gs.print_to_console("SL_Y = '" + str(SL_Y) + "'", 5, True, logFile)
    gs.print_to_console("SL_X = '" + str(SL_X) + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("FT_Ramp = '" + FT_Ramp + "'", 5, True, logFile)
    gs.print_to_console("FT_Sys = '" + FT_Sys + "'", 5, True, logFile)
    gs.print_to_console("FT_GP = '" + FT_GP + "'", 5, True, logFile)
    gs.print_to_console("FT_Fwy = '" + FT_Fwy + "'", 5, True, logFile)
    gs.print_to_console("MF_FT_Ramp = '" + MF_FT_Ramp + "'", 5, True, logFile)
    gs.print_to_console("MF_FT_Sys = '" + MF_FT_Sys + "'", 5, True, logFile)
    gs.print_to_console("MF_FT_GP = '" + MF_FT_GP + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("WalkSpeed = '" + str(WalkSpeed) + "'", 4, True, logFile)
    gs.print_to_console("BikeSpeed = '" + str(BikeSpeed) + "'", 4, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("SpeedOverride = '" + str(SpeedOverride) + "'", 5, True, logFile)
    gs.print_to_console("OneWayBump_Cap = '" + str(OneWayBump_Cap) + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("CapacityOverride = '" + str(CapacityOverride) + "'", 5, True, logFile)
    gs.print_to_console("OneWayBump_Spd = '" + str(OneWayBump_Spd) + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("Run_Op_Proj = '" + str(Run_Op_Proj) + "'", 5, True, logFile)
    gs.print_to_console("OpProj_Fac = '" + str(OpProj_Fac) + "'", 5, True, logFile)
    gs.print_to_console("CAV_MPR = '" + str(CAV_MPR) + "'", 5, True, logFile)
    gs.print_to_console("Rel_LN_Toggle = '" + str(Rel_LN_Toggle) + "'", 5, True, logFile)
    gs.print_to_console("MinRampPen = '" + str(MinRampPen) + "'", 5, True, logFile)

    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("input files", 4, True, logFile)
    gs.print_to_console(
        "Master_Link_shp (in '"
        + str(ModelDir_Py)
        + "\\1_Inputs\\3_Highway\\') = '"
        + in_MasterLink_shp
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "TAZ_shp (in '" + str(ModelDir_Py) + "\\1_Inputs\\1_TAZ\\') = '" + in_TAZ_shp + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "UTA_IMZ_shp (in '"
        + str(ModelDir_Py)
        + "\\1_Inputs\\4_Transit\\IMZ\\') = '"
        + in_IMZ_shp
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "TollZoneID_shp (in '"
        + str(ModelDir_Py)
        + "\\1_Inputs\\3_Highway\\') = '"
        + str(in_Toll_shp)
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("    TollZoneField = '" + TollZnField + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "SE_dbf (in '" + str(ScenarioDir_Py) + "\\0_InputProcessing\\') = '" + in_SE_dbf + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "Master_Link_dbf (in '"
        + str(ScenarioDir_Py)
        + "\\Temp\\0_InputProcessing\\') = '"
        + in_Link_dbf
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console(
        "Master_Node_dbf (in '"
        + str(ScenarioDir_Py)
        + "\\Temp\\0_InputProcessing\\') = '"
        + in_Node_dbf
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console(
        "Transit_dbf     (in '"
        + str(ScenarioDir_Py)
        + "\\Temp\\0_InputProcessing\\') = '"
        + in_Tran_dbf
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console(
        "SpdCap_csv      (in ModelDir_Py + '1_Inputs\6_Segments\\') = '" + str(in_Segs_shp) + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console(
        "Segs_shp        (in ModelDir_Py + '1_Inputs\0_GlobalData\0_SpeedCap\\') = '"
        + str(in_SpdCap_csv)
        + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console(
        "ScrnLneShp      (in ModelDir_Py + '1_Inputs\6_Segments\\Screenlines\\') = '"
        + str(in_ScrnLne_shp)
        + "'",
        5,
        True,
        logFile,
    )

    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("output files", 3, True, logFile)
    gs.print_to_console("in '" + str(ScenarioDir_Py) + "\\_Log'", 4, True, logFile)
    gs.print_to_console("out_Log_txt     = '" + out_Log_txt + "'", 5, True, logFile)
    gs.print_to_console("out_report1_csv = '_debug\\" + out_report1_csv + "'", 5, True, logFile)
    gs.print_to_console("out_report2_csv = '_debug\\" + out_report2_csv + "'", 5, True, logFile)
    gs.print_to_console("out_report3_csv = '_debug\\" + out_report3_csv + "'", 5, True, logFile)
    gs.print_to_console("out_report4_csv = '_debug\\" + out_report4_csv + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("in '" + str(ScenarioDir_Py) + "\\0_InputProcessing'", 4, True, logFile)
    gs.print_to_console(
        "out_Transit_Link_shp = 'Transit\\" + out_Transit_Link_shp + "'", 5, True, logFile
    )
    gs.print_to_console(
        "out_Transit_Node_shp = 'Transit\\" + out_Transit_Node_shp + "'", 5, True, logFile
    )
    gs.print_to_console(
        "out_WalkBuffer_shp   = 'WalkBuffer\\" + out_WalkBuffer_shp + "'", 5, True, logFile
    )
    gs.print_to_console("out_imz_tot_csv = '" + out_imz_tot_csv + "'", 5, True, logFile)
    gs.print_to_console("out_imz_taz_csv = '" + out_imz_taz_csv + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "in '" + str(ScenarioDir_Py) + "\\Temp\\0_InputProcessing'", 4, True, logFile
    )
    gs.print_to_console("out_Master_Link_csv   = '" + out_Master_Link_csv + "'", 5, True, logFile)
    gs.print_to_console("out_Master_Node_csv   = '" + out_Master_Node_csv + "'", 5, True, logFile)
    gs.print_to_console("out_Toll_Link_csv     = '" + out_Toll_Link_csv + "'", 5, True, logFile)
    gs.print_to_console("out_Toll_Node_csv     = '" + out_Toll_Node_csv + "'", 5, True, logFile)
    gs.print_to_console("out_Scenario_Link_csv = '" + out_Scenario_Link_csv + "'", 5, True, logFile)

    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("intersection density", 3, True, logFile)
    gs.print_to_console("in '1_Inputs\\3_Highway\\_Intersection Density\\'", 4, True, logFile)
    gs.print_to_console(
        "in_IntDen_StreetConHex = '" + in_IntDen_StreetConHex + "'", 5, True, logFile
    )
    gs.print_to_console(
        "    StreetConHex_BaseYear = " + str(StreetConHex_BaseYear), 5, True, logFile
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("in_IntDen_GreenPct = '" + in_IntDen_GreenPct + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("in '" + str(ScenarioDir_Py) + "\\0_InputProcessing\\'", 4, True, logFile)
    gs.print_to_console("out_IntDensity = '" + out_IntDensity + "'", 5, True, logFile)

    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("density and design with decay function", 3, True, logFile)
    gs.print_to_console(
        "in '" + str(ScenarioDir_Py) + "\\0_InputProcessing\\IntersectionDensity\\'",
        4,
        True,
        logFile,
    )
    gs.print_to_console("in_IntDensity = '" + out_IntDensity + "'", 5, True, logFile)
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "TAZ_shp (in '" + str(ModelDir_Py) + "\\1_Inputs\\1_TAZ\\') = '" + in_TAZ_shp + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "SE_dbf (in '" + str(ScenarioDir_Py) + "\\0_InputProcessing\\') = '" + in_SE_dbf + "'",
        5,
        True,
        logFile,
    )
    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console(
        "in '" + str(ScenarioDir_Py) + "\\0_InputProcessing\\IntersectionDensity\\'",
        4,
        True,
        logFile,
    )
    gs.print_to_console("out_IntDensity = '" + out_DensityDesign + "'", 5, True, logFile)

    gs.print_to_console("", 0, True, logFile)
    gs.print_to_console("screenline segment lookup", 3, True, logFile)
    gs.print_to_console("in '" + str(ScenarioDir_Py) + "Temp\\5_AssignHwy'", 4, True, logFile)
    gs.print_to_console("out_screenline_csv = '" + out_screenline_csv + "'", 5, True, logFile)

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_GlobalParam = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_GlobalParam - time_begin_GlobalParam), 2, True, logFile
    )

    # ============================================================================================================
    # Read in Data
    # ============================================================================================================
    gs.print_to_console("Read in Data...", 1, True, logFile)

    # get time (in seconds)
    time_begin_ReadData = datetime.now()

    # ----------------------------------------------------------------------------------------
    # read input files
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("read input files into GeoDataFrames", 2, True, logFile)

    # ------------------------------------------------------------------------------
    # set paths
    path_in_MasterLink_shp = ModelDir_Py / "1_Inputs" / "3_Highway" / in_MasterLink_shp
    path_in_TAZ_shp = ModelDir_Py / "1_Inputs" / "1_TAZ" / in_TAZ_shp
    path_in_IMZ_shp = ModelDir_Py / "1_Inputs" / "4_Transit" / "IMZ" / in_IMZ_shp
    path_in_Toll_shp = ModelDir_Py / "1_Inputs" / "3_Highway" / in_Toll_shp
    path_in_Segs_shp = ModelDir_Py / "1_Inputs" / "6_Segment" / in_Segs_shp
    path_in_SpdCap_csv = ModelDir_Py / "1_Inputs" / "0_GlobalData" / "0_SpeedCap" / in_SpdCap_csv
    path_in_Cav2_csv = (
        ModelDir_Py / "1_Inputs" / "0_GlobalData" / "0_SpeedCap" / "CAV CapFac by MPR - 2 Lanes.csv"
    )
    path_in_Cav3_csv = (
        ModelDir_Py
        / "1_Inputs"
        / "0_GlobalData"
        / "0_SpeedCap"
        / "CAV CapFac by MPR - 3p Lanes.csv"
    )
    path_in_Urb_dbf = ScenarioDir_Py / "0_InputProcessing" / "Urbanization.dbf"
    path_in_SE_dbf = ScenarioDir_Py / "0_InputProcessing" / in_SE_dbf

    path_in_Link_dbf = ScenarioDir_Py / "Temp" / "0_InputProcessing" / in_Link_dbf
    path_in_Node_dbf = ScenarioDir_Py / "Temp" / "0_InputProcessing" / in_Node_dbf
    path_in_Tran_dbf = ScenarioDir_Py / "Temp" / "0_InputProcessing" / in_Tran_dbf

    path_in_IntDen_GreenPct = (
        ModelDir_Py / "1_Inputs" / "3_Highway" / "_Intersection Density" / in_IntDen_GreenPct
    )
    path_in_IntDen_StreetConHex = (
        ModelDir_Py / "1_Inputs" / "3_Highway" / "_Intersection Density" / in_IntDen_StreetConHex
    )

    path_in_imz_d2d_share = (
        ModelDir_Py / "1_Inputs" / "0_GlobalData" / "4_ModeChoice" / in_imz_d2d_share
    )

    path_in_scrnlne_shp = ModelDir_Py / "1_Inputs" / "6_Segment" / "Screenlines" / in_ScrnLne_shp

    # read in TAZ shapefile
    gs.print_to_console(path_in_TAZ_shp, 3, True, logFile)
    gdf_TAZ = gpd.read_file(path_in_TAZ_shp)

    # read in UTA IMZ shapefile
    gs.print_to_console(path_in_IMZ_shp, 3, True, logFile)
    gdf_UTA_IMZ = gpd.read_file(path_in_IMZ_shp)

    # read in toll zone shapefile
    gs.print_to_console(path_in_Toll_shp, 3, True, logFile)
    gdf_Toll = gpd.read_file(path_in_Toll_shp)

    # read in Greenspace % file
    gs.print_to_console(path_in_IntDen_GreenPct, 3, True, logFile)
    df_GreenPct = pd.read_csv(path_in_IntDen_GreenPct)

    # read in Street Connectivity Hexagon shapefile
    gs.print_to_console(path_in_IntDen_StreetConHex, 3, True, logFile)
    gdf_StreetConHex = gpd.read_file(path_in_IntDen_StreetConHex)

    # read in segment shapefile
    gs.print_to_console(path_in_Segs_shp, 3, True, logFile)
    gdf_Segments = gpd.read_file(path_in_Segs_shp)

    # read in Speed Capacity File
    gs.print_to_console(path_in_SpdCap_csv, 3, True, logFile)
    df_SpdCap = pd.read_csv(path_in_SpdCap_csv)

    # read in CAV Capacity Factor for 2 lanes
    gs.print_to_console(path_in_Cav2_csv, 3, True, logFile)
    df_Cav2 = pd.read_csv(path_in_Cav2_csv)

    # read in CAV Capacity Factor for 3p lanes
    gs.print_to_console(path_in_Cav3_csv, 3, True, logFile)
    df_Cav3 = pd.read_csv(path_in_Cav3_csv)

    # read in Urbanization file
    gs.print_to_console(path_in_Urb_dbf, 3, True, logFile)
    df_Urb = pd.DataFrame(iter(DBF(path_in_Urb_dbf)))

    # read in SE file
    gs.print_to_console(path_in_SE_dbf, 3, True, logFile)
    df_SE = pd.DataFrame(iter(DBF(path_in_SE_dbf)))

    # read in transit line shapefile
    # note: use DBFRead to convert dbf input file to pandas DataFrame
    gs.print_to_console(path_in_Tran_dbf, 3, True, logFile)
    df_TransitLinks = pd.DataFrame(iter(DBF(path_in_Tran_dbf)))

    # read in imz door-to-door csv file
    gs.print_to_console(path_in_imz_d2d_share, 3, True, logFile)
    df_d2d_share = pd.read_csv(path_in_imz_d2d_share)

    # read in screenline shpfile
    gs.print_to_console(path_in_scrnlne_shp, 3, True, logFile)
    gdf_Screenlines = gpd.read_file(path_in_scrnlne_shp)

    # ----------------------------------------------------------------------------------------
    # Read in Node & Merge Link Geometry to Link DBF
    # ----------------------------------------------------------------------------------------
    gs.print_to_console(path_in_Node_dbf, 3, True, logFile)
    gs.print_to_console(path_in_Link_dbf, 3, True, logFile)
    gdf_Master_link, gdf_Master_node, my_warning = us.build_network_geometry(
        path_link_dbf=path_in_Link_dbf,
        path_link_shp=path_in_MasterLink_shp,
        path_node_dbf=path_in_Node_dbf,
        return_nodes=True,
    )

    # If the string isn't empty, print it
    if my_warning:
        gs.print_to_console(my_warning, 1, True, logFile)

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_ReadData = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_ReadData - time_begin_ReadData), 2, True, logFile
    )

    # ============================================================================================================
    # Update Master Net
    # ============================================================================================================
    gs.print_to_console("Update Master Net...", 1, True, logFile)

    # get time (in seconds)
    time_begin_MasterNet = datetime.now()

    # ----------------------------------------------------------------------------------------
    # update Master links
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("update Master links", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("update TAZID field", 3, True, logFile)

    # ------------------------------------------------
    gs.print_to_console("calculate link midpoint", 4, True, logFile)

    # reset link geometry to midpoint
    gdf_Master_link_mid = gdf_Master_link.copy()

    gdf_Master_link_mid = gdf_Master_link_mid.set_geometry(gdf_Master_link_mid.geometry.centroid)

    # ------------------------------------------------
    gs.print_to_console("join TAZ to link midpoint", 4, True, logFile)

    # spatial join Master Net link midpoints & TAZ
    gdf_Master_link_mid_joinTAZ = gpd.sjoin_nearest(
        gdf_Master_link_mid, gdf_TAZ, distance_col="nearest_dist"
    )

    # ------------------------------------------------
    gs.print_to_console("drop duplicate records", 4, True, logFile)

    # drop duplicates where TAZ are equidistant from the link midpoint by keeping the first occurence
    gdf_Master_link_mid_joinTAZ_unique = gdf_Master_link_mid_joinTAZ.drop_duplicates(
        subset=["A", "B"], keep="first", ignore_index=True
    )

    # ------------------------------------------------
    gs.print_to_console("set TAZID for centroid connectors", 4, True, logFile)

    # set TAZID to be A or B node number if A or B value is <= UsedZones, otherwise use joined TAZID
    #   note: calls 'calcTAZID_Link' function
    gdf_Master_link_mid_joinTAZ_unique_TAZID = gdf_Master_link_mid_joinTAZ_unique.copy()

    gdf_Master_link_mid_joinTAZ_unique_TAZID["TAZID_left"] = (
        gdf_Master_link_mid_joinTAZ_unique_TAZID.apply(
            lambda row: us.calcTAZID_Link(row["TAZID_right"], row["A"], row["B"], UsedZones), axis=1
        )
    )

    # ------------------------------------------------
    gs.print_to_console("update TAZID field", 4, True, logFile)

    # select columns to include in table join
    df_Master_link_mid_joinTAZ_unique_TAZID = gdf_Master_link_mid_joinTAZ_unique_TAZID[
        ["A", "B", "TAZID_left"]
    ]

    # merge updated TAZID field to Master Net link gdf
    gdf_Master_link_joinTAZID = pd.DataFrame.merge(
        gdf_Master_link,
        df_Master_link_mid_joinTAZ_unique_TAZID,
        how="left",
        on=["A", "B"],
    )

    # update TAZID field
    gdf_Master_link_joinTAZID["TAZID"] = gdf_Master_link_joinTAZID["TAZID_left"]
    gdf_Master_link_joinTAZID["TAZID"] = gdf_Master_link_joinTAZID["TAZID"].fillna(0)

    # drop joined TAZID field
    gdf_Master_link_TAZID = gdf_Master_link_joinTAZID.copy()

    gdf_Master_link_TAZID = gdf_Master_link_TAZID.drop(columns="TAZID_left")

    # ------------------------------------------------------------------------------
    gs.print_to_console("update distance field (in miles)", 3, True, logFile)

    # update link distance field
    gdf_Master_link_TAZID_dist = gdf_Master_link_TAZID.copy()

    gdf_Master_link_TAZID_dist["DISTANCE"] = gdf_Master_link_TAZID_dist.geometry.length / 1609.34

    # ------------------------------------------------------------------------------
    gs.print_to_console("add network direction field", 3, True, logFile)

    # add direction
    gdf_Master_link_TAZID_dist_dir = gdf_Master_link_TAZID_dist.copy()

    gdf_Master_link_TAZID_dist_dir["NET_DIR"] = gdf_Master_link_TAZID_dist_dir["geometry"].apply(
        us.determine_link_direction
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("add FT_GROUP field", 3, True, logFile)

    # copy gdf
    gdf_Master_link_TAZID_dist_dir_FTGROUP = gdf_Master_link_TAZID_dist_dir.copy()

    # set FT_GROUP selection criteria
    # condition to select centroid connectors
    select_FTGROUP_centcon = (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"] == 1) & ~(
        (gdf_Master_link_TAZID_dist_dir_FTGROUP["A"] > 9999)
        & (gdf_Master_link_TAZID_dist_dir_FTGROUP["B"] > 9999)
    )

    # condition to select arterial types
    select_FTGROUP_arterial = (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(2, 5)) | (
        gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(10, 19)
    )

    # condition to select local roads
    select_FTGROUP_local = gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(6, 8)

    # condition to select freeway types
    select_FTGROUP_freeway = (
        (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(21, 27))
        | (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(31, 38))
        | (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"] == 40)
    )

    # condition to select ramps
    select_FTGROUP_ramp = (
        (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"] == 20)
        | (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(28, 30))
        | (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"].between(41, 42))
    )

    # condition to select managed lane access link
    select_FTGROUP_manaccess = gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"] == 39

    # condition to select transit only links
    select_FTGROUP_transit = (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"] >= 50) | (
        (gdf_Master_link_TAZID_dist_dir_FTGROUP["FT"] == 1)
        & (gdf_Master_link_TAZID_dist_dir_FTGROUP["A"] > 9999)
        & (gdf_Master_link_TAZID_dist_dir_FTGROUP["B"] > 9999)
    )

    # populate FT_GROUP field
    # set a default value
    gdf_Master_link_TAZID_dist_dir_FTGROUP["FT_GROUP"] = "Unknown"

    # update for centroid connectors records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_centcon, "FT_GROUP"] = (
        "Centroid Connector"
    )

    # update for arterial records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_arterial, "FT_GROUP"] = "Arterial"

    # update for local records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_local, "FT_GROUP"] = (
        "Local or Unpaved"
    )

    # update for freeway records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_freeway, "FT_GROUP"] = "Freeway"

    # update for ramp records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_ramp, "FT_GROUP"] = "Ramp"

    # update for managed lane access link records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_manaccess, "FT_GROUP"] = (
        "Managed Lane Access Link"
    )

    # update for transit only records
    gdf_Master_link_TAZID_dist_dir_FTGROUP.loc[select_FTGROUP_transit, "FT_GROUP"] = "Bus-Rail Link"

    # ------------------------------------------------------------------------------
    gs.print_to_console("add TAZ fields", 3, True, logFile)

    # add TAZ shapefile fields
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields = gdf_Master_link_TAZID_dist_dir_FTGROUP.copy()

    df_TAZfields_forlinks = pd.DataFrame(
        gdf_TAZ[
            [
                "TAZID",
                "CO_IDX",
                "CO_TAZID",
                "SUBAREAID",
                "CO_FIPS",
                "CO_NAME",
                "CITY_FIPS",
                "CITY_UGRC",
                "CITY_NAME",
                "DISTSUPER",
                "DSUP_NAME",
                "DISTLRG",
                "DLRG_NAME",
                "DISTMED",
                "DMED_NAME",
                "DISTSML",
                "DSML_NAME",
                "PLANAREA",
                "CITYGRP",
                "REMM",
                "CBD",
            ]
        ]
    )

    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields = pd.merge(
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields,
        df_TAZfields_forlinks,
        on="TAZID",
        how="left",
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate external field", 3, True, logFile)

    # initialize df
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields.copy()
    )

    # calculate EXTERNAL field
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext["EXTERNAL"] = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext.apply(
            lambda row: (
                1 if row["A"] in externalzones_range or row["B"] in externalzones_range else 0
            ),
            axis=1,
        )
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate oneway field", 3, True, logFile)

    # initialize df
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext.copy()
    )

    # reverse A and B nodes to prepe for calculating oneway links
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy_reverse = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy.copy()
    )
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy_reverse = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy_reverse.rename(
            columns={"A": "B", "B": "A", "LANES": "LANES_R"}
        )
    )
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy_reverse = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy_reverse[["A", "B", "LANES_R"]]
    )

    # calculate oneway
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy = pd.merge(
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy,
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy_reverse,
        on=["A", "B"],
        how="left",
    )
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy["ONEWAY"] = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy.apply(
            lambda row: (
                1 if row["LANES"] > 0 and (pd.isna(row["LANES_R"]) or row["LANES_R"] == 0) else 2
            ),
            axis=1,
        )
    )

    # drop unneeded columns
    gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy = (
        gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy.drop(columns={"LANES_R"})
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("create final gdf & output csv", 3, True, logFile)

    # create final updated Master link gdf
    gdf_Master_link_final = gdf_Master_link_TAZID_dist_dir_FTGROUP_TAZfields_Ext_1wy.copy()

    # sort data
    gdf_Master_link_final = gdf_Master_link_final.sort_values(
        by=["A", "B"], ascending=[True, True], ignore_index=True
    )

    # move geometry column to end
    move_to_end = "geometry"
    cols = [col for col in gdf_Master_link_final.columns if col != move_to_end] + [move_to_end]
    gdf_Master_link_final = gdf_Master_link_final[cols]

    # write to csv file
    path_out_Master_Link_tmp_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Master_link.csv"
    )

    gdf_Master_link_final.to_csv(path_out_Master_Link_tmp_csv, index=False)

    # create final link DataFrame & add ';' to first field name
    df_Master_link_UpdatedFields = gdf_Master_link_final[
        ["A", "B", "DISTANCE", "LINKID", "TAZID", "EXTERNAL", "ONEWAY", "SUBAREAID"]
    ].rename(columns={"A": ";A"})

    # write to csv file
    path_out_Master_Link_csv = ScenarioDir_Py / "Temp" / "0_InputProcessing" / out_Master_Link_csv

    df_Master_link_UpdatedFields.to_csv(path_out_Master_Link_csv, index=False)

    # ----------------------------------------------------------------------------------------
    # update Master nodes
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("update Master nodes", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("update TAZID field", 3, True, logFile)

    # ------------------------------------------------
    gs.print_to_console("join TAZ to nodes", 4, True, logFile)

    # spatial join Master Net nodes & TAZ
    gdf_Master_node_joinTAZ = gpd.sjoin_nearest(
        gdf_Master_node, gdf_TAZ, distance_col="nearest_dist"
    )

    # ------------------------------------------------
    gs.print_to_console("drop duplicate records", 4, True, logFile)

    # drop duplicates where TAZ are equidistant from the node by keeping the first occurence
    gdf_Master_node_joinTAZ_unique = gdf_Master_node_joinTAZ.drop_duplicates(
        subset="N", keep="first", ignore_index=True
    )

    # ------------------------------------------------
    gs.print_to_console("set TAZID for centroids", 4, True, logFile)

    # set TAZID to be node number if N value is <= UsedZones, otherwise use joined TAZID
    #   note: calls 'calcTAZID_Node' function
    gdf_Master_node_joinTAZ_unique_TAZID = gdf_Master_node_joinTAZ_unique.copy()

    gdf_Master_node_joinTAZ_unique_TAZID["TAZID_left"] = gdf_Master_node_joinTAZ_unique_TAZID.apply(
        lambda row: us.calcTAZID_Node(row["TAZID_right"], row["N"], UsedZones), axis=1
    )

    # ------------------------------------------------
    gs.print_to_console("update TAZID field", 4, True, logFile)

    # select columns to include in table-join
    df_Master_node_joinTAZ_unique_TAZID = gdf_Master_node_joinTAZ_unique_TAZID[["N", "TAZID_left"]]

    # merge updated TAZID field to Master Net node gdf
    gdf_Master_node_joinTAZID = pd.DataFrame.merge(
        gdf_Master_node, df_Master_node_joinTAZ_unique_TAZID, how="left", left_on="N", right_on="N"
    )

    # update TAZID field
    gdf_Master_node_joinTAZID["TAZID"] = gdf_Master_node_joinTAZID["TAZID_left"]
    gdf_Master_node_joinTAZID["TAZID"] = gdf_Master_node_joinTAZID["TAZID"].fillna(0)

    # drop joined TAZID field
    gdf_Master_node_TAZID = gdf_Master_node_joinTAZID.copy()

    gdf_Master_node_TAZID = gdf_Master_node_TAZID.drop(columns="TAZID_left")

    # ------------------------------------------------------------------------------
    gs.print_to_console("add TAZ fields", 3, True, logFile)

    # add TAZ shapefile fields
    gdf_Master_node_TAZID_TAZfields = gdf_Master_node_TAZID.copy()

    # select TAZ fields to add to nodes
    df_TAZfields_fornodes = pd.DataFrame(
        gdf_TAZ[
            [
                "TAZID",
                "CO_IDX",
                "CO_TAZID",
                "SUBAREAID",
                "CO_FIPS",
                "CO_NAME",
                "CITY_FIPS",
                "CITY_UGRC",
                "CITY_NAME",
                "DISTSUPER",
                "DSUP_NAME",
                "DISTLRG",
                "DLRG_NAME",
                "DISTMED",
                "DMED_NAME",
                "DISTSML",
                "DSML_NAME",
                "PLANAREA",
                "CITYGRP",
                "REMM",
                "CBD",
                "TERMTIME",
                "PRKCSTPERM",
                "PRKCSTTEMP",
                "DEVACRES",
                "WALK100",
                "ECOEDPASS",
                "FREEFARE",
            ]
        ]
    )

    gdf_Master_node_TAZID_TAZfields = pd.merge(
        gdf_Master_node_TAZID_TAZfields, df_TAZfields_fornodes, on="TAZID", how="left"
    )

    # recalculate DEVACRES, WALK100, ECOEDPASS, FREEFARE to 0 if not on TAZ centroids
    gdf_Master_node_TAZID_TAZfields.loc[
        gdf_Master_node_TAZID_TAZfields["N"] > UsedZones, "DEVACRES"
    ] = 0
    gdf_Master_node_TAZID_TAZfields.loc[
        gdf_Master_node_TAZID_TAZfields["N"] > UsedZones, "WALK100"
    ] = 0
    gdf_Master_node_TAZID_TAZfields.loc[
        gdf_Master_node_TAZID_TAZfields["N"] > UsedZones, "ECOEDPASS"
    ] = 0
    gdf_Master_node_TAZID_TAZfields.loc[
        gdf_Master_node_TAZID_TAZfields["N"] > UsedZones, "FREEFARE"
    ] = 0

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate external field", 3, True, logFile)

    # initialize df
    gdf_Master_node_TAZID_TAZfields_Ext = gdf_Master_node_TAZID_TAZfields.copy()

    # calculate external
    gdf_Master_node_TAZID_TAZfields_Ext["EXTERNAL"] = gdf_Master_node_TAZID_TAZfields_Ext.apply(
        lambda row: 1 if row["N"] in externalzones_range else 0, axis=1
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("update Master node data & create output csv", 3, True, logFile)

    # create final updated Master node gdf
    gdf_Master_node_final = gdf_Master_node_TAZID_TAZfields_Ext.copy()

    # sort data
    gdf_Master_node_final = gdf_Master_node_final.sort_values(
        by="N", ascending=True, ignore_index=True
    )

    # move geometry column to end
    move_to_end = "geometry"
    cols = [col for col in gdf_Master_node_final.columns if col != move_to_end] + [move_to_end]
    gdf_Master_node_final = gdf_Master_node_final[cols]

    # write to csv file
    path_out_node_tmp_csv = ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Master_node.csv"

    gdf_Master_node_final.to_csv(path_out_node_tmp_csv, index=False)

    # create final DataFrame & add ';' to first field name
    df_Master_node_UpdatedFields = gdf_Master_node_final[
        ["N", "X", "Y", "TAZID", "EXTERNAL", "SUBAREAID"]
    ].rename(columns={"N": ";N"})

    # write to csv file
    path_out_node_csv = ScenarioDir_Py / "Temp" / "0_InputProcessing" / out_Master_Node_csv

    df_Master_node_UpdatedFields.to_csv(path_out_node_csv, index=False)

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_MasterNet = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_MasterNet - time_begin_MasterNet), 2, True, logFile
    )

    # ============================================================================================================
    # Create Scenario Network
    # ============================================================================================================
    gs.print_to_console("Create Scenario Network...", 1, True, logFile)

    # get time (in seconds)
    time_begin_ScenarioNet = datetime.now()

    # ----------------------------------------------------------------------------------------
    # extract Scenario Net from Master Net
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("extract Scenario Net from Master Net", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("create initial Scenario links", 3, True, logFile)

    # create initial Scenario links
    # note: Scenario links include bus-rail (transit only) links
    gdf_Scenario_link = gdf_Master_link_final.copy()

    gdf_Scenario_link = gdf_Scenario_link[
        (gdf_Scenario_link["LANES"] > 0) | (gdf_Scenario_link["FT"] >= 50)
    ].sort_values(by=["A", "B"], ascending=[True, True], ignore_index=True)

    # update SEGID field
    gdf_Scenario_link["SGX"] = gdf_Scenario_link["SGX"].fillna("")
    gdf_Scenario_link.loc[gdf_Scenario_link["SGX"].str.len() > 0, "SEGID"] = gdf_Scenario_link[
        "SGX"
    ]

    # ------------------------------------------------------------------------------
    gs.print_to_console("create initial Scenario nodes", 3, True, logFile)

    # create initial Scenario nodes
    # note: set() automatically handles uniqueness
    gdf_Scenario_node = gdf_Master_node_final.copy()

    ds_A_unique_set = set(gdf_Scenario_link["A"])
    ds_B_unique_set = set(gdf_Scenario_link["B"])

    # note: this used to be intersection, but would filter out nodes needed for scenario network
    unique_AB = ds_A_unique_set.union(ds_B_unique_set)

    # ensure all taz centroids exist
    node_range = set(unique_AB).union(set(UsedZones_range))

    gdf_Scenario_node = gdf_Scenario_node[gdf_Scenario_node["N"].isin(node_range)]

    # ----------------------------------------------------------------------------------------
    # update Scenario links - Part 1
    # ----------------------------------------------------------------------------------------
    # (there are 2 parts to creating scenario links because some attributes need node attributes to calculate)
    gs.print_to_console("update Scenario links - part 1", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("update direction based on SEGID", 3, True, logFile)

    # ------------------------------------------------
    gs.print_to_console("process Segment shapefile", 4, True, logFile)

    # ````````````````````````````
    gs.print_to_console("initialize segment GeoDataFrame", 5, True, logFile)

    # initialize segment gdf
    gdf_Segments_ini = gdf_Segments.copy()

    gdf_Segments_ini = gdf_Segments_ini[["SEGID", "DIRECTION", "BMP", "EMP", "geometry"]].rename(
        columns={"SEGID": "SEG_SEGID", "DIRECTION": "SEG_DIR"}
    )

    # ````````````````````````````
    gs.print_to_console("buffer segments", 5, True, logFile)

    # create a buffer around the segments
    #   note: buffer distance already in meters
    gdf_Segments_ini_buf = gdf_Segments_ini.copy()

    gdf_Segments_ini_buf = gdf_Segments_ini_buf[["SEG_SEGID", "SEG_DIR", "geometry"]]

    gdf_Segments_ini_buf["geometry"] = gdf_Segments_ini_buf.buffer(
        distance=BuffDist_segments, cap_style="flat"
    )

    # ````````````````````````````
    gs.print_to_console("separate buffer by direction", 5, True, logFile)

    # separate buffer by dirction
    gdf_Segments_ini_buf_NS = gdf_Segments_ini_buf.copy()
    gdf_Segments_ini_buf_EW = gdf_Segments_ini_buf.copy()

    gdf_Segments_ini_buf_NS = gdf_Segments_ini_buf_NS[gdf_Segments_ini_buf_NS["SEG_DIR"] == "NB/SB"]
    gdf_Segments_ini_buf_EW = gdf_Segments_ini_buf_EW[gdf_Segments_ini_buf_EW["SEG_DIR"] == "EB/WB"]

    # ------------------------------------------------
    gs.print_to_console("initialize Scenario link data", 4, True, logFile)

    # copy gdf
    gdf_Scenario_link_ini = gdf_Scenario_link.copy()

    # set FTTYPE selection criteria
    # condition to select freeway links
    select_FTTYPE_freeway = gdf_Scenario_link_ini["FT_GROUP"] == "Freeway"

    # condition to select non-freeway links
    select_FTTYPE_nonfwy = (
        (gdf_Scenario_link_ini["FT_GROUP"] == "Arterial")
        | (gdf_Scenario_link_ini["FT_GROUP"] == "Local or Unpaved")
        | (gdf_Scenario_link_ini["FT_GROUP"] == "Bus-Rail Link")
    )

    # populate FTTYPE field
    # set default value
    gdf_Scenario_link_ini["FTTYPE"] = "Other"

    # update for freeway records
    gdf_Scenario_link_ini.loc[select_FTTYPE_freeway, "FTTYPE"] = "Freeway"

    # update for non-freeway records
    gdf_Scenario_link_ini.loc[select_FTTYPE_nonfwy, "FTTYPE"] = "Non-Freeway"

    # select fields
    gdf_Scenario_link_ini = gdf_Scenario_link_ini[
        ["A", "B", "LINKID", "SEGID", "NET_DIR", "FT", "FTTYPE", "PLANAREA", "geometry"]
    ].rename(columns={"SEGID": "NET_SEGID"})

    # ------------------------------------------------
    gs.print_to_console("separate links by FTTYPE & direction", 4, True, logFile)

    # copy Scenario link initialized gdf
    gdf_Scenario_link_ini_fwy_NS = gdf_Scenario_link_ini.copy()
    gdf_Scenario_link_ini_fwy_EW = gdf_Scenario_link_ini.copy()

    gdf_Scenario_link_ini_nfw = gdf_Scenario_link_ini.copy()
    gdf_Scenario_link_ini_nfw_NS = gdf_Scenario_link_ini.copy()
    gdf_Scenario_link_ini_nfw_EW = gdf_Scenario_link_ini.copy()

    gdf_Scenario_link_ini_oth = gdf_Scenario_link_ini.copy()

    # filter Scenario link gdf - freeway
    gdf_Scenario_link_ini_fwy_NS = gdf_Scenario_link_ini_fwy_NS[
        (gdf_Scenario_link_ini_fwy_NS["FTTYPE"] == "Freeway")
        & (gdf_Scenario_link_ini_fwy_NS["NET_DIR"].isin(["NB", "SB"]))
    ]

    gdf_Scenario_link_ini_fwy_EW = gdf_Scenario_link_ini_fwy_EW[
        (gdf_Scenario_link_ini_fwy_EW["FTTYPE"] == "Freeway")
        & (gdf_Scenario_link_ini_fwy_EW["NET_DIR"].isin(["EB", "WB"]))
    ]

    # filter Scenario link gdf - non-freeway
    gdf_Scenario_link_ini_nfw = gdf_Scenario_link_ini_nfw[
        (gdf_Scenario_link_ini_nfw["FTTYPE"] == "Non-Freeway")
    ]

    gdf_Scenario_link_ini_nfw_NS = gdf_Scenario_link_ini_nfw_NS[
        (gdf_Scenario_link_ini_nfw_NS["FTTYPE"] == "Non-Freeway")
        & (gdf_Scenario_link_ini_nfw_NS["NET_DIR"].isin(["NB", "SB"]))
    ]

    gdf_Scenario_link_ini_nfw_EW = gdf_Scenario_link_ini_nfw_EW[
        (gdf_Scenario_link_ini_nfw_EW["FTTYPE"] == "Non-Freeway")
        & (gdf_Scenario_link_ini_nfw_EW["NET_DIR"].isin(["EB", "WB"]))
    ]

    # filter Scenario link gdf - all other links
    gdf_Scenario_link_ini_oth = gdf_Scenario_link_ini_oth[
        (gdf_Scenario_link_ini_oth["FTTYPE"] == "Other")
    ]

    # ------------------------------------------------
    gs.print_to_console("merge freeway links & segment buffer", 4, True, logFile)

    # calculate segid from segment buffer using function
    path_out_report1_csv = ScenarioDir_Py / "_Log" / "_debug" / out_report1_csv

    gdf_ns_freeways_joined = us.get_segid_from_buffer(
        gdf_Scenario_link_ini_fwy_NS,
        gdf_Segments_ini_buf_NS,
        gdf_Segments_ini,
        "Freeway",
        True,
        path_out_report1_csv,
    )
    gdf_ew_freeways_joined = us.get_segid_from_buffer(
        gdf_Scenario_link_ini_fwy_EW,
        gdf_Segments_ini_buf_EW,
        gdf_Segments_ini,
        "Freeway",
        False,
        path_out_report1_csv,
    )

    # concatenate N/S and E/W datasets
    gdf_freeway_links_pro = pd.concat(
        [gdf_ns_freeways_joined, gdf_ew_freeways_joined], ignore_index=True
    )

    # merge original segment attributes onto merge freeway dataset
    df_Segments = pd.DataFrame(gdf_Segments_ini).drop(columns={"geometry"})

    gdf_freeway_links_pro = gdf_freeway_links_pro.merge(
        df_Segments, left_on="SEGID", right_on="SEG_SEGID", how="left"
    )

    # calculate temporary direction field as a mix of segment direction and network direction
    gdf_freeway_links_pro["DIRECTION"] = gdf_freeway_links_pro.apply(
        lambda row: row["SEG_DIR"] if pd.notna(row["SEG_DIR"]) else row["NET_DIR"], axis=1
    )

    # print report
    gdf_freeway_links_report = gdf_freeway_links_pro[
        ["PLANAREA", "LINKID", "FTTYPE", "FT", "NET_SEGID", "SEG_SEGID"]
    ]

    # drop columns
    gdf_freeway_links_final = gdf_freeway_links_pro.drop(columns={"SEG_SEGID", "NET_SEGID"})

    # ------------------------------------------------
    gs.print_to_console("merge non-freeway links & segment buffer", 4, True, logFile)

    # get segid from buffer for non-freeway links (for reporting purposes)
    gdf_ns_nonfreeway_joined = us.get_segid_from_buffer(
        gdf_Scenario_link_ini_nfw_NS,
        gdf_Segments_ini_buf_NS,
        gdf_Segments_ini,
        "Arterial",
        False,
        path_out_report1_csv,
    )
    gdf_ew_nonfreeway_joined = us.get_segid_from_buffer(
        gdf_Scenario_link_ini_nfw_EW,
        gdf_Segments_ini_buf_EW,
        gdf_Segments_ini,
        "Arterial",
        False,
        path_out_report1_csv,
    )

    # get final attributes for non-freeway links
    gdf_nonfreeway_links_final = gdf_Scenario_link_ini_nfw.merge(
        df_Segments, left_on="NET_SEGID", right_on="SEG_SEGID", how="left"
    )

    # calculate temporary direction field as a mix of segment direction and network direction
    gdf_nonfreeway_links_final["DIRECTION"] = gdf_nonfreeway_links_final.apply(
        lambda row: row["SEG_DIR"] if pd.notna(row["SEG_DIR"]) else row["NET_DIR"], axis=1
    )

    # determine SEGID column to be used in processing
    gdf_nonfreeway_links_final = gdf_nonfreeway_links_final.rename(
        columns={"NET_SEGID": "SEGID"}
    ).drop(columns={"SEG_SEGID"})

    # ------------------------------------------------
    gs.print_to_console("concatenate freeway and non-freeway links", 4, True, logFile)

    # concatenate freeway and non-freeway links
    gdf_links_w_segids = pd.concat(
        [gdf_freeway_links_final, gdf_nonfreeway_links_final], ignore_index=True
    )

    # ------------------------------------------------
    gs.print_to_console("report mismatched SEGIDs", 4, True, logFile)

    # join nonfreeway variables that underwent joining with segment buffer
    gdf_nonfreeway_links_report = pd.concat(
        [gdf_ns_nonfreeway_joined, gdf_ew_nonfreeway_joined], ignore_index=True
    )

    # merge original segment attributes onto merge freeway dataset
    gdf_nonfreeway_links_report = gdf_nonfreeway_links_report.merge(
        df_Segments, left_on="SEGID", right_on="SEG_SEGID", how="left"
    )

    # calculate temporary direction field as a mix of segment direction and network direction
    gdf_nonfreeway_links_report["DIRECTION"] = gdf_nonfreeway_links_report.apply(
        lambda row: row["SEG_DIR"] if pd.notna(row["SEG_DIR"]) else row["NET_DIR"], axis=1
    )

    # drop unneeded columns
    gdf_nonfreeway_links_report = gdf_nonfreeway_links_report[
        ["PLANAREA", "LINKID", "FTTYPE", "FT", "NET_SEGID", "SEG_SEGID"]
    ]

    # join reporting variables
    report_links = pd.concat(
        [gdf_freeway_links_report, gdf_nonfreeway_links_report], ignore_index=True
    )

    # generate report in scenario directory
    path_out_report2_csv = ScenarioDir_Py / "_Log" / "_debug" / out_report2_csv
    us.make_mismatch_report(report_links, path_out_report2_csv)

    # ------------------------------------------------
    gs.print_to_console("update link based on Segment direction", 4, True, logFile)

    # ````````````````````````````
    gs.print_to_console("compute link direction based on Segment direction", 5, True, logFile)

    # update direction based on Segment direction
    gdf_direction = gdf_links_w_segids.copy()
    gdf_direction["DIRECTION"] = gdf_direction.apply(us.update_direction, axis=1)

    # ````````````````````````````
    gs.print_to_console("determine missing direction", 5, True, logFile)

    # get smaller dataframe to make it easier to work with
    df_direction = pd.DataFrame(gdf_direction)[
        ["PLANAREA", "A", "B", "LINKID", "FTTYPE", "FT", "SEGID", "NET_DIR", "SEG_DIR", "DIRECTION"]
    ]

    # set initial looping variables
    df_direction["DIRECTION2"] = df_direction["DIRECTION"]
    previous_na_count = (
        df_direction["DIRECTION"].isna().sum()
    )  # Initial count of NaNs in the starting column
    last_col = "DIRECTION"

    # loop through, using the fill_directions function, to determine missing directions; loop until functions stops improving answers or it hits 12 iterations
    for i in range(2, MaxIters + 2):
        current_col = f"DIRECTION{i}"
        next_col = f"DIRECTION{i + 1}"

        # Apply the fill_directions function and create the next column
        df_direction[next_col] = df_direction[current_col]
        df_direction = df_direction.groupby("SEGID", group_keys=False).apply(
            lambda g: us.fill_directions(g, next_col, current_col)
        )

        # Check if the number of NaNs in the new column matches the previous column
        current_na_count = df_direction[next_col].isna().sum()
        if current_na_count == previous_na_count:
            break

        previous_na_count = current_na_count  # Update the previous NA count
        last_col = next_col  # Update the last column

    # ````````````````````````````
    gs.print_to_console("drop intermediate columns & rename", 5, True, logFile)

    # drop intermediate columns & rename
    columns_to_drop = [f"DIRECTION{j}" for j in range(2, i + 2)] + ["DIRECTION"]
    if last_col in columns_to_drop:
        columns_to_drop.remove(last_col)
    df_direction.drop(columns=columns_to_drop, inplace=True)
    df_direction.rename(columns={last_col: "DIRECTION_FINAL"}, inplace=True)

    # ````````````````````````````
    gs.print_to_console("fill na values with link direction", 5, True, logFile)

    # fill last remaining na values with link direction (later print report of these values)
    df_direction_final = df_direction.copy()
    df_direction_final["DIRECTION_FINAL"] = df_direction_final["DIRECTION_FINAL"].fillna(
        df_direction_final["NET_DIR"]
    )
    df_direction_final = df_direction_final[["LINKID", "DIRECTION_FINAL"]]

    # ````````````````````````````
    gs.print_to_console("create final gdf with updated direction", 5, True, logFile)

    # create final geodataframe with updated DIRECTION field
    gdf_links_w_direction = gdf_links_w_segids.merge(df_direction_final, on="LINKID", how="left")
    gdf_links_w_direction["DIRECTION"] = gdf_links_w_direction["DIRECTION_FINAL"].fillna(
        gdf_links_w_direction["DIRECTION"]
    )
    gdf_links_w_direction["DIRECTION"] = gdf_links_w_direction["DIRECTION"].fillna(
        gdf_links_w_direction["NET_DIR"]
    )

    # ````````````````````````````
    gs.print_to_console("update Scenario link", 5, True, logFile)

    # merge updated DIRECTION to Scenario links
    df_links_w_direction = gdf_links_w_direction[["LINKID", "DIRECTION"]]
    gdf_Scenario_link_dir = gdf_Scenario_link.merge(df_links_w_direction, on="LINKID", how="left")
    gdf_Scenario_link_dir["DIRECTION"] = gdf_Scenario_link_dir["DIRECTION"].fillna(
        gdf_Scenario_link_dir["NET_DIR"]
    )

    # save final output to temp folder (DO THIS LATER ON NOW)
    # path_out_Scenario_Link_csv = os.path.join(ModelDir_Py, ScenarioDir_Py,"Temp\\0_InputProcessing", out_Scenario_Link_csv)
    # df_links_w_direction = pd.DataFrame(gdf_links_w_direction).drop(columns={'geometry'})
    # df_links_w_direction.to_csv(path_out_Scenario_Link_csv, index=False)

    # ------------------------------------------------
    gs.print_to_console("report mismatched direction", 4, True, logFile)

    # Filter rows where 'DIRECTION_FINAL' is empty (NaN)
    missing_direction_df = df_direction[df_direction["DIRECTION_FINAL"].isna()]

    # Create a report with the desired columns and add the 'NOTES' column
    report_df = missing_direction_df[["PLANAREA", "LINKID", "FTTYPE", "SEGID"]].copy()
    report_df["NOTES"] = (
        "Network Alightment Error; mismatch between segment direction and link direction"
    )

    # Save the report to a CSV file
    path_out_report3_csv = ScenarioDir_Py / "_Log" / "_debug" / out_report3_csv
    report_df.to_csv(path_out_report3_csv, index=False)

    # ------------------------------------------------------------------------------
    gs.print_to_console("update Toll Zone ID", 3, True, logFile)

    # ------------------------------------------------
    gs.print_to_console("select eligible Toll links", 4, True, logFile)

    # create toll link gdf
    gdf_Toll_link = gdf_Scenario_link_dir.copy()

    sel_TollLinks = (gdf_Toll_link["FT"] >= 20) & (gdf_Toll_link["FT"] <= 42)

    gdf_Toll_link = gdf_Toll_link[sel_TollLinks]

    # ------------------------------------------------
    gs.print_to_console("update Toll Zone ID field", 4, True, logFile)

    # ````````````````````````````
    gs.print_to_console("calculate toll link midpoint", 5, True, logFile)

    # reset link geometry to midpoint
    gdf_Toll_link_mid = gdf_Toll_link.copy()

    gdf_Toll_link_mid = gdf_Toll_link_mid.set_geometry(gdf_Toll_link_mid.geometry.centroid)

    # ````````````````````````````
    gs.print_to_console("join link midpoints & Toll Zone shapefile", 5, True, logFile)

    # spatial join toll link midpoints & Toll Zone shapefile
    gdf_Toll_link_mid_joinToll = gpd.sjoin(
        gdf_Toll_link_mid, gdf_Toll, how="left", predicate="within"
    )

    # ``````````````````````````
    gs.print_to_console("drop duplicate records", 5, True, logFile)

    # drop duplicates
    gdf_Toll_link_mid_joinToll_unique = gdf_Toll_link_mid_joinToll.drop_duplicates(
        subset="LINKID", keep="first", ignore_index=True
    )

    # ````````````````````````````
    gs.print_to_console("update HOT_ZONEID field", 5, True, logFile)

    # update HOT_ZONEID field
    gdf_Toll_link_mid_joinToll_unique_TollID = gdf_Toll_link_mid_joinToll_unique.copy()

    gdf_Toll_link_mid_joinToll_unique_TollID["HOT_ZONEID"] = (
        gdf_Toll_link_mid_joinToll_unique_TollID[TollZnField]
    )

    # select columns to include in table join
    df_Toll_link_mid_joinToll_unique_TollID = gdf_Toll_link_mid_joinToll_unique_TollID[
        ["LINKID", "HOT_ZONEID"]
    ].rename(columns={"HOT_ZONEID": "HOT_ZONEID_updated"})

    # merge updated TAZID field to Master Net link gdf
    gdf_Scenario_link_dir_toll = pd.DataFrame.merge(
        gdf_Scenario_link_dir,
        df_Toll_link_mid_joinToll_unique_TollID,
        how="left",
        left_on="LINKID",
        right_on="LINKID",
    )

    # update HOT_ZONEID field
    # gdf_Scenario_link_dir_toll['HOT_ZONEID'] = 0
    gdf_Scenario_link_dir_toll["HOT_ZONEID"] = gdf_Scenario_link_dir_toll["HOT_ZONEID_updated"]
    gdf_Scenario_link_dir_toll["HOT_ZONEID"] = gdf_Scenario_link_dir_toll["HOT_ZONEID"].fillna(0)

    # drop joined HOT_ZONEID field
    gdf_Scenario_link_dir_toll = gdf_Scenario_link_dir_toll.drop(columns="HOT_ZONEID_updated")

    # ------------------------------------------------
    gs.print_to_console("create toll zone link csv", 4, True, logFile)

    # create final DataFrame & add ';' to first field name
    df_Toll_link_final = gdf_Toll_link_mid_joinToll_unique_TollID[["A", "B", "HOT_ZONEID"]].rename(
        columns={"A": ";A"}
    )

    # sort data
    df_Toll_link_final = df_Toll_link_final.sort_values(
        by=[";A", "B"], ascending=[True, True], ignore_index=True
    )

    # write out csv file
    path_out_Toll_Link_csv = ScenarioDir_Py / "Temp" / "0_InputProcessing" / out_Toll_Link_csv

    df_Toll_link_final.to_csv(path_out_Toll_Link_csv, index=False)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate additional attributes", 3, True, logFile)

    # ------------------------------------------------
    gs.print_to_console("calculate ANGLE, IB_OB, and PKDIRPRD", 4, True, logFile)

    # ````````````````````````````
    gs.print_to_console("calculate ANGLE", 5, True, logFile)

    # initialize dataframe
    gdf_Scenario_link_dir_toll_ib = gdf_Scenario_link_dir_toll.copy()

    # calculate ANGLE
    #   note: angle is measured in degrees based on the start of the link
    #         datum starts EB
    #         East=0 or 360, North=90, West=180, South=270
    gdf_Scenario_link_dir_toll_ib["ANGLE"] = gdf_Scenario_link_dir_toll_ib["geometry"].apply(
        us.determine_angle
    )

    # ````````````````````````````
    gs.print_to_console("calculate IB_OB", 5, True, logFile)

    # calculate x and y cooridnate for each A node using the geometry field
    gdf_Scenario_link_dir_toll_ib["A_X"] = gdf_Scenario_link_dir_toll_ib["geometry"].apply(
        lambda geom: geom.coords[0][0]
    )
    gdf_Scenario_link_dir_toll_ib["A_Y"] = gdf_Scenario_link_dir_toll_ib["geometry"].apply(
        lambda geom: geom.coords[0][1]
    )

    # set OB as the default IB_OB value
    gdf_Scenario_link_dir_toll_ib["IB_OB"] = "OB"

    # use Ogden travel shed to calculate IB_OB
    ogden_condition = gdf_Scenario_link_dir_toll_ib["A_Y"] > Og_Cor_Y
    gdf_Scenario_link_dir_toll_ib.loc[
        ogden_condition
        & (
            (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "NB")
            & (gdf_Scenario_link_dir_toll_ib["A_Y"] < Og_Y)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "SB")
            & (gdf_Scenario_link_dir_toll_ib["A_Y"] > Og_Y)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "EB")
            & (gdf_Scenario_link_dir_toll_ib["A_X"] < Og_X)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "WB")
            & (gdf_Scenario_link_dir_toll_ib["A_X"] > Og_X)
        ),
        "IB_OB",
    ] = "IB"

    # use Provo travel shed to calculate IB_OB
    provo_condition = gdf_Scenario_link_dir_toll_ib["A_Y"] < Pr_Cor_Y
    gdf_Scenario_link_dir_toll_ib.loc[
        provo_condition
        & (
            (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "NB")
            & (gdf_Scenario_link_dir_toll_ib["A_Y"] < Pr_Y)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "SB")
            & (gdf_Scenario_link_dir_toll_ib["A_Y"] > Pr_Y)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "EB")
            & (gdf_Scenario_link_dir_toll_ib["A_X"] < Pr_X)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "WB")
            & (gdf_Scenario_link_dir_toll_ib["A_X"] > Pr_X)
        ),
        "IB_OB",
    ] = "IB"

    # use Salt Lake City travel shed to calculate IB_OB
    gdf_Scenario_link_dir_toll_ib.loc[
        ~ogden_condition
        & ~provo_condition
        & (
            (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "NB")
            & (gdf_Scenario_link_dir_toll_ib["A_Y"] < SL_Y)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "SB")
            & (gdf_Scenario_link_dir_toll_ib["A_Y"] > SL_Y)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "EB")
            & (gdf_Scenario_link_dir_toll_ib["A_X"] < SL_X)
            | (gdf_Scenario_link_dir_toll_ib["DIRECTION"] == "WB")
            & (gdf_Scenario_link_dir_toll_ib["A_X"] > SL_X)
        ),
        "IB_OB",
    ] = "IB"

    # drop intermediate columns
    gdf_Scenario_link_dir_toll_ib.drop(["A_X", "A_Y"], axis=1, inplace=True)

    # ````````````````````````````
    gs.print_to_console("calculate PKDIRPRD", 5, True, logFile)

    # calculate PkDirPrd using IB_OB
    gdf_Scenario_link_dir_toll_ib["PKDIRPRD"] = gdf_Scenario_link_dir_toll_ib["IB_OB"].apply(
        lambda ib_ob: 1 if ib_ob == "IB" else 3
    )

    # ------------------------------------------------
    gs.print_to_console("assign attributes from urbanization file", 4, True, logFile)

    # initialization urbanization df with important fields
    df_Urb_short = df_Urb[["Z", "URBANVAL", "ATYPE", "TERMTIME"]]
    df_Urb_short = df_Urb_short.rename(columns={"ATYPE": "AREATYPE"})

    # initialize dataframe
    gdf_Scenario_link_dir_toll_ib_urb = gdf_Scenario_link_dir_toll_ib.copy()

    # merge urbanization file for URBANVAL and AREATYPE
    gdf_Scenario_link_dir_toll_ib_urb = gdf_Scenario_link_dir_toll_ib_urb.merge(
        df_Urb_short, left_on="TAZID", right_on="Z", how="left"
    )
    gdf_Scenario_link_dir_toll_ib_urb.loc[
        gdf_Scenario_link_dir_toll_ib_urb["TAZID"] > UsedZones, ["URBANVAL", "AREATYPE"]
    ] = pd.NA
    gdf_Scenario_link_dir_toll_ib_urb = gdf_Scenario_link_dir_toll_ib_urb.drop(columns={"Z"})

    # calculate for external zones range
    gdf_Scenario_link_dir_toll_ib_urb.loc[
        (
            gdf_Scenario_link_dir_toll_ib_urb["A"].isin(externalzones_range)
            | gdf_Scenario_link_dir_toll_ib_urb["B"].isin(externalzones_range)
        ),
        ["URBANVAL"],
    ] = 0
    gdf_Scenario_link_dir_toll_ib_urb.loc[
        (
            gdf_Scenario_link_dir_toll_ib_urb["A"].isin(externalzones_range)
            | gdf_Scenario_link_dir_toll_ib_urb["B"].isin(externalzones_range)
        ),
        ["AREATYPE"],
    ] = 1

    # calculate ATYPENAME
    AREATYPE_TO_NAME = {1: "Rural", 2: "Transition", 3: "Suburban", 4: "Urban", 5: "CBD-like"}
    gdf_Scenario_link_dir_toll_ib_urb["ATYPENAME"] = (
        gdf_Scenario_link_dir_toll_ib_urb["AREATYPE"].map(AREATYPE_TO_NAME).fillna("na")
    )

    # calculate ATYPEGRP
    atypegrp_conditions = [
        gdf_Scenario_link_dir_toll_ib_urb["AREATYPE"].between(1, 2),  # AREATYPE in the range 1-2
        gdf_Scenario_link_dir_toll_ib_urb["AREATYPE"].between(3, 5),  # AREATYPE in the range 3-5
    ]
    atypegrp_choices = ["Rural", "Urban"]
    gdf_Scenario_link_dir_toll_ib_urb["ATYPEGRP"] = np.select(
        atypegrp_conditions, atypegrp_choices, default="na"
    )

    # ------------------------------------------------
    gs.print_to_console("calculate FTCLASS and LANE_MILE", 4, True, logFile)

    # calculate FTCLASS
    gdf_Scenario_link_dir_toll_ib_urb_FT = gdf_Scenario_link_dir_toll_ib_urb.copy()
    gdf_Scenario_link_dir_toll_ib_urb_FT["FTCLASS"] = gdf_Scenario_link_dir_toll_ib_urb_FT[
        "FT"
    ].apply(us.assign_ftclass)

    # calculate LANE_MILE
    gdf_Scenario_link_dir_toll_ib_urb_FT["LANE_MILE"] = round(
        gdf_Scenario_link_dir_toll_ib_urb_FT["LANES"]
        * gdf_Scenario_link_dir_toll_ib_urb_FT["DISTANCE"],
        2,
    )

    # ------------------------------------------------
    gs.print_to_console("calculate freeflow speed and time values", 4, True, logFile)

    # initialize dataframe
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff = gdf_Scenario_link_dir_toll_ib_urb_FT.copy()

    # prepare speed-cap file for looking up freeflow speed
    df_Spd_short = df_SpdCap[[";FT", "SPDAT1", "SPDAT2", "SPDAT3", "SPDAT4", "SPDAT5"]].rename(
        columns={";FT": "FT"}
    )
    ftSpd_long = pd.melt(df_Spd_short, id_vars=["FT"], var_name="AREATYPE", value_name="FF_SPD")
    ftSpd_long["AREATYPE"] = ftSpd_long["AREATYPE"].str.extract(r"(\d+)").astype(int)

    # merge ff_spd onto df
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff = pd.merge(
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff, ftSpd_long, on=["FT", "AREATYPE"], how="left"
    )

    # calculate final free flow speed by applying the following adjustments for certain cases
    #   1. Adjust for calibration factor on select functional types (FT 2-7)
    #   1b. Adjust for calibration factor on expressways/freeways (FT 12-15, 20-42)
    #   2. Adjust for speed factor
    #   3. Adjust for one-way arterials
    #   4. Adjust for grade-separated managed lanes
    #   5. Override calculate value if 'SpeedOverride' toggle is turned on
    #   6. Round to 2 decimals

    # ````````````````````````````
    # 1. calibration factor (FT 2-7: principal/minor arterials, collectors, locals)
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FT"].between(2, 7), "FF_SPD"
    ] *= calibFac_ff_spd_ArtColLoc

    # 1b. SPLIT: calibration factors, separate for FT 12-15 (expressways) and
    #     FT 20-42 (freeways, managed motorways, and ramps)
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FT"].between(12, 15), "FF_SPD"
    ] *= calibFac_ff_spd_Expwy
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FT"].between(20, 42), "FF_SPD"
    ] *= calibFac_ff_spd_Fwy

    # ````````````````````````````
    # 2. speed factor
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["SFAC"] > 0, "FF_SPD"
    ] = (
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_SPD"]
        * gdf_Scenario_link_dir_toll_ib_urb_FT_ff["SFAC"]
    )

    # ````````````````````````````
    # 3. one-way arterials
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
        (gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FT"].between(2, 7))
        & (gdf_Scenario_link_dir_toll_ib_urb_FT_ff["ONEWAY"] == 1),
        "FF_SPD",
    ] *= OneWayBump_Spd

    # ````````````````````````````
    # 4. grade-separated managed lanes
    #    note: assume speed is 20% higher than regular arterial speed
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
        (gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FT"].between(2, 19))
        & (gdf_Scenario_link_dir_toll_ib_urb_FT_ff["REL_LN"].between(21, 29)),
        "FF_SPD",
    ] *= 1.20

    # ````````````````````````````
    # 5. speed override
    if SpeedOverride == 1:
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff.loc[
            gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_SPD_OV"] > 0, "FF_SPD"
        ] = gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_SPD_OV"]

    # ````````````````````````````
    # 6. round
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_SPD"] = round(
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_SPD"], 2
    )

    # calculate freeflow time using distance and ff_spd
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_TIME"] = (
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff.apply(
            lambda row: (row["DISTANCE"] / row["FF_SPD"]) * 60 if row["FF_SPD"] > 0 else -99, axis=1
        )
    )
    gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_TIME"] = round(
        gdf_Scenario_link_dir_toll_ib_urb_FT_ff["FF_TIME"], 4
    )

    # ------------------------------------------------
    gs.print_to_console("calculate capacity CAP1HR1LN", 4, True, logFile)

    # initialize dataframe
    gdf_Scenario_link_cap = gdf_Scenario_link_dir_toll_ib_urb_FT_ff.copy()

    # prepare speed-cap file for looking up capaicty
    df_Cap_short = df_SpdCap[
        [";FT", "CAPLN1", "CAPLN2", "CAPLN3", "CAPLN4", "CAPLN5", "CAPLN6", "CAPLN7"]
    ].rename(columns={";FT": "FT"})
    ftCapLn_long = pd.melt(
        df_Cap_short, id_vars=["FT"], var_name="lanescap", value_name="CAP1HR1LN"
    )
    ftCapLn_long["lanescap"] = ftCapLn_long["lanescap"].str.extract(r"(\d+)").astype(int)
    ftCapLn_long

    # merge to get cap1hr1ln
    gdf_Scenario_link_cap["lanescap"] = gdf_Scenario_link_cap["LANES"].apply(
        lambda x: x if 1 <= x <= 7 else 7
    )
    gdf_Scenario_link_cap = gdf_Scenario_link_cap.merge(
        ftCapLn_long, on=["FT", "lanescap"], how="left"
    )

    # calculate final capacity by applying following adjustments
    #   1. Adjust for calibration factor on select functional types (FT 2-7)
    #   1b. Adjust for calibration factor on expressways/freeways (FT 12-15, 20-42)
    #   2. Adjust by area type
    #   3. Adjust by capacity factor
    #   4. Adjust for oneway-arterials
    #   5. Adjust for operational projects
    #   6. Adjust for CAVs
    #   7. Override calculated value if 'CapacityOverride' toggle is turned on
    #   8. Round

    # ````````````````````````````
    # 1. calibration factor (FT 2-7: principal/minor arterials, collectors, locals)
    gdf_Scenario_link_cap.loc[gdf_Scenario_link_cap["FT"].between(2, 7), "CAP1HR1LN"] *= (
        calibFac_cap_ArtColLoc
    )

    # 1b. calibration factor (FT 12-15: expressways; FT 20-42: freeways,
    #     managed motorways, and ramps -- share one factor)
    gdf_Scenario_link_cap.loc[
        gdf_Scenario_link_cap["FT"].between(12, 15) | gdf_Scenario_link_cap["FT"].between(20, 42),
        "CAP1HR1LN",
    ] *= calibFac_cap_ExpwyFwy

    # ````````````````````````````
    # 2. area type
    gdf_Scenario_link_cap.loc[gdf_Scenario_link_cap["FT"].between(2, 7), "CAP1HR1LN"] *= (
        gdf_Scenario_link_cap["AREATYPE"]
        .map({1: 1.10, 2: 1.05, 3: 1.00, 4: 0.95, 5: 0.90})
        .fillna(1)
    )

    # ````````````````````````````
    # 3. capacity factor
    gdf_Scenario_link_cap.loc[gdf_Scenario_link_cap["CFAC"] > 0, "CAP1HR1LN"] *= (
        gdf_Scenario_link_cap["CFAC"]
    )

    # ````````````````````````````
    # 4. oneway-arterials
    #    note: assume capacity is 10% higher than regular arterial capacity
    gdf_Scenario_link_cap.loc[
        ((gdf_Scenario_link_cap["FT"].between(2, 6)) & (gdf_Scenario_link_cap["ONEWAY"] == 1)),
        "CAP1HR1LN",
    ] *= OneWayBump_Cap

    # ````````````````````````````
    # 5. operational projects
    if Run_Op_Proj == 1:
        gdf_Scenario_link_cap.loc[gdf_Scenario_link_cap["OP_PROJ"] > 0, "CAP1HR1LN"] *= OpProj_Fac

    gdf_Scenario_link_cap = gdf_Scenario_link_cap.drop(columns={"lanescap"})

    # ````````````````````````````
    # 6. cav adjustments

    # reorganize cav2 adjustment factor dataframe
    df_Cav2.columns = [df_Cav2.columns[0]] + [f"MPR_{i}" for i in range(len(df_Cav2.columns) - 1)]
    df_Cav2 = df_Cav2.rename(columns={";index_2Ln": "cap"})
    df_Cav2_long = pd.melt(df_Cav2, id_vars=["cap"], var_name="CAV_IDX", value_name="CapFac")
    df_Cav2_long["CAV_IDX"] = df_Cav2_long["CAV_IDX"].str.replace("MPR_", "").astype(int)

    # reorganize cav3 adjustment factor dataframe
    df_Cav3.columns = [df_Cav3.columns[0]] + [f"MPR_{i}" for i in range(len(df_Cav2.columns) - 1)]
    df_Cav3 = df_Cav3.rename(columns={";index_3pLn": "cap"})
    df_Cav3_long = pd.melt(df_Cav3, id_vars=["cap"], var_name="CAV_IDX", value_name="CapFac")
    df_Cav3_long["CAV_IDX"] = df_Cav3_long["CAV_IDX"].str.replace("MPR_", "").astype(int)

    # initialize dataframe
    gdf_Scenario_link_cap_cav = gdf_Scenario_link_cap.copy()

    # calculate CAV capacity adjustment
    # (adjust freeway general purpose lane (including Managed Motorways) capacity based on connected-autonomous vehicle market penetration rate)
    if CAV_MPR > 0:
        # constrain CAV_IDX to [0, 20]
        CAV_IDX = CAV_MPR / 5
        CAV_IDX = min(max(CAV_IDX, 0), 20)

        # calculate upper and lower index
        CAV_IDX_Lower = np.trunc(CAV_IDX).astype(int)
        CAV_IDX_Upper = CAV_IDX_Lower + 1 if CAV_IDX_Lower < 20 else 20

        # prepare reference dfs
        df_Cav2_lower = df_Cav2_long[df_Cav2_long["CAV_IDX"] == CAV_IDX_Lower]
        df_Cav2_upper = df_Cav2_long[df_Cav2_long["CAV_IDX"] == CAV_IDX_Upper]
        df_Cav3_lower = df_Cav3_long[df_Cav3_long["CAV_IDX"] == CAV_IDX_Lower]
        df_Cav3_upper = df_Cav3_long[df_Cav3_long["CAV_IDX"] == CAV_IDX_Upper]

        # filter valid rows upfront
        valid_rows = gdf_Scenario_link_cap_cav[
            (
                gdf_Scenario_link_cap_cav["FT"].isin(range(22, 27))
                | gdf_Scenario_link_cap_cav["FT"].isin(range(32, 37))
            )
            & (gdf_Scenario_link_cap_cav["LANES"] >= 2)
            & (gdf_Scenario_link_cap_cav["CAP1HR1LN"] >= 0)
        ]

        # define interpolation function for valid rows
        def compute_capfac(row):
            if row["LANES"] == 1 or row["LANES"] == 2:
                lower = us.interpolate_capfac(row["CAP1HR1LN"], df_Cav2_lower)
                upper = us.interpolate_capfac(row["CAP1HR1LN"], df_Cav2_upper)
                return lower + (upper - lower) * (CAV_IDX - CAV_IDX_Lower)
            if row["LANES"] >= 3:
                lower = us.interpolate_capfac(row["CAP1HR1LN"], df_Cav3_lower)
                upper = us.interpolate_capfac(row["CAP1HR1LN"], df_Cav3_upper)
                return lower + (upper - lower) * (CAV_IDX - CAV_IDX_Lower)
            return 1

        # apply the function only to valid rows
        valid_rows["CAPFAC"] = valid_rows.apply(compute_capfac, axis=1)

        # merge back the results
        gdf_Scenario_link_cap_cav = gdf_Scenario_link_cap_cav.merge(
            valid_rows[["A", "B", "CAPFAC"]], how="left", on=["A", "B"]
        )

        # fill missing CAPFAC values with 1 for rows not meeting the criteria
        gdf_Scenario_link_cap_cav["CAPFAC"] = gdf_Scenario_link_cap_cav["CAPFAC"].fillna(1)

        # recalculate CAP1HR1LN using capacity factor
        gdf_Scenario_link_cap_cav["CAP1HR1LN"] = (
            gdf_Scenario_link_cap_cav["CAP1HR1LN"] * gdf_Scenario_link_cap_cav["CAPFAC"]
        )
        gdf_Scenario_link_cap_cav = gdf_Scenario_link_cap_cav.drop(columns={"CAPFAC"})

    # ````````````````````````````
    # 7. capacity override
    if CapacityOverride == 1:
        gdf_Scenario_link_cap_cav.loc[gdf_Scenario_link_cap_cav["CAP_OV"] > 0, "CAP1HR1LN"] = (
            gdf_Scenario_link_cap_cav["CAP_OV"]
        )

    # ````````````````````````````
    # 8. round
    gdf_Scenario_link_cap_cav["CAP1HR1LN"] = round(gdf_Scenario_link_cap_cav["CAP1HR1LN"], 0)

    # ------------------------------------------------
    gs.print_to_console("calculate period capacities", 4, True, logFile)

    # calculate period capacities using CAP1HR1LN
    gdf_Scenario_link_cap_cav["AM_CAP"] = (
        gdf_Scenario_link_cap_cav["CAP1HR1LN"] * gdf_Scenario_link_cap_cav["LANES"] * 3
    )
    gdf_Scenario_link_cap_cav["MD_CAP"] = (
        gdf_Scenario_link_cap_cav["CAP1HR1LN"] * gdf_Scenario_link_cap_cav["LANES"] * 6
    )
    gdf_Scenario_link_cap_cav["PM_CAP"] = (
        gdf_Scenario_link_cap_cav["CAP1HR1LN"] * gdf_Scenario_link_cap_cav["LANES"] * 3
    )
    gdf_Scenario_link_cap_cav["EV_CAP"] = (
        gdf_Scenario_link_cap_cav["CAP1HR1LN"] * gdf_Scenario_link_cap_cav["LANES"] * 12
    )

    # ------------------------------------------------
    gs.print_to_console("calculate reliability lane capacity", 4, True, logFile)

    # initialize dataframe
    gdf_Scenario_link_cap_cav_rl = gdf_Scenario_link_cap_cav.copy()

    # calculate number of reliability lanes
    gdf_Scenario_link_cap_cav_rl["REL_NUM_LN"] = (
        gdf_Scenario_link_cap_cav_rl["REL_LN"]
        - np.trunc(gdf_Scenario_link_cap_cav_rl["REL_LN"] / 10).astype(int) * 10
    )

    # define the multipliers for different 'Rel_LN' ranges
    rel_ln_multipliers = {
        # arterial managed (HOT) lanes
        #   note: assume managed lane maintiains LOS C, whcih is roughly 65% of LOS E capacity | Rel_LN=1-9 does NOT add to GP capacity
        (1, 9): 0.65,
        # arterial reversible GP lanes
        #   note: assume full lane capacity, added to peak directiosn only
        (11, 19): 1.0,
        # arterial grade-separated GP lanes
        #   note: assume capacity is 20% higher than regular arterial capacity, added to all time periods
        (21, 29): 0.20,
    }

    # calculate reliability lane capacity based on mulipliers set for different functional types
    gdf_Scenario_link_cap_cav_rl["RELCAP1HR"] = 0
    for (lower, upper), multiplier in rel_ln_multipliers.items():
        gdf_Scenario_link_cap_cav_rl.loc[
            (gdf_Scenario_link_cap_cav_rl["FT"].between(2, 19))
            & (gdf_Scenario_link_cap_cav_rl["REL_LN"].between(lower, upper)),
            "RELCAP1HR",
        ] = (
            gdf_Scenario_link_cap_cav_rl["CAP1HR1LN"]
            * gdf_Scenario_link_cap_cav_rl["REL_NUM_LN"]
            * multiplier
        )

    # round to 0 decimals
    gdf_Scenario_link_cap_cav_rl["REL_LN"] = round(gdf_Scenario_link_cap_cav_rl["REL_LN"], 0)

    # set factor if reversable lane
    # adds new lanes or replaces off-peak lanes
    ReplaceLane = Rel_LN_Toggle
    ReplaceLaneFac = 0
    if ReplaceLane == 1:
        ReplaceLaneFac = -1

    # ````````````````````````````
    gs.print_to_console(
        "recalculate period capaicities based on reliability lanes", 5, True, logFile
    )

    # recalculate AM_CAP, MD_CAP, PM_CAP, and EV_CAP based on IB_OB and REL_LN
    multipliers = {"AM_CAP": 3, "MD_CAP": 6, "PM_CAP": 3, "EV_CAP": 12}

    # function to calculate capacity updates
    def calculate_cap(row, cap_field):
        multiplier = multipliers[cap_field]
        if 11 <= row["REL_LN"] <= 19:
            if (row["IB_OB"] == "IB" and cap_field in ["MD_CAP", "PM_CAP"]) or (
                row["IB_OB"] == "OB" and cap_field in ["AM_CAP", "EV_CAP"]
            ):
                return row[cap_field] + row["RELCAP1HR"] * multiplier * ReplaceLaneFac
            return row[cap_field] + row["RELCAP1HR"] * multiplier
        if 21 <= row["REL_LN"] <= 29:
            return row[cap_field] + row["RELCAP1HR"] * multiplier
        return row[cap_field]

    # apply calculations for each capacity field
    for cap_field in multipliers:
        gdf_Scenario_link_cap_cav_rl[cap_field] = gdf_Scenario_link_cap_cav_rl.apply(
            calculate_cap, axis=1, args=(cap_field,)
        )

    # ensure capacities are not negative
    gdf_Scenario_link_cap_cav_rl["AM_CAP"] = gdf_Scenario_link_cap_cav_rl["AM_CAP"].clip(lower=0)
    gdf_Scenario_link_cap_cav_rl["MD_CAP"] = gdf_Scenario_link_cap_cav_rl["MD_CAP"].clip(lower=0)
    gdf_Scenario_link_cap_cav_rl["PM_CAP"] = gdf_Scenario_link_cap_cav_rl["PM_CAP"].clip(lower=0)
    gdf_Scenario_link_cap_cav_rl["EV_CAP"] = gdf_Scenario_link_cap_cav_rl["EV_CAP"].clip(lower=0)

    # drop unneeded columns
    gdf_Scenario_link_cap_cav_rl = gdf_Scenario_link_cap_cav_rl.drop(columns={"REL_NUM_LN"})

    # ------------------------------------------------
    gs.print_to_console("calculate HOV/HOT capacities", 4, True, logFile)

    # initialize dataframe
    gdf_Scenario_link_cap_cav_rl_ad = gdf_Scenario_link_cap_cav_rl.copy()

    # calculate ADHOVCAP1H --------------------------------------------------
    #   note: in distribution trips are excluded from using HOV/HOT links, so thisfield is used to account for HOV/HOT capacity on general purpose links
    #         (field is coded on GP links where adjacent HOV/HOT are present)

    # set initial ADHOVCAP1H values
    gdf_Scenario_link_cap_cav_rl_ad["ADHOVCAP1H"] = 0
    gdf_Scenario_link_cap_cav_rl_ad.loc[
        (gdf_Scenario_link_cap_cav_rl_ad["FT"].between(2, 19))
        & (gdf_Scenario_link_cap_cav_rl_ad["REL_LN"].between(1, 9)),
        "ADHOVCAP1H",
    ] = gdf_Scenario_link_cap_cav_rl_ad["RELCAP1HR"]

    # prepare capacity table
    ftCapLn_long_38 = ftCapLn_long.copy()
    ftCapLn_long_38 = ftCapLn_long_38.rename(columns={"CAP1HR1LN": "ADHOVCAP1H"})
    ftCapLn_long_38["ADHOVCAP1H"] = ftCapLn_long_38.apply(
        lambda row: row["ADHOVCAP1H"] if row["FT"] == 38 else 0, axis=1
    )
    ftCapLn_long_38 = ftCapLn_long_38[ftCapLn_long_38["FT"] == 38].drop(columns=["FT"])

    # calculate number of managed lanes and year managed lane comes online from HOV_LYEAR value
    gdf_Scenario_link_cap_cav_rl_ad["HOVNUM"] = np.trunc(
        gdf_Scenario_link_cap_cav_rl_ad["HOV_LYEAR"] / 10000
    ).astype(int)
    gdf_Scenario_link_cap_cav_rl_ad["HOVYEAR"] = (
        gdf_Scenario_link_cap_cav_rl_ad["HOV_LYEAR"]
        - gdf_Scenario_link_cap_cav_rl_ad["HOVNUM"] * 10000
    )

    # merge to get cap1hr1ln
    gdf_Scenario_link_cap_cav_rl_ad["lanescap"] = gdf_Scenario_link_cap_cav_rl_ad["HOVNUM"].apply(
        lambda x: x if 1 <= x <= 7 else 7
    )
    gdf_Scenario_link_cap_cav_rl_ad = gdf_Scenario_link_cap_cav_rl_ad.merge(
        ftCapLn_long_38, on=["lanescap"], how="left"
    )

    # calculate final ADHOVCAP1H value
    gdf_Scenario_link_cap_cav_rl_ad["ADHOVCAP1H"] = np.where(
        (gdf_Scenario_link_cap_cav_rl_ad["HOVNUM"] > 0)
        & (NetworkYear >= gdf_Scenario_link_cap_cav_rl_ad["HOVYEAR"])
        & (gdf_Scenario_link_cap_cav_rl_ad["FT"].isin(list(range(22, 27)) + list(range(32, 37)))),
        gdf_Scenario_link_cap_cav_rl_ad["ADHOVCAP1H_y"] * gdf_Scenario_link_cap_cav_rl_ad["HOVNUM"],
        gdf_Scenario_link_cap_cav_rl_ad["ADHOVCAP1H_x"],
    )

    # round and get rid of unneeded columns
    gdf_Scenario_link_cap_cav_rl_ad["ADHOVCAP1H"] = round(
        gdf_Scenario_link_cap_cav_rl_ad["ADHOVCAP1H"], 0
    )
    gdf_Scenario_link_cap_cav_rl_ad = gdf_Scenario_link_cap_cav_rl_ad.drop(
        columns={"lanescap", "ADHOVCAP1H_x", "ADHOVCAP1H_y", "HOVNUM", "HOVYEAR"}
    )

    # ------------------------------------------------------------------------------
    # Please note that the final scenario links are not written out here. This is because there are some
    #  attributes on the links that can only be calculated after the node processing is completed. As a
    #  result, there is a "Part 2" to the scenario links that occurs after this section "Part 1". The final
    #  scenario link network is output after "Part 2".
    # ------------------------------------------------------------------------------

    # copy to final gdf
    gdf_Scenario_link_part1 = gdf_Scenario_link_cap_cav_rl_ad.copy()

    # ----------------------------------------------------------------------------------------
    # update Scenario nodes
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("update Scenario nodes", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("update Toll Zone ID", 3, True, logFile)

    # ------------------------------------------------
    gs.print_to_console("select eligible Toll nodes", 4, True, logFile)

    # create toll node gdf
    gdf_Toll_node = gdf_Scenario_node.copy()

    sel_TollNodes = gdf_Toll_node["N"] > UsedZones

    gdf_Toll_node = gdf_Toll_node[sel_TollNodes]

    # ------------------------------------------------
    # update Toll Zone ID field
    gs.print_to_console("update Toll Zone ID field", 4, True, logFile)

    # ````````````````````````````
    gs.print_to_console("join nodes & Toll Zone shapefile", 5, True, logFile)

    # spatial join toll join nodes & Toll Zone shapefile
    gdf_Toll_node_joinToll = gpd.sjoin(gdf_Toll_node, gdf_Toll, how="left", predicate="within")

    # ````````````````````````````
    gs.print_to_console("drop duplicate records", 5, True, logFile)

    # drop duplicates
    gdf_Toll_node_joinToll_unique = gdf_Toll_node_joinToll.drop_duplicates(
        subset="N", keep="first", ignore_index=True
    )

    # ````````````````````````````
    gs.print_to_console("update HOT_ZONEID field", 5, True, logFile)

    # update HOT_ZONEID field
    gdf_Toll_node_joinToll_unique_TollID = gdf_Toll_node_joinToll_unique.copy()

    gdf_Toll_node_joinToll_unique_TollID["HOT_ZONEID"] = gdf_Toll_node_joinToll_unique_TollID[
        TollZnField
    ]

    # select columns to include in table join
    df_Toll_node_joinToll_unique_TollID = gdf_Toll_node_joinToll_unique_TollID[
        ["N", "HOT_ZONEID"]
    ].rename(columns={"HOT_ZONEID": "HOT_ZONEID_updated"})

    # merge updated TAZID field to Master Net link gdf
    gdf_Scenario_node_toll = pd.DataFrame.merge(
        gdf_Scenario_node,
        df_Toll_node_joinToll_unique_TollID,
        how="left",
        left_on="N",
        right_on="N",
    )

    # update HOT_ZONEID field
    gdf_Scenario_node_toll["HOT_ZONEID"] = gdf_Scenario_node_toll["HOT_ZONEID_updated"]
    gdf_Scenario_node_toll["HOT_ZONEID"] = gdf_Scenario_node_toll["HOT_ZONEID"].fillna(0)

    # drop joined HOT_ZONEID field
    gdf_Scenario_node_toll = gdf_Scenario_node_toll.drop(columns="HOT_ZONEID_updated")

    # ------------------------------------------------
    gs.print_to_console("create toll zone node csv", 4, True, logFile)

    # create final DataFrame & add ';' to first field name
    df_Toll_node_final = gdf_Scenario_node_toll[["N", "X", "Y", "HOT_ZONEID"]].rename(
        columns={"N": ";N"}
    )

    # sort data
    df_Toll_node_final = df_Toll_node_final.sort_values(
        by=[";N"], ascending=[True], ignore_index=True
    )

    # write out csv file
    path_out_Toll_Node_csv = ScenarioDir_Py / "Temp" / "0_InputProcessing" / out_Toll_Node_csv

    df_Toll_node_final.to_csv(path_out_Toll_Node_csv, index=False)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate HOT charge point", 3, True, logFile)

    # initialize df
    gdf_Scenario_node_toll_chg = gdf_Scenario_node_toll.copy()

    # initialize the HOT_CHRGPT column
    gdf_Scenario_node_toll_chg["HOT_CHRGPT"] = 0

    # filter the links DataFrame for relevant rows
    df_Scenario_link_htzn4nds = gdf_Scenario_link_part1[["A", "B", "FT", "HOT_ZONEID"]]
    df_Scenario_link_htzn4nds = df_Scenario_link_htzn4nds[
        df_Scenario_link_htzn4nds["FT"].isin([38, 39])
    ]

    # loop through nodes
    for node_num in gdf_Scenario_node_toll_chg["N"]:
        # filter rows where 'A' or 'B' equals the current N Node number
        df_filtered = df_Scenario_link_htzn4nds[
            (df_Scenario_link_htzn4nds["A"] == node_num)
            | (df_Scenario_link_htzn4nds["B"] == node_num)
        ].copy()

        # skip if no relevant links exist for the current node
        if df_filtered.empty:
            continue

        # compute IB_OB column relative to current node
        df_filtered["IB_OB"] = ["OB" if a == node_num else "IB" for a in df_filtered["A"]]

        # extract unique IB and OB HOT_ZONEID values
        ib_hz_values = df_filtered.loc[df_filtered["IB_OB"] == "IB", "HOT_ZONEID"].unique()
        ob_hz_values = df_filtered.loc[df_filtered["IB_OB"] == "OB", "HOT_ZONEID"].unique()

        # filter conditions for determining HOT Charge Points
        has_IB_FT_39 = (
            df_filtered[(df_filtered["IB_OB"] == "IB") & (df_filtered["FT"] == 39)].shape[0] > 0
        )
        has_OB_FT_38 = (
            df_filtered[(df_filtered["IB_OB"] == "OB") & (df_filtered["FT"] == 38)].shape[0] > 0
        )
        has_IB_FT_38 = (
            df_filtered[(df_filtered["IB_OB"] == "IB") & (df_filtered["FT"] == 38)].shape[0] > 0
        )
        has_ob_hz = any(value > 0 for value in ob_hz_values)
        has_diff_hz = len(set(ib_hz_values) & set(ob_hz_values)) < len(set(ib_hz_values)) or len(
            set(ib_hz_values) & set(ob_hz_values)
        ) < len(set(ob_hz_values))

        # extract the HOT_ZONEID for the current node
        hot_zoneid_en = gdf_Scenario_node_toll_chg.loc[
            gdf_Scenario_node_toll_chg["N"] == node_num, "HOT_ZONEID"
        ].iloc[0]

        # set default chargepoint
        hot_chrg = 0

        # Condition: Access link connects to HOT lane
        if has_IB_FT_39 and has_OB_FT_38:
            hot_chrg += 10

        # Condition: HOT link transitions between HOT zones
        if has_IB_FT_38 and has_ob_hz and has_diff_hz:
            hot_chrg += 1
            if len(ob_hz_values) > 0 and hot_zoneid_en not in ob_hz_values:
                hot_chrg += 1

        # update the gdf with the computed charge
        gdf_Scenario_node_toll_chg.loc[
            gdf_Scenario_node_toll_chg["N"] == node_num, "HOT_CHRGPT"
        ] = hot_chrg

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate ramp group and managed freeway id", 3, True, logFile)

    # note: ramp groups are identified as the connection point where a ramp connects with a general purpose lane

    # ft list for fts relavant to ramp groups and managed freeway ids
    rmp_ft_list = (
        FT_Ramp_range
        + FT_Sys_range
        + FT_GP_range
        + FT_Fwy_range
        + MF_FT_Ramp_range
        + MF_FT_Sys_range
        + MF_FT_GP_range
    )
    rmp_ft_list_final = sorted(list(dict.fromkeys(rmp_ft_list)))

    # initialize df
    gdf_Scenario_node_toll_chg_rmp = gdf_Scenario_node_toll_chg.copy()

    # initialize the RMPGPID and MANFWYID columns
    gdf_Scenario_node_toll_chg_rmp["RMPGPID"] = 0
    gdf_Scenario_node_toll_chg_rmp["MANFWYID"] = 0

    # initialize counter variables
    rmp = 0
    sysrmp = 0

    # Initialize an empty DataFrame to store the combined results
    df_rmp_debug = pd.DataFrame()

    # filter the part1 links df for relevant rows
    df_Scenario_link_rmp4nds = gdf_Scenario_link_part1[["A", "B", "FT"]]
    df_Scenario_link_rmp4nds = df_Scenario_link_rmp4nds[
        df_Scenario_link_rmp4nds["FT"].isin(rmp_ft_list_final)
    ]

    # loop through nodes
    for node_num in gdf_Scenario_node_toll_chg["N"]:
        # filter rows where 'A' or 'B' equals the current N Node number
        df_filtered = df_Scenario_link_rmp4nds[
            (df_Scenario_link_rmp4nds["A"] == node_num)
            | (df_Scenario_link_rmp4nds["B"] == node_num)
        ].copy()

        # skip if no relevant links exist for the current node
        if df_filtered.empty:
            continue

        # compute IB_OB column relative to current node
        df_filtered["IB_OB"] = ["OB" if a == node_num else "IB" for a in df_filtered["A"]]

        # filter conditions for determining ramp groups and managed freeways
        num_IB_FT_Ramp = df_filtered[
            (df_filtered["IB_OB"] == "IB") & (df_filtered["FT"].isin(FT_Ramp_range))
        ].shape[0]
        num_IB_MF_FT_Ramp = df_filtered[
            (df_filtered["IB_OB"] == "IB") & (df_filtered["FT"].isin(MF_FT_Ramp_range))
        ].shape[0]
        num_IB_FT_Sys = df_filtered[
            (df_filtered["IB_OB"] == "IB") & (df_filtered["FT"].isin(FT_Sys_range))
        ].shape[0]
        num_IB_MF_FT_Sys = df_filtered[
            (df_filtered["IB_OB"] == "IB") & (df_filtered["FT"].isin(MF_FT_Sys_range))
        ].shape[0]
        num_OB_FT_GP = df_filtered[
            (df_filtered["IB_OB"] == "OB") & (df_filtered["FT"].isin(FT_GP_range))
        ].shape[0]
        num_OB_MF_FT_GP = df_filtered[
            (df_filtered["IB_OB"] == "OB") & (df_filtered["FT"].isin(MF_FT_GP_range))
        ].shape[0]
        num_OB_FT_Sys = df_filtered[
            (df_filtered["IB_OB"] == "OB") & (df_filtered["FT"].isin(FT_Sys_range))
        ].shape[0]

        # Set default RMPGPID and MANFWYID variables
        RMPGPID = 0
        MANFWYID = 0

        # Condition: calculate ID where ramp connects to general purpose lane
        num_ib_ramps = num_IB_FT_Ramp + num_IB_MF_FT_Ramp
        num_ob_ramps = num_OB_FT_GP + num_OB_MF_FT_GP + num_OB_FT_Sys

        if num_ib_ramps > 0:
            if num_ob_ramps > 0:
                rmp += 1  # old code: rmp += num_ib_ramps
                RMPGPID = rmp

                if num_IB_MF_FT_Ramp > 0 and num_OB_MF_FT_GP > 0:
                    MANFWYID = 1

        # Condition: calculate ID where system-to-system ramp connects to general purpose lane
        num_ib_ramps_2 = num_IB_FT_Sys + num_IB_MF_FT_Sys
        num_ob_ramps_2 = num_OB_FT_GP + num_OB_MF_FT_GP

        if num_ib_ramps_2 > 0:
            if num_ob_ramps_2 > 0:
                if RMPGPID == 0:
                    sysrmp += 1  # old code: sysrmp += num_ib_ramps_2
                    RMPGPID = 500 + sysrmp
                else:
                    df_filtered["N"] = node_num
                    df_rmp_debug = pd.concat([df_rmp_debug, df_filtered], ignore_index=True)

                if num_IB_FT_Sys > 0 and num_OB_MF_FT_GP > 0:
                    MANFWYID = 2

        # update the gdf with the computed charge
        gdf_Scenario_node_toll_chg_rmp.loc[
            gdf_Scenario_node_toll_chg_rmp["N"] == node_num, "RMPGPID"
        ] = RMPGPID
        gdf_Scenario_node_toll_chg_rmp.loc[
            gdf_Scenario_node_toll_chg_rmp["N"] == node_num, "MANFWYID"
        ] = MANFWYID

    # Prepare debug dataframe
    df_rmp_debug = df_rmp_debug[["N", "A", "B", "FT", "IB_OB"]]
    df_rmp_debug["Notes"] = df_rmp_debug["N"].apply(
        lambda n: f"Node {n} contains on-ramp and sys-sys-ramp. Consider splitting links."
    )

    # Save the report to a CSV file
    path_out_report4_csv = ScenarioDir_Py / "_Log" / "_debug" / out_report4_csv
    df_rmp_debug.to_csv(path_out_report4_csv, index=False)

    # ------------------------------------------------------------------------------
    gs.print_to_console("assign attributes from urbanization file", 3, True, logFile)

    # initialize df
    gdf_Scenario_node_toll_chg_rmp_urb = gdf_Scenario_node_toll_chg_rmp.copy()
    gdf_Scenario_node_toll_chg_rmp_urb = gdf_Scenario_node_toll_chg_rmp_urb.drop(
        columns={"TERMTIME"}
    )

    # merge urbanization file for URBANVAL, AREATYPE, and TERMTIME variables
    gdf_Scenario_node_toll_chg_rmp_urb = gdf_Scenario_node_toll_chg_rmp_urb.merge(
        df_Urb_short, left_on="TAZID", right_on="Z", how="left"
    )
    gdf_Scenario_node_toll_chg_rmp_urb.loc[
        gdf_Scenario_node_toll_chg_rmp_urb["TAZID"] > UsedZones, ["URBANVAL", "AREATYPE"]
    ] = pd.NA
    gdf_Scenario_node_toll_chg_rmp_urb.loc[
        gdf_Scenario_node_toll_chg_rmp_urb["N"] > UsedZones, ["TERMTIME"]
    ] = pd.NA
    gdf_Scenario_node_toll_chg_rmp_urb = gdf_Scenario_node_toll_chg_rmp_urb.drop(columns={"Z"})

    # calculate for external zones range
    gdf_Scenario_node_toll_chg_rmp_urb.loc[
        gdf_Scenario_node_toll_chg_rmp_urb["N"].isin(externalzones_range), ["URBANVAL"]
    ] = 0
    gdf_Scenario_node_toll_chg_rmp_urb.loc[
        gdf_Scenario_node_toll_chg_rmp_urb["N"].isin(externalzones_range), ["AREATYPE"]
    ] = 1
    gdf_Scenario_node_toll_chg_rmp_urb.loc[
        gdf_Scenario_node_toll_chg_rmp_urb["N"].isin(externalzones_range), ["TERMTIME"]
    ] = 0

    # calculate ATYPENAME
    gdf_Scenario_node_toll_chg_rmp_urb["ATYPENAME"] = (
        gdf_Scenario_node_toll_chg_rmp_urb["AREATYPE"].map(AREATYPE_TO_NAME).fillna("na")
    )

    # calculate ATYPEGRP
    atypegrp_conditions = [
        gdf_Scenario_node_toll_chg_rmp_urb["AREATYPE"].between(1, 2),  # AREATYPE in the range 1-2
        gdf_Scenario_node_toll_chg_rmp_urb["AREATYPE"].between(3, 5),  # AREATYPE in the range 3-5
    ]
    atypegrp_choices = ["Rural", "Urban"]
    gdf_Scenario_node_toll_chg_rmp_urb["ATYPEGRP"] = np.select(
        atypegrp_conditions, atypegrp_choices, default="na"
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("assign attributes from se file", 3, True, logFile)

    # initialize df
    gdf_Scenario_node_toll_chg_rmp_urb_se = gdf_Scenario_node_toll_chg_rmp_urb.copy()

    # prep SE file
    se_columns = [
        "TOTHH",
        "HHPOP",
        "HHSIZE",
        "TOTEMP",
        "RETEMP",
        "INDEMP",
        "OTHEMP",
        "ALLEMP",
        "RETL",
        "FOOD",
        "MANU",
        "WSLE",
        "OFFI",
        "GVED",
        "HLTH",
        "OTHR",
        "AGRI",
        "MING",
        "CONS",
        "HBJ",
        "MEDINCOME",
        "ENROL_ELEM",
        "ENROL_MIDL",
        "ENROL_HIGH",
        "HHJOBINT",
    ]
    df_SE_short = df_SE[["Z"] + se_columns]
    df_SE_short = df_SE_short.rename(columns={"Z": "TAZID"})

    # merge se file for additional node varaibles
    gdf_Scenario_node_toll_chg_rmp_urb_se = gdf_Scenario_node_toll_chg_rmp_urb_se.merge(
        df_SE_short, on="TAZID", how="left"
    )
    gdf_Scenario_node_toll_chg_rmp_urb_se.loc[
        gdf_Scenario_node_toll_chg_rmp_urb_se["N"] > UsedZones, se_columns
    ] = 0

    # ------------------------------------------------------------------------------
    gs.print_to_console("write out updated Scenario node", 3, True, logFile)

    # copy to final gdf
    gdf_Scenario_node_final = gdf_Scenario_node_toll_chg_rmp_urb_se.copy()

    # sort data
    gdf_Scenario_node_final = gdf_Scenario_node_final.sort_values(
        by=["N"], ascending=True, ignore_index=True
    )

    # convert columns to integer to avoid floating 0s
    int_columns = [
        "SUBAREAID",
        "HOT_ZONEID",
        "AREATYPE",
        "TERMTIME",
        "CO_TAZID",
        "CO_FIPS",
        "CITY_FIPS",
        "DISTSUPER",
        "DISTLRG",
        "DISTMED",
        "DISTSML",
        "REMM",
        "CBD",
    ]
    gdf_Scenario_node_final[int_columns] = (
        gdf_Scenario_node_final[int_columns].fillna(0).astype(int)
    )

    # rearrange columns
    node_col_order = (
        [
            "N",
            "X",
            "Y",
            "NODENAME",
            "EXTERNAL",
            "PNR",
            "CRTFAREZN",
            "TAZID",
            "SUBAREAID",
            "HOT_ZONEID",
            "HOT_CHRGPT",
            "RMPGPID",
            "MANFWYID",
            "URBANVAL",
            "AREATYPE",
            "ATYPENAME",
            "ATYPEGRP",
            "TERMTIME",
            "CO_TAZID",
            "CO_FIPS",
            "CO_NAME",
            "CITY_FIPS",
            "CITY_UGRC",
            "CITY_NAME",
            "CITYGRP",
            "PLANAREA",
            "DISTSUPER",
            "DSUP_NAME",
            "DISTLRG",
            "DLRG_NAME",
            "DISTMED",
            "DMED_NAME",
            "DISTSML",
            "DSML_NAME",
            "REMM",
            "CBD",
            "DEVACRES",
            "WALK100",
            "ECOEDPASS",
            "FREEFARE",
            "TOTHH",
            "HHPOP",
            "HHSIZE",
            "TOTEMP",
            "RETEMP",
            "INDEMP",
            "OTHEMP",
            "ALLEMP",
            "RETL",
            "FOOD",
            "MANU",
            "WSLE",
            "OFFI",
            "GVED",
            "HLTH",
            "OTHR",
            "AGRI",
            "MING",
            "CONS",
            "HBJ",
            "MEDINCOME",
            "ENROL_ELEM",
            "ENROL_MIDL",
            "ENROL_HIGH",
            "HHJOBINT",
        ]
        + AddNodeFields_list
        + ["geometry"]
    )
    gdf_Scenario_node_final = gdf_Scenario_node_final[node_col_order]

    # filter nodes to subsets using part 1 scenario links
    gdf_Scenario_link_part1_busrail = gdf_Scenario_link_part1[
        gdf_Scenario_link_part1["FT"].isin([50, 60, 70, 80, 90])
    ]
    gdf_Scenario_link_part1_road = gdf_Scenario_link_part1[
        ~gdf_Scenario_link_part1["FT"].isin([50, 60, 70, 80, 90])
    ]

    busrail_values = pd.unique(gdf_Scenario_link_part1_busrail[["A", "B"]].values.ravel())
    road_values = set(gdf_Scenario_link_part1_road[["A", "B"]].stack()).union(set(UsedZones_range))

    gdf_Scenario_node_final_busrail = gdf_Scenario_node_final[
        gdf_Scenario_node_final["N"].isin(busrail_values)
    ]
    gdf_Scenario_node_final_road = gdf_Scenario_node_final[
        gdf_Scenario_node_final["N"].isin(road_values)
    ]

    # write out temp csv file
    path_out_Scenario_node_all_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Scenario_node_all.csv"
    )
    path_out_Scenario_node_busrail_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Scenario_node_busrail.csv"
    )
    path_out_Scenario_node_road_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Scenario_node_road.csv"
    )

    gdf_Scenario_node_final.to_csv(path_out_Scenario_node_all_csv, index=False)
    gdf_Scenario_node_final_busrail.to_csv(path_out_Scenario_node_busrail_csv, index=False)
    gdf_Scenario_node_final_road.to_csv(path_out_Scenario_node_road_csv, index=False)

    # write out final scenario node files
    path_out_Scenario_node_csv = (
        ScenarioDir_Py / "0_InputProcessing" / "ScenarioNet" / "scenario - Node.csv"
    )
    gdf_Scenario_node_final_road.to_csv(path_out_Scenario_node_csv, index=False)

    path_out_Scenario_node_shp = (
        ScenarioDir_Py / "0_InputProcessing" / "ScenarioNet" / "scenario - Node.shp"
    )
    gdf_Scenario_node_final_road.to_file(path_out_Scenario_node_shp, index=False)

    # ----------------------------------------------------------------------------------------
    # update Scenario links - Part 2
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("update Scenario links - part 2", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate HOT charge point", 3, True, logFile)

    # initialize df
    gdf_Scenario_link_chg = gdf_Scenario_link_part1.copy()

    # get HOT_CHRGPT and RMPGPID from nodes file
    node_chrg_A = gdf_Scenario_node_final.copy()[["N", "HOT_CHRGPT", "RMPGPID", "MANFWYID"]].rename(
        columns={"HOT_CHRGPT": "HOT_CHRGPT_A", "RMPGPID": "RMPGPID_A", "MANFWYID": "MANFWYID_A"}
    )
    node_chrg_B = gdf_Scenario_node_final.copy()[["N", "HOT_CHRGPT", "RMPGPID", "MANFWYID"]].rename(
        columns={"HOT_CHRGPT": "HOT_CHRGPT_B", "RMPGPID": "RMPGPID_B", "MANFWYID": "MANFWYID_B"}
    )

    gdf_Scenario_link_chg = gdf_Scenario_link_chg.merge(
        node_chrg_A, left_on="A", right_on="N", how="left"
    ).drop(columns={"N"})
    gdf_Scenario_link_chg = gdf_Scenario_link_chg.merge(
        node_chrg_B, left_on="B", right_on="N", how="left"
    ).drop(columns={"N"})

    # calculate HOT_CHRGPT
    gdf_Scenario_link_chg["HOT_CHRGPT"] = 0
    gdf_Scenario_link_chg.loc[
        (gdf_Scenario_link_chg["FT"] == 39)
        & (gdf_Scenario_link_chg["HOT_CHRGPT_B"].between(10, 12)),
        "HOT_CHRGPT",
    ] = 1
    gdf_Scenario_link_chg.loc[
        (gdf_Scenario_link_chg["FT"] == 38) & (gdf_Scenario_link_chg["HOT_CHRGPT_B"].isin([1, 11])),
        "HOT_CHRGPT",
    ] = 1
    gdf_Scenario_link_chg.loc[
        (gdf_Scenario_link_chg["FT"] == 38) & (gdf_Scenario_link_chg["HOT_CHRGPT_A"].isin([2, 12])),
        "HOT_CHRGPT",
    ] = 1

    # ------------------------------------------------------------------------------
    gs.print_to_console(
        "calculate ramp group, managed freeway id, and ramp penalty", 3, True, logFile
    )

    # calculate RMPGPID and MANFWYID variables
    gdf_Scenario_link_chg_rmp = gdf_Scenario_link_chg.copy()

    # Conditions:
    has_bRMP_F = (gdf_Scenario_link_chg_rmp["RMPGPID_B"] > 0) & (
        gdf_Scenario_link_chg_rmp["FT"].isin(
            FT_Ramp_range + FT_Sys_range + MF_FT_Ramp_range + MF_FT_Sys_range
        )
    )
    has_aRMP_GP = (gdf_Scenario_link_chg_rmp["RMPGPID_A"] > 0) & (
        gdf_Scenario_link_chg_rmp["FT"].isin(FT_GP_range + MF_FT_GP_range)
    )
    has_bRMP_MF = (gdf_Scenario_link_chg_rmp["RMPGPID_B"] > 0) & (
        gdf_Scenario_link_chg_rmp["FT"].isin(MF_FT_Ramp_range + MF_FT_Sys_range)
    )
    has_aRMP_MF = (gdf_Scenario_link_chg_rmp["RMPGPID_A"] > 0) & (
        gdf_Scenario_link_chg_rmp["FT"].isin(MF_FT_GP_range)
    )

    # calculate RAMPGPID based on conditions
    gdf_Scenario_link_chg_rmp["RMPGPID"] = 0
    gdf_Scenario_link_chg_rmp.loc[has_bRMP_F, "RMPGPID"] = gdf_Scenario_link_chg_rmp.loc[
        has_bRMP_F, "RMPGPID_B"
    ]
    gdf_Scenario_link_chg_rmp.loc[has_aRMP_GP, "RMPGPID"] = (
        gdf_Scenario_link_chg_rmp.loc[has_aRMP_GP, "RMPGPID_A"] + 1000
    )

    # calculate MANFWYID based on conditions
    gdf_Scenario_link_chg_rmp["MANFWYID"] = 0
    gdf_Scenario_link_chg_rmp.loc[has_bRMP_MF, "MANFWYID"] = gdf_Scenario_link_chg_rmp.loc[
        has_bRMP_MF, "MANFWYID_B"
    ]
    gdf_Scenario_link_chg_rmp.loc[has_aRMP_MF, "MANFWYID"] = 10

    # drop unneeded columns
    gdf_Scenario_link_chg_rmp = gdf_Scenario_link_chg_rmp.drop(
        columns={
            "HOT_CHRGPT_A",
            "HOT_CHRGPT_B",
            "RMPGPID_A",
            "RMPGPID_B",
            "MANFWYID_A",
            "MANFWYID_B",
        }
    )

    # initialize df
    gdf_Scenario_link_chg_rmp_pen = gdf_Scenario_link_chg_rmp.copy()

    # calculate ramp penatly using ramp group and ft ranges
    gdf_Scenario_link_chg_rmp_pen["FF_RAMPPEN"] = np.where(
        (gdf_Scenario_link_chg_rmp_pen["RMPGPID"].isin(range(1, 500)))
        & (~gdf_Scenario_link_chg_rmp_pen["FT"].isin(FT_Sys_range + MF_FT_Sys_range)),
        MinRampPen,
        0,
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("write out scenario link - part 2 (final)", 3, True, logFile)

    # copy to final gdf
    gdf_Scenario_link_final = gdf_Scenario_link_chg_rmp_pen.copy()

    # sort data
    gdf_Scenario_link_final = gdf_Scenario_link_final.sort_values(
        by=["A", "B"], ascending=[True, True], ignore_index=True
    )

    # convert columns to integer to avoid floating 0s
    int_columns = [
        "SUBAREAID",
        "HOT_ZONEID",
        "AREATYPE",
        "RELCAP1HR",
        "CAP1HR1LN",
        "AM_CAP",
        "MD_CAP",
        "PM_CAP",
        "EV_CAP",
        "ADHOVCAP1H",
        "CO_TAZID",
        "CO_FIPS",
        "CITY_FIPS",
        "DISTSUPER",
        "DISTLRG",
        "DISTMED",
        "DISTSML",
        "REMM",
        "CBD",
    ]
    gdf_Scenario_link_final[int_columns] = (
        gdf_Scenario_link_final[int_columns].fillna(0).astype(int)
    )

    # rearrange columns
    link_col_order = (
        [
            "A",
            "B",
            "DISTANCE",
            "STREET",
            "ONEWAY",
            "EXTERNAL",
            "LANES",
            "FT",
            "SFAC",
            "CFAC",
            "TRK_RSTRCT",
            "HOV_LYEAR",
            "OP_PROJ",
            "REL_LN",
            "LINKID",
            "TAZID",
            "SEGID",
            "SUBAREAID",
            "HOT_ZONEID",
            "HOT_CHRGPT",
            "RMPGPID",
            "MANFWYID",
            "FTCLASS",
            "URBANVAL",
            "AREATYPE",
            "ATYPENAME",
            "ATYPEGRP",
            "LANE_MILE",
            "ANGLE",
            "DIRECTION",
            "IB_OB",
            "PKDIRPRD",
            "TURN_PEN",
            "FF_SPD",
            "FF_TIME",
            "FF_RAMPPEN",
            "CAP1HR1LN",
            "RELCAP1HR",
            "AM_CAP",
            "MD_CAP",
            "PM_CAP",
            "EV_CAP",
            "ADHOVCAP1H",
            "CO_TAZID",
            "CO_FIPS",
            "CO_NAME",
            "CITY_FIPS",
            "CITY_UGRC",
            "CITY_NAME",
            "CITYGRP",
            "PLANAREA",
            "DISTSUPER",
            "DSUP_NAME",
            "DISTLRG",
            "DLRG_NAME",
            "DISTMED",
            "DMED_NAME",
            "DISTSML",
            "DSML_NAME",
            "REMM",
            "CBD",
        ]
        + AddLinkFields_list
        + ["geometry"]
    )
    gdf_Scenario_link_final = gdf_Scenario_link_final[link_col_order]

    # specify outputs
    gdf_Scenario_link_final_busrail = gdf_Scenario_link_final[
        gdf_Scenario_link_final["FT"].isin([50, 60, 70, 80, 90])
    ]
    gdf_Scenario_link_final_road = gdf_Scenario_link_final[
        ~gdf_Scenario_link_final["FT"].isin([50, 60, 70, 80, 90])
    ]

    # write out temp csv file
    path_out_Scenario_link_all_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Scenario_link_all.csv"
    )
    path_out_Scenario_link_busrail_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Scenario_link_busrail.csv"
    )
    path_out_Scenario_link_road_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / "tmp_Scenario_link_road.csv"
    )

    gdf_Scenario_link_final.to_csv(path_out_Scenario_link_all_csv, index=False)
    gdf_Scenario_link_final_busrail.to_csv(path_out_Scenario_link_busrail_csv, index=False)
    gdf_Scenario_link_final_road.to_csv(path_out_Scenario_link_road_csv, index=False)

    # write out final scenario link files
    path_out_Scenario_link_csv = (
        ScenarioDir_Py / "0_InputProcessing" / "ScenarioNet" / "scenario - Link.csv"
    )
    gdf_Scenario_link_final_road.to_csv(path_out_Scenario_link_csv, index=False)

    path_out_Scenario_link_shp = (
        ScenarioDir_Py / "0_InputProcessing" / "ScenarioNet" / "scenario - Link.shp"
    )
    gdf_Scenario_link_final_road.to_file(path_out_Scenario_link_shp, index=False)

    # save shortened output to temp folder
    path_out_Scenario_Link_csv = (
        ScenarioDir_Py / "Temp" / "0_InputProcessing" / out_Scenario_Link_csv
    )
    df_Scenario_link_final_short = gdf_Scenario_link_final[
        ["A", "B", "DISTANCE", "LINKID", "LANES", "FT", "DIRECTION", "SEGID"]
    ]
    df_Scenario_link_final_short.to_csv(path_out_Scenario_Link_csv, index=False)

    # ----------------------------------------------------------------------------------------
    # Warnings and Errors
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("print out scenario net warnings/errors", 2, True, logFile)

    # WARNING 1: Lanes=0
    df_lanes_0 = gdf_Scenario_link_chg_rmp_pen[
        (gdf_Scenario_link_chg_rmp_pen["LANES"] == 0)
        & (gdf_Scenario_link_chg_rmp_pen["FT"] > 0)
        & (gdf_Scenario_link_chg_rmp_pen["FT"] <= 40)
    ]

    if not df_lanes_0.empty:
        linkid_list_lanes = df_lanes_0["LINKID"].tolist()
        gs.print_to_console("", 0, True, logFile)
        gs.print_to_console("WARNING: One or more links have lanes equal to 0!", 3, True, logFile)
        gs.print_to_console(f"LINKIDs with lanes=0: {linkid_list_lanes}", 4, True, logFile)

    # WARNING 2: Negative Values
    df_filtered = gdf_Scenario_link_chg_rmp_pen[
        gdf_Scenario_link_chg_rmp_pen["FT"].between(0, 40, inclusive="both")
    ]
    df_numeric = df_filtered.select_dtypes(include=["number"])
    df_negative = df_numeric[df_numeric < 0].dropna(how="all")

    if not df_negative.empty:
        negative_field_counts = {
            field: (df_negative[field] < 0).sum() for field in df_negative.columns
        }

        negative_field_counts = {
            field: count for field, count in negative_field_counts.items() if count > 0
        }

        if negative_field_counts:
            gs.print_to_console("", 0, True, logFile)
            gs.print_to_console(
                "WARNING: Some links have negative values in at least one field!", 3, True, logFile
            )
            for field, count in negative_field_counts.items():
                gs.print_to_console(
                    f"Field: {field}, Negative links count: {count}", 4, True, logFile
                )

    # ERROR 1: FT=0
    df_ft_0 = gdf_Scenario_link_chg_rmp_pen[gdf_Scenario_link_chg_rmp_pen["FT"] == 0]

    if not df_ft_0.empty:
        linkid_list = df_ft_0["LINKID"].tolist()

        gs.print_to_console("", 0, True, logFile)
        gs.print_to_console("ERROR: One or more links have an FT equal to 0!", 3, True, logFile)
        gs.print_to_console(f"LINKIDs with FT=0: {linkid_list}", 4, True, logFile)
        raise RuntimeError(
            f"ERROR: One or more links have an FT equal to 0! LINKIDs: {linkid_list}"
        )

    # ----------------------------------------------------------------------------------------
    # create Ramp Connection/Downstream Freeway Tag File
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("create ramp connection/downstream freeway tag file", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("create downstream freeway tags", 3, True, logFile)

    # initialize df using final scenario links
    gdf_Scenario_link_fwys = gdf_Scenario_link_final.copy()
    gdf_Scenario_link_fwys = gdf_Scenario_link_fwys[
        gdf_Scenario_link_fwys["FT"].isin(range(20, 43))
    ]

    # use functions to determien ramp connections
    gdf_Scenario_link_fwys_con = us.process_all_b_nodes(
        gdf_Scenario_link_fwys, FT_GP_range, MF_FT_GP_range, max_count=10
    )

    # clean up final output to sort, rename, and drop duplicates
    gdf_Scenario_link_fwys_sor = gdf_Scenario_link_fwys_con.sort_values(
        by="RMPGPID", ascending=True
    ).reset_index(drop=True)
    gdf_Scenario_link_fwys_sor[";RampID"] = gdf_Scenario_link_fwys_sor["RMPGPID"]
    gdf_Scenario_link_fwys_sor = gdf_Scenario_link_fwys_sor.drop(columns={"RMPGPID", "B"})
    gdf_Scenario_link_fwys_sor = gdf_Scenario_link_fwys_sor[
        [
            ";RampID",
            "GPID_1",
            "GPID_2",
            "GPID_3",
            "GPID_4",
            "GPID_5",
            "GPID_6",
            "GPID_7",
            "GPID_8",
            "GPID_9",
            "GPID_10",
        ]
    ]
    gdf_Scenario_link_fwys_sor = gdf_Scenario_link_fwys_sor.drop_duplicates()

    # ------------------------------------------------------------------------------
    gs.print_to_console("write ramp-to-freeway connection file", 3, True, logFile)

    gdf_Scenario_link_fwys_sor.to_csv(
        ScenarioDir_Py / "0_InputProcessing" / "RampGP_Connection.csv", index=False
    )

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_ScenarioNet = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_ScenarioNet - time_begin_ScenarioNet), 2, True, logFile
    )

    # ============================================================================================================
    # Create Transit Shapefiles
    # ============================================================================================================
    gs.print_to_console("Create Transit Shapefiles...", 1, True, logFile)

    # get time (in seconds)
    time_begin_TransitShp = datetime.now()

    # ----------------------------------------------------------------------------------------
    # create Transit link shapefile
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("create Transit link shapefile", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("create initial Transit link gdf", 3, True, logFile)

    # merge Scenario link data to Transit link df
    df_Transit_link_ini = pd.DataFrame.merge(
        df_TransitLinks,
        gdf_Scenario_link_final,
        how="left",
        left_on=["A", "B"],
        right_on=["A", "B"],
    )

    # make transit df into gdf
    gdf_Transit_link_ini = gpd.GeoDataFrame(df_Transit_link_ini)

    # keep only transit modes
    gdf_Transit_link_ini = gdf_Transit_link_ini[
        (df_Transit_link_ini["MODE"] >= 1) & (df_Transit_link_ini["MODE"] <= 9)
    ]

    # sort data
    gdf_Transit_link_ini = gdf_Transit_link_ini.sort_values(
        by=["MODE", "NAME", "LINKSEQ"], ascending=[True, True, True], ignore_index=True
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("update route name & link sequence fields", 3, True, logFile)

    # remove the '-' character from end route name
    gdf_Transit_link_ini_name = gdf_Transit_link_ini.copy()

    gdf_Transit_link_ini_name["NAME"] = gdf_Transit_link_ini_name["NAME"].apply(
        lambda x: x.removesuffix("-")
    )

    # update link sequence to include reveerse route
    gdf_Transit_link_ini_name["LINKSEQ2"] = 1

    # Define a lambda function within an apply to conditionally update LINKSEQ within each group
    gdf_Transit_link_ini_name["LINKSEQ2"] = gdf_Transit_link_ini_name.groupby(
        "NAME", group_keys=False
    ).apply(
        lambda group: group[
            "LINKSEQ2"
        ].cumsum()  # + group['LONGNAME'].str.endswith('-').shift(fill_value=0).cumsum()
    )

    # potential way using FOR loop (code start, needs to be finished)
    # select_rev_routes = gdf_Transit_link_ini_name['LONGNAME'].str.endswith('-')
    # for i in range(1, len(gdf_Transit_link_ini_name)):
    #     if select_rev_routes.iloc[i]:  # If NAME ends with '-'
    #         gdf_Transit_link_ini_name.at[i, 'LINKSEQ2'] = gdf_Transit_link_ini_name.at[i - 1, 'LINKSEQ2'] + 1
    #     else:
    #         gdf_Transit_link_ini_name.at[i, 'LINKSEQ2'] = 1  # Reset LINKSEQ if condition is not met

    # ------------------------------------------------------------------------------
    gs.print_to_console("write out Transit link shapefile", 3, True, logFile)

    # use merged geometry to create gdf
    gdf_Transit_link_final = gdf_Transit_link_ini_name.copy()

    # include select fields
    gdf_Transit_link_final = gdf_Transit_link_final[
        [
            "A",
            "B",
            "LINKID",
            "MODE",
            "OPERATOR",
            "NAME",
            "LONGNAME",
            "LINKSEQ",
            "LINKSEQ2",
            "STOPA",
            "STOPB",
            "DISTANCE",
            "TAZID",
            "LANES",
            "FT",
            "geometry",
        ]
    ]

    # export to shapefile
    path_out_Transit_Link_shp = path_outfolder_Transit / out_Transit_Link_shp

    gdf_Transit_link_final.to_file(path_out_Transit_Link_shp, driver="ESRI Shapefile")

    # ----------------------------------------------------------------------------------------
    # create Transit node shapefile
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("create Transit node shapefile", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("create initial Transit nodes", 3, True, logFile)

    # get nodes used with transit links
    # note: set() automatically handles uniqueness
    ds_A_Transit_unique = set(gdf_Transit_link_final["A"])
    ds_B_Transit_unique = set(gdf_Transit_link_final["B"])
    ds_N_Transit_unique = ds_A_Transit_unique.intersection(ds_B_Transit_unique)

    # create initial Transit nodes
    gdf_Transit_node_ini = gdf_Scenario_node_final.copy()
    gdf_Transit_node_ini = gdf_Transit_node_ini[gdf_Transit_node_ini["N"].isin(ds_N_Transit_unique)]

    # select fields
    gdf_Transit_node_ini = gdf_Transit_node_ini[["N", "X", "Y", "TAZID", "geometry"]]

    # ------------------------------------------------------------------------------
    gs.print_to_console("identify stop nodes by mode", 3, True, logFile)

    # add stops by mode columns
    gdf_Transit_node_ini_stop = gdf_Transit_node_ini.copy()

    gdf_Transit_node_ini_stop["STOP"] = 0
    gdf_Transit_node_ini_stop["STOP4"] = 0
    gdf_Transit_node_ini_stop["STOP5"] = 0
    gdf_Transit_node_ini_stop["STOP6"] = 0
    gdf_Transit_node_ini_stop["STOP7"] = 0
    gdf_Transit_node_ini_stop["STOP8"] = 0
    gdf_Transit_node_ini_stop["STOP9"] = 0

    # selectrion criteria for mode & stop node from Transit link file
    sel_Mode4_StopA = (gdf_Transit_link_final["MODE"] == 4) & (gdf_Transit_link_final["STOPA"] == 1)
    sel_Mode4_StopB = (gdf_Transit_link_final["MODE"] == 4) & (gdf_Transit_link_final["STOPB"] == 1)

    sel_Mode5_StopA = (gdf_Transit_link_final["MODE"] == 5) & (gdf_Transit_link_final["STOPA"] == 1)
    sel_Mode5_StopB = (gdf_Transit_link_final["MODE"] == 5) & (gdf_Transit_link_final["STOPB"] == 1)

    sel_Mode6_StopA = (gdf_Transit_link_final["MODE"] == 6) & (gdf_Transit_link_final["STOPA"] == 1)
    sel_Mode6_StopB = (gdf_Transit_link_final["MODE"] == 6) & (gdf_Transit_link_final["STOPB"] == 1)

    sel_Mode7_StopA = (gdf_Transit_link_final["MODE"] == 7) & (gdf_Transit_link_final["STOPA"] == 1)
    sel_Mode7_StopB = (gdf_Transit_link_final["MODE"] == 7) & (gdf_Transit_link_final["STOPB"] == 1)

    sel_Mode8_StopA = (gdf_Transit_link_final["MODE"] == 8) & (gdf_Transit_link_final["STOPA"] == 1)
    sel_Mode8_StopB = (gdf_Transit_link_final["MODE"] == 8) & (gdf_Transit_link_final["STOPB"] == 1)

    sel_Mode9_StopA = (gdf_Transit_link_final["MODE"] == 9) & (gdf_Transit_link_final["STOPA"] == 1)
    sel_Mode9_StopB = (gdf_Transit_link_final["MODE"] == 9) & (gdf_Transit_link_final["STOPB"] == 1)

    # get set of unique stop nodes for each mode
    ds_A_stop4_unique = set(gdf_Transit_link_final.loc[sel_Mode4_StopA, "A"])
    ds_B_stop4_unique = set(gdf_Transit_link_final.loc[sel_Mode4_StopB, "B"])
    ds_N_stop4_unique = ds_A_stop4_unique.intersection(ds_B_stop4_unique)

    ds_A_stop5_unique = set(gdf_Transit_link_final.loc[sel_Mode5_StopA, "A"])
    ds_B_stop5_unique = set(gdf_Transit_link_final.loc[sel_Mode5_StopB, "B"])
    ds_N_stop5_unique = ds_A_stop5_unique.intersection(ds_B_stop5_unique)

    ds_A_stop6_unique = set(gdf_Transit_link_final.loc[sel_Mode6_StopA, "A"])
    ds_B_stop6_unique = set(gdf_Transit_link_final.loc[sel_Mode6_StopB, "B"])
    ds_N_stop6_unique = ds_A_stop6_unique.intersection(ds_B_stop6_unique)

    ds_A_stop7_unique = set(gdf_Transit_link_final.loc[sel_Mode7_StopA, "A"])
    ds_B_stop7_unique = set(gdf_Transit_link_final.loc[sel_Mode7_StopB, "B"])
    ds_N_stop7_unique = ds_A_stop7_unique.intersection(ds_B_stop7_unique)

    ds_A_stop8_unique = set(gdf_Transit_link_final.loc[sel_Mode8_StopA, "A"])
    ds_B_stop8_unique = set(gdf_Transit_link_final.loc[sel_Mode8_StopB, "B"])
    ds_N_stop8_unique = ds_A_stop8_unique.intersection(ds_B_stop8_unique)

    ds_A_stop9_unique = set(gdf_Transit_link_final.loc[sel_Mode9_StopA, "A"])
    ds_B_stop9_unique = set(gdf_Transit_link_final.loc[sel_Mode9_StopB, "B"])
    ds_N_stop9_unique = ds_A_stop9_unique.intersection(ds_B_stop9_unique)

    # populate stop by mode fields
    gdf_Transit_node_ini_stop.loc[
        gdf_Transit_node_ini_stop["N"].isin(ds_N_stop4_unique), "STOP4"
    ] = 1
    gdf_Transit_node_ini_stop.loc[
        gdf_Transit_node_ini_stop["N"].isin(ds_N_stop5_unique), "STOP5"
    ] = 1
    gdf_Transit_node_ini_stop.loc[
        gdf_Transit_node_ini_stop["N"].isin(ds_N_stop6_unique), "STOP6"
    ] = 1
    gdf_Transit_node_ini_stop.loc[
        gdf_Transit_node_ini_stop["N"].isin(ds_N_stop7_unique), "STOP7"
    ] = 1
    gdf_Transit_node_ini_stop.loc[
        gdf_Transit_node_ini_stop["N"].isin(ds_N_stop8_unique), "STOP8"
    ] = 1
    gdf_Transit_node_ini_stop.loc[
        gdf_Transit_node_ini_stop["N"].isin(ds_N_stop9_unique), "STOP9"
    ] = 1

    gdf_Transit_node_ini_stop.loc[
        (gdf_Transit_node_ini_stop["STOP4"] == 1)
        | (gdf_Transit_node_ini_stop["STOP5"] == 1)
        | (gdf_Transit_node_ini_stop["STOP6"] == 1)
        | (gdf_Transit_node_ini_stop["STOP7"] == 1)
        | (gdf_Transit_node_ini_stop["STOP8"] == 1)
        | (gdf_Transit_node_ini_stop["STOP9"] == 1),
        "STOP",
    ] = 1

    # ------------------------------------------------------------------------------
    gs.print_to_console("write out Transit node shapefile", 3, True, logFile)

    # use merged geometry to create gdf
    gdf_Transit_node_final = gdf_Transit_node_ini_stop.copy()

    # sort data
    gdf_Scenario_node_final = gdf_Scenario_node_final.sort_values(
        by=["N"], ascending=True, ignore_index=True
    )

    # reorganize columns
    gdf_Transit_node_final = gdf_Transit_node_final[
        ["N", "X", "Y", "STOP", "STOP4", "STOP5", "STOP6", "STOP7", "STOP8", "STOP9", "geometry"]
    ]
    gdf_Transit_node_final = gpd.GeoDataFrame(gdf_Transit_node_final)

    # export to shapefile
    path_out_Transit_Node_shp = path_outfolder_Transit / out_Transit_Node_shp

    gdf_Transit_node_final.to_file(path_out_Transit_Node_shp, driver="ESRI Shapefile")

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_TransitShp = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_TransitShp - time_begin_TransitShp), 2, True, logFile
    )

    # ============================================================================================================
    # Create Walk Buffer File
    # ============================================================================================================
    gs.print_to_console("Create Walk Buffer File...", 1, True, logFile)

    # get time (in seconds)
    time_begin_WalkBuff = datetime.now()

    # ----------------------------------------------------------------------------------------
    # separte local & non-local transit
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("separte local & non-local transit", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("select local bus from Transit links", 3, True, logFile)

    # filter Transit link data for local bus
    gdf_Transit_link_lcl = gdf_Transit_link_final.copy()

    gdf_Transit_link_lcl = gdf_Transit_link_lcl[gdf_Transit_link_lcl["MODE"] == 4]

    # add local buffer field
    gdf_Transit_link_lcl["Buf_Local"] = 1

    # drop duplicate records
    gdf_Transit_link_lcl_unique = gdf_Transit_link_lcl.drop_duplicates(
        subset=["A", "B"], keep="first", ignore_index=True
    )

    # dissolve to create 1 multi-line feature
    gdf_Transit_link_lcl_unique_dis = gdf_Transit_link_lcl_unique.dissolve()

    # select fields
    gdf_Transit_link_lcl_unique_dis = gdf_Transit_link_lcl_unique_dis[["Buf_Local", "geometry"]]

    # ------------------------------------------------------------------------------
    gs.print_to_console("select Premium (non-local) stops from Transit nodes", 3, True, logFile)

    # filter Transit node data for premium mode (non-local bus) stops
    gdf_Transit_node_prem = gdf_Transit_node_final.copy()

    gdf_Transit_node_prem = gdf_Transit_node_prem[
        (gdf_Transit_node_prem["STOP5"] == 1)
        | (gdf_Transit_node_prem["STOP6"] == 1)
        | (gdf_Transit_node_prem["STOP7"] == 1)
        | (gdf_Transit_node_prem["STOP8"] == 1)
        | (gdf_Transit_node_prem["STOP9"] == 1)
    ]

    # add premium buffer field
    gdf_Transit_node_prem["Buf_Premium"] = 1

    # drop duplicate records
    gdf_Transit_node_prem_unique = gdf_Transit_node_prem.drop_duplicates(
        subset="N", keep="first", ignore_index=True
    )

    # dissolve to create 1 multi-point feature
    gdf_Transit_node_prem_unique_dis = gdf_Transit_node_prem_unique.dissolve()

    # select fields
    gdf_Transit_node_prem_unique_dis = gdf_Transit_node_prem_unique_dis[["Buf_Premium", "geometry"]]

    # ----------------------------------------------------------------------------------------
    # create Transit buffers
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("create Transit buffers", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("create local bus buffer", 3, True, logFile)

    # create buffer
    gdf_Transit_link_lcl_unique_dis_buf = gdf_Transit_link_lcl_unique_dis.copy()

    # create buffer
    # note: reset buffer distance to meters (1609.344 m = 1 mi)
    BuffDist_local_meters = BuffDist_local * 1609.344

    gdf_Transit_link_lcl_unique_dis_buf["geometry"] = gdf_Transit_link_lcl_unique_dis_buf.buffer(
        BuffDist_local_meters
    )

    # calculate area for checking
    gdf_Transit_link_lcl_unique_dis_buf["chk_AreaLoc"] = gdf_Transit_link_lcl_unique_dis_buf[
        "geometry"
    ].area

    # ------------------------------------------------------------------------------
    gs.print_to_console("create premium (non-local) buffer", 3, True, logFile)

    # create buffer
    gdf_Transit_node_prem_unique_dis_buf = gdf_Transit_node_prem_unique_dis.copy()

    # create buffer
    # note: reset buffer distance to meters (1609.344 m = 1 mi)
    BuffDist_premium_meters = BuffDist_premium * 1609.344

    gdf_Transit_node_prem_unique_dis_buf["geometry"] = gdf_Transit_node_prem_unique_dis_buf.buffer(
        BuffDist_premium_meters
    )

    # calculate area for checking
    gdf_Transit_node_prem_unique_dis_buf["chk_AreaPrem"] = gdf_Transit_node_prem_unique_dis_buf[
        "geometry"
    ].area

    # ------------------------------------------------------------------------------
    gs.print_to_console("combine local bus & premium buffers", 3, True, logFile)

    # union local bus & premium buffers
    gdf_Transit_lclprem_buf = gdf_Transit_link_lcl_unique_dis_buf.overlay(
        gdf_Transit_node_prem_unique_dis_buf, how="union"
    )

    # add combined buffer fields
    sel_BufBoth = (gdf_Transit_lclprem_buf["Buf_Local"] == 1) & (
        gdf_Transit_lclprem_buf["Buf_Premium"] == 1
    )
    sel_BufEither = (gdf_Transit_lclprem_buf["Buf_Local"] == 1) | (
        gdf_Transit_lclprem_buf["Buf_Premium"] == 1
    )

    gdf_Transit_lclprem_buf.loc[sel_BufBoth == 1, "Buf_Both"] = 1
    gdf_Transit_lclprem_buf.loc[sel_BufEither == 1, "Buf_Either"] = 1

    # fill na with 0
    gdf_Transit_lclprem_buf = gdf_Transit_lclprem_buf.fillna(0)

    # calculate buffer areas
    gdf_Transit_lclprem_buf["chk_AreaComb"] = gdf_Transit_lclprem_buf["geometry"].area

    # select fields
    gdf_Transit_lclprem_buf = gdf_Transit_lclprem_buf[
        [
            "Buf_Local",
            "Buf_Premium",
            "Buf_Both",
            "Buf_Either",
            "chk_AreaLoc",
            "chk_AreaPrem",
            "chk_AreaComb",
            "geometry",
        ]
    ]

    # ----------------------------------------------------------------------------------------
    # calculate walk buffer percent
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("calculate walk buffer percent", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate TAZ area", 3, True, logFile)

    # calculate TAZ area
    gdf_TAZ_ini = gdf_TAZ.copy()

    gdf_TAZ_ini["AreaTAZ"] = gdf_TAZ_ini["geometry"].area

    gdf_TAZ_ini = gdf_TAZ_ini[["TAZID", "AreaTAZ", "WALK100", "geometry"]]

    # ------------------------------------------------------------------------------
    gs.print_to_console("intersect TAZ & walk buffer polygon", 3, True, logFile)

    # intersect TAZ & walk buffer
    gdf_TAZ_walkbuf_intersect = gdf_TAZ_ini.overlay(gdf_Transit_lclprem_buf, how="intersection")

    # calculate area fields
    gdf_TAZ_walkbuf_intersect["chk_AreaIntersect"] = gdf_TAZ_walkbuf_intersect["geometry"].area

    gdf_TAZ_walkbuf_intersect.loc[(gdf_TAZ_walkbuf_intersect["Buf_Local"] == 1), "AreaLocal"] = (
        gdf_TAZ_walkbuf_intersect["geometry"].area
    )
    gdf_TAZ_walkbuf_intersect.loc[(gdf_TAZ_walkbuf_intersect["Buf_Premium"] == 1), "AreaPrem"] = (
        gdf_TAZ_walkbuf_intersect["geometry"].area
    )
    gdf_TAZ_walkbuf_intersect.loc[(gdf_TAZ_walkbuf_intersect["Buf_Either"] == 1), "AreaComb"] = (
        gdf_TAZ_walkbuf_intersect["geometry"].area
    )

    gdf_TAZ_walkbuf_intersect = gdf_TAZ_walkbuf_intersect.fillna(0)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate Walk Buffer percent", 3, True, logFile)

    # create initial walk buffere dataframe
    gdf_TAZ_walkbuf_intersect_pct = gdf_TAZ_walkbuf_intersect.copy()

    # calculate walk buffer % fields
    gdf_TAZ_walkbuf_intersect_pct["WalkLocal"] = (
        gdf_TAZ_walkbuf_intersect_pct["AreaLocal"] / gdf_TAZ_walkbuf_intersect_pct["AreaTAZ"] * 100
    )
    gdf_TAZ_walkbuf_intersect_pct["WalkPrem"] = (
        gdf_TAZ_walkbuf_intersect_pct["AreaPrem"] / gdf_TAZ_walkbuf_intersect_pct["AreaTAZ"] * 100
    )
    gdf_TAZ_walkbuf_intersect_pct["WalkComb"] = (
        gdf_TAZ_walkbuf_intersect_pct["AreaComb"] / gdf_TAZ_walkbuf_intersect_pct["AreaTAZ"] * 100
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("summarize data by TAZID", 3, True, logFile)

    # sum walk buffer % by TAZID
    df_WalkBuffer_ini_byTAZID = gdf_TAZ_walkbuf_intersect_pct.copy()

    df_WalkBuffer_ini_byTAZID = df_WalkBuffer_ini_byTAZID[
        ["TAZID", "WalkLocal", "WalkPrem", "WalkComb", "AreaLocal", "AreaPrem", "AreaComb"]
    ]

    df_WalkBuffer_ini_byTAZID = df_WalkBuffer_ini_byTAZID.groupby("TAZID").sum().reset_index()

    # round to 1 decimal place
    df_WalkBuffer_ini_byTAZID["WalkLocal"] = df_WalkBuffer_ini_byTAZID["WalkLocal"].round(0)
    df_WalkBuffer_ini_byTAZID["WalkPrem"] = df_WalkBuffer_ini_byTAZID["WalkPrem"].round(0)
    df_WalkBuffer_ini_byTAZID["WalkComb"] = df_WalkBuffer_ini_byTAZID["WalkComb"].round(0)

    # ------------------------------------------------------------------------------
    gs.print_to_console("create final Walk Buffer shapefile", 3, True, logFile)

    # join to TAZ shapefile
    gdf_TAZ_WalkBuffer = pd.DataFrame.merge(
        gdf_TAZ_ini, df_WalkBuffer_ini_byTAZID, how="left", left_on="TAZID", right_on="TAZID"
    )

    # fill na data
    gdf_TAZ_WalkBuffer = gdf_TAZ_WalkBuffer.fillna(0)

    # calculate final walk % field
    gdf_TAZ_WalkBuffer["WalkPct"] = gdf_TAZ_WalkBuffer["WalkComb"]
    gdf_TAZ_WalkBuffer.loc[gdf_TAZ_WalkBuffer["WALK100"] > 0, "WalkPct"] = gdf_TAZ_WalkBuffer[
        "WALK100"
    ]

    # write out final Walk Buffer table & shapefile
    gdf_TAZ_WalkBuffer = gdf_TAZ_WalkBuffer[
        [
            "TAZID",
            "WalkPct",
            "WALK100",
            "WalkComb",
            "WalkLocal",
            "WalkPrem",
            "AreaTAZ",
            "AreaComb",
            "AreaLocal",
            "AreaPrem",
            "geometry",
        ]
    ].sort_values(by="TAZID", ascending=True, ignore_index=True)

    # export to shapefile
    path_out_WalkBuffer_shp = path_outfolder_WalkBuffer / out_WalkBuffer_shp

    gdf_TAZ_WalkBuffer.to_file(path_out_WalkBuffer_shp, driver="ESRI Shapefile")

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_WalkBuff = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_WalkBuff - time_begin_WalkBuff), 2, True, logFile
    )

    # ============================================================================================================
    # Calculate Intersection Density
    # ============================================================================================================
    gs.print_to_console("Calculate Intersection Density...", 1, True, logFile)

    # get time (in seconds)
    time_begin_IntDensity = datetime.now()

    # ----------------------------------------------------------------------------------------
    # calculate TAZ-Level Intersection Density for Base-Year
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("calculate TAZ-Level Intersection Density for Base-Year", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate hexagon area", 3, True, logFile)

    # calculate hexagon area
    gdf_StreetConHex_area = gdf_StreetConHex.copy()

    gdf_StreetConHex_area["area_hex"] = gdf_StreetConHex_area.geometry.area

    # ------------------------------------------------------------------------------
    gs.print_to_console("intersect hexagon & TAZ", 3, True, logFile)

    # intersect hexagons & TAZ
    gdf_hex_TAZ_intersect = gpd.overlay(gdf_StreetConHex_area, gdf_TAZ, how="intersection")[
        ["hex_id", "TAZID", "Tot_Point", "area_hex", "geometry"]
    ]

    # ------------------------------------------------------------------------------
    gs.print_to_console("proportion hexagon 'Tot_Point' to intersected polygons", 3, True, logFile)

    # calculate the area of intersected polygons
    gdf_hex_TAZ_intersect_den = gdf_hex_TAZ_intersect.copy()

    gdf_hex_TAZ_intersect_den["area_hexTAZ"] = gdf_hex_TAZ_intersect_den.geometry.area

    # calculate the proportion of the intersection area relative to the hexagon area
    gdf_hex_TAZ_intersect_den["area_proportion"] = (
        gdf_hex_TAZ_intersect_den["area_hexTAZ"] / gdf_hex_TAZ_intersect_den["area_hex"]
    )

    # proportionally distribute hexagon 'Tot_Point' based on the proportion of the intersected area
    gdf_hex_TAZ_intersect_den["proportional_Points"] = (
        gdf_hex_TAZ_intersect_den["Tot_Point"] * gdf_hex_TAZ_intersect_den["area_proportion"]
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("aggregate proportional points by TAZ", 3, True, logFile)

    # aggregate proportional points by TAZ
    df_TAZ_pointden = (
        gdf_hex_TAZ_intersect_den.groupby("TAZID")
        .agg({"proportional_Points": "sum"})
        .rename(columns={"proportional_Points": "Points_TAZ"})
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("join to TAZ gdf & finish calculation", 3, True, logFile)

    # calculate TAZ area in square km
    gdf_TAZ_BYden = gdf_TAZ.copy().sort_values(by="TAZID")

    gdf_TAZ_BYden["TAZ_km2"] = gdf_TAZ_BYden.geometry.area / 1_000_000

    # join aggregated sums back to the original TAZ GeoDataFrame & fill missing data with 0
    gdf_TAZ_BYden = gdf_TAZ_BYden.join(df_TAZ_pointden, how="left", on="TAZID")

    gdf_TAZ_BYden["Points_TAZ"] = gdf_TAZ_BYden["Points_TAZ"].fillna(0)

    # calcualte intersection density
    gdf_TAZ_BYden["IntDen_BY"] = gdf_TAZ_BYden["Points_TAZ"] / gdf_TAZ_BYden["TAZ_km2"]

    # filter columns
    gdf_TAZ_BYden = gdf_TAZ_BYden[
        [
            "TAZID",
            "CO_TAZID",
            "SUBAREAID",
            "CO_NAME",
            "IntDen_BY",
            "Points_TAZ",
            "TAZ_km2",
            "geometry",
        ]
    ]

    # ----------------------------------------------------------------------------------------
    # calculate Intersection Density for Forecast Year
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("calculate Intersection Density for Forecast Year", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console(
        "filter greenspace percent file for hexagon base year & scenario (network) year",
        3,
        True,
        logFile,
    )

    # filter green field percent for base year (of hexagon file)
    df_GreenPct_BY = df_GreenPct[["TAZID", str(StreetConHex_BaseYear)]].rename(
        columns={str(StreetConHex_BaseYear): "GrnPct_BY"}
    )

    # filter green field percent for network year
    df_GreenPct_SY = df_GreenPct[["TAZID", str(NetworkYear)]].rename(
        columns={str(NetworkYear): "GrnPct_SY"}
    )

    # filter green field percent for network year
    df_GreenPct_yr = pd.merge(df_GreenPct_BY, df_GreenPct_SY, on="TAZID", how="left").sort_values(
        by="TAZID"
    )

    # ------------------------------------------------------------------------------
    gs.print_to_console("estimate intersection density from greenspace percent", 3, True, logFile)

    df_GreenPct_yr_den = df_GreenPct_yr.copy()

    # define equation parameters then estimate base & scenario year intersection density
    #   note: if Greenspace % = -1, set intersection density to 0
    GreenPct_coef = -17.5359
    GreenPct_cons = 20.9744

    df_GreenPct_yr_den["est_BY"] = df_GreenPct_yr_den["GrnPct_BY"] * GreenPct_coef + GreenPct_cons
    df_GreenPct_yr_den["est_SY"] = df_GreenPct_yr_den["GrnPct_SY"] * GreenPct_coef + GreenPct_cons

    df_GreenPct_yr_den.loc[df_GreenPct_yr_den["GrnPct_BY"] == -1, "est_BY"] = 0
    df_GreenPct_yr_den.loc[df_GreenPct_yr_den["GrnPct_SY"] == -1, "est_SY"] = 0

    # calculate intersection density change
    df_GreenPct_yr_den["IntDen_dif"] = df_GreenPct_yr_den["est_SY"] - df_GreenPct_yr_den["est_BY"]

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate scenario intersection density", 3, True, logFile)

    # join estimated intersection density & fill missing data with 0
    gdf_TAZ_IntDen = gdf_TAZ_BYden.copy()

    gdf_TAZ_IntDen = pd.merge(gdf_TAZ_IntDen, df_GreenPct_yr_den, how="left", on="TAZID").fillna(0)

    # calculate scenario year intersection density
    gdf_TAZ_IntDen["IntDen"] = gdf_TAZ_IntDen["IntDen_BY"] + gdf_TAZ_IntDen["IntDen_dif"]

    # ensure interesection density does not go negative
    #  note: overwrite negative values with base year intersection density scaled by ratio of 'GrnPct_BY'/'GrnPct_SY'
    gdf_TAZ_IntDen.loc[gdf_TAZ_IntDen["IntDen"] < 0, "IntDen"] = (
        gdf_TAZ_IntDen["IntDen_BY"] * gdf_TAZ_IntDen["GrnPct_BY"] / gdf_TAZ_IntDen["GrnPct_SY"]
    )

    # filter columns
    gdf_TAZ_IntDen = gdf_TAZ_IntDen[
        [
            "TAZID",
            "CO_TAZID",
            "SUBAREAID",
            "CO_NAME",
            "IntDen",
            "IntDen_BY",
            "Points_TAZ",
            "TAZ_km2",
            "IntDen_dif",
            "est_SY",
            "est_BY",
            "GrnPct_SY",
            "GrnPct_BY",
            "geometry",
        ]
    ].rename(columns={"Points_TAZ": "IntPts_BY"})

    # ------------------------------------------------------------------------------
    gs.print_to_console("write out intersection density files", 3, True, logFile)

    # write to shapefile
    gdf_TAZ_IntDen.to_file(
        path_outfolder_IntDensity / f"{out_IntDensity}.shp", driver="ESRI Shapefile"
    )

    # write to csv file
    df_TAZ_IntDen = gdf_TAZ_IntDen.drop(columns="geometry")

    df_TAZ_IntDen.to_csv(path_outfolder_IntDensity / f"_{out_IntDensity}.csv", index=False)

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_IntDensity = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_IntDensity - time_begin_IntDensity), 2, True, logFile
    )

    # ============================================================================================================
    # Calculate IMZ Trips
    # ============================================================================================================
    gs.print_to_console("Calculate IMZ Trips...", 1, True, logFile)

    # get time (in seconds)
    time_begin_IMZ = datetime.now()

    # ----------------------------------------------------------------------------------------
    # calculate IMZ By Taz
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("calculate IMZ by TAZ", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("spatial join uta imz zones with taz shapefile", 3, True, logFile)

    # Create centroid GeoDataFrame from gdf_TAZ
    gdf_UTA_IMZ = gdf_UTA_IMZ.to_crs(gdf_TAZ.crs)
    gdf_TAZ["centroid"] = gdf_TAZ.geometry.centroid
    gdf_TAZ_centroids = gpd.GeoDataFrame(
        gdf_TAZ.drop(columns="geometry"), geometry=gdf_TAZ["centroid"], crs=gdf_TAZ.crs
    )

    # Spatial join with gdf_UTA_IMZ
    joined = gpd.sjoin(gdf_TAZ_centroids, gdf_UTA_IMZ, how="left", predicate="intersects")
    df_imz = joined[["TAZID", "IMZ_ID", "IMZ_NAME", "YEAR"]]

    # Prep Geodataframe
    gdf_TAZ_geom = gdf_TAZ[["TAZID", "geometry"]]
    gdf_imz = df_imz.merge(gdf_TAZ_geom, on="TAZID", how="left")

    # Filter to network year
    gdf_imz = gdf_imz[gdf_imz["YEAR"] <= NetworkYear]
    gdf_imz = gpd.GeoDataFrame(gdf_imz)

    # ----------------------------------------------------------------------------------------
    # calculate imz door-to-door share
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("calculate imz door-to-door share", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console(
        "spatial join scenario transit nodes with taz-imz geodataframe", 3, True, logFile
    )

    # Calculate number and amount of transit nodes within each imz zone
    gdf_transit_nodes_d2d = gdf_Transit_node_final[gdf_Transit_node_final["STOP"] > 0].copy()
    gdf_transit_nodes_d2d["STOP"] = (
        gdf_transit_nodes_d2d["STOP4"]
        + gdf_transit_nodes_d2d["STOP5"]
        + gdf_transit_nodes_d2d["STOP6"]
        + gdf_transit_nodes_d2d["STOP7"]
        + gdf_transit_nodes_d2d["STOP8"]
        + gdf_transit_nodes_d2d["STOP9"]
    )

    # Transit nodes within polygons
    gdf_imz_d2d_inside = gpd.sjoin(
        gdf_imz, gdf_transit_nodes_d2d, how="left", predicate="contains"
    ).fillna(0)

    # Calculate additional CRT stops that don't exist within the imz zones, but are located within 0.5 miles of the outer boundary.
    gdf_UTA_IMZ_crt_buffered = gdf_UTA_IMZ.copy()
    gdf_UTA_IMZ_crt_buffered["geometry"] = gdf_UTA_IMZ.geometry.buffer(buffer_crt_m)

    # subtract original stops to only get "donut" area
    gdf_UTA_IMZ_crt_donut = gdf_UTA_IMZ_crt_buffered.copy()
    gdf_UTA_IMZ_crt_donut["geometry"] = gdf_UTA_IMZ_crt_buffered.geometry.difference(
        gdf_UTA_IMZ.geometry
    )

    # filter to only crt stops
    gdf_transit_nodes_d2d_crt = gdf_transit_nodes_d2d[gdf_transit_nodes_d2d["STOP8"] > 0].copy()
    gdf_transit_nodes_d2d_crt[["STOP4", "STOP5", "STOP6", "STOP7", "STOP9"]] = 0
    gdf_transit_nodes_d2d_crt["STOP"] = gdf_transit_nodes_d2d_crt["STOP8"]

    # join to get total number of additional crt stops by zone
    gdf_nearby_crt_only = gpd.sjoin(
        gdf_UTA_IMZ_crt_donut[["IMZ_ID", "geometry"]],
        gdf_transit_nodes_d2d_crt,
        how="left",
        predicate="contains",
    )
    df_nearby_stop8 = (
        gdf_nearby_crt_only.groupby("IMZ_ID", as_index=False)["STOP8"]
        .sum()
        .rename(columns={"STOP8": "STOP8_nearby"})
    )

    # Calculate additional LRT stops that don't exist within the imz zones, but are located within 0.1 miles of the outer boundary.
    gdf_UTA_IMZ_lrt_buffered = gdf_UTA_IMZ.copy()
    gdf_UTA_IMZ_lrt_buffered["geometry"] = gdf_UTA_IMZ.geometry.buffer(buffer_lrt_m)

    # subtract original stops to only get "donut" area
    gdf_UTA_IMZ_lrt_donut = gdf_UTA_IMZ_lrt_buffered.copy()
    gdf_UTA_IMZ_lrt_donut["geometry"] = gdf_UTA_IMZ_lrt_buffered.geometry.difference(
        gdf_UTA_IMZ.geometry
    )

    # filter to only lrt stops
    gdf_transit_nodes_d2d_lrt = gdf_transit_nodes_d2d[gdf_transit_nodes_d2d["STOP7"] > 0].copy()
    gdf_transit_nodes_d2d_lrt[["STOP4", "STOP5", "STOP6", "STOP8", "STOP9"]] = 0
    gdf_transit_nodes_d2d_lrt["STOP"] = gdf_transit_nodes_d2d_lrt["STOP7"]

    # join to get total number of additional lrt stops by zone
    gdf_nearby_lrt_only = gpd.sjoin(
        gdf_UTA_IMZ_lrt_donut[["IMZ_ID", "geometry"]],
        gdf_transit_nodes_d2d_lrt,
        how="left",
        predicate="contains",
    )
    df_nearby_stop7 = (
        gdf_nearby_lrt_only.groupby("IMZ_ID", as_index=False)["STOP7"]
        .sum()
        .rename(columns={"STOP7": "STOP7_nearby"})
    )

    # Sum up number of stops per zone, and add in additional CRT stops within close proximity to zone
    stop_fields = ["STOP", "STOP4", "STOP5", "STOP6", "STOP7", "STOP8", "STOP9"]
    gdf_zone_agg = gdf_imz_d2d_inside.groupby("IMZ_ID")[stop_fields].sum().reset_index()
    gdf_zone_agg = gdf_zone_agg[pd.to_numeric(gdf_zone_agg["IMZ_ID"], errors="coerce") > 0]

    # merge additional CRT stops
    gdf_zone_agg = gdf_zone_agg.merge(df_nearby_stop8, on="IMZ_ID", how="left").fillna(
        {"STOP8_nearby": 0}
    )
    gdf_zone_agg["STOP8"] += gdf_zone_agg["STOP8_nearby"]
    gdf_zone_agg = gdf_zone_agg.drop(columns="STOP8_nearby")

    # merge additional LRT stops
    gdf_zone_agg = gdf_zone_agg.merge(df_nearby_stop7, on="IMZ_ID", how="left").fillna(
        {"STOP7_nearby": 0}
    )
    gdf_zone_agg["STOP7"] += gdf_zone_agg["STOP7_nearby"]
    gdf_zone_agg = gdf_zone_agg.drop(columns="STOP7_nearby")

    # calculate rail and bus stop totals
    gdf_zone_agg_short = gdf_zone_agg.copy()
    gdf_zone_agg_short["CRT"] = gdf_zone_agg_short["STOP8"]
    gdf_zone_agg_short["LRT"] = gdf_zone_agg_short["STOP7"]
    gdf_zone_agg_short["RAIL"] = gdf_zone_agg_short["CRT"] + gdf_zone_agg_short["LRT"]
    gdf_zone_agg_short["BUS"] = (
        gdf_zone_agg_short["STOP4"]
        + gdf_zone_agg_short["STOP5"]
        + gdf_zone_agg_short["STOP6"]
        + gdf_zone_agg_short["STOP9"]
    )
    gdf_zone_agg_short = gdf_zone_agg_short[["IMZ_ID", "BUS", "RAIL"]]

    # ------------------------------------------------------------------------------
    gs.print_to_console(
        "calcualte percent drive-transit area in each imz district", 3, True, logFile
    )

    transit_nodes = gdf_transit_nodes_d2d.copy()
    uta_zones = gdf_UTA_IMZ.copy()
    uta_zones = uta_zones[uta_zones["YEAR"] <= NetworkYear]
    uta_zones = uta_zones.dissolve(by=["IMZ_ID", "IMZ_NAME"], as_index=False)

    # Ensure everything is in a projected CRS
    transit_nodes = transit_nodes.to_crs(epsg=26912)
    uta_zones = uta_zones.to_crs(transit_nodes.crs)

    # Define buffer distances in meters
    buffer_05_miles = 0.5 * 1609.34
    buffer_025_miles = 0.25 * 1609.34

    # --- STEP 1: Create buffers ---
    buffer_05 = transit_nodes[(transit_nodes[["STOP7", "STOP8"]] > 0).any(axis=1)].copy()
    buffer_05["geometry"] = buffer_05.buffer(buffer_05_miles)

    buffer_025 = transit_nodes[
        (transit_nodes[["STOP4", "STOP5", "STOP6", "STOP9"]] > 0).any(axis=1)
    ].copy()
    buffer_025["geometry"] = buffer_025.buffer(buffer_025_miles)

    # Combine buffers
    all_buffers = pd.concat([buffer_05, buffer_025], ignore_index=True)
    all_buffers = gpd.GeoDataFrame(all_buffers, geometry="geometry", crs=transit_nodes.crs)

    # --- STEP 2: Union buffers ---
    access_area_union = unary_union(all_buffers.geometry)

    # --- STEP 3 & 4: Subtract and compute percentages ---
    def calc_inaccessible_percentage(poly_geom, access_union_geom):
        if not poly_geom.is_valid:
            poly_geom = poly_geom.buffer(0)
        total_area = poly_geom.area
        accessible_geom = poly_geom.intersection(access_union_geom)
        accessible_area = accessible_geom.area
        inaccessible_area = total_area - accessible_area
        return (inaccessible_area / total_area) * 100 if total_area > 0 else 0

    # Apply to all IMZ polygons
    uta_zones["pct_drive_transit"] = uta_zones.geometry.apply(
        lambda geom: calc_inaccessible_percentage(geom, access_area_union)
    )
    uta_zones["pct_drive_transit"] = uta_zones["pct_drive_transit"] / 100
    uta_zones_pct = uta_zones[["IMZ_ID", "IMZ_NAME", "pct_drive_transit"]]

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate transit conneciton score", 3, True, logFile)

    df_imz_data = gdf_zone_agg_short.copy()
    df_imz_data = df_imz_data.merge(uta_zones_pct, on=["IMZ_ID"], how="left")

    # calculate transit scores
    df_imz_data["BUS_NUM"] = df_imz_data["BUS"] * 0.01
    df_imz_data["Transit_Connection_Score"] = (
        df_imz_data["RAIL"] + df_imz_data["BUS_NUM"]
    ) * df_imz_data["pct_drive_transit"]

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate door-to-door share using lookup table", 3, True, logFile)

    # function to get match transit conneciton score with lookup table to get d2d share
    def get_d2d_share(score, d2d_share):
        for _, row in d2d_share.iterrows():
            if (
                score > row["min-score"] or (score == 0 and row["min-score"] == 0)
            ) and score <= row["max-score"]:
                return row["d2d-share"]
        return pd.NA

    # calculate door-to-door share using lookup table
    df_imz_d2d = df_imz_data.copy()

    df_imz_d2d["D2D_Share"] = df_imz_data["Transit_Connection_Score"].apply(
        lambda score: get_d2d_share(score, df_d2d_share)
    )
    df_imz_d2d = df_imz_d2d[["IMZ_ID", "IMZ_NAME", "D2D_Share"]]

    # ----------------------------------------------------------------------------------------
    # calculate imz demand
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("calculate imz demand", 2, True, logFile)

    # ------------------------------------------------------------------------------
    gs.print_to_console("calculate demand variable used for estimation", 3, True, logFile)

    # prep taz, imz, and door to door tables
    df_TAZ = pd.DataFrame(gdf_TAZ_geom).drop(columns="geometry")
    df_IMZ = pd.DataFrame(gdf_imz).drop(columns={"geometry", "YEAR"})
    df_d2d = df_imz_d2d.copy()

    # prep se and urbanization files
    df_SE_IMZ = df_SE.copy()
    df_SE_IMZ = df_SE_IMZ[["Z", "HHPOP", "RETEMP"]]
    df_Urb_IMZ = df_Urb[["Z", "DEVACRES"]]

    # merge all relavant information into one df
    df_IMZ = df_IMZ.merge(df_d2d, on=["IMZ_ID", "IMZ_NAME"], how="left").rename(
        columns={"d2d_share_est": "d2d_share"}
    )
    df_IMZ = df_IMZ.drop_duplicates()
    df_TAZ_IMZ = df_TAZ.merge(df_IMZ, on="TAZID", how="left")
    df_TAZ_IMZ = df_TAZ_IMZ.merge(df_SE_IMZ, left_on="TAZID", right_on="Z", how="left").drop(
        columns={"Z"}
    )
    df_TAZ_IMZ = df_TAZ_IMZ.merge(df_Urb_IMZ, left_on="TAZID", right_on="Z", how="left")

    # caclulate additional information & cleanup
    df_TAZ_IMZ["DEMAND_VAR"] = (df_TAZ_IMZ["HHPOP"] + df_TAZ_IMZ["RETEMP"]) / df_TAZ_IMZ["DEVACRES"]
    df_TAZ_IMZ["D2D_Share"] = df_TAZ_IMZ["D2D_Share"].fillna(0)

    # ------------------------------------------------------------------------------
    gs.print_to_console("use demand model to estimate trips at TAZ level", 3, True, logFile)

    df_TAZ_IMZ_2 = df_TAZ_IMZ.copy()

    # calculate imz trips at taz level
    df_TAZ_IMZ_2["EST_TRIPS"] = np.where(
        df_TAZ_IMZ_2["IMZ_ID"].notnull(),
        coef_demand * (df_TAZ_IMZ_2["HHPOP"] + df_TAZ_IMZ_2["RETEMP"]) / df_TAZ_IMZ_2["DEVACRES"],
        0,
    )

    df_TAZ_IMZ_2["D2D_TRIPS"] = df_TAZ_IMZ_2["EST_TRIPS"] * df_TAZ_IMZ_2["D2D_Share"]

    # ------------------------------------------------------------------------------
    gs.print_to_console("summarize estimated imz trips at the imz level", 3, True, logFile)

    # total d2d trips by imz zone
    imz_totals = (
        df_TAZ_IMZ_2.groupby(["IMZ_ID", "IMZ_NAME"])[["EST_TRIPS", "D2D_TRIPS"]].sum().reset_index()
    )
    imz_totals = imz_totals.rename(columns={"EST_TRIPS": "TOT_TRIPS"})
    imz_totals["FLM_TRIPS"] = imz_totals["TOT_TRIPS"] - imz_totals["D2D_TRIPS"]

    # round to 2 decimal places
    imz_totals["D2D_TRIPS"] = imz_totals["D2D_TRIPS"].round(2)
    imz_totals["FLM_TRIPS"] = imz_totals["FLM_TRIPS"].round(2)
    imz_totals["TOT_TRIPS"] = (imz_totals["D2D_TRIPS"] + imz_totals["FLM_TRIPS"]).round(2)

    # only keep D2D trips since we can't model FLM_TRIPS at this point
    imz_totals = imz_totals[["IMZ_ID", "IMZ_NAME", "D2D_TRIPS"]]

    # df_TAZ_IMZ_final = df_TAZ_IMZ_2[['TAZID','IMZ_ID','IMZ_NAME','EST_TRIPS','D2D_TRIPS']].copy()
    # df_TAZ_IMZ_final = df_TAZ_IMZ_final.rename(columns={'EST_TRIPS':'TOT_TRIPS'})
    # df_TAZ_IMZ_final['FLM_TRIPS'] = df_TAZ_IMZ_final['TOT_TRIPS'] - df_TAZ_IMZ_final['D2D_TRIPS']
    # df_TAZ_IMZ_final['D2D_TRIPS'] = df_TAZ_IMZ_final['D2D_TRIPS'].round(2)
    # df_TAZ_IMZ_final['FLM_TRIPS'] = df_TAZ_IMZ_final['FLM_TRIPS'].round(2)
    # df_TAZ_IMZ_final['TOT_TRIPS'] = (df_TAZ_IMZ_final['D2D_TRIPS'] + df_TAZ_IMZ_final['FLM_TRIPS']).round(2)

    df_TAZ_IMZ_lookup = df_TAZ_IMZ_2[["TAZID", "IMZ_ID", "IMZ_NAME"]].copy()

    # write to csv file
    path_out_imz_tot_csv = path_outfolder_IMZ / out_imz_tot_csv
    path_out_imz_taz_csv = path_outfolder_IMZ_Temp / out_imz_taz_csv

    imz_totals.to_csv(path_out_imz_tot_csv, index=False)

    df_TAZ_IMZ_lookup.to_csv(path_out_imz_taz_csv, index=False)

    # ============================================================================================================
    # Create Households/Jobs Intersection Density and Intersection Score with Decay Function file
    # ============================================================================================================
    gs.print_to_console(
        "Calculate Households/Jobs Intersection Density and Intersection Score with Decay Function...",
        1,
        True,
        logFile,
    )

    # get time (in seconds)
    time_begin_DensityDesign = datetime.now()

    # ----------------------------------------------------------------------------------------
    # preproces x, y, area, and centroid geometries
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("preproces x, y, area, and centroid geometries", 2, True, logFile)

    # get taz shapefile
    gs.print_to_console("get taz shapefile", 3, True, logFile)
    shp_path = Path(path_in_TAZ_shp).with_suffix(".shp")
    TAZ_gdf0 = gpd.read_file(shp_path)
    TAZ_gdf0 = TAZ_gdf0.to_crs(26912)
    TAZ_gdf0 = TAZ_gdf0[["geometry", "TAZID", "CO_TAZID"]]

    # Compute centroids
    TAZ_gdf0["centroid"] = TAZ_gdf0.geometry.centroid
    TAZ_gdf0["area"] = TAZ_gdf0.geometry.area
    TAZ_gdf0["x"] = TAZ_gdf0["centroid"].x
    TAZ_gdf0["y"] = TAZ_gdf0["centroid"].y

    # get se file
    gs.print_to_console("get se file", 3, True, logFile)
    se_df = df_SE[["Z", "TOTEMP", "TOTHH"]]
    se_df = se_df.rename(columns={"Z": "TAZID"})

    # get instersection score file
    gs.print_to_console("get intersection score file", 3, True, logFile)
    intersection_score_df = gdf_TAZ_IntDen[["TAZID", "IntDen"]]
    intersection_score_df = intersection_score_df.rename(columns={"IntDen": "IntPts_KM2"})
    se_df = se_df.merge(intersection_score_df, how="left", on="TAZID")

    # ----------------------------------------------------------------------------------------
    # Calculate Density and Design using Decay Function
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("Calculate Density and Design using Decay Function", 2, True, logFile)

    # Join socio-economic variables
    gs.print_to_console("Join socio-economic variables", 3, True, logFile)
    se_df["composite_se"] = 1.8 * se_df["TOTHH"] + se_df["TOTEMP"]
    se_df["diversity_se"] = (se_df["TOTHH"] * se_df["TOTEMP"]) / (se_df["TOTHH"] + se_df["TOTEMP"])
    se_df["composite_se"] = se_df["composite_se"].fillna(0)
    se_df["diversity_se"] = se_df["diversity_se"].fillna(0)
    se_df["IntPts_KM2"] = se_df["IntPts_KM2"].fillna(0)
    TAZ_gdf = TAZ_gdf0.merge(
        se_df[["TAZID", "composite_se", "diversity_se", "IntPts_KM2"]], on="TAZID", how="left"
    )
    TAZ_gdf["composite_se"] = TAZ_gdf["composite_se"] / TAZ_gdf["area"]

    # Compute centroid distance matrix
    gs.print_to_console("Compute centroid distance and time matrix", 3, True, logFile)
    coords = TAZ_gdf[["x", "y"]].values
    distance_matrix = pairwise_distances(coords, metric="euclidean")
    walkspeed_meters_per_min = WalkSpeed * 1609.34 / 60  # 2.5 mph ≈  67 meters/min
    bikespeed_meters_per_min = BikeSpeed * 1609.34 / 60  #  10 mph ≈ 268 meters/min
    walk_time_matrix = distance_matrix / walkspeed_meters_per_min
    bike_time_matrix = distance_matrix / bikespeed_meters_per_min

    # Compute weights
    gs.print_to_console("Compute weights/decay", 3, True, logFile)
    walk_weights = np.where(
        walk_time_matrix <= 10, 1, np.where(walk_time_matrix <= 20, (20 - walk_time_matrix) / 10, 0)
    )
    bike_weights = np.where(
        bike_time_matrix <= 10, 1, np.where(bike_time_matrix <= 30, (30 - bike_time_matrix) / 20, 0)
    )

    # Calculate accessibility index
    gs.print_to_console("Calculate accessibility index", 3, True, logFile)
    composite_values = TAZ_gdf["composite_se"].values
    diversity_values = TAZ_gdf["diversity_se"].values
    connectivity_values = TAZ_gdf["IntPts_KM2"].values
    walk_weighted_scores_comp = (walk_weights * composite_values).sum(axis=1)
    bike_weighted_scores_comp = (bike_weights * composite_values).sum(axis=1)
    walk_weighted_scores_dive = (walk_weights * diversity_values).sum(axis=1)
    bike_weighted_scores_dive = (bike_weights * diversity_values).sum(axis=1)
    walk_weighted_scores_conn = (walk_weights * connectivity_values).sum(axis=1)
    bike_weighted_scores_conn = (bike_weights * connectivity_values).sum(axis=1)

    total_walk_weights = walk_weights.sum(axis=1)
    total_bike_weights = bike_weights.sum(axis=1)

    # use shortened column names since will be a dbf
    TAZ_gdf["WalkDen"] = walk_weighted_scores_comp / total_walk_weights
    TAZ_gdf["BikeDen"] = bike_weighted_scores_comp / total_bike_weights
    TAZ_gdf["WalkDiv"] = walk_weighted_scores_dive / total_walk_weights
    TAZ_gdf["BikeDiv"] = bike_weighted_scores_dive / total_bike_weights
    TAZ_gdf["WalkDes"] = walk_weighted_scores_conn / total_walk_weights
    TAZ_gdf["BikeDes"] = bike_weighted_scores_conn / total_bike_weights

    # ----------------------------------------------------------------------------------------
    # Write out density and design files
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("Write out density and design files", 2, True, logFile)

    # write to shapefile
    gdf_TAZ_DensityDesign = TAZ_gdf[
        [
            "TAZID",
            "WalkDen",
            "BikeDen",
            "WalkDiv",
            "BikeDiv",
            "WalkDes",
            "BikeDes",
            "IntPts_KM2",
            "geometry",
        ]
    ]
    gdf_TAZ_DensityDesign.to_file(
        path_outfolder_IntDensity / f"{out_DensityDesign}.shp", driver="ESRI Shapefile"
    )

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_end_DensityDesign = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_end_DensityDesign - time_begin_DensityDesign), 2, True, logFile
    )

    # ============================================================================================================
    # Create Screenline Segment Lookup Table
    # ============================================================================================================
    gs.print_to_console("Create Screenline Segment Lookup Table...", 1, True, logFile)

    # get time (in seconds)
    time_begin_Screenline = datetime.now()

    # ----------------------------------------------------------------------------------------
    # join screenline and segment shapefiles
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("join screenline and segment shapefiles", 2, True, logFile)

    screenline_segment_lookup = gpd.sjoin(
        gdf_Screenlines[["ID2", "geometry"]],
        gdf_Segments[["SEGID", "geometry"]],
        how="inner",
        predicate="intersects",
    )

    screenline_segment_lookup = screenline_segment_lookup.rename(columns={"ID2": "ScreenlineID"})

    screenline_segment_lookup = (
        screenline_segment_lookup[["ScreenlineID", "SEGID"]]
        .drop_duplicates()
        .sort_values(["ScreenlineID", "SEGID"])
        .reset_index(drop=True)
    )

    # ----------------------------------------------------------------------------------------
    # Write out screenline segment lookup file
    # ----------------------------------------------------------------------------------------
    gs.print_to_console("Write out screenline segment lookup file", 2, True, logFile)

    # write to csv
    screenline_segment_lookup.to_csv(path_outfolder_ScrnLne_Temp / out_screenline_csv, index=False)

    # ----------------------------------------------------------------------------------------
    # calculate elapsed time
    # ----------------------------------------------------------------------------------------
    time_begin_Screenline = datetime.now()

    gs.print_to_console(
        "elapsed time: " + str(time_begin_Screenline - time_begin_Screenline), 2, True, logFile
    )

    # ============================================================================================================
    # Finish Script
    # ============================================================================================================
    gs.print_to_console("All Finished", 1, True, logFile)

    # get time (in seconds)
    time_end = datetime.now()

    # print to console & log
    gs.print_to_console("total script run time:   " + str(time_begin), 2, True, logFile)
    gs.print_to_console("start time:              " + str(time_begin), 3, True, logFile)
    gs.print_to_console("end time:                " + str(time_end), 3, True, logFile)
    gs.print_to_console("elapsed time:            " + str(time_end - time_begin), 2, True, logFile)

    # close log file
    logFile.close()

    # pause console to check printed messages
    # input("Press Enter to continue...")

except:
    # print error message to log file if something doesn't work
    tb = sys.exc_info()[2]
    msg_error_traceback = traceback.format_tb(tb)[0]
    msg_error_system = str(sys.exc_info())
    msg_error_GeoPandas = str(sys.exc_info()[1])

    # print to log
    gs.print_to_log("", 0, logFile)
    gs.print_to_log("", 0, logFile)
    gs.print_to_log(
        " ============================================================================================================",
        1,
        logFile,
    )
    gs.print_to_log("There was an error running this script...", 1, logFile)
    gs.print_to_log("", 0, logFile)
    gs.print_to_log("PYTHON ERRORS:", 1, logFile)
    gs.print_to_log("Traceback info:", 2, logFile)
    gs.print_to_log(msg_error_traceback, 2, logFile)
    gs.print_to_log("Error Info:", 2, logFile)
    gs.print_to_log(msg_error_system, 2, logFile)
    gs.print_to_log("Geopandas Error Info:", 2, logFile)
    gs.print_to_log(msg_error_GeoPandas, 2, logFile)
    gs.print_to_log("", 0, logFile)

    # print to console
    gs.print_to_console("", 0, False)
    gs.print_to_console("", 0, False)
    gs.print_to_console(
        " ============================================================================================================",
        1,
        False,
    )

    log_path = ScenarioDir_Py / "_Log" / out_Log_txt

    gs.print_to_console("*** There was an error running this script", 1, False)
    gs.print_to_console(f"Please check '{log_path}' for error messages.", 1, False)
    gs.print_to_console("", 0, False)

    # pause console to check printed messages
    input("Press Enter to continue...")

    # exit python & hand control back to Cube
    sys.exit(1)
