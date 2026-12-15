# RadBoard design notes (rev A)

A PoE-powered ESP32 board that switches one **24 V thermal (wax) radiator valve
actuator** and reads **DS18B20 1-Wire** temperature sensors. Data and power come
over a single Ethernet cable (IEEE 802.3af).

## 1. Requirements

| Requirement | How it's met |
|---|---|
| ESP32 based | ESP32-WROOM-32E module (Wi-Fi/BLE stays available as a fallback) |
| Data over Ethernet | LAN8720A 10/100 PHY on the ESP32's internal EMAC (RMII) |
| Power over Ethernet | PoE magjack with internal bridges → Silvertel Ag9912 802.3af PD module (isolated 12 V) |
| Drive a 24 V device | MT3608 boost to 24 V → protected low-side MOSFET switch with current sense |
| Temperature input | 3-pin screw terminal for DS18B20, with PTC + ESD protection |
| Programmable | USB-C (CH340C) with auto-reset; BOOT/RESET buttons |

## 2. Block diagram

```mermaid
flowchart LR
  RJ45["RJ45 PoE magjack<br/>ARJP11A (bridges inside)"] -- "37–57 V" --> PD["Ag9912 PD module<br/>802.3af, isolated 12 V / 1 A"]
  RJ45 -- "TX/RX pairs" --> PHY["LAN8720A PHY"]
  PHY -- "RMII + MDIO<br/>50 MHz from IO17" --> ESP["ESP32-WROOM-32E"]
  PD -- "12 V" --> BOOST["MT3608 boost<br/>24 V, EN=IO13"]
  PD -- "12 V" --> OR(("diode OR<br/>VSYS"))
  USB["USB-C + CH340C"] -- "5 V" --> OR
  USB -- "UART + auto-reset" --> ESP
  OR --> BUCK["AP63203 buck<br/>3.3 V 2 A"] --> ESP
  BOOST -- "24 V" --> FUSE["TPS1H000 high-side<br/>0.4 A limit, latch-off"] --> VALVE["Valve terminal J2"]
  VALVE --> FET["Si2318 low-side<br/>gate=IO32"] --> SHUNT["0.1 Ω + INA180A2<br/>→ IO34"]
  TEMP["DS18B20 terminal J3"] -- "1-Wire" --> ESP
```

## 3. Power

### 3.1 PoE input
* **J1 Abracon ARJP11A-MASA-B-A-EMU2**: 10/100 magjack. Both bridge rectifiers
  (data-pair *and* spare-pair, i.e. Mode A and Mode B PSEs) are inside the jack,
  so V+/V- (pins 9/10) is already polarised DC. Bob Smith terminations are
  inside too. Pin 7, the Bob Smith common, goes to chassis through C13 (1 nF 2 kV).
* **D1 SMAJ58CA + C1 100 nF/100 V** across the input, as the Ag99xx datasheet recommends.
* **U1 Silvertel Ag9912LP** (through-hole DIL; the Ag9912M is the SMT version and
  needs a footprint change). It handles detection, classification and a
  **1500 V isolated** 12 V output (12 W at 70 °C). With ADJ open it gives 12.0 V.

Everything to the right of U1 is SELV and floats with respect to the cable.
The shield and chassis bleed to GND through C14 (1 nF 2 kV) and R9 (1 MΩ).

### 3.2 Rails
| Rail | Source | Load |
|---|---|---|
| +12V | Ag9912 | boost input, VSYS |
| VSYS | 12 V ⊕ USB 5 V via SS14 diodes | AP63203 buck |
| +3V3 | AP63203WU (fixed 3.3 V, 2 A) | ESP32, PHY, CH340C, INA180, sensor |
| +24V | MT3608 boost from 12 V, enabled by IO13 | valve only |

The board runs from USB alone for flashing and debug. The 24 V boost only
runs from PoE, so a laptop's USB port is never asked to heat a valve.

