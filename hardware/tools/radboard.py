#!/usr/bin/env python3
"""RadBoard: PoE-powered ESP32 radiator valve controller.

Source of truth for the schematic. Run:
    python3 hardware/tools/radboard.py
to regenerate hardware/*.kicad_sch and hardware/tools/netlist.json.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from schgen import Design  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)

# ---------------------------------------------------------------- footprints
R0603 = "Resistor_SMD:R_0603_1608Metric"
R0805 = "Resistor_SMD:R_0805_2012Metric"
R1206 = "Resistor_SMD:R_1206_3216Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
C1812 = "Capacitor_SMD:C_1812_4532Metric"
CP8x10 = "Capacitor_SMD:CP_Elec_8x10"
CP6x7 = "Capacitor_SMD:CP_Elec_6.3x7.7"
LED0603 = "LED_SMD:LED_0603_1608Metric"
SMA = "Diode_SMD:D_SMA"
SOD323 = "Diode_SMD:D_SOD-323"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
L0603 = "Inductor_SMD:L_0603_1608Metric"
L_SRN4018 = "Inductor_SMD:L_Bourns-SRN4018"
L_SRN6045 = "Inductor_SMD:L_Bourns_SRN6045TA"
F1812 = "Fuse:Fuse_1812_4532Metric"
F0805 = "Fuse:Fuse_0805_2012Metric"
SW_TACT = "Button_Switch_SMD:SW_SPST_TL3342"
TB2 = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"
TB3 = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal"
HVSSOP8 = "Package_SO:HVSSOP-8-1EP_3x3mm_P0.65mm_EP1.57x1.89mm"
HDR6 = "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical"
MH = "MountingHole:MountingHole_3.2mm_M3"

d = Design("RadBoard PoE radiator valve controller", rev="A", date="2026-12-02")


# ------------------------------------------------------------------ helpers
class Grid:
    """Hands out positions for small parts, left to right then down."""

    def __init__(self, x0, y0, cols, dx=17.78, dy=40.64):
        self.x0, self.y0, self.cols, self.dx, self.dy = x0, y0, cols, dx, dy
        self.i = 0

    def __call__(self):
        p = (self.x0 + (self.i % self.cols) * self.dx,
             self.y0 + (self.i // self.cols) * self.dy)
        self.i += 1
        return p

    def skip(self, n=1):
        self.i += n


def R(s, ref, val, a, b, at, fp=R0603, mpn="", desc=""):
    return s.add(ref, "Device:R", val, fp, at, {"1": a, "2": b}, mpn=mpn, desc=desc)


def C(s, ref, val, a, b, at, fp=C0603, mpn="", desc=""):
    return s.add(ref, "Device:C", val, fp, at, {"1": a, "2": b}, mpn=mpn, desc=desc)


def CP(s, ref, val, pos, neg, at, fp=CP8x10, mpn="", desc=""):
    return s.add(ref, "Device:C_Polarized", val, fp, at, {"1": pos, "2": neg},
                 mpn=mpn, desc=desc)


def LED(s, ref, val, anode, cathode, at, mpn=""):
    return s.add(ref, "Device:LED", val, LED0603, at, {"2": anode, "1": cathode}, mpn=mpn, rot=180)


def DS(s, ref, val, anode, cathode, at, fp=SMA, mpn=""):
    return s.add(ref, "Device:D_Schottky", val, fp, at, {"2": anode, "1": cathode}, mpn=mpn, rot=180)


def TVS(s, ref, val, a, b, at, fp=SMA, mpn="", desc=""):
    return s.add(ref, "Device:D_TVS", val, fp, at, {"1": a, "2": b}, mpn=mpn, desc=desc)


def FB(s, ref, val, a, b, at, mpn="Murata BLM18PG221SN1D"):
    return s.add(ref, "Device:FerriteBead_Small", val, L0603, at, {"1": a, "2": b}, mpn=mpn)


def FLAG(s, net, at):
    s.add("#FLG_" + net.replace("+", "P"), "power:PWR_FLAG", "PWR_FLAG", "", at,
          {"1": net}, stub=2.54)


# =================================================================== POWER
p = d.sheet("Power", "power.kicad_sch", "PoE power, 12 V / 3.3 V / 24 V rails")
p.note(20, 25, "PoE PD front end: the ARJP11A jack has both bridge rectifiers on board (Mode A + Mode B),\n"
               "so POE_VP/POE_VN is already polarised 37-57 V DC. The Ag9912 module does the 802.3af\n"
               "signature, classification and an isolated (1500 V) 12 V output. Everything after U1 is SELV.", 1.6)
TVS(p, "D1", "SMAJ58CA", "POE_VP", "POE_VN", (40.64, 66.04), mpn="Littelfuse SMAJ58CA",
    desc="Input surge clamp, as Ag99xx datasheet recommends")
C(p, "C1", "100n 100V", "POE_VP", "POE_VN", (60.96, 66.04), fp=C1206, mpn="X7R 100V 1206")
p.add("U1", "Converter_DCDC:Ag9905LP", "Ag9912LP", "Converter_DCDC:Converter_DCDC_Silvertel_Ag99xxLP_THT",
      (91.44, 66.04),
      {"5": "POE_VP", "6": "POE_VP", "7": "POE_VN", "8": "POE_VN",
       "1": "+12V", "2": "+12V", "3": "GND", "4": None},
      mpn="Silvertel Ag9912LP (or Ag9912M SMT)",
      desc="802.3af PD module, 12 V 1 A isolated. ADJ left open = 12.0 V")
CP(p, "C2", "220u 25V", "+12V", "GND", (124.46, 66.04), mpn="Panasonic EEE-FK1E221P",
   desc="Bulk output cap - check Ag9912 datasheet minimum")
C(p, "C3", "10u 25V", "+12V", "GND", (139.7, 66.04), fp=C1206)
FLAG(p, "POE_VN", (40.64, 88.9))

# 12 V and USB 5 V are diode-ORed into VSYS so the 3.3 V buck runs from either.
p.note(170, 25, "VSYS = 12 V (PoE) OR 5 V (USB, for bench flashing). The valve boost only runs from PoE.", 1.6)
DS(p, "D2", "SS14", "+12V", "VSYS", (180.34, 45.72), mpn="SS14")
DS(p, "D3", "SS14", "VBUS", "VSYS", (180.34, 66.04), mpn="SS14")
FLAG(p, "VSYS", (200.66, 45.72))
p.add("U2", "Regulator_Switching:AP63203WU", "AP63203WU", "Package_TO_SOT_SMD:TSOT-23-6",
      (233.68, 66.04),
      {"3": "VSYS", "2": "VSYS", "4": "GND", "5": "SW_3V3", "6": "BST_3V3", "1": "+3V3"},
      mpn="Diodes AP63203WU-7", desc="3.3 V 2 A sync buck, 3.8-32 V in")
g = Grid(210.82, 96.52, 7, dx=17.78)
C(p, "C4", "10u 50V", "VSYS", "GND", g(), fp=C1206)
C(p, "C5", "100n", "BST_3V3", "SW_3V3", g())
p.add("L1", "Device:L", "4u7", L_SRN4018, g(), {"1": "SW_3V3", "2": "+3V3"},
      mpn="Bourns SRN4018-4R7M")
C(p, "C6", "22u 10V", "+3V3", "GND", g(), fp=C0805)
C(p, "C7", "22u 10V", "+3V3", "GND", g(), fp=C0805)
FLAG(p, "+3V3", g())
R(p, "R8", "1k", "+3V3", "LED_PWR", g())
LED(p, "D5", "GREEN", "LED_PWR", "GND", (347.98, 96.52), mpn="0603 green")
p.note(325, 80, "Power LED", 1.4)

# 24 V boost for the valve actuator
p.note(20, 140, "24 V boost (MT3608): Vout = 0.6 V x (1 + R2/R3) = 24.0 V. Enabled by BOOST_EN (IO13), default OFF.\n"
                "Budget: Ag9912 gives 12 W. A 24 V thermal actuator takes about 1-2 W running and up to about 300 mA inrush\n"
                "(7 W) for the first 1-2 minutes. The ESP32 + PHY take about 1 W, which leaves headroom.", 1.6)
p.add("U3", "Regulator_Switching:MT3608", "MT3608", "Package_TO_SOT_SMD:SOT-23-6",
      (114.3, 190.5),
      {"5": "+12V", "4": "BOOST_EN", "2": "GND", "1": "SW_24V", "3": "FB_24V", "6": None},
      mpn="Aerosemi MT3608", desc="1.2 MHz boost, 4 A switch, 28 V max out")
g = Grid(25.4, 177.8, 4, dx=17.78)
C(p, "C8", "22u 25V", "+12V", "GND", g(), fp=C1210)
R(p, "R1", "100k", "BOOST_EN", "GND", g(), desc="Keeps boost off while ESP32 boots")
g = Grid(147.32, 177.8, 10, dx=17.78)
p.add("L2", "Device:L", "22u", L_SRN6045, g(), {"1": "+12V", "2": "SW_24V"},
      mpn="Bourns SRN6045TA-220M", desc="Isat >= 2 A")
g.skip()
DS(p, "D4", "SS34", "SW_24V", "+24V", (175.26, 213.36), mpn="SS34")
R(p, "R2", "390k 1%", "+24V", "FB_24V", g())
R(p, "R3", "10k 1%", "FB_24V", "GND", g())
C(p, "C9", "10u 50V", "+24V", "GND", g(), fp=C1210)
C(p, "C10", "10u 50V", "+24V", "GND", g(), fp=C1210)
CP(p, "C34", "47u 35V", "+24V", "GND", g(), fp=CP6x7)
FLAG(p, "+24V", g())

# Rail monitors to ADC1
p.note(20, 230, "Rail monitors (ADC1, safe with Wi-Fi on): V24_SENSE = 24 V/11 = 2.18 V, V12_SENSE = 12 V x 22/122 = 2.16 V", 1.6)
g = Grid(25.4, 248.92, 8, dx=17.78)
R(p, "R4", "100k 1%", "+24V", "V24_SENSE", g())
R(p, "R5", "10k 1%", "V24_SENSE", "GND", g())
C(p, "C11", "100n", "V24_SENSE", "GND", g())
g.skip()
R(p, "R6", "100k 1%", "+12V", "V12_SENSE", g())
R(p, "R7", "22k 1%", "V12_SENSE", "GND", g())
C(p, "C12", "100n", "V12_SENSE", "GND", g())

# ================================================================ ETHERNET
e = d.sheet("Ethernet", "ethernet.kicad_sch", "RJ45 PoE magjack + LAN8720A RMII PHY")
e.note(20, 25, "LAN8720A in REF_CLK-in mode: the ESP32 drives 50 MHz out of GPIO17 (APLL) into XTAL1/CLKIN.\n"
               "Straps: PHYAD0 = 0 (R16), nINTSEL = 1 (LED2 pulled up through the LED), REGOFF = 0 (internal 1.2 V reg on),\n"
               "MODE[2:0] = 111 (internal pull-ups, all modes + auto-neg). Keep the RMII traces short (< 50 mm) and matched.", 1.6)
e.add("J1", "Connector:RJ45_Abracon_ARJP11A-MASA-B-A-EMU2", "ARJP11A-MASA-B-A-EMU2",
      "Connector_RJ:RJ45_Abracon_ARJP11A-MA_Horizontal", (66.04, 88.9),
      {"1": "ETH_TXP", "2": "ETH_TXN", "3": "ETH_RXP", "6": "ETH_RXN",
       "4": "ETH_CT", "5": "ETH_CT", "9": "POE_VP", "10": "POE_VN",
       "7": "BOB_SMITH", "SH": "CHASSIS",
       "13": "JLED_Y_A", "14": "PHY_LED2", "11": "PHY_LED1_R", "12": "GND"},
      mpn="Abracon ARJP11A-MASA-B-A-EMU2",
      desc="10/100 PoE magjack with internal bridges. CHECK LED pin polarity against datasheet")
g = Grid(25.4, 137.16, 6, dx=17.78)
C(e, "C13", "1n 2kV", "BOB_SMITH", "CHASSIS", g(), fp=C1812, mpn="X7R 2kV 1812")
C(e, "C14", "1n 2kV", "CHASSIS", "GND", g(), fp=C1812, mpn="X7R 2kV 1812")
R(e, "R9", "1M", "CHASSIS", "GND", g(), fp=R1206)
R(e, "R19", "330", "PHY_LED1", "PHY_LED1_R", g(), desc="LED1: active-high (REGOFF strap = 0)")
R(e, "R20", "330", "+3V3", "JLED_Y_A", g(), desc="LED2: active-low (nINTSEL strap = 1)")

g = Grid(124.46, 45.72, 6, dx=17.78)
FB(e, "FB1", "220R@100M", "+3V3", "ETH_CT", g())
C(e, "C15", "10u", "ETH_CT", "GND", g(), fp=C0805)
C(e, "C16", "100n", "ETH_CT", "GND", g())
R(e, "R10", "49R9 1%", "ETH_CT", "ETH_TXP", g())
R(e, "R11", "49R9 1%", "ETH_CT", "ETH_TXN", g())
R(e, "R12", "49R9 1%", "ETH_CT", "ETH_RXP", g())
R(e, "R13", "49R9 1%", "ETH_CT", "ETH_RXN", g())
FB(e, "FB2", "220R@100M", "+3V3", "VDDA_ETH", g())
C(e, "C17", "10u", "VDDA_ETH", "GND", g(), fp=C0805)
C(e, "C18", "100n", "VDDA_ETH", "GND", g())
C(e, "C19", "100n", "VDDA_ETH", "GND", g())
C(e, "C20", "100n", "+3V3", "GND", g(), desc="VDDIO decoupling")
C(e, "C21", "1u", "VDDCR", "GND", g())
C(e, "C22", "470p", "VDDCR", "GND", g())

e.add("U4", "Interface_Ethernet:LAN8720A", "LAN8720A",
      "Package_DFN_QFN:VQFN-24-1EP_4x4mm_P0.5mm_EP2.5x2.5mm_ThermalVias",
      (226.06, 177.8),
      {"1": "VDDA_ETH", "19": "VDDA_ETH", "9": "+3V3", "6": "VDDCR", "25": "GND",
       "21": "ETH_TXP", "20": "ETH_TXN", "23": "ETH_RXP", "22": "ETH_RXN",
       "24": "RBIAS", "3": "PHY_LED1", "2": "PHY_LED2",
       "17": "EMAC_TXD0", "18": "EMAC_TXD1", "16": "EMAC_TXEN",
       "8": "EMAC_RXD0", "7": "EMAC_RXD1", "11": "EMAC_CRSDV", "10": "PHYAD0",
       "12": "EMAC_MDIO", "13": "EMAC_MDC", "15": "PHY_NRST", "14": None,
       "5": "ETH_CLKIN", "4": None},
      mpn="Microchip LAN8720A-CP-TR")
g = Grid(284.48, 162.56, 6, dx=17.78)
R(e, "R14", "12k1 1%", "RBIAS", "GND", g())
R(e, "R16", "10k", "PHYAD0", "GND", g(), desc="PHY address 0")
R(e, "R17", "1k5", "+3V3", "EMAC_MDIO", g(), desc="MDIO pull-up")
R(e, "R18", "10k", "+3V3", "PHY_NRST", g())
C(e, "C23", "100n", "PHY_NRST", "GND", g())
R(e, "R15", "33R", "EMAC_CLK", "ETH_CLKIN", g(), desc="Series termination at ESP32 GPIO17, place near U5")
FLAG(e, "CHASSIS", (124.46, 162.56))

# ===================================================================== MCU
m = d.sheet("MCU", "mcu.kicad_sch", "ESP32-WROOM-32E, buttons, LEDs, expansion")
m.note(20, 25, "Pin map: RMII fixed pins (IO19/21/22/25/26/27), IO17 = 50 MHz RMII clock out, IO23/IO18 = MDC/MDIO, IO5 = PHY reset.\n"
               "IO32 valve gate, IO33 1-Wire, IO34 valve current, IO35 24 V monitor, IO36 12 V monitor, IO13 boost enable,\n"
               "IO2 status LED, IO4 user button. IO12 (flash-voltage strap) is left unconnected on purpose.", 1.6)
m.add("U5", "RF_Module:ESP32-WROOM-32E", "ESP32-WROOM-32E-N8", "RF_Module:ESP32-WROOM-32D",
      (165.1, 152.4),
      {"2": "+3V3", "1": "GND", "15": "GND", "38": "GND", "39": "GND",
       "3": "ESP_EN", "25": "ESP_IO0", "35": "ESP_TXD", "34": "ESP_RXD",
       "28": "EMAC_CLK", "31": "EMAC_TXD0", "36": "EMAC_TXD1", "33": "EMAC_TXEN",
       "10": "EMAC_RXD0", "11": "EMAC_RXD1", "12": "EMAC_CRSDV",
       "37": "EMAC_MDC", "30": "EMAC_MDIO", "29": "PHY_NRST",
       "8": "VALVE_EN", "9": "ONEWIRE", "6": "VALVE_ISENSE", "7": "V24_SENSE",
       "4": "V12_SENSE", "5": "EXP_IO39", "16": "BOOST_EN", "24": "STATUS_LED",
       "26": "USER_BTN", "27": "EXP_IO16", "13": "EXP_IO14", "23": "EXP_IO15",
       "14": None},
      mpn="Espressif ESP32-WROOM-32E-N8",
      desc="Antenna must overhang the board edge or sit over a copper keep-out")
g = Grid(25.4, 76.2, 6, dx=17.78)
C(m, "C24", "22u 10V", "+3V3", "GND", g(), fp=C0805)
C(m, "C25", "100n", "+3V3", "GND", g())
R(m, "R21", "10k", "+3V3", "ESP_EN", g())
C(m, "C26", "1u", "ESP_EN", "GND", g())
R(m, "R22", "10k", "+3V3", "ESP_IO0", g())
R(m, "R24", "10k", "+3V3", "USER_BTN", g())
g = Grid(25.4, 137.16, 3, dx=50.8, dy=25.4)
m.add("SW1", "Switch:SW_Push", "RESET", SW_TACT, g(), {"1": "ESP_EN", "2": "GND"}, mpn="E-Switch TL3342F160QG")
m.add("SW2", "Switch:SW_Push", "BOOT", SW_TACT, g(), {"1": "ESP_IO0", "2": "GND"}, mpn="E-Switch TL3342F160QG")
m.add("SW3", "Switch:SW_Push", "USER", SW_TACT, g(), {"1": "USER_BTN", "2": "GND"},
      mpn="E-Switch TL3342F160QG", desc="Manual valve override / factory reset")
R(m, "R23", "1k", "STATUS_LED", "LED_STAT", (25.4, 195.58))
LED(m, "D6", "BLUE", "LED_STAT", "GND", (50.8, 195.58), mpn="0603 blue")
m.add("J5", "Connector_Generic:Conn_01x06", "EXPANSION", HDR6, (274.32, 101.6),
      {"1": "+3V3", "2": "EXP_IO16", "3": "EXP_IO14", "4": "EXP_IO15", "5": "EXP_IO39", "6": "GND"},
      desc="Spare IO, e.g. I2C SDA=IO16 SCL=IO14 for a display or SHT4x")
for i, x in enumerate((274.32, 289.56, 304.8, 320.04)):
    m.add(f"H{i+1}", "Mechanical:MountingHole", "M3", MH, (x, 165.1), {})

# ===================================================================== USB
u = d.sheet("USB", "usb.kicad_sch", "USB-C programming port (CH340C) + auto-reset")
u.note(20, 25, "USB is for flashing and debug only. VBUS feeds VSYS through D3, so the board runs without PoE (no valve power).", 1.6)
u.add("J6", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
      (50.8, 101.6),
      {"A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
       "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "S1": "GND",
       "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_DP", "B6": "USB_DP",
       "A7": "USB_DN", "B7": "USB_DN", "A8": None, "B8": None},
      mpn="HRO TYPE-C-31-M-12")
g = Grid(101.6, 50.8, 4, dx=17.78)
R(u, "R25", "5k1", "USB_CC1", "GND", g())
R(u, "R26", "5k1", "USB_CC2", "GND", g())
FLAG(u, "VBUS", g())
u.add("U6", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
      (111.76, 139.7),
      {"1": "USB_DP", "6": "USB_DP", "3": "USB_DN", "4": "USB_DN", "5": "VBUS", "2": "GND"},
      mpn="ST USBLC6-2SC6")
u.add("U7", "Interface_USB:CH340C", "CH340C", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
      (177.8, 116.84),
      {"16": "+3V3", "4": "+3V3", "1": "GND", "5": "USB_DP", "6": "USB_DN",
       "2": "ESP_RXD", "3": "ESP_TXD", "13": "USB_DTR", "14": "USB_RTS",
       "9": None, "10": None, "11": None, "12": None, "15": None, "8": None},
      mpn="WCH CH340C", desc="Internal oscillator; V3 tied to VCC for 3.3 V operation")
C(u, "C27", "100n", "+3V3", "GND", (152.4, 76.2))
u.note(220, 76, "Auto-reset (same as ESP32 DevKitC): DTR/RTS -> EN/IO0", 1.4)
u.add("Q1", "Device:Q_NPN_BEC", "MMBT3904", SOT23, (243.84, 101.6),
      {"1": "AR_B1", "2": "USB_RTS", "3": "ESP_EN"}, mpn="MMBT3904")
u.add("Q2", "Device:Q_NPN_BEC", "MMBT3904", SOT23, (243.84, 139.7),
      {"1": "AR_B2", "2": "USB_DTR", "3": "ESP_IO0"}, mpn="MMBT3904")
R(u, "R27", "10k", "USB_DTR", "AR_B1", (218.44, 101.6))
R(u, "R28", "10k", "USB_RTS", "AR_B2", (218.44, 139.7))

# =================================================================== VALVE
v = d.sheet("Valve", "valve.kicad_sch", "24 V thermal actuator driver + current sense")
v.note(20, 25, "U9 (high side, 0.4 A limit, latch-off) and Q3 (low side) both follow IO32: a wiring short latches U9 off in ~2 ms.\n"
               "Low-side switch with current sense. Thermal (wax) actuators are mostly resistive/PTC, but the cable and any\n"
               "relay-style loads are inductive, so there is a freewheel diode and a TVS. INA180A2 (x50) on 0.1 ohm gives\n"
               "5 V/A: 300 mA inrush = 1.5 V. Firmware uses this to detect open circuit (no valve), a short, and the PTC settling.\n"
               "IO32 can be PWMed (100 Hz or slower: U9 switches in ~0.1-0.3 ms) to cut hold power once the actuator is open.", 1.6)
v.add("J2", "Connector:Screw_Terminal_01x02", "VALVE 24V", TB2, (50.8, 88.9),
      {"1": "VALVE_P", "2": "VALVE_N"}, mpn="Phoenix MKDS 1,5/2-5,08",
      desc="Pin 1 = +24 V (switched return on pin 2)")
# Protected high-side switch: limits a wiring short to 0.40 A and latches off
# after ~2 ms, so a short can't collapse the PoE 12 V rail (see hardware/sim).
v.add("U9", "RadBoard:TPS1H000-Q1", "TPS1H000AQDGNRQ1", HVSSOP8, (88.9, 66.04),
      {"8": "+24V", "7": "VALVE_P", "1": "HS_IN", "2": "GND", "3": None,
       "5": "HS_DELAY", "4": "HS_CL", "6": "GND", "9": "GND"},
      mpn="TI TPS1H000AQDGNRQ1",
      desc="40 V smart high-side switch, current limit 0.4 A, latch-off; IN follows VALVE_EN")
g = Grid(25.4, 50.8, 4, dx=17.78)
R(v, "R36", "10k", "VALVE_EN", "HS_IN", g(), desc="TI-recommended series resistor on IN")
R(v, "R37", "1k2 1%", "HS_CL", "GND", g(), desc="I_lim = 0.8 V x 600 / 1.2k = 0.40 A")
C(v, "C31", "4n7", "HS_DELAY", "GND", g(), desc="Latch-off delay ~0.4 ms + 1.5 ms")
C(v, "C32", "100n 50V", "+24V", "GND", g(), desc="U9 VS decoupling")
TVS(v, "D7", "SMAJ26CA", "VALVE_P", "GND", (114.3, 76.2), mpn="Littelfuse SMAJ26CA")
DS(v, "D8", "SS14", "VALVE_N", "VALVE_P", (114.3, 101.6), mpn="SS14")
R(v, "R33", "10k", "VALVE_P", "LED_VALVE", (139.7, 76.2), desc="Valve-energised indicator across the load")
LED(v, "D9", "RED", "LED_VALVE", "VALVE_N", (160.02, 96.52), mpn="0603 red")
v.add("Q3", "Device:Q_NMOS_GSD", "Si2318CDS", SOT23, (101.6, 139.7),
      {"1": "VALVE_G", "3": "VALVE_N", "2": "VALVE_SHUNT"},
      mpn="Vishay Si2318CDS-T1-GE3", desc="40 V, 42 mOhm at 4.5 V Vgs, logic level")
R(v, "R29", "100R", "VALVE_EN", "VALVE_G", (71.12, 139.7))
R(v, "R30", "100k", "VALVE_G", "GND", (83.82, 160.02), desc="Gate pull-down: valve OFF at boot/reset")
R(v, "R31", "0R1 1%", "VALVE_SHUNT", "GND", (127.0, 165.1), fp=R1206, mpn="Yageo PT1206FR-070R1L",
  desc="Kelvin-connect to U8")
v.add("U8", "Amplifier_Current:INA180A2", "INA180A2", "Package_TO_SOT_SMD:SOT-23-5",
      (182.88, 165.1),
      {"3": "VALVE_SHUNT", "4": "GND", "5": "+3V3", "2": "GND", "1": "ISENSE_RAW"},
      mpn="TI INA180A2IDBVR")
g = Grid(213.36, 152.4, 4, dx=17.78)
C(v, "C28", "100n", "+3V3", "GND", g())
R(v, "R32", "1k", "ISENSE_RAW", "VALVE_ISENSE", g())
C(v, "C29", "100n", "VALVE_ISENSE", "GND", g())

# ================================================================== SENSOR
t = d.sheet("Sensor", "sensor.kicad_sch", "DS18B20 1-Wire temperature input")
t.note(20, 25, "3-wire DS18B20 (powered mode). Several sensors can share the bus, e.g. room + flow pipe.\n"
               "PTC F2 protects 3V3 if the sensor cable is shorted; TVS diodes for ESD on the field wiring.", 1.6)
t.add("J3", "Connector:Screw_Terminal_01x03", "TEMP 1-WIRE", TB3, (50.8, 88.9),
      {"1": "OW_3V3", "2": "OW_DQ", "3": "GND"}, mpn="Phoenix MKDS 1,5/3-5,08",
      desc="1 = 3V3 (red), 2 = DQ (yellow), 3 = GND (black)")
t.add("F2", "Device:Polyfuse_Small", "0.1A hold", F0805, (88.9, 66.04),
      {"1": "+3V3", "2": "OW_3V3"}, mpn="Bourns MF-PSMF010X-2")
g = Grid(109.22, 76.2, 6, dx=17.78)
R(t, "R34", "4k7", "+3V3", "OW_DQ", g(), desc="1-Wire pull-up")
R(t, "R35", "22R", "OW_DQ", "ONEWIRE", g(), desc="Series damping to IO33")
C(t, "C30", "100n", "OW_3V3", "GND", g())
TVS(t, "D10", "PESD5V0S1BL", "OW_DQ", "GND", (175.26, 76.2), fp=SOD323, mpn="Nexperia PESD5V0S1BL")
TVS(t, "D11", "PESD5V0S1BL", "OW_3V3", "GND", (175.26, 101.6), fp=SOD323, mpn="Nexperia PESD5V0S1BL")

d.root_notes = [
    (25.4, 25.4, "RadBoard - ESP32 + LAN8720 Ethernet, powered by 802.3af PoE (Ag9912 isolated 12 V),\n"
                 "drives one 24 V thermal radiator valve actuator and reads DS18B20 1-Wire temperature sensors.", 2.0),
    (25.4, 140, "Inter-sheet nets use global labels; rails use power symbols. See docs/ for design notes.", 1.5),
]

if __name__ == "__main__":
    d.write(OUT)
    n = len([c for c in d.all_comps() if not c.ref.startswith("#")])
    print(f"wrote {len(d.sheets)} sheets, {n} components")
