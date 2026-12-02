#!/usr/bin/env python3
"""Build an UNROUTED starting-point PCB from tools/netlist.json (KiCad 7 pcbnew API).

Run with the system python that has KiCad's pcbnew module:
    /usr/bin/python3 hardware/tools/gen_pcb.py
It creates hardware/RadBoard.kicad_pcb with: board outline, mounting holes,
every footprint placed by functional block, nets assigned (ratsnest visible),
GND pours on the isolated (secondary) side, an antenna keep-out, and an
isolation keep-out strip between the PoE line side and the SELV side.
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

W, H = 125.0, 90.0          # board size, mm
ISO_X = 37.0                # centre of the isolation strip (x), see U1 placement
ISO_W = 3.0                 # >= 2.5 mm creepage for 1500 Vrms functional isolation

mm = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


comps = {c["ref"]: c for c in json.load(open(os.path.join(HERE, "netlist.json")))}

# Use KiCad's own net names (e.g. "/Power/SW_24V" for sheet-local nets) from the
# exported schematic netlist so "Update PCB from Schematic" is a no-op.
sys.path.insert(0, HERE)
from sexpr import parse, find, find_all  # noqa: E402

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
# RJ45 on the left edge. Choose the rotation that puts the jack mouth (the
# end of the body away from the pins) at x = 0.
best = None
for rot in (0, 90, 180, 270):
    place("J1", 0, 26, rot)
    x0, y0, x1, y1 = bbox(footprints["J1"])
    px, _ = pad_centroid("J1", {"1", "2", "3", "4", "5", "6", "9", "10"})
    score = px - (x0 + x1) / 2          # pins well to the right = mouth on the left
    if best is None or score > best[0]:
        best = (score, rot)
place("J1", -2.0, 24, best[1])       # body overhangs the edge slightly, like a panel jack

# Ag9912 straddles the isolation strip: VIN pads on the left, VDC pads on the right.
for rot in (0, 90, 180, 270):
    place("U1", ISO_X - 8, 30, rot)
    vin = pad_centroid("U1", {"5", "6", "7", "8"})
    out = pad_centroid("U1", {"1", "2", "3"})
    if vin[0] < out[0] - 5:
        break
x0, y0, x1, y1 = bbox(footprints["U1"])
place("U1", ISO_X - (x1 - x0) / 2, 30, footprints["U1"].GetOrientationDegrees())

# ESP32 module top-right with the antenna end flush to the top edge.
# Footprint F.Fab outline is x -9.05..9.05, y -15.79 (antenna end)..9.81.
mod_x = 76.0
footprints["U5"].SetOrientationDegrees(0)
footprints["U5"].SetPosition(V(mod_x + 9.05, 15.79))

# Field connectors on the right edge.
for ref, y in (("J2", 36), ("J3", 50)):
    place(ref, 0, 0, 0)
    bx0, by0, bx1, by1 = bbox(footprints[ref])
    place(ref, W - (bx1 - bx0) - 0.3, y, 0)
# USB-C at the bottom edge
place("J6", 80, H - 9.5, 0)
for ref, (x, y) in {"H1": (2, 2), "H2": (W - 8.5, 2), "H3": (2, H - 8.5), "H4": (W - 8.5, H - 8.5)}.items():
    place(ref, x, y)

# ----------------------------------------------------------- small blocks
# Primary (PoE line) side - only PoE input parts live left of the isolation strip.
pack(["D1", "C1", "C13"], (2, 52, ISO_X - ISO_W / 2 - 0.5, 66))
# Chassis bleed parts deliberately bridge the strip (CHASSIS <-> GND).
place("C14", ISO_X - 3.0, 70, 0)
place("R9", ISO_X - 2.5, 76, 0)
pack(["U4", "R10", "R11", "R12", "R13", "FB1", "C15", "C16", "FB2", "C17", "C18", "C19",
      "C20", "C21", "C22", "R14", "R16", "R17", "R18", "C23", "R19", "R20", "R15"],
     (ISO_X + ISO_W / 2 + 0.5, 7, 70, 28))
pack(["C2", "C3", "D2", "D3", "U2", "C4", "C5", "L1", "C6", "C7", "R8", "D5",
      "U3", "C8", "R1", "L2", "D4", "R2", "R3", "C9", "C10", "C34",
      "R4", "R5", "C11", "R6", "R7", "C12"],
     (ISO_X + ISO_W / 2 + 9.5, 30, 75, H - 11))
pack(["C24", "C25", "R21", "C26", "R22", "R24", "R23", "D6", "J5"], (76, 30, 97, 50))
pack(["F1", "D7", "D8", "Q3", "R29", "R30", "R31", "U8", "C28", "R32", "C29", "R33", "D9"],
     (98, 10, W - 1, 35))
pack(["F2", "R34", "R35", "C30", "D10", "D11"], (98, 62, W - 1, 73))
pack(["U7", "U6", "R25", "R26", "C27", "Q1", "Q2", "R27", "R28"], (76, 52, 97, 79))
pack(["SW1", "SW2", "SW3"], (ISO_X + ISO_W / 2 + 9.5, H - 10, 75, H - 1), gap=2.0, rot=90)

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
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    if name:
        z.SetZoneName(name)
    board.Add(z)
    return z


sec_x = ISO_X + ISO_W / 2
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    poly_zone([(sec_x + 0.5, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (sec_x + 0.5, H - 0.5)],
              layer=layer, net_name="GND", name="GND_SECONDARY")
# isolation strip: no copper between PoE line side and SELV side (except U1 / C14 / R9 pads)
poly_zone([(ISO_X - ISO_W / 2, 0), (ISO_X + ISO_W / 2, 0), (ISO_X + ISO_W / 2, H), (ISO_X - ISO_W / 2, H)],
          keepout=True, name="ISOLATION_1500V", layers=[pcbnew.F_Cu, pcbnew.B_Cu])
# antenna keep-out (module antenna end + 5 mm either side, per Espressif guidelines)
poly_zone([(mod_x - 5, 0), (mod_x + 18 + 5, 0), (mod_x + 18 + 5, 7.0), (mod_x - 5, 7.0)],
          keepout=True, name="ANTENNA_KEEPOUT", layers=[pcbnew.F_Cu, pcbnew.B_Cu])


def silk_text(text, x, y, size=1.2, layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(V(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(size * 0.15))
    board.Add(t)


silk_text("RadBoard rev A", 60, H - 2.0, 1.5)
silk_text("PoE IN", 8, 22)
silk_text("VALVE 24V", W - 8, 32)
silk_text("TEMP 1-WIRE", W - 9, 48)
silk_text("<- ISOLATION ->", ISO_X, 28.5, 0.9)

# design rules (also mirrored in RadBoard.kicad_pro)
ds = board.GetDesignSettings()
ds.m_TrackMinWidth = mm(0.15)
ds.m_MinClearance = mm(0.15)
ds.m_ViasMinSize = mm(0.5)
ds.m_MinThroughDrill = mm(0.2)   # ESP32/LAN8720 footprints use 0.2 mm thermal vias
ds.SetCopperLayerCount(4 if os.environ.get("RADBOARD_4LAYER") else 2)

board.Save(OUT)
# Re-load from disk before filling: the filler needs a fully initialised board.
board = pcbnew.LoadBoard(OUT)
board.BuildConnectivity()
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
board.Save(OUT)
print("wrote", OUT, "footprints:", len(footprints), "nets:", len(nets))
