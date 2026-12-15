"""Tiny KiCad 7 schematic generator.

Components are described in Python with an explicit pin -> net map. Each
connected pin gets a short wire stub that ends in a net label (local or global)
or a power symbol; unconnected pins get a no-connect flag. The result is a
"label-style" schematic: every connection is named, so it reads like a netlist
in schematic form and stays easy to review and edit in Eeschema.
"""
import copy
import json
import os
import uuid as _uuid

from sexpr import Q, parse, dumps, find, find_all

SYMBOL_DIR = os.environ.get("KICAD7_SYMBOL_DIR", "/usr/share/kicad/symbols")
PROJECT = "RadBoard"

# Nets drawn with power symbols instead of labels.
POWER_SYMBOLS = {
    "GND": "power:GND",
    "+3V3": "power:+3V3",
    "+5V": "power:+5V",
    "+12V": "power:+12V",
    "+24V": "power:+24V",
    "VBUS": "power:VBUS",
}
GROUND_STYLE = {"GND"}  # symbol body hangs below the pin at rotation 0

_ns = _uuid.UUID("6f1d6f9a-3c43-4e1c-9a0e-2a7d2f0b9a11")


def stable_uuid(*parts):
    return str(_uuid.uuid5(_ns, "/".join(str(p) for p in parts)))


class Lib:
    def __init__(self):
        self.files = {}

    def _lib(self, nick):
        if nick not in self.files:
            path = os.path.join(SYMBOL_DIR, nick + ".kicad_sym")
            if nick == PROJECT:          # project library: hardware/lib/RadBoard.kicad_sym
                path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "lib", nick + ".kicad_sym")
            tree = parse(open(path, encoding="utf-8").read())
            self.files[nick] = {x[1]: x for x in find_all(tree, "symbol")}
        return self.files[nick]

    def symbol(self, lib_id):
        """Return a flattened copy of the symbol named 'Lib:Name'."""
        nick, name = lib_id.split(":", 1)
        syms = self._lib(nick)
        sym = copy.deepcopy(syms[name])
        ext = find(sym, "extends")
        if ext:
            parent = copy.deepcopy(syms[ext[1]])
            child_props = find_all(sym, "property")
            body = [x for x in parent
                    if not (isinstance(x, list) and x and x[0] == "property")]
            # insert child's properties where parent's were
            idx = next(i for i, x in enumerate(body)
                       if isinstance(x, list) and x and x[0] == "symbol")
            sym = body[:idx] + child_props + body[idx:]
            for sub in find_all(sym, "symbol"):
                sub[1] = Q(str(sub[1]).replace(ext[1] + "_", name + "_", 1))
        sym[1] = Q(lib_id)
        return sym

    def pins(self, lib_id):
        sym = self.symbol(lib_id)
        out = []
        for sub in find_all(sym, "symbol"):
            parts = str(sub[1]).rsplit("_", 2)
            unit, conv = int(parts[-2]), int(parts[-1])
            if unit not in (0, 1) or conv not in (0, 1):
                continue
            for p in find_all(sub, "pin"):
                at = find(p, "at")
                out.append(dict(
                    type=p[1], number=str(find(p, "number")[1]),
                    name=str(find(p, "name")[1]),
                    x=float(at[1]), y=float(at[2]), angle=int(float(at[3]))))
        return out

    def body_rect(self, lib_id):
        sym = self.symbol(lib_id)
        for sub in find_all(sym, "symbol"):
            for r in find_all(sub, "rectangle"):
                s, e = find(r, "start"), find(r, "end")
                xs = sorted([float(s[1]), float(e[1])])
                ys = sorted([-float(s[2]), -float(e[2])])
                return xs[0], ys[0], xs[1], ys[1]
        return None


LIB = Lib()

# outward stub direction (screen coords, y down) from library pin angle
OUTWARD = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}


def rotate_pin(p, rot):
    """Rotate a library pin by rot degrees counter-clockwise (KiCad convention)."""
    if rot == 0:
        return p
    q = dict(p)
    cs = {90: (0, 1), 180: (-1, 0), 270: (0, -1)}[rot]
    q["x"] = round(p["x"] * cs[0] - p["y"] * cs[1], 4)
    q["y"] = round(p["x"] * cs[1] + p["y"] * cs[0], 4)
    q["angle"] = (p["angle"] + rot) % 360
    return q


