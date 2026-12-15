# 3D render

Renders the board with KiCad's coloured VRML component models in three.js.

```sh
sudo apt install kicad-packages3d       # KiCad 3D model library (~5.5 GB installed)
/usr/bin/python3 prep.py                # layer SVGs + scene.json from ../../RadBoard.kicad_pcb
npm install && npm run render           # writes docs/img/render-*.png
```

* The Ag9912LP module (U1) and the ARJP11A magjack (J1) have no KiCad 3D model,
  so they are drawn as plain placeholder blocks of roughly the right size.
* U4, U5, F1 and J6 have no model for their exact footprint, so `prep.py`
  substitutes the nearest library model (same package/body, render only).
* Copper (tracks, pours, vias) comes from the F.Cu layer SVG, under the solder-mask tint.
* If `npm install` pulls a Playwright whose browser isn't installed, run with the
  system Playwright instead: `NODE_PATH=$(npm root -g) npm run render`.
