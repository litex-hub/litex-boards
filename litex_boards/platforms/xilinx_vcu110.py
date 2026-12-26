#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2026 Jakub Janeczko <jjaneczko@kuznia-rdzeni.org>
# SPDX-License-Identifier: BSD-2-Clause

from litex.build.generic_platform import *
from litex.build.xilinx import XilinxUSPlatform, VivadoProgrammer

# IOs ----------------------------------------------------------------------------------------------

_io = [
    # Clocks / Reset
    ("clk300", 0,
        Subsignal("p", Pins("J24"), IOStandard("DIFF_SSTL12")),
        Subsignal("n", Pins("H24"), IOStandard("DIFF_SSTL12")),
    ),
    ("clk125", 0,
        Subsignal("p", Pins("AV20"), IOStandard("LVDS")),
        Subsignal("n", Pins("AW20"), IOStandard("LVDS")),
    ),
    ("user_si570_clk", 0,
        Subsignal("p", Pins("AY20"), IOStandard("LVDS")),
        Subsignal("n", Pins("BA20"), IOStandard("LVDS")),
    ),
    ("user_sma_clk", 0,
        Subsignal("p", Pins("AY27"), IOStandard("DIFF_HSTL_I")),
        Subsignal("n", Pins("AY28"), IOStandard("DIFF_HSTL_I")),
    ),
    ("fpga_emcclk", 0, Pins("BE20"), IOStandard("LVCMOS18")),
    ("cpu_reset", 0, Pins("J29"), IOStandard("LVCMOS12")),

    # LEDs
    ("user_led", 0, Pins("N25"), IOStandard("LVCMOS12")),
    ("user_led", 1, Pins("N22"), IOStandard("LVCMOS12")),
    ("user_led", 2, Pins("M22"), IOStandard("LVCMOS12")),
    ("user_led", 3, Pins("M26"), IOStandard("LVCMOS12")),
    ("user_led", 4, Pins("M25"), IOStandard("LVCMOS12")),
    ("user_led", 5, Pins("P24"), IOStandard("LVCMOS12")),
    ("user_led", 6, Pins("N24"), IOStandard("LVCMOS12")),
    ("user_led", 7, Pins("N23"), IOStandard("LVCMOS12")),

    # DIP Switches
    ("user_dip_btn", 0, Pins("BD28"), IOStandard("LVCMOS15")),
    ("user_dip_btn", 1, Pins("BC28"), IOStandard("LVCMOS15")),
    ("user_dip_btn", 2, Pins("BE25"), IOStandard("LVCMOS15")),
    ("user_dip_btn", 3, Pins("BF25"), IOStandard("LVCMOS15")),

    # Push Buttons
    ("user_btn_n", 0, Pins("AT11"), IOStandard("LVCMOS18")),
    ("user_btn_s", 0, Pins("BC16"), IOStandard("LVCMOS18")),
    ("user_btn_w", 0, Pins("AM16"), IOStandard("LVCMOS18")),
    ("user_btn_e", 0, Pins("AY13"), IOStandard("LVCMOS18")),
    ("user_btn_c", 0, Pins("L26"),  IOStandard("LVCMOS12")),

    # I2C
    ("i2c", 0,
        Subsignal("scl", Pins("AV19"), IOStandard("LVCMOS18")),
        Subsignal("sda", Pins("AV21"), IOStandard("LVCMOS18")),
    ),
    ("i2c_mux_reset_n", 0, Pins("AR18"), IOStandard("LVCMOS18")),

    # SGMII Ethernet
    ("eth_clocks", 0,
        Subsignal("p", Pins("AY19"), IOStandard("LVDS")),
        Subsignal("n", Pins("AY18"), IOStandard("LVDS")),
    ),
    ("eth", 0,
        Subsignal("rst_n", Pins("BB18"), IOStandard("LVCMOS18")),
        Subsignal("int_n", Pins("BC21"), IOStandard("LVCMOS18")),
        Subsignal("mdio",  Pins("BB21"), IOStandard("LVCMOS18")),
        Subsignal("mdc",   Pins("BC18"), IOStandard("LVCMOS18")),
        Subsignal("rx_p",  Pins("BC20"), IOStandard("LVDS")),
        Subsignal("rx_n",  Pins("BC19"), IOStandard("LVDS")),
        Subsignal("tx_p",  Pins("BA19"), IOStandard("LVDS")),
        Subsignal("tx_n",  Pins("BB19"), IOStandard("LVDS")),
    ),

    # Serial (USB UART)
    ("serial", 0,
        Subsignal("rx",  Pins("AR20"), IOStandard("LVCMOS18")),
        Subsignal("tx",  Pins("AT20"), IOStandard("LVCMOS18")),
        Subsignal("rts", Pins("AU19"), IOStandard("LVCMOS18")),
        Subsignal("cts", Pins("AR19"), IOStandard("LVCMOS18")),
    ),

    # SPI Flash (QSPI1)
    ("spiflash", 0, # clock needs to be accessed through primitive
        Subsignal("cs_n", Pins("AP20")),
        Subsignal("dq",   Pins("BE19 BF19 BD18 BE18")),
        IOStandard("LVCMOS18"),
    ),
    ("spiflash4x", 0, # clock needs to be accessed through primitive
        Subsignal("cs_n", Pins("AP20")),
        Subsignal("dq",   Pins("BE19 BF19 BD18 BE18")),
        IOStandard("LVCMOS18"),
    ),

    # QDR II+ 18-bit SRAM
    ("qdr", 0,
        Subsignal("a", Pins(
            "BA22 AY24 AW23 AV24 AW22 BB24 BE23 BD23 "
            "BC23 BE24 BF22 BF21 BC24 BB23 BE22 BD22 "
            "BB22 BA24 BA25 AV23 AY25 AY22")),
        Subsignal("d", Pins(
            "AM23 AM24 AN23 AP22 AM26 AN25 AN26 AP25 AP23 "
            "AU26 AT26 AR25 AT24 AR24 AU22 AT22 AR22 AR23")),
        Subsignal("q", Pins(
            "AN28 AM29 AN29 AM31 AP28 AN31 AR27 AR29 AR30 "
            "AV29 AV28 AU29 AW26 AU28 AU27 AT29 AT27 AT31")),
        Subsignal("cq",    Pins("AT30")),
        Subsignal("cq_n",  Pins("AV26")),
        Subsignal("bws_n", Pins("AN24 AT25")),
        Subsignal("doff_n", Pins("AW25")),
        Subsignal("k_p",   Pins("AU23"), IOStandard("DIFF_HSTL_I")),
        Subsignal("k_n",   Pins("AU24"), IOStandard("DIFF_HSTL_I")),
        Subsignal("rps_n", Pins("BF24"), IOStandard("HSTL_I")),
        Subsignal("wps_n", Pins("AY23")),
        IOStandard("HSTL_I_DCI"),
    ),

    # RLDRAM3 18-bit
    ("rldram", 0,
        Subsignal("a", Pins("A20 F20 E18 H18 G18 H19 J19 F18 A19 H20 J20"), IOStandard("SSTL12")),
        Subsignal("ba", Pins("E19 A18 B20 G20"), IOStandard("SSTL12")),
        Subsignal("dq", Pins(
            "K16 L15 L20 L18 J16 L19 K18 M20 K19 "
            "N19 M16 M17 N20 P16 M15 P17 P20 P19"), IOStandard("SSTL12")),
        Subsignal("dm",      Pins("L16 N17"), IOStandard("SSTL12")),
        Subsignal("dk_n",    Pins("A21 C18"), IOStandard("DIFF_SSTL12")),
        Subsignal("dk_p",    Pins("B21 C19"), IOStandard("DIFF_SSTL12")),
        Subsignal("qk_n",    Pins("J17 M18"), IOStandard("DIFF_SSTL12")),
        Subsignal("qk_p",    Pins("K17 N18"), IOStandard("DIFF_SSTL12")),
        Subsignal("qvld",    Pins("J15"),     IOStandard("SSTL12")),
        Subsignal("ck_n",    Pins("D19"),     IOStandard("DIFF_SSTL12")),
        Subsignal("ck_p",    Pins("D20"),     IOStandard("DIFF_SSTL12")),
        Subsignal("we_n",    Pins("B18"),     IOStandard("SSTL12")),
        Subsignal("ref_n",   Pins("C20"),     IOStandard("SSTL12")),
        Subsignal("reset_n", Pins("E21"),     IOStandard("SSTL12")),
        Subsignal("cs_n",    Pins("F19"),     IOStandard("SSTL12")),
    ),

    # RLDRAM3 36-bit
    ("rldram", 1,
        Subsignal("a", Pins("D25 C24 D24 F23 E23 B22 C23 G21 F24 A23 B23"), IOStandard("SSTL12")),
        Subsignal("ba", Pins("C25 E24 B25 C22"), IOStandard("SSTL12")),
        Subsignal("dq", Pins(
            "C27 D29 A29 B27 B26 A28 C28 C29 B28 "
            "K29 J26 K28 N27 L28 K26 M27 K27 L29 "
            "H27 J27 G26 F29 G28 E27 E29 F26 F28 "
            "N29 N32 M30 N30 K31 M32 J32 J31 K32"), IOStandard("SSTL12")),
        Subsignal("dm",      Pins("E28 L30"), IOStandard("SSTL12")),
        Subsignal("dk_n",    Pins("G23 G22"), IOStandard("DIFF_SSTL12")),
        Subsignal("dk_p",    Pins("H23 H22"), IOStandard("DIFF_SSTL12")),
        Subsignal("qk_n",    Pins("D27 M28 H29 L31"), IOStandard("DIFF_SSTL12")),
        Subsignal("qk_p",    Pins("D26 N28 H28 M31"), IOStandard("DIFF_SSTL12")),
        Subsignal("qvld",    Pins("A26 G27"), IOStandard("SSTL12")),
        Subsignal("ck_n",    Pins("F25"),     IOStandard("DIFF_SSTL12")),
        Subsignal("ck_p",    Pins("G25"),     IOStandard("DIFF_SSTL12")),
        Subsignal("we_n",    Pins("A25"),     IOStandard("SSTL12")),
        Subsignal("ref_n",   Pins("A24"),     IOStandard("SSTL12")),
        Subsignal("reset_n", Pins("F21"),     IOStandard("SSTL12")),
        Subsignal("cs_n",    Pins("E22"),     IOStandard("SSTL12")),
    ),

    # System Controller GPIOs
    ("sysctlr_gpio", 0, Pins("AU18"), IOStandard("LVCMOS18")),
    ("sysctlr_gpio", 1, Pins("AM21"), IOStandard("LVCMOS18")),
    ("sysctlr_gpio", 2, Pins("AV18"), IOStandard("LVCMOS18")),

    # Fan Control
    ("fan", 0,
        Subsignal("pwm",  Pins("AT21"), IOStandard("LVCMOS18")),
        Subsignal("tach", Pins("AT19"), IOStandard("LVCMOS18")),
    ),

    # PMBus / Maxim Cable / PCIe Cable Reset
    ("pmbus_alert",     0, Pins("AU21"), IOStandard("LVCMOS18")),
    ("maxim_cable_b",   0, Pins("K24"),  IOStandard("LVCMOS12")),
    ("pcie_cperst_b",   0, Pins("AN16"), IOStandard("LVCMOS18")),
]

# Connectors ---------------------------------------------------------------------------------------

_connectors = [
    ("pmod", "L23 J22 J21 J25 K23 K21 L24 H25"), # LVCMOS12
]

# Platform -----------------------------------------------------------------------------------------

class Platform(XilinxUSPlatform):
    default_clk_name   = "clk125"
    default_clk_period = 1e9/125e6

    def __init__(self, toolchain="vivado"):
        XilinxUSPlatform.__init__(self, "xcvu190-flgc2104-2-e", _io, _connectors, toolchain=toolchain)

    def create_programmer(self):
        return VivadoProgrammer()

    def do_finalize(self, fragment):
        XilinxUSPlatform.do_finalize(self, fragment)
        self.add_period_constraint(self.lookup_request("clk300",      loose=True), 1e9/300e6)
        self.add_period_constraint(self.lookup_request("clk125",      loose=True), 1e9/125e6)
        self.add_period_constraint(self.lookup_request("fpga_emcclk", loose=True), 1e9/90e6)
