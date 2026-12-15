#!/usr/bin/env python3
"""Coupled routing of the two 100BASE-TX pairs (J1 magjack <-> U4 LAN8720A).

Imported by gen_pcb.py (termination placement) and autoroute.py (locked
pre-routes). Run it directly to print lengths and intra-pair skew:

    /usr/bin/python3 hardware/tools/diffpair.py

Geometry (mm, board coordinates):

* Each pair is a centreline with 45-degree chamfered corners, offset +/- PITCH/2
  into its P and N traces, so the two stay coupled through every bend.
  W = 0.28 mm, gap 0.22 mm: 0.5 mm pitch = the QFN pin pitch, so each pair
  lands straight on its two adjacent PHY pins.
* B.Cu from J1's pins (through-hole, so no extra via): east along the top edge,
  south while still west of the ESP32 antenna keep-out (all layers, x > 30,
  y < 6.2), then diagonally under U1 (whose F.Cu "Underside" keep-out band
  rules out F.Cu there), passing between U1 pins 2 and 3.
* One via per trace in the corridor east of U1, the pair spread to 1 mm pitch
  for the via pair, then F.Cu: south, east above the PHY, down onto pins
  20-23. TX is the outer pair at the top, RX at the bottom: the pairs never
  cross, and no trace crosses another.
* The RX pair stays >= 2.5 mm from U1's POE_VP pins (PoE isolation rule).
* Terminations (49.9 ohm to the centre tap) sit on the outside of each trace so
  no stub crosses its partner: R11 (TXN) east of the corridor, R12 (RXP) south
  of the bottom run, R13 (RXN) and R10 (TXP) side by side in a widened gap
  between the pairs, their CT pads joined and taken to B.Cu by one via.
* Length matching: the J1 fan-out makes N the longer trace (pin 6 is two rows
  below pin 3, pin 2 a column behind pin 1). The P trace gets 45-degree bumps
  close to the jack, pointing away from its partner, with the amplitude solved
  for zero skew.
"""
import math

W = 0.28          # trace width
PITCH = 0.5       # centre-to-centre within a pair (gap = PITCH - W)
VIA = 0.6         # signal and CT vias (drill = half)
VIA_SPREAD = 0.25 # each trace steps out this far for the via pair (1 mm pitch)

# Pair centrelines (B.Cu part ends at the via row VIA_Y) and corner chamfers.
# The diagonal is x - y = K (RX) and K + 1.5*sqrt2 (TX: 1.5 mm centre spacing).
K = 18.3
TX_X, RX_X = 41.75, 38.15             # corridor centre columns (3.1 mm apart: gap for R13/R10)
TX_LINE = [(19.0, 2.25), (29.25, 2.25), (29.25, 29.25 - K - 1.5 * math.sqrt(2)),
           (TX_X, TX_X - K - 1.5 * math.sqrt(2)), (TX_X, 28.15), (47.755, 28.15), (47.755, 31.317)]
RX_LINE = [(21.6, 4.9), (27.75, 4.9), (27.75, 27.75 - K),
           (RX_X, RX_X - K), (RX_X, 29.65), (46.755, 29.65), (46.755, 31.317)]
CHAMFER = [1.0, 0, 0, 1.0, 0.5]      # 90-degree corners only; 45-degree ones stay sharp
VIA_Y = 23.0                          # B.Cu -> F.Cu

# J1 fan-out (pad centre first), joining each trace's coupled start point
FANOUT = {
    "TXN": [(15.775, 6.335), (15.775, 2.5), (16.275, 2.0)],
    "TXP": [(18.315, 5.065), (18.315, 3.0), (18.815, 2.5)],
    # RXN climbs the channel between J1's pin columns, crosses between pins 1/3
    "RXN": [(15.775, 11.415), (17.045, 10.145), (17.045, 6.335), (19.6, 6.335), (21.285, 4.65)],
    "RXP": [(18.315, 7.605), (19.085, 6.835), (19.807, 6.835), (21.492, 5.15)],
}
J1_PIN = {"TXP": "1", "TXN": "2", "RXP": "3", "RXN": "6"}
U4_PIN = {"RXP": "23", "RXN": "22", "TXP": "21", "TXN": "20"}

