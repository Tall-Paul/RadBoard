#!/usr/bin/env python3
"""Tie the GND pours together after autorouting (KiCad 7 pcbnew API).

    /usr/bin/python3 hardware/tools/stitch.py [pitch_mm]

autoroute.py routes GND as a normal net, so every pad is already connected; the
F.Cu + B.Cu pours on top of that are chopped into fragments by the routed
tracks. This stitches them into two solid, low-impedance planes:

1. Grid stitching: a through via on a regular grid wherever the whole via lands
   inside the *filled* GND copper on both layers. The fill is already pulled back
   from other nets by the zone clearance, so these vias clear everything.
2. Islands: a via into every fill fragment that has no GND via/THT pad in it
   (where one fits; slivers next to pads may be too small, which is harmless
   because GND is routed).
3. Escapes (safety net, e.g. with autoroute.ROUTE_GND = False): for every GND
   pad DRC still reports as unconnected, the nearest spot
   where a via fits (clear of other nets on both layers) inside the B.Cu GND fill,
   joined to the pad by a short F.Cu track.

Stitching vias (GND vias with no track) and escape tracks (GND, ESC_W wide) plus
their vias are removed and re-created on each run. Re-fills and saves the board.
"""
import math
import os
import re
import subprocess
import sys
import tempfile

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pcbio import save_board  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(os.path.dirname(HERE), "RadBoard.kicad_pcb")
VIA_D, VIA_DRILL = 0.6, 0.3
ESC_W = 0.35             # escape track width; also how this script recognises its tracks
CLEAR = 0.25             # clearance to other nets for escape vias/tracks
MARGIN = 0.05            # extra filled copper required around a grid via
CORNER = (29.0, 31.0)    # pour-free PoE corner (gen_pcb.py ISO_X, PRI_Y)
mm = pcbnew.FromMM


def fill(board):
    for z in board.Zones():
        if not z.GetIsRuleArea():
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def inside(polys, x, y, r):
    pts = [(x, y)] + [(x + r * math.cos(a), y + r * math.sin(a))
                      for a in [i * math.pi / 6 for i in range(12)]]
    return all(polys.Contains(V(px, py)) for px, py in pts)


def add_via(board, net, x, y):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(V(x, y))
    v.SetWidth(mm(VIA_D))
    v.SetDrill(mm(VIA_DRILL))
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetNet(net)
    board.Add(v)


HOLE_GAP = 1.0           # min centre distance from a new via to any existing hole (mm)


