#!/usr/bin/env python3
"""Run the RadBoard ngspice simulations, check limits, write results.md + plots.

    cd hardware/sim && python3 run.py            # needs ngspice, matplotlib

Each scenario is one of the .cir files with some .param values (or text)
replaced. Measurements come from the netlists' .meas statements; the checks
below compare them with part ratings / timing budgets.
"""
import os
import re
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PLOTS = os.path.join(HERE, "plots")

U9_OLD = "XU9 p24 valve_p io TPS1H000"
PTC_NEW = "RF1 p24 valve_p 0.25"
GND_OLD = "Lsh shn valve_n 50n"
GND_NEW = "Lsh shn 0 50n"

# (name, netlist, {param: value}, [(old, new) text replacements], plot spec)
SCENARIOS = [
    ("valve_thermal", "valve.cir", {"LOADR": "80", "LOADL": "5u"}, [("QMODEL", "Si2318")],
     ("Valve driver, thermal actuator (80 ohm)", ["v(valve_n)", "v(valve_g)", "v(valve_isense)", "i(lload)"])),
    ("valve_hivt", "valve.cir", {"LOADR": "80", "LOADL": "5u"}, [("QMODEL", "Si2318_hiVt")], None),
    ("valve_solenoid", "valve.cir", {"LOADR": "290", "LOADL": "0.5", "TSTOP": "20m"}, [("QMODEL", "Si2318")],
     ("Valve driver, inductive load (24 V solenoid coil, 290 ohm / 0.5 H)",
      ["v(valve_n)", "v(valve_g)", "v(valve_isense)", "i(lload)"])),
    ("boost", "boost.cir", {}, [],
     ("24 V boost: PoE power-up, enable at 5 ms, valve on 9-12 ms", ["v(p24)", "v(p12)", "i(vsense)"])),
    ("boost_hotplug", "boost.cir", {"T12": "20u"}, [], None),
    ("buck_12v", "buck.cir", {"VIN": "12"}, [],
     ("3.3 V buck from PoE 12 V, 80 mA -> 550 mA burst at 4 ms", ["v(v33)", "v(vsys)", "i(vsense)"])),
    ("buck_usb", "buck.cir", {"VIN": "5"}, [],
     ("3.3 V buck from USB 5 V, 80 mA -> 550 mA burst at 4 ms", ["v(v33)", "v(vsys)", "i(vsense)"])),
    ("reset", "reset.cir", {}, [], ("ESP32 EN (power-on reset, RESET button at 60 ms)", ["v(v33)", "v(en)"])),
    ("onewire_1m", "onewire.cir", {"LEN": "1"}, [], None),
    ("onewire_10m", "onewire.cir", {"LEN": "10"}, [], None),
    ("onewire_30m", "onewire.cir", {"LEN": "30"}, [], None),
    ("onewire_50m", "onewire.cir", {"LEN": "50"}, [], None),
    ("onewire_50m_2k2", "onewire.cir", {"LEN": "50"}, [("R34 v33 ow_dq 4.7k", "R34 v33 ow_dq 2.2k")], None),
    # valve-output faults; U9 (TPS1H000, 0.4 A limit, latch-off) is in the path
    ("short_valve", "short.cir", {}, [],
     ("Fault: valve terminals shorted, valve switched on at 10 ms (boost off)",
      ["v(p12)", "v(v33)", "v(p24)", "i(lsh)"])),
    ("short_valve_boost", "short.cir", {"BOOST": "1"}, [],
     ("Fault: valve terminals shorted, valve switched on at 10 ms (boost on, 24 V)",
      ["v(p12)", "v(v33)", "v(p24)", "i(lsh)"])),
    ("short_to_gnd", "short.cir", {}, [(GND_OLD, GND_NEW)],
     ("Fault: valve + wire shorted to GND at 10 ms (boost off)",
      ["v(p12)", "v(v33)", "v(p24)", "i(lsh)"])),
    ("short_to_gnd_boost", "short.cir", {"BOOST": "1"}, [(GND_OLD, GND_NEW)], None),
    # the previous design (F1 PTC, cold 0.25 ohm) for comparison: fails
    ("short_valve_ptc", "short.cir", {}, [(U9_OLD, PTC_NEW)], None),
]

