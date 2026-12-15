#!/usr/bin/env python3
"""Build an UNROUTED starting-point PCB from tools/netlist.json (KiCad 7 pcbnew API).

Run with the system python that has KiCad's pcbnew module:
    /usr/bin/python3 hardware/tools/gen_pcb.py
It creates hardware/RadBoard.kicad_pcb with: board outline, mounting holes,
every footprint placed by functional block, nets assigned (ratsnest visible),
GND pours on the isolated (secondary) side, an antenna keep-out, and a
marked PoE line-side area (top-left) that the pours keep out of. The 2.5 mm
creepage itself is enforced by the custom rule in RadBoard.kicad_dru.
Footprints carry the schematic symbol paths, so "Update PCB from Schematic"
in KiCad keeps them linked. Routing is left to the designer.
"""
import json
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "RadBoard.kicad_pcb")
FP_DIR = os.environ.get("KICAD7_FOOTPRINT_DIR", "/usr/share/kicad/footprints")

W, H = 100.0, 80.0          # board size, mm (<= 100 x 100 for the cheapest fab tier)
ISO_X = 29.0                # x of the isolation boundary; U1 straddles it
PRI_Y = 31.0                # bottom of the PoE line-side (primary) area
ISO_W = 3.0                 # >= 2.5 mm creepage for 1500 Vrms functional isolation

mm = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


comps = {c["ref"]: c for c in json.load(open(os.path.join(HERE, "netlist.json")))}

# Use KiCad's own net names (e.g. "/Power/SW_24V" for sheet-local nets) from the
# exported schematic netlist so "Update PCB from Schematic" is a no-op.
sys.path.insert(0, HERE)
from sexpr import parse, find, find_all  # noqa: E402
from pcbio import save_board  # noqa: E402
import diffpair  # noqa: E402

_net = parse(open(os.path.join(HERE, "RadBoard.net")).read())
kicad_name = {}
for n in find_all(find(_net, "nets"), "net"):
    for node in find_all(n, "node"):
        kicad_name[(str(find(node, "ref")[1]), str(find(node, "pin")[1]))] = str(find(n, "name")[1])
for ref, c in comps.items():
    c["pads"] = {pad: kicad_name[(ref, pad)] for pad in c["pads"]}
board = pcbnew.BOARD()
nets = {}


def net(name):
    if name not in nets:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
        nets[name] = n
    return nets[name]


footprints = {}
for ref, c in comps.items():
    lib, name = c["footprint"].split(":")
    fp = pcbnew.FootprintLoad(os.path.join(FP_DIR, lib + ".pretty"), name)
    if fp is None:
        sys.exit(f"cannot load footprint {c['footprint']} for {ref}")
    fp.SetReference(ref)
    fp.SetValue(c["value"])
    fp.SetFPIDAsString(c["footprint"]) if hasattr(fp, "SetFPIDAsString") else None
    fp.SetPath(pcbnew.KIID_PATH(c["path"]))
    fp.SetProperty("Sheetname", c["sheet"]) if hasattr(fp, "SetProperty") else None
    fp.SetProperty("Sheetfile", c["sheetfile"]) if hasattr(fp, "SetProperty") else None
    board.Add(fp)
    for pad in fp.Pads():
        n = c["pads"].get(pad.GetNumber())
        if n:
            pad.SetNet(net(n))
    footprints[ref] = fp


def bbox(fp):
    b = fp.GetBoundingBox(False, False)
    return (pcbnew.ToMM(b.GetX()), pcbnew.ToMM(b.GetY()),
            pcbnew.ToMM(b.GetRight()), pcbnew.ToMM(b.GetBottom()))


def place(ref, x, y, rot=0, flip=False):
    fp = footprints[ref]
    fp.SetOrientationDegrees(rot)
    fp.SetPosition(V(0, 0))
    x0, y0, x1, y1 = bbox(fp)
    # (x, y) is the TOP-LEFT of the footprint's bounding box
    fp.SetPosition(V(x - x0, y - y0))