**MT3608 feedback:** Vout = 0.6 V × (1 + 390k/10k) = **24.0 V**. The MT3608 is
rated to 28 V out, so there's 4 V of headroom. D7 (SMAJ26CA) clamps the valve
side. R1 holds EN low until firmware enables it.

### 3.3 Power budget (802.3af, PD side ≤ 12.95 W; Ag9912 ≤ 12 W)
| Load | Typical | Worst case |
|---|---|---|
| ESP32 (Ethernet + Wi-Fi idle) | 0.4 W | 1.0 W (Wi-Fi TX bursts) |
| LAN8720A | 0.2 W | 0.25 W |
| CH340C, LEDs, INA180, sensors | 0.05 W | 0.1 W |
| Valve, running (24 V × ~60–80 mA) | 1.5–2 W | 3 W |
| Valve, **inrush** (24 V × ≤300 mA for 1–2 min, PTC element) | – | 7.2 W |
| Boost/buck losses (~85–90 %) | 0.4 W | 1.4 W |
| **Total** | **~2.5–3 W** | **~10.9 W** |

This fits within Class 0/3, but the inrush case leaves little margin. Check
the actuator datasheet you choose (e.g. Danfoss TWA-A 24 V: 2 W, ≤250 mA inrush;
Möhlenhoff Alpha 5 24 V: 1 W, ≤300 mA for < 2 min). Do not hang more than one
actuator on J2 without moving to 802.3at (Ag5300/Ag5400 series) or soft-starting
in firmware with PWM.

## 4. Ethernet

* **LAN8720A** in *REF_CLK-in* mode. The ESP32 generates 50 MHz from its APLL on
  **GPIO17** (`ETH_CLOCK_GPIO17_OUT`), and that drives XTAL1/CLKIN through R15 33 Ω.
  This avoids putting a 50 MHz oscillator on GPIO0 (a boot strap). The same
  arrangement is used by the Olimex ESP32-POE.
* Straps: **PHYAD0 = 0** (R16 pull-down) → PHY address 0. **nINTSEL = 1**: LED2
  is wired active-low from 3V3, which pulls the pin up and selects REF_CLK-in.
  **REGOFF = 0**: LED1 is wired active-high to GND, so the internal 1.2 V
  regulator is on (VDDCR gets 1 µF + 470 pF). MODE[2:0] uses the internal
  pull-ups = 111 (auto-negotiation, all modes).
* The magnetics' PHY-side centre taps (TCT/RCT) and the four 49.9 Ω line
  terminations go to 3V3 through ferrite FB1, as in Microchip's LAN8720
  reference design. VDD1A/VDD2A get their own ferrite (FB2).
* **nRST** = IO5, with a 10k pull-up and 100 nF. Firmware pulses it after the
  RMII clock starts. In ESPHome, set it as `power_pin`.

## 5. ESP32 pin map

| GPIO | Function | Notes |
|---|---|---|
| 0 | BOOT button / auto-reset | strap, pulled up |
| 1 / 3 | UART0 TX / RX → CH340C | |
| 2 | Status LED (blue) | strap: LED to GND keeps it low ✓ |
| 4 | User button (active low) | manual override |
| 5 | PHY nRST | |
| 12 | **not connected** | flash-voltage strap, must be low at boot |
| 13 | BOOST_EN (24 V boost enable) | 100k pull-down |
| 14 / 15 / 16 / 39 | Expansion header J5 | e.g. I2C SDA=16, SCL=14 |
| 17 | RMII 50 MHz clock out | |
| 18 / 23 | MDIO / MDC | |
| 19 / 22 / 21 | RMII TXD0 / TXD1 / TX_EN | fixed by EMAC |
| 25 / 26 / 27 | RMII RXD0 / RXD1 / CRS_DV | fixed by EMAC |
| 32 | VALVE_EN (MOSFET gate) | 100k pull-down: valve OFF at reset |
| 33 | 1-Wire DQ | 4.7k pull-up |
| 34 | VALVE_ISENSE (ADC1_6) | 5 V/A |
| 35 | V24_SENSE (ADC1_7) | ÷11 |
| 36 (VP) | V12_SENSE (ADC1_0) | ×22/122 |

