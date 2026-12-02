#!/usr/bin/env bash
# Regenerate schematic, project, PCB placement, BOM and review outputs (KiCad 7).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tools/radboard.py
python3 tools/write_project.py
kicad-cli sch export netlist -o tools/RadBoard.net RadBoard.kicad_sch >/dev/null
python3 tools/check_netlist.py tools/RadBoard.net
python3 tools/bom.py
if [ "${1:-}" = "--pcb" ]; then
  # Overwrites RadBoard.kicad_pcb - only for the initial placement!
  /usr/bin/python3 tools/gen_pcb.py
fi
mkdir -p output
kicad-cli sch export pdf -o output/RadBoard-schematic.pdf RadBoard.kicad_sch >/dev/null
echo "done"
