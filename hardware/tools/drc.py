#!/usr/bin/env python3
"""Run KiCad DRC on RadBoard.kicad_pcb and print a summary (KiCad 7 python API).

    /usr/bin/python3 hardware/tools/drc.py [board.kicad_pcb] [--report out.rpt]

Prints the violation count per type, the nets that still have unconnected
items, and every clearance/short violation in full. Exit code 1 if there are
errors other than the footprint-library / silkscreen / thermal-relief notes,
which are expected for this generated board.
"""
import collections
import os
import re
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(os.path.dirname(HERE), "RadBoard.kicad_pcb")
BENIGN = {"lib_footprint_issues", "lib_footprint_mismatch", "silk_over_copper",
          "silk_overlap", "silk_edge_clearance", "starved_thermal",
          "text_height", "text_thickness"}


def main(argv):
    path = PCB
    report = None
    args = list(argv)
    if "--report" in args:
        i = args.index("--report")
        report = args[i + 1]
        del args[i:i + 2]
    if args:
        path = args[0]
    if report is None:
        report = os.path.join(tempfile.mkdtemp(prefix="radboard-drc-"), "drc.rpt")
    board = pcbnew.LoadBoard(path)
    pcbnew.WriteDRCReport(board, report, pcbnew.EDA_UNITS_MILLIMETRES, True)
    text = open(report).read()

    items = re.split(r"\n(?=\[)", text)
    types = collections.Counter()
    unconnected = collections.Counter()
    serious = []
    for it in items:
        m = re.match(r"\[(\w+)\]", it)
        if not m:
            continue
        t = m.group(1)
        types[t] += 1
        if t == "unconnected_items":
            for net in re.findall(r"\[([^\]]+)\]", it.split("\n", 1)[1] if "\n" in it else "")[:1]:
                unconnected[net] += 1
        elif t not in BENIGN:
            serious.append(it.strip())

    print(f"DRC report: {report}")
    for t, n in sorted(types.items(), key=lambda kv: -kv[1]):
        print(f"  {n:4d}  {t}{'' if t in BENIGN else '  <--' if t != 'unconnected_items' else ''}")
    if unconnected:
        print("unconnected by net:")
        for net, n in unconnected.most_common():
            print(f"  {n:3d}  {net}", flush=True)
    for s in serious[:60]:
        print("----\n" + s)
    if len(serious) > 60:
        print(f"... {len(serious) - 60} more")
    return 1 if serious or unconnected else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