All analog inputs are on ADC1, so they keep working while Wi-Fi is on.

## 6. Valve driver

* **Q3 Si2318CDS** (40 V, 42 mΩ at 4.5 V, specified at 2.5 V Vgs) as a
  low-side switch. R29 100 Ω gate resistor, R30 100k pull-down.
* **D8 SS14** freewheels the cable and any inductive load. **D7 SMAJ26CA**
  clamps transients.
* **U9 TPS1H000-Q1** (TI, 40 V, 1 Ω smart high-side switch) feeds J2 pin 1
  from +24 V and replaces the PTC of earlier revisions. Its IN follows IO32
  through R36 10k, so both switches turn on and off together. R37 1k2 on CL
  sets the current limit to 0.8 V × 600 / 1.2 kΩ = **0.40 A** (0.36–0.44 A).
  C31 4n7 on DELAY selects **latch-off**: after ~0.4 ms + ~1.5 ms in current
  limit, U9 turns off and stays off until IN is toggled low. DIAG_EN is tied
  low (no diagnostics current; the INA180 does that job), so FAULT is unused.
  C32 100n decouples VS. Thermal shutdown (175 °C) is a second line of defence.
* **R31 0.1 Ω + U8 INA180A2 (×50)** gives 5 V/A into IO34 through an RC filter
  (1k/100n). A 300 mA inrush reads 1.5 V, and the ~70 mA running current reads
  0.35 V. Firmware can detect:
  * **open circuit** (valve unplugged or failed): < 10 mA after 5 s on
  * **short**: ~0.4 A for ~2 ms, then 0 as U9 latches off. If the current
    falls to 0 right after switch-on, turn IO32 off, wait, retry once or
    twice (each retry re-arms U9), then flag a wiring fault.
  * the PTC heating curve, as a sanity check that the actuator is warming
* **D9 + R33** is an "energised" LED across the load. It draws 2 mA, which is
  below the open-circuit threshold.
* Thermal actuators don't need PWM. IO32 can still PWM (≤ 100 Hz: U9's
  turn-on/off delays are 20–90 µs, plus slew) to cut holding power.
* The valve's normal inrush (≤ 0.3 A) is below U9's minimum limit of 0.36 A.
  A valve with a bigger inrush would trip the latch: raise R37's limit only
  as far as the PoE budget allows (24 V × I_lim comes out of the boost
  during a fault).

> J2 polarity: pin 1 = +24 V, pin 2 = switched return. Thermal actuators aren't
> polarised, but other 24 V DC loads may be.

## 7. Temperature input

* **J3**: 1 = 3V3 (via PTC F2, 100 mA), 2 = DQ, 3 = GND. DS18B20 in powered (3-wire) mode.
* R34 4.7k pull-up on the bus side, R35 22 Ω series to IO33, PESD5V0S1BL ESD
  diodes on DQ and 3V3.
* Several sensors can share the bus (e.g. room air + flow pipe). For long
  runs (> 10 m) use twisted pair and consider dropping R34 to 2.2k.

## 8. PCB layout and routing

`RadBoard.kicad_pcb` is **placed and autorouted**: a **100 × 80 mm** 2-layer
board (inside JLCPCB's cheapest ≤ 100 × 100 mm tier), 4 × M3 holes, GND pours on
both layers stitched with vias, and keep-outs. The routing is a machine first
pass that passes DRC. **Review it in KiCad before ordering** (see the list at the
end of this section).

How it's produced (all scripted, KiCad 7 + Freerouting 1.9.0, see
`hardware/tools/`):

1. `gen_pcb.py`: placement, outline, pours, keep-outs (only for a fresh start,
   because it overwrites the board).
2. `autoroute.py <freerouting-1.9.0.jar>`: removes all tracks, adds the locked
   pre-routes (J1's line-side stubs and the two Ethernet pairs from
   `diffpair.py`), exports a Specctra DSN with the extra PoE rules, routes
   it headless with Freerouting, and imports the result.