class Comp:
    def __init__(self, ref, lib_id, value, footprint, at, nets, mpn="",
                 desc="", stub=2.54, dnp=False, rot=0):
        self.ref, self.lib_id, self.value = ref, lib_id, value
        self.footprint, self.at, self.nets = footprint, at, dict(nets)
        self.mpn, self.desc, self.stub, self.dnp = mpn, desc, stub, dnp
        self.rot = rot
        self.sheet = None
        self.uuid = None


class Sheet:
    def __init__(self, name, filename, title, paper="A3"):
        self.name, self.filename, self.title, self.paper = (
            name, filename, title, paper)
        self.uuid = stable_uuid("sheet", filename)
        self.comps = []
        self.notes = []

    def add(self, *args, **kw):
        c = Comp(*args, **kw)
        c.sheet = self
        c.uuid = stable_uuid("sym", self.filename, c.ref)
        self.comps.append(c)
        return c

    def note(self, x, y, text, size=1.8):
        self.notes.append((x, y, text, size))


def _font(size=1.27):
    return ["font", ["size", size, size]]


def _prop(name, value, x, y, justify=None, hide=False, size=1.27):
    eff = ["effects", _font(size)]
    if justify:
        eff.append(["justify"] + justify)
    if hide:
        eff.append("hide")
    return ["property", Q(name), Q(value), ["at", x, y, 0], eff]


