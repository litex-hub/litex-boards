#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2026 Sahaj Sarup <sahajsarup@gmail.com>
# SPDX-License-Identifier: BSD-2-Clause

# LilyGO T-FPGA: ESP32-S3 + Gowin GW1NSR-LV4CQN48PC6/I5 (GW1NSR-4C, hard Cortex-M3 "EMCU").
#
# Pin numbers are FPGA package pins, taken from the T-FPGA V1.0 CORE and MAIN (baseboard) schematics:
# https://github.com/Xinyuan-LilyGO/T-FPGA/tree/master/schematic
#
# The ESP32-S3 (AXP2101 PMU) must have enabled the FPGA rails before the FPGA is configured.
# Bank voltages with LilyGO's stock example/ESP32-S3/turn_on_power (ALDO1..4 -> Bank 0..3):
#   Bank 0 = 3v3, Bank 1 = 3v3 (clock, button, ESP32 link), Bank 2 = 3v3 (P5 PMOD, serial),
#   Bank 3 = 1v8 (LED, P3 PMOD; fixed, it also powers the HyperRAM).
#   FPGA_VCORE = 1v2 on DCDC4
# If your ESP32 firmware sets other voltages, the serial IO standard has to match Bank 2's rail.

from litex.build.generic_platform import *
from litex.build.gowin.platform import GowinPlatform
from litex.build.openfpgaloader import OpenFPGALoader

# IOs ----------------------------------------------------------------------------------------------

_io = [
    # clk / rst.
    ("clk27", 0, Pins("45"), IOStandard("LVCMOS33")),

    # Button
    ("user_btn_n", 0, Pins("46"), IOStandard("LVCMOS33")),

    # Led
    ("user_led", 0, Pins("15"), IOStandard("LVCMOS18")),

    # Serial: (FIXME: For tests, change or remove.)
    ("serial", 0,
        Subsignal("tx", Pins("28")),
        Subsignal("rx", Pins("27")),
        IOStandard("LVCMOS33"),
    ),
]

# Connectors ---------------------------------------------------------------------------------------

# Baseboard PMODs, FPGA package pins in header pin order (1..8).
_connectors = [
    ["P3", "21 20 19 18 17 16 14 13"], # FPGA_IOB16B/A, IOB13B/A, IOB6B/A, IOB4B/A (Bank 3, 1.8V).
    ["P5", "35 34 32 31 30 29 28 27"], # FPGA_IOR2A/B, IOR11A/B, IOR15A/B, IOR17A/B (Bank 2).
]

# Platform -----------------------------------------------------------------------------------------

class Platform(GowinPlatform):
    default_clk_name   = "clk27"
    default_clk_period = 1e9/27e6

    def __init__(self, toolchain="apicula", serial_tx="28", serial_rx="27", serial_iostd="LVCMOS33"):
        io = [e for e in _io if e[0] != "serial"]
        io.append(("serial", 0,
            Subsignal("tx", Pins(serial_tx)),
            Subsignal("rx", Pins(serial_rx)),
            IOStandard(serial_iostd),
        ))
        GowinPlatform.__init__(self, "GW1NSR-LV4CQN48PC6/I5", io, _connectors,
            toolchain  = toolchain,
            devicename = "GW1NSR-4C",
        )

    def create_programmer(self, freq=500000):
        return OpenFPGALoader(board="lilygo-t-fpga", freq=freq)

    def do_finalize(self, fragment):
        GowinPlatform.do_finalize(self, fragment)
        self.add_period_constraint(self.lookup_request("clk27", loose=True), 1e9/27e6)