3. `stitch.py`: GND stitching vias that tie the F.Cu and B.Cu pours into solid
   planes.
4. `drc.py`: DRC summary. Expect 0 clearance errors and 0 unconnected items.
   The remaining warnings are footprint-library notes (no `fp-lib-table` in
   the repo), silkscreen overlaps and a few starved thermal reliefs.

Design rules and decisions:

1. **Isolation.** The PoE line side is the top-left corner (J1, D1, C1, C13,
   U1's VIN row), marked with a dashed silkscreen line. The GND pours stay out
   of it. `RadBoard.kicad_dru` adds a DRC rule: the **PoE** net class
   (POE_VP, POE_VN, and BOB_SMITH, which sits on the cable side of the 2 kV Bob
   Smith capacitor C13) must keep ≥ 2.5 mm from every other net. Pads inside
   J1's courtyard are exempt, since the jack's own pin spacing is the
   manufacturer's isolation design. The autorouter gets the same rule as a
   class-to-class clearance (2.55 mm).
   - J1's pitch (2.54 mm) is below that, so the line-side pins leave the pin
     field through short **locked pre-routes**:
     - POE_VP and POE_VN stubs;
     - BOB_SMITH all the way to C13 on B.Cu;
     - the CT pin-to-pin link.
     The Ethernet pairs (item 4) are locked pre-routes too.
     Don't move these without re-checking the clearance.
   - The 2.5 mm is a same-layer (creepage) rule. A few isolated-side tracks
     cross under line-side copper on the other layer, relying on the 1.6 mm of
     FR-4 as solid insulation. That's well beyond what 1500 V functional
     isolation needs, but if you want zero overlap, reroute those by hand.
2. **Antenna.** The ESP32 antenna end sits at the top edge over the
   `ANTENNA_KEEPOUT` area. There's no copper on any layer under it. Keep the
   metal enclosure and radiator away from it (or use the -32UE with an external
   antenna).
3. **RMII.** Keep it short and over solid GND. R15 (the 50 MHz clock series
   resistor) should be near the ESP32 IO17 pin. **The autorouter does not
   length-match.** Check the clock and the TXD/RXD groups (±5 mm) and tidy them.
4. **Ethernet pairs.** TXP/TXN and RXP/RXN are routed as **coupled
   differential pairs**, generated by `tools/diffpair.py` and locked, so the
   autorouter works around them:
   - 0.28 mm traces with a 0.22 mm gap (0.5 mm pitch, the same as the QFN
     pins, so each pair lands straight on its two adjacent PHY pins). Every
     bend is a 45° chamfer, offset so the pair stays coupled through it.
   - Path: B.Cu from J1's pins along the top edge, south while still west of
     the ESP32 antenna keep-out, then diagonally under U1, between its pins 2
     and 3 (U1's F.Cu "Underside" keep-out rules out F.Cu there). One via per
     trace, spread to a 1 mm via pair in the corridor east of U1. Then F.Cu to
     the PHY. TX is the outer pair at the top and RX at the bottom, so the pairs
     never cross. The RX pair keeps ≥ 2.5 mm from U1's POE_VP pins.
   - **Length-matched** to within 0.01 mm in each pair. The J1 fan-out makes N
     5–7 mm longer, so the P trace gets 45° tuning bumps near the jack (TXP on
     the top run, RXP on the diagonal), pointing away from its partner.
   - **Terminations** (R10–R13, 49.9 Ω to the centre tap) sit beside the pair
     5–15 mm (trace length) from the PHY, each on the outside of its own trace so no stub
     crosses the partner. R13 and R10 share a widened gap between the pairs,
     with their CT pads joined and taken to B.Cu by one via.
   - **Impedance:** on a 1.6 mm 2-layer board, 0.28/0.22 mm edge-coupled
     microstrip is roughly 130–150 Ω differential, not 100 Ω. A true 100 Ω
     pair needs ~0.8 mm traces, which won't fit the 0.5 mm-pitch PHY. The runs
     are ~5.5 cm, short against the ~1 m wavelength of 100BASE-TX's 31 MHz
     fundamental, so the mismatch is harmless in practice. The 4-layer option
     (item 8) gives real 100 Ω.
   - Over the PoE corner there's no pour on either layer (isolation), so the
     first ~2 cm has no reference plane. The rest runs over the GND pours.
   - To change the path, edit `diffpair.py` (run it to print lengths and skew)
     and re-run `autoroute.py`. Moving R10–R13 means `build.sh --pcb` first,
     because `gen_pcb.py` takes their positions from `diffpair.py`.
5. **Switchers.** Keep the MT3608 loop (C8 → L2 → U3 SW → D4 → C9/C10 → GND)
   and the AP63203 loop tight. Run SW nodes short, with no other traces under
   them. Check the autorouted SW_24V/SW_3V3 nodes and shorten them if needed.
6. **Valve current.** The Power net class is 0.5 mm, which is plenty for the
   ~0.3 A valve current. +24V and VALVE_P use their own **Valve24** class
   (0.4 mm / 0.2 mm) so tracks fit U9's 0.65 mm pin pitch; U9 caps their
   current at 0.4 A. The boost output caps (C9/C10/C34) and D4 are on +24V
   too: keep that ripple loop short. U9's pads have a 0.15 mm local
   clearance (their own pad gap), and `autoroute.py` hands Freerouting
   narrowed stand-ins for them. Kelvin-connect R31 to U8 (IN+ at R31's top pad, IN- at
   R31's GND pad) and check the autorouter didn't share that path.
7. **Thermal.** The Ag9912 module and boost dissipate ~1 W at full load.
   Leave copper around them and don't box the board in airtight.
8. **4-layer option.** A 4-layer stack-up (signal/GND/power/signal) makes the
   RMII and diff pairs much easier, for a small extra cost at JLCPCB.

Hand-review checklist for the autorouted board: RMII lengths and the 50 MHz clock (item 3), switcher loops (item 5), the
shunt Kelvin connection (item 6), and the PoE corner (item 1). Re-run
`tools/drc.py` after any edit.

`gen_pcb.py` only creates the first placement, and `autoroute.py` re-routes
from scratch, discarding hand edits. Once you start hand-editing, work in KiCad
(**Update PCB from Schematic**, F8) and stop re-running the scripts.

## 9. Circuit simulation

`hardware/sim/` holds ngspice models of the analog blocks. Run `python3 run.py`
there; [results](../hardware/sim/results.md) and plots are committed. The
models are generic and behavioural (see the sim README), so they catch sizing
and topology mistakes, not part-specific detail. Findings:

- **Valve driver:** OK. 0.30 A into an 80 Ω actuator; Q3 fully on at 3.3 V
  gate drive, even with a worst-case 2.5 V threshold. D8 clamps the turn-off
  spike to ~24.3 V, also with a 0.5 H solenoid coil. ISENSE reads 1.50 V
  (inside the ADC's 2.45 V range) and settles within 0.25 ms.
- **24 V boost:** OK. 24.0 V under load, L2 peaks ~1.1 A, and the rail
  overshoots to ~25.6 V after the valve switches off (pessimistic model; MT3608
  max is 28 V). With the boost disabled, +24 V sits at ~11.9 V (12 V through L2
  and D4), so firmware must enable the boost **before** turning the valve on.
  V24_SENSE also reads ~11.9 V, not 0, when the boost is off.
- **3.3 V buck:** OK from both 12 V and USB-only 5 V; a 0.47 A Wi-Fi burst dips
  it to ~3.2 V (pessimistic model).
- **ESP32 reset:** OK. EN rises ~13 ms after the 3.3 V rail is stable.
- **1-Wire:** OK to ~30 m of cable with the 4k7 pull-up. For longer runs,
  fit 2k2 for R34 (50 m then passes).
- **Fault: valve wiring short — fixed by U9.** The first revision had only a
  PTC (F1) in the valve feed. A short across the valve, or the valve's + wire
  touching GND, then pulled current from 12 V straight through L2/D4 (a boost
  can't limit that): the Ag9912 hit its current limit, the ESP32 browned out
  within ~0.5 ms, and Q3 took ~85 W peak / ~14 mJ (`short_valve_ptc` keeps
  this case for comparison). With U9 (TPS1H000-Q1, §6) in the feed, the fault
  current is held at 0.40 A and U9 latches off after ~1.9 ms, with the boost
  off (12 V through L2/D4) or running (24 V). 3.3 V is undisturbed in all four
  cases; Q3 sees ~23 µJ; U9 absorbs ~18 mJ per fault with the boost running
  (~9.7 W for ~1.9 ms), well inside what its thermal shutdown is built for.
  The model is behavioural (limit + latch timer); the real part's sub-µs
  fast-trip and limit loop aren't modelled.

## 10. Before you order: things to verify

These come from library symbols, footprints or memory, and have **not** been
checked against a datasheet in this repo:

- [ ] **Ag9912LP pinout and footprint.** The KiCad library only has the
      Ag9905LP symbol/footprint, used here. The Ag99xx family shares the LP
      pinout, but confirm it, plus the minimum output capacitance (C2) and
      whether the ADJ pin needs a resistor.
- [ ] **ARJP11A LED pin polarity** (11–14), and that the LED anodes/cathodes are
      separate pins as the KiCad symbol shows.
- [ ] **U9 TPS1H000AQDGNRQ1** stock at JLCPCB/LCSC (not checked), and the
      KiCad HVSSOP-8 footprint (EP 1.57 × 1.89 mm) against TI's DGN land
      pattern. The pinout and component values come from the TI datasheet.
- [ ] AP63203 inductor value (4.7 µH used) against the datasheet table for 3.3 V.
- [ ] L2 saturation current ≥ 2 A at 22 µH (SRN6045TA-220M or equivalent).
- [x] Terminal-block wire-entry direction: checked in the 3D render, J2/J3 now face the right-hand edge.
- [ ] ERC in KiCad 8/9. The files were generated and connectivity-checked
      with KiCad 7, whose CLI has no ERC.

## 11. Bring-up order

1. With no PoE: plug in USB-C. You should see 3.3 V and the green LED, and the
   CH340 should enumerate. Flash the ESPHome config.
2. Check the Ethernet link LEDs with a non-PoE switch (USB power).
3. Connect a PoE switch with nothing on J2. Check 12 V, then enable the boost
   from firmware and check 24 V (V24_SENSE should read ~2.18 V).
4. Fit a 120 Ω/5 W resistor on J2 (200 mA) and check the current-sense
   reading (~1.0 V on IO34).
5. Fit the actuator and DS18B20, then run the thermostat.

## 12. Cost estimate (5 boards, JLCPCB Economic PCBA + hand-fitted THT)

Typical-pricing estimate, not a live quote; treat as ±30 %. Prices are in USD.

| Item | 5 boards |
|---|---|
| Bare PCB, 2-layer, 100 × 80 mm (≤ 100 × 100 tier) | $2–5 |
| PCBA setup + stencil | ~$10 |
| Extended-part fees ($3 × ~15–20 unique parts, once per order) | $45–60 |
| SMD parts (~$9–12/board) | $45–60 |
| Solder joints | ~$5 |
| Shipping (DHL) | $20–30 |
| **JLCPCB subtotal** | **~$130–170** |
| Ag9912LP ×5, ARJP11A ×5, terminals/headers (Mouser/DigiKey/Farnell) | ~$110–120 |
| **Total** | **~$240–290 (≈ $50–58 per board)** |

Add ~20 % import VAT in the UK. The biggest remaining costs are the
extended-part fees and the Ag9912 module. To cut them:
- Swap parts to JLCPCB "basic" library equivalents (buttons, TVS, inductors,
  LEDs, USB-C); each swap saves a $3 fee.
- Drop USB-C + CH340C for a 6-pin UART header (saves 2–3 fee lines and ~$1/board).
- Order 10 boards: the fees are per order, so the per-board cost falls to ~$40–45.
