"""Writes the CRT skims' factor files for custom-tdm-scripts/crt-terminal/05_Skim_Tran_CRTTerminal.s.

    python write_terminal_fac.py <stock PT_Parameter dir> <out dir> <wait factor> <terminal nodes>

Copies FAC_8_CRT_walk.FAC, FAC_8_CRT_walk_flag.FAC, and FAC_8_CRT_drive.FAC from the
scenario's stock PT_Parameter folder into <out dir>. With <wait factor> > 0 (the
CRT_TermWaitFactor switch; 0 = stock) each copy gets one more line,

    WAITFACTOR = <wait factor>,  NODES=<terminal nodes>

after the stock all-node WAITFACTOR = 2.0, so initial and transfer waits at the terminal
stations are weighted by <wait factor> instead (a later NODES line overrides an earlier one
for the nodes it lists, as the stock files layer XWAITCURVE). Run by Cube with the TDM's own
Python (py-tdm-env); standard library only. Exits non-zero on any problem, which stops the
model run."""
import re
import sys
from pathlib import Path

FILES = ["FAC_8_CRT_walk.FAC", "FAC_8_CRT_walk_flag.FAC", "FAC_8_CRT_drive.FAC"]
STOCK_WAIT = re.compile(r"^[ \t]*WAITFACTOR[ \t]*=[ \t]*2\.0,[ \t]*NODES=10000-89999[^\r\n]*", re.M)
NODES = re.compile(r"^\d+(-\d+)?(,\d+(-\d+)?)*$")


def main(src_dir: str, out_dir: str, factor: str, nodes: str) -> int:
    src, out = Path(src_dir), Path(out_dir)
    wait = float(factor)
    nodes = nodes.strip().strip("'\"").replace(" ", "")
    if wait < 0:
        raise SystemExit(f"CRT_TermWaitFactor must be >= 0 (0 = stock), got {factor}")
    if wait > 0 and not NODES.match(nodes):
        raise SystemExit(f"CRT_TermNodes must be node numbers or ranges, comma-separated; got {nodes!r}")
    out.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        text = (src / name).read_bytes().decode("utf-8")
        m = STOCK_WAIT.search(text)
        if not m:
            raise SystemExit(f"{src / name}: no stock 'WAITFACTOR = 2.0, NODES=10000-89999' line to layer on")
        if wait > 0:
            nl = "\r\n" if "\r\n" in text else "\n"
            line = (f"    WAITFACTOR    = {wait:g},  NODES={nodes}"
                    f"   ;CUSTOM CRT_TermWaitFactor: terminal stations (custom-tdm-scripts/crt-terminal/)")
            text = text[:m.end()] + nl + line + text[m.end():]
        (out / name).write_bytes(text.encode("utf-8"))
        print(f"write_terminal_fac: {name} -> {out}" + (f" (terminal wait factor {wait:g} at {nodes})" if wait > 0 else " (stock)"))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    sys.exit(main(*sys.argv[1:]))