def holes(board):
    pts = [t.GetPosition() for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    pts += [p.GetPosition() for f in board.GetFootprints() for p in f.Pads()
            if p.GetDrillSize().x > 0]
    return [(pcbnew.ToMM(v.x), pcbnew.ToMM(v.y)) for v in pts]


def far_from(hs, x, y):
    return all((hx - x) ** 2 + (hy - y) ** 2 >= HOLE_GAP ** 2 for hx, hy in hs)


def gnd_polys(board):
    polys = {}
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        p = pcbnew.SHAPE_POLY_SET()
        for z in board.Zones():
            if not z.GetIsRuleArea() and z.GetNetname() == "GND" and z.IsOnLayer(layer):
                p.Append(z.GetFilledPolysList(layer))
        polys[layer] = p
    return polys


def strip_previous(board, code):
    def is_esc(t):
        return (t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == code
                and t.GetWidth() == mm(ESC_W))
    ends = set()       # GND track ends that are not ours (e.g. Freerouting's J1-12 route)
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == code and not is_esc(t):
            ends |= {(t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)}
    for t in list(board.GetTracks()):
        if is_esc(t) or (t.Type() == pcbnew.PCB_VIA_T and t.GetNetCode() == code
                         and (t.GetPosition().x, t.GetPosition().y) not in ends):
            board.Remove(t)


def grid_stitch(board, gnd, pitch):
    polys = gnd_polys(board)
    bb = board.GetBoardEdgesBoundingBox()
    x0, y0 = pcbnew.ToMM(bb.GetX()), pcbnew.ToMM(bb.GetY())
    x1, y1 = x0 + pcbnew.ToMM(bb.GetWidth()), y0 + pcbnew.ToMM(bb.GetHeight())
    r = VIA_D / 2 + MARGIN
    hs = holes(board)
    placed = 0
    y = y0 + pitch / 2
    while y < y1:
        x = x0 + pitch / 2
        while x < x1:
            if far_from(hs, x, y) and all(inside(polys[l], x, y, r) for l in polys):
                add_via(board, gnd, x, y)
                hs.append((x, y))
                placed += 1
            x += pitch
        y += pitch
    return placed


def unconnected_gnd_pads(board):
    rpt = os.path.join(tempfile.mkdtemp(prefix="radboard-stitch-"), "drc.rpt")
    pcbnew.WriteDRCReport(board, rpt, pcbnew.EDA_UNITS_MILLIMETRES, True)
    out = set()
    for block in re.split(r"\n(?=\[)", open(rpt).read()):
        if not block.startswith("[unconnected_items]"):
            continue
        for ref_num in re.findall(r"Pad (\S+) \[GND\] of (\S+)", block):
            out.add((ref_num[1], ref_num[0]))
    return out


def obstacles(board, code):
    """(layer, shape) of every copper item not on net `code`."""
    obs = []
    for t in board.GetTracks():
        if t.GetNetCode() == code:
            continue
        for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
            if t.IsOnLayer(layer):
                obs.append((layer, t.GetEffectiveShape(layer)))
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetNetCode() == code:
                continue
            for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
                if p.IsOnLayer(layer):
                    obs.append((layer, p.GetEffectiveShape(layer)))
    return obs


def clear(obs, shape, layers, clearance):
    c = mm(clearance)
    return not any(l in layers and s.Collide(shape, c) for l, s in obs)


def escapes(board, gnd, todo):
    polys = gnd_polys(board)
    obs = obstacles(board, gnd.GetNetCode())
    bb = board.GetBoardEdgesBoundingBox()
    pads = {(f.GetReference(), p.GetNumber()): p for f in board.GetFootprints() for p in f.Pads()}
    hs = holes(board)
    both = (pcbnew.F_Cu, pcbnew.B_Cu)
    added, failed = [], []
    for key in sorted(todo):
        p = pads[key]
        px, py = pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)
        best = None
        for i in range(4, 25):                       # 1.0 .. 6.0 mm
            r = i * 0.25
            for k in range(36):
                a = k * math.pi / 18
                x, y = px + r * math.cos(a), py + r * math.sin(a)
                if x < CORNER[0] and y < CORNER[1]:
                    continue
                if (not bb.Contains(V(x, y)) or not far_from(hs, x, y)
                        or not inside(polys[pcbnew.B_Cu], x, y, VIA_D / 2)):
                    continue
                via = pcbnew.SHAPE_CIRCLE(V(x, y), mm(VIA_D / 2))
                seg = pcbnew.SHAPE_SEGMENT(p.GetPosition(), V(x, y), mm(ESC_W))
                if clear(obs, via, both, CLEAR) and clear(obs, seg, (pcbnew.F_Cu,), CLEAR):
                    best = (x, y)
                    break
            if best:
                break
        if not best:
            failed.append(key)
            continue
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(p.GetPosition())
        t.SetEnd(V(*best))
        t.SetWidth(mm(ESC_W))
        t.SetLayer(pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
        t.SetNet(gnd)
        board.Add(t)
        add_via(board, gnd, *best)
        hs.append(best)
        added.append(key)
    return added, failed


def island_vias(board, gnd):
    """Via into every fill fragment (either layer) that has no GND via or THT pad."""
    polys = gnd_polys(board)
    code = gnd.GetNetCode()
    links = [t.GetPosition() for t in board.GetTracks()
             if t.Type() == pcbnew.PCB_VIA_T and t.GetNetCode() == code]
    links += [p.GetPosition() for f in board.GetFootprints() for p in f.Pads()
              if p.GetNetCode() == code and p.IsOnLayer(pcbnew.F_Cu) and p.IsOnLayer(pcbnew.B_Cu)]
    placed, no_room = 0, 0
    r = VIA_D / 2 + MARGIN
    hs = holes(board)
    for layer, other in ((pcbnew.F_Cu, pcbnew.B_Cu), (pcbnew.B_Cu, pcbnew.F_Cu)):
        fill_ = polys[layer]
        for i in range(fill_.OutlineCount()):
            outline = fill_.Outline(i)
            if any(outline.PointInside(v) for v in links):
                continue
            bb = outline.BBox()
            x0, y0 = pcbnew.ToMM(bb.GetX()), pcbnew.ToMM(bb.GetY())
            w, h = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
            spot = None
            steps_x, steps_y = int(w / 0.25) + 1, int(h / 0.25) + 1
            for iy in range(steps_y):
                for ix in range(steps_x):
                    x, y = x0 + ix * 0.25, y0 + iy * 0.25
                    if (outline.PointInside(V(x, y)) and far_from(hs, x, y)
                            and inside(fill_, x, y, r) and inside(polys[other], x, y, r)):
                        spot = (x, y)
                        break
                if spot:
                    break
            if spot:
                add_via(board, gnd, *spot)
                links.append(V(*spot))
                hs.append(spot)
                placed += 1
            else:
                no_room += 1
    return placed, no_room


def phase(name, pitch):
    """One phase per process: KiCad 7's swig bindings misbehave when a script
    loads a board a second time after removing items from the first."""
    board = pcbnew.LoadBoard(PCB)
    gnd = board.GetNetsByName()["GND"]
    if name == "strip":                 # no fill here: filling after Remove() crashes
        strip_previous(board, gnd.GetNetCode())
        save_board(board, PCB)
        return 0
    elif name == "grid":
        fill(board)
        print(f"placed {grid_stitch(board, gnd, pitch)} GND stitching vias at {pitch} mm pitch")
    elif name == "islands":
        fill(board)
        n, no_room = island_vias(board, gnd)
        print(f"island vias: {n} placed, {no_room} fragment(s) too small for a via "
              "(fine as long as DRC shows no unconnected GND)")
    elif name == "escape":
        fill(board)
        todo = unconnected_gnd_pads(board)
        if not todo:
            print("escape vias: none needed")
            return 1
        added, failed = escapes(board, gnd, todo)
        print(f"escape vias: {len(added)} added, failed: {failed}")
        if not added:
            return 1
    fill(board)
    save_board(board, PCB)
    return 0


def main(pitch):
    me = [sys.executable, os.path.abspath(__file__)]
    subprocess.run(me + ["--phase", "strip", str(pitch)], check=True)
    subprocess.run(me + ["--phase", "grid", str(pitch)], check=True)
    subprocess.run(me + ["--phase", "islands", str(pitch)], check=True)
    for _ in range(3):
        if subprocess.run(me + ["--phase", "escape", str(pitch)]).returncode:
            break


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--phase":
        rc = phase(sys.argv[2], float(sys.argv[3]))
        sys.stdout.flush()
        os._exit(rc)         # skip teardown: freeing the board can segfault in KiCad 7
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 3.0)