class Design:
    def __init__(self, title, rev, date):
        self.title, self.rev, self.date = title, rev, date
        self.sheets = []
        self.root_uuid = stable_uuid("root")
        self._pwr = 0
        self._flg = 0

    def sheet(self, *a, **kw):
        s = Sheet(*a, **kw)
        self.sheets.append(s)
        return s

    # ------------------------------------------------------------ checks
    def all_comps(self):
        return [c for s in self.sheets for c in s.comps]

    def net_sheets(self):
        out = {}
        for s in self.sheets:
            for c in s.comps:
                for n in c.nets.values():
                    if n is not None:
                        out.setdefault(n, set()).add(s.filename)
        return out

    def validate(self):
        errors = []
        refs = set()
        for c in self.all_comps():
            if c.ref in refs and not c.ref.startswith("#"):
                errors.append("duplicate ref " + c.ref)
            refs.add(c.ref)
            pins = [rotate_pin(p, c.rot) for p in LIB.pins(c.lib_id)]
            numbers = {p["number"] for p in pins}
            for k in c.nets:
                if k not in numbers:
                    errors.append(f"{c.ref}: unknown pin {k}")
            for p in pins:
                if p["number"] not in c.nets and p["type"] != "no_connect":
                    errors.append(f"{c.ref}: pin {p['number']} ({p['name']}) unassigned")
            # stacked pins must share one net
            spots = {}
            for p in pins:
                spots.setdefault((p["x"], p["y"]), set()).add(
                    c.nets.get(p["number"]))
            for spot, nets in spots.items():
                if len(nets) > 1:
                    errors.append(f"{c.ref}: stacked pins at {spot} on nets {nets}")
        # single-pin nets are almost always mistakes
        count = {}
        for c in self.all_comps():
            for n in set(c.nets.values()):
                if n is not None:
                    count[n] = count.get(n, 0) + 1
        for n, k in count.items():
            if k < 2:
                errors.append(f"net {n} has only one connection")
        if errors:
            raise SystemExit("Design errors:\n  " + "\n  ".join(errors))

    # ------------------------------------------------------------ output
    def _power_symbol(self, net, x, y, direction, sheet, items):
        lib_id = POWER_SYMBOLS[net]
        if net in GROUND_STYLE:
            rot = {(0, 1): 0, (-1, 0): 270, (1, 0): 90, (0, -1): 180}[direction]
        else:
            rot = {(0, -1): 0, (-1, 0): 90, (1, 0): 270, (0, 1): 180}[direction]
        self._pwr += 1
        ref = "#PWR%03d" % self._pwr
        u = stable_uuid("pwr", sheet.filename, ref)
        dx, dy = direction
        tx, ty = x + dx * 3.2, y + dy * 3.2
        items.append([
            "symbol", ["lib_id", Q(lib_id)], ["at", x, y, rot], ["unit", 1],
            ["in_bom", "no"], ["on_board", "yes"], ["dnp", "no"],
            ["uuid", u],
            _prop("Reference", ref, x, y, hide=True),
            _prop("Value", net, tx, ty, size=1.0),
            _prop("Footprint", "", x, y, hide=True),
            _prop("Datasheet", "", x, y, hide=True),
            ["pin", Q("1"), ["uuid", stable_uuid(u, "p1")]],
            ["instances", ["project", Q(PROJECT), ["path", Q(self._path(sheet)),
                                                   ["reference", Q(ref)], ["unit", 1]]]],
        ])
        return lib_id

    def _path(self, sheet):
        return "/" + self.root_uuid + "/" + sheet.uuid

    def _symbol_instance(self, c, items, used):
        x, y = c.at
        used.add(c.lib_id)
        pins = [rotate_pin(p, c.rot) for p in LIB.pins(c.lib_id)]
        sym = LIB.symbol(c.lib_id)
        ref_prop = find_all(sym, "property")
        rect = LIB.body_rect(c.lib_id) if c.rot == 0 else None
        ys = [-p["y"] for p in pins] or [0.0]
        two_pin_vertical = len(pins) == 2 and all(p["angle"] in (90, 270) for p in pins)
        two_pin_horizontal = len(pins) == 2 and all(p["angle"] in (0, 180) for p in pins)
        if two_pin_vertical:
            rpos, vpos, just = (x + 2.54, y - 1.0), (x + 2.54, y + 1.6), ["left"]
        elif two_pin_horizontal:
            rpos, vpos, just = (x - 2.54, y - 2.8), (x - 2.54, y + 3.6), ["left"]
        elif rect:
            x0, y0, x1, y1 = rect
            rpos, vpos, just = (x + x0, y + y0 - 1.5), (x + x0, y + y1 + 2.5), ["left"]
        else:
            rpos, vpos, just = (x + 3.0, y + min(ys) - 1.5), (x + 3.0, y + max(ys) + 2.5), ["left"]
        sym_items = [
            "symbol", ["lib_id", Q(c.lib_id)], ["at", x, y, c.rot], ["unit", 1],
            ["in_bom", "no" if c.ref.startswith("#") else "yes"],
            ["on_board", "yes"], ["dnp", "yes" if c.dnp else "no"],
            ["uuid", c.uuid],
            _prop("Reference", c.ref, *rpos, justify=just,
                  hide=c.ref.startswith("#")),
            _prop("Value", c.value, *vpos, justify=just),
            _prop("Footprint", c.footprint, x, y, hide=True),
            _prop("Datasheet", next((str(p[2]) for p in ref_prop if p[1] == "Datasheet"), ""),
                  x, y, hide=True),
        ]
        if c.mpn:
            sym_items.append(_prop("MPN", c.mpn, x, y, hide=True))
        if c.desc:
            sym_items.append(_prop("Notes", c.desc, x, y, hide=True))
        for p in pins:
            sym_items.append(["pin", Q(p["number"]), ["uuid", stable_uuid(c.uuid, p["number"])]])
        sym_items.append(["instances", ["project", Q(PROJECT), [
            "path", Q(self._path(c.sheet)), ["reference", Q(c.ref)], ["unit", 1]]]])
        items.append(sym_items)

        # connections
        done = set()
        gl = self._globals
        for p in pins:
            ex, ey = x + p["x"], y - p["y"]
            key = (round(ex, 3), round(ey, 3))
            if key in done:
                continue
            done.add(key)
            net = c.nets.get(p["number"])
            u = stable_uuid(c.uuid, "conn", p["number"])
            if net is None:
                items.append(["no_connect", ["at", ex, ey], ["uuid", u]])
                continue
            d = OUTWARD[p["angle"]]
            sx, sy = ex + d[0] * c.stub, ey + d[1] * c.stub
            if c.stub:
                items.append(["wire", ["pts", ["xy", ex, ey], ["xy", sx, sy]],
                              ["stroke", ["width", 0], ["type", "default"]],
                              ["uuid", stable_uuid(u, "w")]])
            if net in POWER_SYMBOLS:
                used.add(self._power_symbol(net, sx, sy, d, c.sheet, items))
                continue
            ang = {(-1, 0): 180, (1, 0): 0, (0, -1): 90, (0, 1): 270}[d]
            j = "right" if ang in (180, 270) else "left"
            if net in gl:
                items.append([
                    "global_label", Q(net), ["shape", "bidirectional"],
                    ["at", sx, sy, ang], ["fields_autoplaced"],
                    ["effects", _font(), ["justify", j]], ["uuid", stable_uuid(u, "l")],
                    ["property", Q("Intersheetrefs"), Q("${INTERSHEET_REFS}"),
                     ["at", sx, sy, 0], ["effects", _font(), ["justify", j], "hide"]]])
            else:
                items.append([
                    "label", Q(net), ["at", sx, sy, ang], ["fields_autoplaced"],
                    ["effects", _font(), ["justify", j, "bottom"]],
                    ["uuid", stable_uuid(u, "l")]])

    def _header(self, sheet_uuid, title, paper, page_comment):
        return [
            "kicad_sch", ["version", 20230121], ["generator", "eeschema"],
            ["uuid", sheet_uuid], ["paper", Q(paper)],
            ["title_block", ["title", Q(title)], ["date", Q(self.date)],
             ["rev", Q(self.rev)], ["company", Q("RadBoard")],
             ["comment", 1, Q(page_comment)],
             ["comment", 2, Q("Generated by hardware/tools/radboard.py - edit the script or the schematic, not both")]],
        ]

    def write(self, outdir):
        self.validate()
        ns = self.net_sheets()
        self._globals = {n for n, s in ns.items() if len(s) > 1 and n not in POWER_SYMBOLS}
        for s in self.sheets:
            items, used = [], set()
            for c in s.comps:
                self._symbol_instance(c, items, used)
            for (x, y, text, size) in s.notes:
                items.append(["text", Q(text), ["at", x, y, 0],
                              ["effects", _font(size), ["justify", "left", "bottom"]],
                              ["uuid", stable_uuid("note", s.filename, x, y)]])
            doc = self._header(s.uuid, f"RadBoard - {s.name}", s.paper, s.title)
            doc.append(["lib_symbols"] + [LIB.symbol(u) for u in sorted(used)])
            doc += items
            with open(os.path.join(outdir, s.filename), "w", encoding="utf-8") as f:
                f.write(dumps(doc) + "\n")
        self._write_root(outdir)
        self._write_netlist_json(outdir)

    def _write_root(self, outdir):
        doc = self._header(self.root_uuid, self.title, "A4", "Top level: block overview")
        doc.append(["lib_symbols"])
        x, y = 25.4, 40.64
        for i, s in enumerate(self.sheets):
            w, h = 50.8, 20.32
            sx = x + (i % 3) * 66.04
            sy = y + (i // 3) * 40.64
            doc.append([
                "sheet", ["at", sx, sy], ["size", w, h], ["fields_autoplaced"],
                ["stroke", ["width", 0.1524], ["type", "solid"]],
                ["fill", ["color", 0, 0, 0, 0.0]], ["uuid", s.uuid],
                _prop("Sheetname", s.name, sx, sy - 0.7116, justify=["left", "bottom"]),
                _prop("Sheetfile", s.filename, sx, sy + h + 0.5844, justify=["left", "top"]),
                ["instances", ["project", Q(PROJECT), ["path", Q("/" + self.root_uuid),
                                                       ["page", Q(str(i + 2))]]]]])
        for (tx, ty, text, size) in getattr(self, "root_notes", []):
            doc.append(["text", Q(text), ["at", tx, ty, 0],
                        ["effects", _font(size), ["justify", "left", "bottom"]],
                        ["uuid", stable_uuid("rootnote", tx, ty)]])
        doc.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])
        with open(os.path.join(outdir, PROJECT + ".kicad_sch"), "w", encoding="utf-8") as f:
            f.write(dumps(doc) + "\n")

    def _write_netlist_json(self, outdir):
        comps = []
        for c in self.all_comps():
            if c.ref.startswith("#"):
                continue
            comps.append(dict(ref=c.ref, value=c.value, footprint=c.footprint,
                              mpn=c.mpn, desc=c.desc, sheet=c.sheet.name,
                              sheetfile=c.sheet.filename,
                              path="/" + c.sheet.uuid + "/" + c.uuid,
                              lib_id=c.lib_id, dnp=c.dnp,
                              pads={k: v for k, v in c.nets.items() if v is not None}))
        with open(os.path.join(outdir, "tools", "netlist.json"), "w") as f:
            json.dump(comps, f, indent=1)
