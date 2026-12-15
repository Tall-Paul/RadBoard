#!/usr/bin/env python3
"""Autoroute RadBoard.kicad_pcb with Freerouting (KiCad 7 pcbnew API).

    /usr/bin/python3 hardware/tools/autoroute.py /path/to/freerouting-1.9.0.jar [max_passes]
    /usr/bin/python3 hardware/tools/autoroute.py --export         # DSN only
    /usr/bin/python3 hardware/tools/autoroute.py --import X.ses   # SES only

1. Removes all tracks, adds the locked J1 pre-route stubs, copies the board,
   strips the copper pours (Freerouting treats pours on signal layers as
   obstacles) and exports a Specctra DSN.
2. Patches the DSN for PoE isolation and GND handling (see below).
3. Runs Freerouting headless, then imports the .ses result into the real
   board, re-fills the GND pours and saves RadBoard.kicad_pcb.
Existing tracks are removed first, so this always routes from scratch.
Afterwards run stitch.py (GND stitching vias) and drc.py.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sexpr  # noqa: E402
from pcbio import save_board  # noqa: E402
import diffpair  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(os.path.dirname(HERE), "RadBoard.kicad_pcb")

# Net classes, widths and clearances come from RadBoard.kicad_pro via KiCad's DSN
# export. On top of that this script adds what the DSN export can't express:
#
# * PoE isolation. Every PoE-class net (POE_VP/VN, BOB_SMITH: cable potential)
#   gets a class-to-class clearance of POE_GAP to every other class, mirroring
#   the 2.5 mm rule in RadBoard.kicad_dru.
# * J1's pin field. The magjack's own pitch (2.54 mm) is below the creepage
#   distance, which is why the DRC rule exempts J1's courtyard. Freerouting has
#   no area exemptions, so its line-side pins (7, 9, 10) leave the pin field via
#   short locked stubs (PREROUTES, added to the board and kept), the CT pins are
#   linked pin-to-pin, and in the DSN only those three pads are shrunk to
#   POE_PIN_UM so that the isolated-side pins next to them stay reachable.
# * GND is routed like any other net (ROUTE_GND). Leaving it to the pours alone
#   was tried: the routed tracks cut the B.Cu pour around the PHY so badly that
#   ~15 decoupling caps had no way down. With ROUTE_GND = False only the GND pins
#   inside the pour-free PoE corner are routed, to the nearest GND pad outside it.
POE_CLASS = "PoE"
POE_GAP = 2550                       # um; DRC wants 2.5 mm
POE_PIN_UM = 300
J1_POE_PINS = ("7", "9", "10")
CORNER = (29.0, 31.0)                # gen_pcb.py ISO_X, PRI_Y: no pour at x < 29, y < 31
GND_POUR = "GND"
# HVSSOP-8 (0.65 mm pitch, 1.45 x 0.5 mm pads): in the DSN each pad is shrunk
# to 0.3 mm only on the side(s) facing a neighbour (y extents in um, image coords)
FINE_PITCH = {"U9": (1450, {"1": (-150, 250), "8": (-150, 250),     # top row: neighbour below
                            "4": (-250, 150), "5": (-250, 150),     # bottom row: neighbour above
                            "2": (-150, 150), "3": (-150, 150), "6": (-150, 150), "7": (-150, 150)})}
ROUTE_GND = True

# Locked pre-routes: (layer, width_mm, via_mm or None, path). Path points are
# ("J1", "7") for a pad centre, ("J1", "7", dx, dy) for an offset from it (mm),
# A(x, y) for an absolute board position (mm), or "via" to drop a via and
# continue on the other layer. A path starts on a pad (its net is the path's).
P = lambda ref, num, dx=0.0, dy=0.0: (ref, num, dx, dy)  # noqa: E731
A = lambda x, y: (None, None, x, y)                         # noqa: E731  absolute (mm)
PREROUTES = [
    # line-side pins out of J1's pin field (Freerouting carries on from the ends)
    ("F.Cu", 0.3, None, [P("J1", "9"), P("J1", "9", 2.6, 1.2)]),       # POE_VP
    ("F.Cu", 0.3, None, [P("J1", "10"), P("J1", "10", 1.2, 2.8)]),     # POE_VN
    # BOB_SMITH all the way to C13: down on B.Cu under the line-side cluster (all
    # PoE-class copper, so only 0.5 mm apart), via, onto C13 pin 1. Keeps >= 2.5 mm
    # from the GND pour, which starts at y = PRI_Y + ISO_W / 2 = 32.5 mm.
    ("B.Cu", 0.3, 0.8, [P("J1", "7"), P("J1", "7", 2.5, 0.9), P("J1", "7", 2.5, 16.2),
                        P("C13", "1", 1.5, 1.315), "via", P("C13", "1")]),
    # ETH_CT pins 4 and 5 linked across the jack (F.Cu: the pairs leave on B.Cu)
    ("F.Cu", 0.25, None, [P("J1", "5"), P("J1", "4")]),
    # both Ethernet pairs, coupled end to end, with their termination stubs
    # (geometry in diffpair.py)
]
PREROUTES += diffpair.preroutes(P, A)


def add_preroutes(board):
    # Resolve every pad first: in KiCad 7's swig bindings, adding items to the
    # board invalidates the python wrapper's footprint list.
    pads = {(f.GetReference(), p.GetNumber()): (p.GetPosition(), p.GetNetname())
            for f in board.GetFootprints() for p in f.Pads()}
    nets = board.GetNetsByName()
    other = {"F.Cu": "B.Cu", "B.Cu": "F.Cu"}
    layers = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu}
    for layer, width, via_d, path in PREROUTES:
        net = nets[pads[path[0][:2]][1]]
        prev = None
        for pt in path:
            if pt == "via":
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(prev)
                v.SetWidth(pcbnew.FromMM(via_d))
                v.SetDrill(pcbnew.FromMM(via_d / 2))
                v.SetViaType(pcbnew.VIATYPE_THROUGH)
                v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
                v.SetNet(net)
                v.SetLocked(True)
                board.Add(v)
                layer = other[layer]
                continue
            base = pads[pt[:2]][0] if pt[0] else pcbnew.VECTOR2I(0, 0)
            cur = pcbnew.VECTOR2I(base.x + pcbnew.FromMM(pt[2]), base.y + pcbnew.FromMM(pt[3]))
            if prev is not None:
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(prev)
                t.SetEnd(cur)
                t.SetWidth(pcbnew.FromMM(width))
                t.SetLayer(layers[layer])
                t.SetNet(net)
                t.SetLocked(True)
                board.Add(t)
            prev = cur


def prune_stubs():
    """Delete locked pre-route stubs that ended up dangling (Freerouting reached
    the pad another way). Keeps the board DRC-clean of track_dangling warnings."""
    board = pcbnew.LoadBoard(PCB)
    tracks = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    pts = {}
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            pts.setdefault((t.GetPosition().x, t.GetPosition().y, "via"), []).append(t)
    pads = [p for f in board.GetFootprints() for p in f.Pads()]
    removed = 0
    for t in tracks:
        if not t.IsLocked():
            continue
        for end in (t.GetEnd(), t.GetStart()):
            others = [o for o in tracks if o is not t and o.GetNetCode() == t.GetNetCode()
                      and (o.GetStart() == end or o.GetEnd() == end)]
            on_pad = any(p.GetNetCode() == t.GetNetCode() and p.HitTest(end) for p in pads)
            on_via = (end.x, end.y, "via") in pts
            if not others and not on_pad and not on_via:
                board.Remove(t)
                removed += 1
                break
    save_board(board, PCB)
    print(f"pruned {removed} dangling pre-route stub(s)")


def corner_gnd_pins(board):
    """DSN pin names for the GND pads to route: those inside the PoE corner plus,
    for each, the nearest GND pad outside it."""
    inside, outside = [], []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.GetNetname() != GND_POUR:
                continue
            x, y = pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)
            name = f"{fp.GetReference()}-{p.GetNumber()}"
            (inside if x < CORNER[0] and y < CORNER[1] else outside).append((name, x, y))
    pins = set()
    for name, x, y in inside:
        pins.add(name)
        pins.add(min(outside, key=lambda o: (o[1] - x) ** 2 + (o[2] - y) ** 2)[0])
    return sorted(pins)


def patch_dsn(text, gnd_pins):
    # 1. GND: optionally only the corner pins (the pours connect the rest)
    if not ROUTE_GND:
        text = re.sub(r"\(net %s\s*\(pins[^)]*\)" % re.escape(GND_POUR),
                      "(net %s\n      (pins %s)" % (GND_POUR, " ".join(gnd_pins)), text)
    # 2. shrink J1's line-side pads
    m = re.search(r'\(component ("[^"]+"|\S+)\s*\(place J1 ', text)
    image = m.group(1)
    i = text.index("(image %s" % image)
    j = text.index("\n    )", i)
    block = text[i:j]
    for num in J1_POE_PINS:
        block = re.sub(r"\(pin \S+ %s " % num, "(pin PoEPinTiny %s " % num, block)
    text = text[:i] + block + text[j:]
    k = text.index("(library") + len("(library")
    text = (text[:k] + "\n    (padstack PoEPinTiny (shape (circle F.Cu %d)) "
            "(shape (circle B.Cu %d)) (attach off))" % (POE_PIN_UM, POE_PIN_UM) + text[k:])
    # 2b. fine-pitch pads: their real 0.15 mm gaps are below every clearance
    # rule, so Freerouting would treat the pins as blocked; route to narrower
    # stand-ins (the real pads have a 0.15 mm local clearance in gen_pcb.py)
    for ref, (w, pins) in FINE_PITCH.items():
        m = re.search(r'\(component ("[^"]+"|\S+)\s*\(place %s ' % ref, text)
        i = text.index("(image %s" % m.group(1))
        j = text.index("\n    )", i)
        block = text[i:j]
        stacks = {}
        for num, (y0, y1) in pins.items():
            name = "FinePitch_%d_%d" % (-y0, y1)
            stacks[name] = (y0, y1)
            block = re.sub(r"\(pin \S+ %s " % num, "(pin %s %s " % (name, num), block)
        text = text[:i] + block + text[j:]
        k = text.index("(library") + len("(library")
        text = text[:k] + "".join(
            "\n    (padstack %s (shape (rect F.Cu %d %d %d %d)) (attach off))"
            % (name, -w // 2, y0, w // 2, y1) for name, (y0, y1) in stacks.items()) + text[k:]
    # 3. PoE <-> every other class
    classes = re.findall(r"\n    \(class (\S+) ", text)
    rules = "".join("\n    (class_class (classes %s %s) (rule (clearance %d)))"
                    % (POE_CLASS, c, POE_GAP) for c in classes if c != POE_CLASS)
    k = text.index("\n  (wiring")
    k = text.rindex(")", 0, k)            # closing paren of (network ...)
    return text[:k] + rules + "\n  " + text[k:]


def strip_tracks(keep_locked):
    board = pcbnew.LoadBoard(PCB)
    for t in list(board.GetTracks()):
        if not (keep_locked and t.IsLocked()):
            board.Remove(t)
    save_board(board, PCB)


def preroute():
    board = pcbnew.LoadBoard(PCB)
    add_preroutes(board)
    save_board(board, PCB)


def export_dsn(work):
    tmp = pcbnew.LoadBoard(PCB)
    gnd_pins = corner_gnd_pins(tmp)
    for z in list(tmp.Zones()):
        if not z.GetIsRuleArea():
            tmp.Remove(z)
    dsn = os.path.join(work, "board.dsn")
    pcbnew.ExportSpecctraDSN(tmp, dsn)
    text = patch_dsn(open(dsn).read(), gnd_pins)
    open(dsn, "w").write(text)
    print("DSN:", dsn, "| GND:", "all pins" if ROUTE_GND else " ".join(gnd_pins))
    return dsn


def run_freerouting(jar, dsn, ses, passes):
    # Freerouting 1.9.0 converges far better on this board than 2.x (which
    # oscillates and ignores -mp). It needs a display, hence xvfb-run.
    # -mt 0 skips the post-route optimiser, which otherwise runs for a very long
    # time on this board for little gain. "-us global" was the only update
    # strategy (of greedy/global/hybrid, sequential/random/prioritized item order)
    # that completed every connection on this board.
    cmd = ["java", "-jar", jar, "-de", dsn, "-do", ses, "-mp", str(passes), "-mt", "0",
           "-us", "global"]
    if shutil.which("xvfb-run") and not os.environ.get("DISPLAY"):
        cmd = ["xvfb-run", "-a"] + cmd
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)


def ses_tracks(ses):
    """Yield ('track', net, layer, width_nm, [(x, y) nm...]) / ('via', net, x, y, dia_nm, drill_nm)."""
    tree = sexpr.parse(open(ses).read())
    routes = sexpr.find(tree, "routes")
    res = sexpr.find(routes, "resolution")
    per_um = float(res[2])                      # e.g. (resolution um 10)
    nm = lambda v: int(round(float(v) / per_um * 1000))
    for net in sexpr.find_all(sexpr.find(routes, "network_out"), "net"):
        name = str(net[1])
        for wire in sexpr.find_all(net, "wire"):
            path = sexpr.find(wire, "path")
            layer, width, coords = str(path[1]), nm(path[2]), path[3:]
            pts = [(nm(coords[i]), -nm(coords[i + 1])) for i in range(0, len(coords) - 1, 2)]
            yield ("track", name, layer, width, pts)
        for via in sexpr.find_all(net, "via"):
            m = re.search(r"_(\d+):(\d+)_um", str(via[1]))
            yield ("via", name, nm(via[2]), -nm(via[3]),
                   int(m.group(1)) * 1000, int(m.group(2)) * 1000)


def import_ses(ses):
    # pcbnew.ImportSpecctraSES() in KiCad 7 only works on the GUI's board, so the
    # session's wires and vias are added through the API instead.
    board = pcbnew.LoadBoard(PCB)     # only the locked PREROUTES left (strip-unlocked)
    locked = set()
    for t in board.GetTracks():       # Freerouting echoes the PREROUTES back
        if t.Type() == pcbnew.PCB_VIA_T:
            locked.add((t.GetPosition().x, t.GetPosition().y))
        else:
            locked.add((t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y))
            locked.add((t.GetEnd().x, t.GetEnd().y, t.GetStart().x, t.GetStart().y))
    nets = board.GetNetsByName()
    layers = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu}
    n_tracks = n_vias = 0
    for item in ses_tracks(ses):
        net = nets[item[1]]
        if item[0] == "track":
            _, _, layer, width, pts = item
            for a, b in zip(pts, pts[1:]):
                if a == b or (*a, *b) in locked:
                    continue
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(pcbnew.VECTOR2I(*a))
                t.SetEnd(pcbnew.VECTOR2I(*b))
                t.SetWidth(width)
                t.SetLayer(layers[layer])
                t.SetNet(net)
                board.Add(t)
                n_tracks += 1
        else:
            _, _, x, y, dia, drill = item
            if (x, y) in locked:
                continue
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(pcbnew.VECTOR2I(x, y))
            v.SetWidth(dia)
            v.SetDrill(drill)
            v.SetViaType(pcbnew.VIATYPE_THROUGH)
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
            v.SetNet(net)
            board.Add(v)
            n_vias += 1
    save_board(board, PCB)
    board = pcbnew.LoadBoard(PCB)
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    save_board(board, PCB)
    print(f"imported {n_tracks} track segments, {n_vias} vias")


def step(*args):
    """Run one board-editing step in a fresh process: KiCad 7's swig bindings
    crash or hand back dead wrappers when one script removes items and keeps
    working on (or reloads) the board."""
    subprocess.run([sys.executable, os.path.abspath(__file__), "--step", *args], check=True)


def main(argv):
    if argv and argv[0] == "--step":
        {"strip-all": lambda: strip_tracks(False),
         "strip-unlocked": lambda: strip_tracks(True),
         "preroute": preroute,
         "export": lambda: export_dsn(argv[2]),
         "import": lambda: import_ses(argv[2]),
         "prune": prune_stubs}[argv[1]]()
        sys.stdout.flush()
        os._exit(0)          # skip teardown: freeing the board can segfault in KiCad 7
    if argv and argv[0] == "--import":
        step("strip-unlocked")
        step("import", argv[1])
        step("prune")
        return
    work = tempfile.mkdtemp(prefix="radboard-route-")
    step("strip-all")
    step("preroute")
    step("export", work)
    if argv and argv[0] == "--export":
        return
    jar = argv[0]
    passes = int(argv[1]) if len(argv) > 1 else 60
    dsn, ses = os.path.join(work, "board.dsn"), os.path.join(work, "board.ses")
    run_freerouting(jar, dsn, ses, passes)
    step("strip-unlocked")
    step("import", ses)
    step("prune")


if __name__ == "__main__":
    main(sys.argv[1:])