# terminations: ref -> (x, y, rotation); rotation 90 puts pad 2 (ETH) on top
TERM = {
    "R13": (39.215, 24.825, 90),   # RXN, in the gap between the pairs
    "R10": (40.685, 24.825, 90),   # TXP, in the gap between the pairs
    "R11": (42.825, 24.825, 90),   # TXN, east of the corridor
    "R12": (42.0, 31.725, 90),     # RXP, south of the bottom run
}
# (ref, trace, ETH pad centre, tap point on the trace)
STUBS = [
    ("R13", "RXN", (39.215, 24.0), (38.4, 24.0)),
    ("R10", "TXP", (40.685, 24.0), (41.5, 24.0)),
    ("R11", "TXN", (42.825, 24.0), (42.0, 24.0)),
    ("R12", "RXP", (42.0, 30.9), (42.0, 29.9)),
]
CT_LINK = [(39.215, 25.65), (39.95, 25.65), (39.95, 26.6), (40.685, 25.65)]  # R13.1, mid, via, R10.1

# Length tuning: trace -> (a point on a straight run, bump count). Bumps go to
# the right of travel (TXP: south, on the top run; RXP: south-west, on the
# diagonal) - away from the partner.
TUNE = {"TXP": ((21.6, 2.5), 3), "RXP": ((29.0, 29.0 - (K - PITCH / 2 * math.sqrt(2))), 5)}
BUMP_L, BUMP_GAP, BUMP_C = 1.2, 0.8, 0.25


def chamfer(pts, sizes):
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        u = ((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b))
        v = ((c[0] - b[0]) / math.dist(b, c), (c[1] - b[1]) / math.dist(b, c))
        if abs(u[0] * v[0] + u[1] * v[1]) > 0.5:     # 45-degree turn: keep the corner
            out.append(b)
            continue
        cut = sizes[i - 1]
        out += [(b[0] - u[0] * cut, b[1] - u[1] * cut), (b[0] + v[0] * cut, b[1] + v[1] * cut)]
    return out + [pts[-1]]


def offset(pts, d):
    """Offset a polyline by d to the left of travel (y down: east -> north)."""
    lines = []
    for a, b in zip(pts, pts[1:]):
        L = math.dist(a, b)
        nx, ny = (b[1] - a[1]) / L, -(b[0] - a[0]) / L
        lines.append(((a[0] + nx * d, a[1] + ny * d), (b[0] + nx * d, b[1] + ny * d)))
    out = [lines[0][0]]
    for (p1, p2), (q1, q2) in zip(lines, lines[1:]):
        dx1, dy1 = p2[0] - p1[0], p2[1] - p1[1]
        dx2, dy2 = q2[0] - q1[0], q2[1] - q1[1]
        den = dx1 * dy2 - dy1 * dx2
        if abs(den) < 1e-12:                 # collinear (e.g. after a zero chamfer)
            out.append(p2)
            continue
        t = ((q1[0] - p1[0]) * dy2 - (q1[1] - p1[1]) * dx2) / den
        out.append((p1[0] + t * dx1, p1[1] + t * dy1))
    return out + [lines[-1][1]]


def seg_index(pts, p):
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        if abs(math.dist(a, p) + math.dist(p, b) - math.dist(a, b)) < 1e-6:
            return i
    raise SystemExit(f"point {p} is not on its trace")


def insert_point(pts, p):
    i = seg_index(pts, p)
    if p not in (pts[i], pts[i + 1]):
        pts.insert(i + 1, p)
    return pts


