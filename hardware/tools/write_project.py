#!/usr/bin/env python3
"""Write RadBoard.kicad_pro (KiCad 7) with net classes for power, PoE and Ethernet."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def nc(name, clearance, track, via=0.6, drill=0.3, dp_w=0.2, dp_gap=0.25):
    return {"name": name, "clearance": clearance, "track_width": track,
            "via_diameter": via, "via_drill": drill,
            "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "diff_pair_width": dp_w, "diff_pair_gap": dp_gap, "diff_pair_via_gap": 0.25,
            "wire_width": 6, "bus_width": 12, "line_style": 0,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)"}


pro = {
    "board": {"design_settings": {"defaults": {}, "rules": {
        "min_clearance": 0.15, "min_track_width": 0.15, "min_through_hole_diameter": 0.2,
        "min_via_diameter": 0.45, "min_copper_edge_clearance": 0.5}}},
    "meta": {"filename": "RadBoard.kicad_pro", "version": 1},
    "net_settings": {
        "classes": [
            nc("Default", 0.2, 0.25),
            nc("Power", 0.25, 0.5, via=0.8, drill=0.4),     # 12 V / boost / valve current
            # +24V and VALVE_P carry <= 0.4 A (U9 limits it); 0.4 / 0.2 fits U9's 0.65 mm pitch
            nc("Valve24", 0.2, 0.4, via=0.8, drill=0.4),
            nc("PoE", 0.5, 0.5, via=0.8, drill=0.4),        # 57 V line side + Bob Smith node (2.5 mm rule in .kicad_dru)
            nc("Chassis", 0.3, 0.5, via=0.8, drill=0.4),    # RJ45 shield
            nc("Ethernet", 0.2, 0.28, dp_w=0.28, dp_gap=0.22),  # coupled pairs, see diffpair.py
            nc("RMII", 0.2, 0.2),
        ],
        "meta": {"version": 3},
        "net_colors": None,
        "netclass_assignments": None,
        "netclass_patterns": (
            [{"netclass": "Power", "pattern": p} for p in
             ("+12V", "*VSYS", "*SW_24V", "*SW_3V3", "*VALVE_N", "*VALVE_SHUNT")]
            + [{"netclass": "Valve24", "pattern": p} for p in ("+24V", "*VALVE_P")]
            + [{"netclass": "PoE", "pattern": p} for p in ("POE_VP", "POE_VN", "*BOB_SMITH")]
            + [{"netclass": "Chassis", "pattern": p} for p in ("*CHASSIS",)]
            + [{"netclass": "Ethernet", "pattern": p} for p in ("*ETH_TX*", "*ETH_RX*")]
            + [{"netclass": "RMII", "pattern": "EMAC_*"}]),
    },
    "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
    "sheets": [],
    "text_variables": {},
}
with open(os.path.join(os.path.dirname(HERE), "RadBoard.kicad_pro"), "w") as f:
    json.dump(pro, f, indent=2)
print("wrote RadBoard.kicad_pro")
