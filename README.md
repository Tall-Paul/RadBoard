# RadBoard

An ESP32 board that controls a **24 V thermal radiator valve**, reads **DS18B20**
temperature sensors, and gets **both power and network from one PoE cable**
(IEEE 802.3af).

![RadBoard 3D render](docs/img/render-3d.png)

<sub>3D render of the placed (not yet routed) board. U1 (Ag9912) and J1 (RJ45 magjack) are placeholder blocks because KiCad has no 3D model for them. More views: [connector side](docs/img/render-3d-connectors.png), [top](docs/img/render-top.png), [placement plot](docs/img/pcb-placement.png).</sub>

| | |
|---|---|
| MCU | ESP32-WROOM-32E |
| Network | LAN8720A 10/100 PHY (RMII), Abracon ARJP11A PoE magjack |
| Power in | 802.3af PoE → Silvertel Ag9912 isolated 12 V module (USB-C also works for bench use) |
| Valve output | 24 V (MT3608 boost), low-side MOSFET, PTC fuse, TVS, current sense (INA180) |
| Sensor input | 3-pin terminal for 1-Wire DS18B20 (several on one bus) |
| Extras | USB-C programming (CH340C + auto-reset), status/power/valve LEDs, user button, 6-pin expansion header |
| Firmware | ESPHome config with thermostat, valve fault detection and rail monitoring |

## Repository layout

```
hardware/
  RadBoard.kicad_pro / .kicad_sch   KiCad project, root sheet
  power|ethernet|mcu|usb|valve|sensor.kicad_sch
  RadBoard.kicad_pcb                100 x 80 mm, placed, NOT routed (starting point)
  RadBoard.kicad_dru                custom DRC rule: 2.5 mm PoE isolation clearance
  bom/RadBoard-BOM.csv              grouped BOM with suggested part numbers
  output/RadBoard-schematic.pdf     schematic PDF for review
  tools/                            generator scripts (see below)
docs/design.md                      design notes, calculations, pin map, layout rules, verify list
firmware/esphome/radboard.yaml      ESPHome config (validated with ESPHome 2026.11)
```

## Status

**Rev A: schematic complete, PCB placed but not routed.** Not built or tested.
Read [docs/design.md §9](docs/design.md#9-before-you-order-things-to-verify)
for the items to check against datasheets before you order.

## Working on the design

The schematic is generated from `hardware/tools/radboard.py`. Each component
and its pin-to-net map is listed there. You can:

* **Edit in KiCad** (7 or newer). Open `hardware/RadBoard.kicad_pro`. From then
  on, treat the KiCad files as the source and stop running the generator.
* **Or edit the script** and regenerate:
  ```sh
  hardware/tools/build.sh          # schematic, project, BOM, PDF, connectivity check
  hardware/tools/build.sh --pcb    # ALSO regenerates the PCB placement (overwrites the layout!)
  ```
  `check_netlist.py` compares the connectivity KiCad extracts from the drawn
  schematic with the intended netlist, so a broken label or stub shows up straight away.

The schematic uses label style: every pin has a short stub with a net label
or power symbol, and blocks connect by global labels. That keeps it easy to
review and diff, but you may want to redraw key areas with wires once the
design settles.
