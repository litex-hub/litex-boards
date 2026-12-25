#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2026 Jerry Liu
# SPDX-License-Identifier: BSD-2-Clause

from litex.build.generic_platform import *
from litex.build.xilinx import Xilinx7SeriesPlatform, VivadoProgrammer

# IOs ----------------------------------------------------------------------------------------------

_io = [
    # Clk
    # The 33.333 MHz oscillator only feeds the PS, the PL-side GCLK input (N18) is not connected.
    # A system clock can still be obtained from the STARTUPE2 configuration clock (CFGMCLK).

    # Leds
    ("user_led", 0, Pins("W14"), IOStandard("LVCMOS33")),  # Red,  Active low.
    ("user_led", 1, Pins("W13"), IOStandard("LVCMOS33")),  # Green, Active low.

    # Serial
    ("serial", 0,  # DATA3 header, pins 19/20.
        Subsignal("tx", Pins("V20")),
        Subsignal("rx", Pins("U19")),
        IOStandard("LVCMOS33")
    ),
]

# Connectors ---------------------------------------------------------------------------------------

_connectors = [
]

# Platform -----------------------------------------------------------------------------------------

class Platform(Xilinx7SeriesPlatform):

    def __init__(self, toolchain="vivado"):
        Xilinx7SeriesPlatform.__init__(self, "xc7z010-clg400-1", _io, _connectors, toolchain=toolchain)

    def create_programmer(self):
        return VivadoProgrammer()
