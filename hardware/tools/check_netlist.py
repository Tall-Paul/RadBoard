#!/usr/bin/env python3
"""Check that the schematic KiCad sees matches the intended design.

Usage: check_netlist.py <kicad netlist (.net)>   (kicad-cli sch export netlist)
Compares every net in tools/netlist.json against the connectivity KiCad
computes from the drawn schematic: the same pins must end up together.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from sexpr import parse, find, find_all  # noqa: E402


def main(netfile):
    tree = parse(open(netfile).read())
    kicad = {}
    for net in find_all(find(tree, "nets"), "net"):
        name = str(find(net, "name")[1])
        nodes = frozenset((str(find(n, "ref")[1]), str(find(n, "pin")[1]))
                          for n in find_all(net, "node")
                          if not str(find(n, "ref")[1]).startswith("#"))
        if nodes and not name.startswith("unconnected-"):
            kicad[nodes] = name
    want = {}
    comps = json.load(open(os.path.join(os.path.dirname(__file__), "netlist.json")))
    for c in comps:
        for pad, net in c["pads"].items():
            want.setdefault(net, set()).add((c["ref"], pad))
    bad = 0
    for net, nodes in sorted(want.items()):
        if frozenset(nodes) not in kicad:
            bad += 1
            print("MISMATCH", net, sorted(nodes))
    extra = len(kicad) - len(want)
    print(f"{len(want)} nets checked, {bad} mismatches, kicad has {len(kicad)} nets")
    return 1 if bad or extra else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
