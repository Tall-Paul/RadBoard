"""Prepare render inputs (layer SVGs, scene.json) from RadBoard.kicad_pcb.

Run with KiCad 7's python: /usr/bin/python3 prep.py  (needs kicad-packages3d)
"""
import json, os, re, subprocess
import pcbnew
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
REPO = os.path.join(HERE, '..', '..', 'RadBoard.kicad_pcb')
if not os.path.exists('models'):
    os.symlink('/usr/share/kicad/3dmodels', 'models')
D = '/usr/share/kicad/3dmodels/'
b = pcbnew.LoadBoard(REPO)
mm = pcbnew.ToMM
# stand-in models for footprints whose library model is missing (render only)
sub = {'U5': 'RF_Module.3dshapes/ESP32-WROOM-32.wrl',
       'U4': 'Package_DFN_QFN.3dshapes/Texas_RGE0024H_VQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm.wrl',
       'U9': 'Package_SO.3dshapes/MSOP-8-1EP_3x3mm_P0.65mm_EP1.68x1.88mm.wrl',
       'J6': 'Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.wrl'}
fps, holes, boxes = [], [], {}
for fp in b.GetFootprints():
    r = fp.GetReference(); pos = fp.GetPosition(); ms = []
    for m in fp.Models():
        f = sub.get(r) or os.path.splitext(re.sub(r'\$\{KICAD\d_3DMODEL_DIR\}/', '', m.m_Filename))[0] + '.wrl'
        if os.path.exists(D + f):
            ms.append(dict(file='models/' + f, off=[m.m_Offset.x, m.m_Offset.y, m.m_Offset.z],
                           rot=[m.m_Rotation.x, m.m_Rotation.y, m.m_Rotation.z],
                           scale=[m.m_Scale.x, m.m_Scale.y, m.m_Scale.z]))
    fps.append(dict(ref=r, x=mm(pos.x), y=mm(pos.y), rot=fp.GetOrientationDegrees(), models=ms))
    for p in fp.Pads():
        if p.GetDrillSize().x > 0:
            q = p.GetPosition(); d = p.GetDrillSize()
            holes.append([mm(q.x), mm(q.y), mm(d.x), mm(d.y)])
    if r in ('U1', 'J1'):
        xs, ys = [], []
        for g in fp.GraphicalItems():
            if g.GetLayer() == pcbnew.F_Fab:
                bb = g.GetBoundingBox(); xs += [mm(bb.GetX()), mm(bb.GetRight())]; ys += [mm(bb.GetY()), mm(bb.GetBottom())]
        boxes[r] = [min(xs), min(ys), max(xs), max(ys)]
for L in ('F.Cu', 'F.Mask', 'F.SilkS'):
    subprocess.run(['kicad-cli', 'pcb', 'export', 'svg', '--layers', L + ',Edge.Cuts', '--page-size-mode', '2',
                    '--exclude-drawing-sheet', '--black-and-white', '-o', L + '.svg', REPO], check=True, capture_output=True)
svg = open('F.SilkS.svg').read()
size = list(map(float, re.search(r'viewBox="0\.0000 0\.0000 ([\d.]+) ([\d.]+)"', svg).groups()))
# board edge = the 0.1 mm stroke group; take min x / min y of its path points
grp = svg[svg.index('stroke-width:0.1000'):]
pts = [tuple(map(float, m)) for m in re.findall(r'[ML]([\d.]+) ([\d.]+)', grp[:2000])]
off = [min(p[0] for p in pts), min(p[1] for p in pts)]
json.dump(dict(fps=fps, holes=holes, boxes=boxes, board=[0, 0, 100, 80], thick=1.6, svgoff=off, svgsize=size),
          open('scene.json', 'w'))
print('svg offset', off, 'size', size, 'models', sum(len(f['models']) for f in fps))