def bumps(pts, start, n, a):
    """n bumps of height a, to the right of travel, from start onwards."""
    i = seg_index(pts, start)
    (ax, ay), (bx, by) = pts[i], pts[i + 1]
    L = math.dist((ax, ay), (bx, by))
    u = ((bx - ax) / L, (by - ay) / L)
    nrm = (-u[1], u[0])
    c, bl = BUMP_C, BUMP_L
    local = []
    for k in range(n):
        s = k * (bl + BUMP_GAP)
        local += [(s, 0), (s + c, c), (s + c, a - c), (s + 2 * c, a), (s + bl - 2 * c, a),
                  (s + bl - c, a - c), (s + bl - c, c), (s + bl, 0)]
    if math.dist(start, (bx, by)) < local[-1][0] + 0.1:
        raise SystemExit(f"run at {start} too short for {n} bumps")
    new = [(round(start[0] + u[0] * s + nrm[0] * h, 4), round(start[1] + u[1] * s + nrm[1] * h, 4))
           for s, h in local]
    return pts[:i + 1] + new + pts[i + 1:]


def via_jog(pts, x, side):
    """Split a trace at VIA_Y on its corridor column: B.Cu part, via point, F.Cu part."""
    pre, via, post = (x, VIA_Y - VIA_SPREAD), (x + side * VIA_SPREAD, VIA_Y), (x, VIA_Y + VIA_SPREAD)
    insert_point(pts, pre)
    insert_point(pts, post)
    i, j = pts.index(pre), pts.index(post)
    return pts[:i + 1] + [via], [via] + pts[j:]


def length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def traces():
    """{name: (b_cu_points, f_cu_points)}; the via sits at b[-1] == f[0]."""
    full = {}
    for pair, line in (("TX", TX_LINE), ("RX", RX_LINE)):
        centre = chamfer(line, CHAMFER)
        for pol, d in (("N", PITCH / 2), ("P", -PITCH / 2)):   # N is north on the top run
            pts = FANOUT[pair + pol] + offset(centre, d)
            pts = [(round(x, 4), round(y, 4)) for x, y in pts]
            full[pair + pol] = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
    for _, name, _, tap in STUBS:
        insert_point(full[name], tap)
    for name, (start, n) in TUNE.items():
        skew = length(full[name[:2] + "N"]) - length(full[name])
        a = (skew / n + BUMP_C * (8 - 4 * math.sqrt(2))) / 2   # each bump adds 2a - 2.343c
        full[name] = bumps(full[name], start, n, a)
    out = {}
    for name, pts in full.items():
        col = (TX_X if name[0] == "T" else RX_X) + (PITCH / 2 if name[2] == "N" else -PITCH / 2)
        out[name] = via_jog(pts, round(col, 4), 1 if name[2] == "N" else -1)
    return out


def preroutes(P, A):
    """PREROUTES entries for autoroute.py: P(ref, pad) and A(x, y) point makers."""
    out = []
    for name, (b, f) in traces().items():
        out.append(("B.Cu", W, VIA, [P("J1", J1_PIN[name])] + [A(*p) for p in b[1:]] + ["via"]
                    + [A(*p) for p in f[1:-1]] + [P("U4", U4_PIN[name])]))
    for ref, _, _, tap in STUBS:
        out.append(("F.Cu", W, None, [P(ref, "2"), A(*tap)]))
    r13, mid, via, r10 = CT_LINK
    out.append(("F.Cu", 0.3, VIA, [P("R13", "1"), A(*mid), A(*via), "via"]))
    out.append(("F.Cu", 0.3, None, [P("R10", "1"), A(*mid)]))
    return out


if __name__ == "__main__":
    t = traces()
    for pair in ("TX", "RX"):
        lp, ln = (sum(length(s) for s in t[pair + pol]) for pol in "PN")
        print(f"{pair}: P {lp:.2f} mm  N {ln:.2f} mm  skew {abs(lp - ln):.3f} mm")
