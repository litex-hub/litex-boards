#!/usr/bin/env python3

#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2026 Sahaj Sarup <sahajsarup@gmail.com>
# SPDX-License-Identifier: BSD-2-Clause
#
# openFPGAloader currently does not support erasing embFlash over GWU2X
# We need to first clear the flash using GOWIN's programmer and then
# flash with openFPGAloader.
#
# programmer_cli --cable "Gowin USB Cable(GWU2X)" --cable-index=0 --device GW1NSR-4C --run 7

from migen import *

from litex.gen import *

from litex_boards.platforms import lilygo_t_fpga

from litex.soc.cores.clock.gowin_gw1n import GW1NPLL
from litex.soc.integration.soc import *
from litex.soc.integration.soc_core import *
from litex.soc.integration.builder import *
from litex.soc.cores.led import LedChaser

# CRG ----------------------------------------------------------------------------------------------

class _CRG(LiteXModule):
    def __init__(self, platform, sys_clk_freq):
        self.rst    = Signal()
        self.cd_sys = ClockDomain()

        # # #

        # Clk / Rst.
        clk27 = platform.request("clk27")
        rst_n = platform.request("user_btn_n", 0)

        # PLL
        self.pll = pll = GW1NPLL(devicename=platform.devicename, device=platform.device)
        self.comb += pll.reset.eq(~rst_n | self.rst)
        pll.register_clkin(clk27, 27e6)
        pll.create_clkout(self.cd_sys, sys_clk_freq)

# BaseSoC ------------------------------------------------------------------------------------------

class BaseSoC(SoCCore):
    def __init__(self, toolchain="apicula", sys_clk_freq=27e6,
        serial_tx       = "28",
        serial_rx       = "27",
        serial_iostd    = "LVCMOS33",
        with_led_chaser = True,
        **kwargs):
        platform = lilygo_t_fpga.Platform(toolchain=toolchain,
            serial_tx    = serial_tx,
            serial_rx    = serial_rx,
            serial_iostd = serial_iostd)

        # CRG --------------------------------------------------------------------------------------
        self.crg = _CRG(platform, sys_clk_freq)

        # SoCCore ----------------------------------------------------------------------------------.
        kwargs["cpu_type"]             = "gowin_emcu"
        kwargs["cpu_variant"]          = "standard" # Only variant supported by the EMCU.
        kwargs["integrated_sram_size"] = 0 # SRAM is directly attached to CPU
        kwargs["integrated_rom_size"]  = 0 # boot flash directly attached to CPU
        SoCCore.__init__(self, platform, sys_clk_freq, ident="LiteX SoC on LilyGO T-FPGA", **kwargs)

        # EMCU memories ----------------------------------------------------------------------------
		# SRAM
        self.bus.add_region("sram", SoCRegion(
            origin = self.cpu.mem_map["sram"],
            size   = 16 * KILOBYTE,
        ))
        # ROM
        self.bus.add_region("rom", SoCRegion(
            origin = self.cpu.mem_map["rom"],
            size   = 32 * KILOBYTE,
            linker = True,
        ))

        # Leds -------------------------------------------------------------------------------------
        if with_led_chaser:
            self.leds = LedChaser(
                pads         = platform.request_all("user_led"),
                sys_clk_freq = sys_clk_freq)

# Build --------------------------------------------------------------------------------------------

def main():
    from litex.build.parser import LiteXArgumentParser
    parser = LiteXArgumentParser(platform=lilygo_t_fpga.Platform, description="LiteX SoC on LilyGO T-FPGA (Gowin EMCU).")
    parser.add_target_argument("--sys-clk-freq",   default=27e6, type=float, help="System clock frequency.")
    parser.add_target_argument("--serial-tx-pin",  default="28",             help="FPGA pin for the UART TX (default: P5 FPGA_IOR17A).")
    parser.add_target_argument("--serial-rx-pin",  default="27",             help="FPGA pin for the UART RX (default: P5 FPGA_IOR17B).")
    parser.add_target_argument("--serial-iostd",   default="LVCMOS33",       help="UART IO standard, must match the bank rail (Bank 2 is 2.5V with the stock ESP32 firmware).")
    parser.add_target_argument("--flash",         action="store_true",      help="Flash bitstream and BIOS (--mcufw) into the internal flash.")
    parser.add_target_argument("--prog-freq",      default=500000, type=int, help="openFPGALoader JTAG frequency (Hz).")
    parser.set_defaults(toolchain="apicula")
    args = parser.parse_args()

    soc = BaseSoC(
        toolchain    = args.toolchain,
        sys_clk_freq = args.sys_clk_freq,
        serial_tx    = args.serial_tx_pin,
        serial_rx    = args.serial_rx_pin,
        serial_iostd = args.serial_iostd,
        **parser.soc_argdict
    )

    builder = Builder(soc, **parser.builder_argdict)
    if args.build:
        builder.build(**parser.toolchain_argdict)

    if args.load:
        prog = soc.platform.create_programmer(freq=args.prog_freq)
        prog.load_bitstream(builder.get_bitstream_filename(mode="sram"))

    if args.flash:
        prog = soc.platform.create_programmer(freq=args.prog_freq)
        prog.flash(
            address   = 0,
            data_file = builder.get_bitstream_filename(mode="flash", ext=".fs"),
            mcufw     = builder.get_bios_filename(),
            verbose   = True,
        )

if __name__ == "__main__":
    main()
