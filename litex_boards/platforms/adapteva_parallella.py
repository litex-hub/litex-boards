# SPDX-License-Identifier: BSD-2-Clause

from litex.build.generic_platform import IOStandard, Misc, Pins, Subsignal
from litex.build.xilinx import XilinxPlatform
from litex.build.xilinx.programmer import VivadoProgrammer

# Adapteva Parallella-I reference design, parallella-hw at a6bcdf844c56366525bef73d3355c75bba19e3f5:
# archive/constraints/parallella_z70x0_loc.xdc and parallella_z7020_loc.xdc
# archive/fpga/src/elink/hdl/{erx_io,etx_io,eclocks}.v (I/O standards and termination)

_io = [
    ("hdmi", 0,
        # The transmitter uses HDMI_D[8:23], in ascending bit order.
        Subsignal("data",  Pins("Y18 W18 V18 V15 R18 P18 Y19 W19 W15 T19 R19 P19 W20 V20 U20 T20")),
        Subsignal("clk",   Pins("R17")),
        Subsignal("vsync", Pins("V17")),
        Subsignal("hsync", Pins("T17")),
        Subsignal("de",    Pins("Y17")),
        Subsignal("spdif", Pins("Y16")),
        Subsignal("int_n", Pins("P20")),
        IOStandard("LVCMOS25"),
    ),
    ("ps_i2c", 0,
        Subsignal("scl", Pins("N18")),
        Subsignal("sda", Pins("N17")),
        IOStandard("LVCMOS25"),
    ),
    ("turbo_mode", 0, Pins("R16"), IOStandard("LVCMOS25")),
    ("prog_io", 0, Pins("N20"), IOStandard("LVCMOS25")),
    ("epiphany_reset_n", 0, Pins("G14"), IOStandard("LVCMOS25"), Misc("DRIVE=4")),

    # Signal direction is relative to the FPGA. The RXI_CCLK nets carry the
    # FPGA-generated Epiphany reference clock.
    ("epiphany_clk", 0,
        Subsignal("p", Pins("H16")),
        Subsignal("n", Pins("H17")),
        IOStandard("LVDS_25"),
    ),
    # TX and RX are named from the FPGA, as in the vendor block design.
    ("elink_tx", 0,
        Subsignal("clk_p",   Pins("F16")),
        Subsignal("clk_n",   Pins("F17")),
        Subsignal("data_p",  Pins("B19 C20 D19 E18 E17 F19 G17 G19")),
        Subsignal("data_n",  Pins("A20 B20 D20 E19 D18 F20 G18 G20")),
        Subsignal("frame_p", Pins("H15")),
        Subsignal("frame_n", Pins("G15")),
        IOStandard("LVDS_25"),
    ),
    ("elink_rx", 0,
        Subsignal("clk_p",   Pins("K17")),
        Subsignal("clk_n",   Pins("K18")),
        Subsignal("data_p",  Pins("K19 L14 L16 M14 L19 M19 M17 N15")),
        Subsignal("data_n",  Pins("J19 L15 L17 M15 L20 M20 M18 N16")),
        Subsignal("frame_p", Pins("J20")),
        Subsignal("frame_n", Pins("H20")),
        IOStandard("LVDS_25"),
        Misc("DIFF_TERM=TRUE"),
    ),
    ("elink_tx_rd_wait", 0, Pins("J15"), IOStandard("LVCMOS25")),
    ("elink_tx_wr_wait", 0,
        Subsignal("p", Pins("J18")),
        Subsignal("n", Pins("H18")),
        IOStandard("LVDS_25"),
        Misc("DIFF_TERM=TRUE"),
    ),
    ("elink_rx_wait", 0,
        Subsignal("rd_p", Pins("K14")),
        Subsignal("rd_n", Pins("J14")),
        Subsignal("wr_p", Pins("K16")),
        Subsignal("wr_n", Pins("J16")),
        IOStandard("LVDS_25"),
    ),

    # Dedicated PS7 pins are assigned by the PS7 IP, with DDR and MIO
    # initialized by the board's existing bootloader.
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

# Expansion GPIO. Select an electrical standard in the design based on the
# connected hardware. P/N follow Adapteva's numbering.
_gpio = [
    ("T16", "U17"), ("V16", "W16"), ("P15", "P16"), ("U18", "U19"),
    ("P14", "R14"), ("T14", "T15"), ("U14", "U15"), ("W14", "Y14"),
    ("U13", "V13"), ("V12", "W13"), ("T12", "U12"), ("T11", "T10"),
    ("Y12", "Y13"), ("W11", "Y11"), ("V11", "V10"), ("T9",  "U10"),
    ("W10", "W9"),  ("U9",  "U8"),  ("V8",  "W8"),  ("Y9",  "Y8"),
    ("Y7",  "Y6"),  ("U7",  "V7"),  ("V6",  "W6"),  ("T5",  "U5"),
]


class Platform(XilinxPlatform):
    device_family = "7series"

    def __init__(self, variant="z7010", toolchain="vivado"):
        devices = {"z7010": "xc7z010clg400-1", "z7020": "xc7z020clg400-1"}
        if variant not in devices:
            raise ValueError(f"Unsupported Parallella variant: {variant}")
        gpio = _gpio[:12] if variant == "z7010" else _gpio
        connectors = [("gpio", {f"{polarity}{i}": pin
                                for i, pair in enumerate(gpio)
                                for polarity, pin in zip(("p", "n"), pair)})]
        XilinxPlatform.__init__(self, devices[variant], _io, connectors, toolchain=toolchain)

    def create_programmer(self):
        return VivadoProgrammer()
