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

# PS7 ----------------------------------------------------------------------------------------------

_ps7_io = [
    # PS7
    ("ps7_clk",   0, Pins(1)),
    ("ps7_porb",  0, Pins(1)),
    ("ps7_srstb", 0, Pins(1)),
    ("ps7_mio",   0, Pins(54)),
    ("ps7_ddram", 0,
        Subsignal("addr",    Pins(15)),
        Subsignal("ba",      Pins(3)),
        Subsignal("cas_n",   Pins(1)),
        Subsignal("ck_n",    Pins(1)),
        Subsignal("ck_p",    Pins(1)),
        Subsignal("cke",     Pins(1)),
        Subsignal("cs_n",    Pins(1)),
        Subsignal("dm",      Pins(4)),
        Subsignal("dq",      Pins(32)),
        Subsignal("dqs_n",   Pins(4)),
        Subsignal("dqs_p",   Pins(4)),
        Subsignal("odt",     Pins(1)),
        Subsignal("ras_n",   Pins(1)),
        Subsignal("reset_n", Pins(1)),
        Subsignal("we_n",    Pins(1)),
        Subsignal("vrn",     Pins(1)),
        Subsignal("vrp",     Pins(1)),
    ),
]

# Connectors ---------------------------------------------------------------------------------------

_connectors = [
]

# PS7 config ---------------------------------------------------------------------------------------

ps7_config = {
    # Both PS MIO banks are 3.3V on EBAZ4203.
    "PCW_PRESET_BANK0_VOLTAGE"       : "LVCMOS 3.3V",
    "PCW_PRESET_BANK1_VOLTAGE"       : "LVCMOS 3.3V",
    # The 33.333 MHz oscillator feeds the PS.
    "PCW_CRYSTAL_PERIPHERAL_FREQMHZ" : "33.333333",
    "PCW_APU_PERIPHERAL_FREQMHZ"     : "666.666687",
    # DDR3 on the PS (single 16-bit chip, 1.5V).
    "PCW_UIPARAM_DDR_ENABLE"         : "1",
    "PCW_UIPARAM_DDR_MEMORY_TYPE"    : "DDR 3",
    "PCW_UIPARAM_DDR_BUS_WIDTH"      : "16 Bit",
    "PCW_UIPARAM_DDR_PARTNO"         : "MT41J256M16 RE-125",
    "PCW_UIPARAM_DDR_FREQ_MHZ"       : "533.333313",
    # PL clock (FCLK0) drives the LiteX system clock.
    "PCW_FPGA_FCLK0_ENABLE"          : "1",
    # PS UART1 on the mainboard's J7 header (MIO 24 = TX, MIO 25 = RX).
    "PCW_UART_PERIPHERAL_FREQMHZ"    : "100",
    "PCW_UART1_PERIPHERAL_ENABLE"    : "1",
    "PCW_UART1_UART1_IO"             : "MIO 24 .. 25",
    # Onboard 128 MiB 8-bit SLC NAND (S34ML01G100TF100) on MIO 0, 2..14.
    "PCW_SMC_PERIPHERAL_FREQMHZ"     : "100",
    "PCW_NAND_PERIPHERAL_ENABLE"     : "1",
    "PCW_NAND_NAND_IO"               : "MIO 0 2.. 14",
    "PCW_NAND_GRP_D8_ENABLE"         : "0",
    "PCW_NAND_CYCLES_T_RC"           : "6",
    "PCW_NAND_CYCLES_T_WC"           : "6",
    "PCW_NAND_CYCLES_T_REA"          : "3",
    "PCW_NAND_CYCLES_T_WP"           : "3",
    "PCW_NAND_CYCLES_T_CLR"          : "2",
    "PCW_NAND_CYCLES_T_AR"           : "2",
    "PCW_NAND_CYCLES_T_RR"           : "4",
    # Enable USB0 so the PS7 exposes the USB0_VBUS_PWRFAULT pin the LiteX wrapper ties off. The port is not
    # used on the board; enabling the (unused) controller only reserves its default MIO group (MIO 28..39).
    "PCW_USB0_PERIPHERAL_ENABLE"     : "1",
}

# Platform -----------------------------------------------------------------------------------------

class Platform(Xilinx7SeriesPlatform):

    def __init__(self, toolchain="vivado"):
        Xilinx7SeriesPlatform.__init__(self, "xc7z010-clg400-1", _io, _connectors, toolchain=toolchain)
        self.add_extension(_ps7_io)
        self.ps7_config = ps7_config

    def create_programmer(self):
        return VivadoProgrammer()