def pack(refs, region, gap=1.0, rot=0):
    """Shelf-pack footprints into region (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = region
    cx, cy, shelf = x0, y0, 0.0
    for ref in refs:
        fp = footprints[ref]
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(V(0, 0))
        bx0, by0, bx1, by1 = bbox(fp)
        w, h = bx1 - bx0, by1 - by0
        if cx + w > x1:
            cx, cy, shelf = x0, cy + shelf + gap, 0.0
        if cy + h > y1:
            raise SystemExit(f"region {region} overflow at {ref}")
        fp.SetPosition(V(cx - bx0, cy - by0))
        cx += w + gap
        shelf = max(shelf, h)


def pad_centroid(ref, numbers):
    pts = [p.GetPosition() for p in footprints[ref].Pads() if p.GetNumber() in numbers]
    return (sum(pcbnew.ToMM(p.x) for p in pts) / len(pts),
            sum(pcbnew.ToMM(p.y) for p in pts) / len(pts))


# --------------------------------------------------------------- big parts
# Top-left corner is the PoE line side: J1 + D1/C1 + U1's VIN row.
# RJ45 on the left edge, mouth outwards (rotation that puts the pins on the right).
best = None
for rot in (0, 90, 180, 270):
    place("J1", 0, 0, rot)
    x0, y0, x1, y1 = bbox(footprints["J1"])
    px, _ = pad_centroid("J1", {"1", "2", "3", "4", "5", "6", "9", "10"})
    score = px - (x0 + x1) / 2
    if best is None or score > best[0]:
        best = (score, rot)
place("J1", -2.0, 1.0, best[1])      # body overhangs the edge slightly, like a panel jack

# Ag9912 straddles the boundary: VIN pads left of ISO_X, VDC pads right of it.
for rot in (0, 90, 180, 270):
    place("U1", 0, 7.0, rot)
    vin = pad_centroid("U1", {"5", "6", "7", "8"})
    out = pad_centroid("U1", {"1", "2", "3"})
    if vin[0] < out[0] - 5:
        break
dx = ISO_X - (vin[0] + out[0]) / 2
p0 = footprints["U1"].GetPosition()
footprints["U1"].SetPosition(V(pcbnew.ToMM(p0.x) + dx, pcbnew.ToMM(p0.y)))

# ESP32 at the top edge, antenna end flush with the board edge.
# Footprint F.Fab outline is x -9.05..9.05, y -15.79 (antenna end)..9.81.
mod_x = 45.0
footprints["U5"].SetOrientationDegrees(0)
footprints["U5"].SetPosition(V(mod_x + 9.05, 15.79))

# Field connectors on the right edge, USB-C on the bottom edge.
# Rotated 90 deg so the wire entries face out over the right-hand edge.
TB_ROT = 90
for ref, y in (("J2", 10), ("J3", 27)):
    place(ref, 0, 0, TB_ROT)
    bx0, by0, bx1, by1 = bbox(footprints[ref])
    place(ref, W - (bx1 - bx0) - 0.3, y, TB_ROT)
place("J6", 50, H - 9.5, 0)
for ref, (x, y) in {"H1": (1.5, PRI_Y + 3), "H2": (W - 8.0, 1.0),
                    "H3": (1.5, H - 8.0), "H4": (W - 8.0, H - 8.0)}.items():
    place(ref, x, y)

# ----------------------------------------------------------- small blocks
# Line-side TVS/cap and the Bob Smith cap sit between J1 and U1's VIN pins so all
# PoE-potential copper stays in one cluster; the strip left of them (x < ~7.5) is
# kept clear so J1's LED/GND pins and the shield can leave the corner >= 2.5 mm
# away from it.
pack(["C1", "D1"], (14.3, 21.0, 21.3, PRI_Y - 1.4), gap=0.5, rot=90)
pack(["C13"], (7.6, 25.6, 14.0, PRI_Y - 1.2), rot=180)   # pin 1 (BOB) right, pin 2 (CHASSIS) left
# Chassis bleed parts sit on the boundary under J1's shield pins (CHASSIS <-> GND).
pack(["C14", "R9"], (12, PRI_Y + 1.5, 30, PRI_Y + 9), rot=90)
# Ethernet PHY: U4 in the middle of its area with a clear ring for fan-out, the
# strip under the ESP32's bottom pin row left empty, line-side termination/CT
# parts (towards J1) on the left, decoupling and strap/RMII parts on the right.
# The 49.9 ohm terminations sit along the coupled pairs (positions from
# diffpair.py, each ETH pad facing its own trace).
place("U4", 44.6, 30.6)
for ref, (x, y, rot) in diffpair.TERM.items():
    footprints[ref].SetOrientationDegrees(rot)
    footprints[ref].SetPosition(V(x, y))
pack(["FB1", "R15"], (ISO_X + 9, 31.2, 41.0, 41), gap=0.6)
pack(["C15", "C16", "FB2", "C17", "C18", "C19", "C20", "C21", "C22", "R14", "R16", "R17", "R18", "C23"],
     (51.0, 28.6, 64, 41), gap=0.6)
pack(["R19", "R20"], (43.4, 37.6, 51.0, 41), gap=0.6)
pack(["C2", "C34", "L2", "D4", "D2", "D3", "C3", "C8", "U3", "R1", "R2", "R3", "C9", "C10",
      "U2", "C4", "C5", "L1", "C6", "C7", "R8", "D5",
      "R4", "R5", "C11", "R6", "R7", "C12"],
     (9.5, 42, 48, H - 1))
pack(["C24", "C25", "R21", "C26", "R22", "R24", "R23", "D6"], (64.5, 26.5, 82, 41))
# The "energised" LED and the ISENSE RC filter go in the strip right of the
# module's own antenna keep-out (it covers x < 78.05, y < 6.24); U9 keeps its
# passives next to it in the main valve block below.
pack(["D9", "R33", "R32", "C29"], (78.6, 1.2, W - 13, 7.3), gap=0.6)
pack(["U9", "C32", "R36", "R37", "C31", "D7", "D8", "Q3", "R29", "R30", "R31", "U8", "C28"],
     (68, 7.5, W - 13, 26))
# U9 (HVSSOP-8, 0.65 mm pitch) has 0.15 mm between its own pads: allow that locally
footprints["U9"].SetLocalClearance(pcbnew.FromMM(0.15))
pack(["F2", "R34", "R35", "C30", "D10", "D11"], (68, 45, W - 1, 54))
pack(["U7", "U6", "R25", "R26", "C27", "Q1", "Q2", "R27", "R28"], (49, 42, 67, H - 11))
pack(["SW1", "SW2", "SW3", "J5"], (68, 54, W - 9, H - 1), gap=1.5, rot=90)

# ------------------------------------------------------------- outline etc
def edge_rect(x0, y0, x1, y1, layer=pcbnew.Edge_Cuts, width=0.1):
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                 ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(V(*a))
        s.SetEnd(V(*b))
        s.SetLayer(layer)
        s.SetWidth(mm(width))
        board.Add(s)


edge_rect(0, 0, W, H)


def poly_zone(pts, layer=None, net_name=None, keepout=False, name="", layers=None):
    z = pcbnew.ZONE(board)
    if layers:
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(l)
        z.SetLayerSet(ls)
    else:
        z.SetLayer(layer)
    outline = z.Outline()
    outline.NewOutline()
    for x, y in pts:
        outline.Append(mm(x), mm(y))
    if keepout:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowCopperPour(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
    else:
        z.SetNet(net(net_name))
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.25))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    if name:
        z.SetZoneName(name)
    board.Add(z)
    return z


# GND pours everywhere except the PoE line-side corner (plus the creepage gap).
gx, gy = ISO_X + ISO_W / 2, PRI_Y + ISO_W / 2
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    poly_zone([(gx, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (0.5, H - 0.5), (0.5, gy), (gx, gy)],
              layer=layer, net_name="GND", name="GND_SECONDARY")
# antenna keep-out (module antenna end + 5 mm either side, per Espressif guidelines)
poly_zone([(mod_x - 5, 0), (mod_x + 18 + 5, 0), (mod_x + 18 + 5, 7.0), (mod_x - 5, 7.0)],
          keepout=True, name="ANTENNA_KEEPOUT", layers=[pcbnew.F_Cu, pcbnew.B_Cu])


def silk_line(a, b, layer=pcbnew.F_SilkS, width=0.15):
    sh = pcbnew.PCB_SHAPE(board)
    sh.SetShape(pcbnew.SHAPE_T_SEGMENT)
    sh.SetStart(V(*a))
    sh.SetEnd(V(*b))
    sh.SetLayer(layer)
    sh.SetWidth(mm(width))
    board.Add(sh)


# dashed outline of the PoE line-side area
for x in range(0, int(ISO_X), 2):
    silk_line((x, PRI_Y), (min(x + 1, ISO_X), PRI_Y))
for y in range(0, int(PRI_Y), 2):
    silk_line((ISO_X, y), (ISO_X, min(y + 1, PRI_Y)))


def silk_text(text, x, y, size=1.2, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(V(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(size * 0.15))
    board.Add(t)


silk_text("RadBoard rev A", 30, H - 2.0, 1.2)
silk_text("PoE LINE SIDE - 1500V", 13, PRI_Y - 0.8, 0.8)
silk_text("VALVE 24V", W - 6, 23.5, 1.0)
silk_text("TEMP", W - 22, 30.0, 1.0)

# design rules (also mirrored in RadBoard.kicad_pro)
ds = board.GetDesignSettings()
ds.m_TrackMinWidth = mm(0.15)
ds.m_MinClearance = mm(0.15)
ds.m_ViasMinSize = mm(0.5)
ds.m_MinThroughDrill = mm(0.2)   # ESP32/LAN8720 footprints use 0.2 mm thermal vias
ds.SetCopperLayerCount(4 if os.environ.get("RADBOARD_4LAYER") else 2)

save_board(board, OUT)
# Re-load from disk before filling: the filler needs a fully initialised board.
board = pcbnew.LoadBoard(OUT)
board.BuildConnectivity()
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
save_board(board, OUT)
print("wrote", OUT, "footprints:", len(footprints), "nets:", len(nets))