# (scenario, measurement, test, limit, description); test: "<", ">", "between"
CHECKS = [
    ("valve_thermal", "i_on", "between", (0.27, 0.31), "valve current (24 V / 80 ohm)"),
    ("valve_thermal", "vadc_on", "<", 2.45, "ISENSE inside the ESP32 ADC's 11 dB range"),
    ("valve_thermal", "vds_on", "<", 0.05, "Q3 Vds when on (fully enhanced at 3.3 V gate)"),
    ("valve_thermal", "t_adc", "<", 2.0e-3, "ISENSE settled (99 %) within 1 ms of switch-on"),
    ("valve_thermal", "vn_peak", "<", 36, "drain spike at turn-off < 90 % of Q3's 40 V"),
    ("valve_hivt", "vds_on", "<", 0.1, "Q3 Vds with a worst-case 2.5 V threshold"),
    ("valve_solenoid", "vn_peak", "<", 36, "drain spike, inductive load, clamped by D8"),
    ("valve_solenoid", "t_off", "<", 0.2, "freewheel current decays (valve actually releases)"),
    ("boost", "v24_ld", "between", (23.5, 24.5), "24 V regulation with the valve on"),
    ("boost", "v24_os", "<", 28, "overshoot after valve off < MT3608 28 V max"),
    ("boost", "il_pk_ld", "<", 2.0, "inductor peak current < L2 saturation (~2 A, check)"),
    ("boost", "v24_off", "between", (11, 12.5), "+24 V rail with boost disabled (= 12 V - diode)"),
    ("boost_hotplug", "il_pk_pu", "<", 2.0, "L2 inrush, Ag9912 output switched on in 20 us"),
    ("boost_hotplug", "v24_pk_pu", "<", 28, "+24 V overshoot, fast 12 V power-up"),
    ("buck_12v", "v33_ss", "between", (3.2, 3.4), "3.3 V regulation"),
    ("buck_12v", "v33_dip", ">", 3.0, "dip on a 0.47 A Wi-Fi burst (ESP32 min 3.0 V)"),
    ("buck_12v", "il_pk", "<", 2.5, "L1 peak current < saturation (SRN4018 ~2.5 A, check)"),
    ("buck_usb", "v33_ss", "between", (3.2, 3.4), "3.3 V from USB only (4.6 V after D3)"),
    ("buck_usb", "v33_dip", ">", 3.0, "dip on a Wi-Fi burst, USB only"),
    ("reset", "t_en_hi", ">", 2.07e-3, "EN rises after 3.3 V is stable (>= 50 us later)"),
    ("onewire_1m", "t_rise_us", "<", 10, "read-1: high (VIH) by ~10 us after falling edge"),
    ("onewire_10m", "t_rise_us", "<", 10, "same, 10 m cable"),
    ("onewire_30m", "t_rise_us", "<", 13, "same, 30 m cable (sample point ~13-15 us)"),
    ("onewire_50m", "t_rise_us", "<", 13, "same, 50 m cable"),
    ("onewire_50m_2k2", "t_rise_us", "<", 13, "50 m cable with a 2k2 pull-up instead of 4k7"),
    ("short_valve", "ilim_avg", "between", (0.36, 0.44), "U9 holds the fault current at its 0.4 A limit"),
    ("short_valve", "t_qoff", "<", 12.5e-3, "U9 latches off (< 2.5 ms after switch-on at 10 ms)"),
    ("short_valve", "v33_min", ">", 2.43, "3.3 V stays above ESP32 brown-out"),
    ("short_valve", "e_q3", "<", 5e-3, "Q3 energy in the fault < ~5 mJ (SOT-23 SOA, check)"),
    ("short_valve_boost", "v33_min", ">", 2.43, "same, boost running (24 V into the short)"),
    ("short_valve_boost", "t_qoff", "<", 12.5e-3, "U9 latches off, boost running"),
    ("short_valve_boost", "e_u9", "<", 30e-3, "U9 energy per fault (thermal shutdown covers more)"),
    ("short_valve_boost", "e_q3", "<", 5e-3, "Q3 energy, boost running"),
    ("short_to_gnd", "v33_min", ">", 2.43, "3.3 V rides through a short to GND"),
    ("short_to_gnd", "t_qoff", "<", 12.5e-3, "U9 latches off, short to GND"),
    ("short_to_gnd_boost", "v33_min", ">", 2.43, "same, boost running"),
]


