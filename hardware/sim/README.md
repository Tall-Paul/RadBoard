# Circuit simulations (ngspice)

```sh
sudo apt install ngspice && pip install matplotlib
cd hardware/sim && python3 run.py      # ~1.5 min; writes results.md and plots/
```

| netlist | block | what it checks |
|---|---|---|
| `valve.cir` | U9 high-side switch (behavioural), Q3 low-side switch, D7/D8, R31 + INA180A2 | on-current, Q3 Vds at 3.3 V gate (also with a worst-case 2.5 V threshold), turn-off spike with a thermal actuator and with a solenoid coil, ISENSE level and settling |
| `boost.cir` | MT3608 24 V boost + the Ag9912 12 V rail | PoE power-up, enable, valve on/off: regulation, overshoot, L2 peak current |
| `buck.cir` | AP63203 3.3 V buck from VSYS | start-up, regulation, Wi-Fi burst dip, L1 peak, USB-only (5 V) supply |
| `reset.cir` | ESP32 EN RC (R21/C26), SW1 | EN rises after the 3.3 V rail is stable |
| `onewire.cir` | DS18B20 bus, 1-50 m cable | read-slot rise time against the ESP32 sample point |
| `short.cir` | power path, average model, U9 behavioural model | valve terminals shorted, or valve wire shorted to GND, with the boost off and on: U9 current limit and latch-off, 3.3 V ride-through, Q3/U9 energy; the old PTC design for comparison |

`run.py` runs each netlist in several scenarios, compares the `.meas` results
with limits and writes [results.md](results.md) and [plots/](plots/).

## Limits of the models

These are **generic behavioural models**, not vendor models (none were
available offline). The numbers in `models.lib` and the limits in `run.py`
are typical datasheet values from memory and are marked "check" where they
matter. They catch topology and sizing mistakes, not part-specific detail.

* MT3608 / AP63203 are modelled as voltage-mode PWM with a soft-started
  reference. The real chips are current mode with their own compensation:
  start-up, ripple and component stress are representative; load-step dips and
  overshoots are pessimistic (the model's loop is slower).
* The Ag9912 is a 12 V source with a 1.5 A current limit (assumed; check the
  datasheet's overload behaviour).
* The PoE module, PHY and ESP32 are loads only. Ethernet isn't simulated.
* Thermal effects (U9 thermal shutdown, MOSFET heating) aren't modelled.
