#!/usr/bin/env python3
"""Grouped BOM from tools/netlist.json -> hardware/bom/RadBoard-BOM.csv"""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
comps = json.load(open(os.path.join(HERE, "netlist.json")))
groups = {}
for c in comps:
    if c["footprint"].startswith("MountingHole"):
        continue
    key = (c["value"], c["footprint"], c["mpn"])
    groups.setdefault(key, []).append(c)


def refkey(r):
    import re
    m = re.match(r"([A-Z]+)(\d+)", r)
    return (m.group(1), int(m.group(2))) if m else (r, 0)


rows = sorted(groups.items(), key=lambda kv: refkey(sorted(c["ref"] for c in kv[1])[0]))
os.makedirs(os.path.join(os.path.dirname(HERE), "bom"), exist_ok=True)
out = os.path.join(os.path.dirname(HERE), "bom", "RadBoard-BOM.csv")
with open(out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Qty", "References", "Value", "Footprint", "Part / MPN", "Notes"])
    for (value, fp, mpn), cs in rows:
        refs = sorted((c["ref"] for c in cs), key=refkey)
        notes = "; ".join(sorted({c["desc"] for c in cs if c["desc"]}))
        w.writerow([len(cs), " ".join(refs), value, fp.split(":")[1], mpn, notes])
print("wrote", out, len(rows), "lines,", sum(len(v) for v in groups.values()), "parts")