def netlist(src, params, repl):
    text = open(os.path.join(HERE, src)).read()
    for k, v in params.items():
        text, n = re.subn(rf"(\.param[^\n]*\b{k}=)\S+", rf"\g<1>{v}", text)
        if not n:
            raise SystemExit(f"{src}: no .param {k}")
    for old, new in repl:
        if old not in text:
            raise SystemExit(f"{src}: '{old}' not found")
        text = text.replace(old, new)
    return text


def run(name, src, params, repl):
    os.makedirs(OUT, exist_ok=True)
    cir = os.path.join(OUT, name + ".cir")
    text = netlist(src, params, repl)
    dat = src.replace(".cir", ".dat")
    text = text.replace(f"wrdata {dat}", f"wrdata {os.path.join(OUT, name + '.dat')}")
    text = text.replace(".include models.lib", f".include {os.path.join(HERE, 'models.lib')}")
    open(cir, "w").write(text)
    res = subprocess.run(["ngspice", "-b", cir], capture_output=True, text=True, cwd=OUT)
    out = res.stdout + res.stderr
    open(os.path.join(OUT, name + ".log"), "w").write(out)
    meas = {}
    for m in re.finditer(r"^(\w+)\s+=\s+([-+0-9.eE]+)", out, re.M):
        meas[m.group(1).lower()] = float(m.group(2))
    if "rror" in out and not meas:
        raise SystemExit(f"{name}: ngspice failed, see out/{name}.log")
    return meas


def plot(name, title, vecs):
    rows = [list(map(float, ln.split())) for ln in open(os.path.join(OUT, name + ".dat")) if ln.strip()]
    step = max(1, len(rows) // 20000)
    rows = rows[::step]
    t = [r[0] * 1e3 for r in rows]
    fig, axes = plt.subplots(len(vecs), 1, figsize=(9, 1.9 * len(vecs)), sharex=True)
    for k, (ax, v) in enumerate(zip(axes, vecs)):
        ax.plot(t, [r[2 * k + 1] for r in rows], lw=0.8, color="#2a6f97")
        ax.set_ylabel(v.replace("v(", "V(").replace("i(", "I("), fontsize=8)
        ax.grid(alpha=0.3)
    axes[-1].set_xlabel("time (ms)")
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    os.makedirs(PLOTS, exist_ok=True)
    fig.savefig(os.path.join(PLOTS, name + ".png"), dpi=110)
    plt.close(fig)


def fmt(v):
    a = abs(v)
    if a and (a < 1e-2 or a >= 1e4):
        return f"{v:.3g}"
    return f"{v:.3f}".rstrip("0").rstrip(".")


def main():
    results = {}
    for name, src, params, repl, pl in SCENARIOS:
        print(f"running {name} ...", flush=True)
        results[name] = run(name, src, params, repl)
        if pl:
            plot(name, *pl)
    lines = ["# Simulation results", "",
             "Generated by `run.py` (ngspice). Generic models: see README.md for what",
             "they can and can't tell you.", "",
             "| | scenario | measurement | value | limit | check |", "|---|---|---|---|---|---|"]
    fails = 0
    for sc, key, test, lim, desc in CHECKS:
        v = results[sc].get(key)
        if v is None:
            ok, vs = False, "missing"
        else:
            vs = fmt(v)
            ok = (v < lim) if test == "<" else (v > lim) if test == ">" else (lim[0] <= v <= lim[1])
        ls = f"{test} {fmt(lim)}" if test != "between" else f"{fmt(lim[0])}-{fmt(lim[1])}"
        fails += not ok
        lines.append(f"| {'PASS' if ok else '**FAIL**'} | {sc} | {key} | {vs} | {ls} | {desc} |")
    lines += ["", "## All measurements", ""]
    for sc, meas in results.items():
        lines.append(f"- **{sc}**: " + ", ".join(f"{k} = {fmt(v)}" for k, v in meas.items()))
    open(os.path.join(HERE, "results.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines[4:6 + len(CHECKS)]))
    print(f"\n{len(CHECKS) - fails}/{len(CHECKS)} checks pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
