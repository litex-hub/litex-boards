#!/usr/bin/env python3

#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2026 Jerry Liu
# SPDX-License-Identifier: BSD-2-Clause

# With the hard-core CPU (--cpu-type zynq7000) the PS7's AXI GP0 master is the LiteX peripheral bus, the
# LiteX BIOS runs on the ARM Cortex-A9, and the system clock is the PS FCLK0 (50 MHz default). The BIOS
# console is PS UART0, routed through EMIO to the DATA3 header pins 19/20 (V20/U19, see the platform).
#
# Program the PS + PL and start the BIOS over JTAG (the board's on-board FT232H) with xsdb:
#
#     connect
#     targets -set -filter {name =~ "APU"}
#     rst -system
#     after 500
#     targets -set -filter {name =~ "ARM*#0"}
#     stop
#     source build/ebaz4203/gateware/ebaz4203.gen/sources_1/ip/Zynq/ps7_init.tcl
#     ps7_init
#     ps7_post_config
#     fpga build/ebaz4203/gateware/ebaz4203.bit
#     dow build/ebaz4203/software/bios/bios.elf
#     con
#
# A JTAG session arms the A9 reset vector catch, so a later board reset can look silent/dead; the stock
# NAND firmware is untouched and a full power-off restores it.

from migen import *

from litex.gen import *

from litex_boards.platforms import ebaz4203

from litex.soc.cores.clock import *
from litex.soc.integration.soc import *
from litex.soc.integration.soc import SoCRegion
from litex.soc.integration.builder import *
from litex.soc.cores.led import LedChaser

# CRG ----------------------------------------------------------------------------------------------

class _CRG(LiteXModule):
    def __init__(self, platform, sys_clk_freq, use_ps7_clk=False):
        self.rst    = Signal()
        self.cd_sys = ClockDomain()

        # # #

        if use_ps7_clk:
            # Use the PS7's FCLK0 as the system clock.
            self.comb += ClockSignal("sys").eq(ClockSignal("ps7"))
            self.comb += ResetSignal("sys").eq(ResetSignal("ps7") | self.rst)
        else:
            # The EBAZ4203 has no PL-side oscillator (the 33.333 MHz crystal only feeds the PS), so use
            # the STARTUPE2 configuration clock (CFGMCLK, ~100 MHz) as the system clock.
            cfgmclk = Signal()
            self.specials += Instance("STARTUPE2",
                i_CLK       = 0,
                i_GSR       = 0,
                i_GTS       = 0,
                i_KEYCLEARB = 1,
                i_PACK      = 0,
                i_USRCCLKO  = 0,
                i_USRCCLKTS = 1,
                i_USRDONEO  = 1,
                i_USRDONETS = 1,
                o_CFGMCLK   = cfgmclk,
            )
            self.specials += Instance("BUFG",
                i_I = cfgmclk,
                o_O = self.cd_sys.clk,
            )
            self.comb += self.cd_sys.rst.eq(self.rst)

# BaseSoC ------------------------------------------------------------------------------------------

class BaseSoC(SoCCore):
    def __init__(self, sys_clk_freq=50e6, with_led_chaser=True, **kwargs):
        platform = ebaz4203.Platform()

        # CRG --------------------------------------------------------------------------------------
        use_ps7_clk = (kwargs.get("cpu_type", None) == "zynq7000")
        self.crg = _CRG(platform, sys_clk_freq, use_ps7_clk)

        # SoCCore ----------------------------------------------------------------------------------
        if kwargs.get("cpu_type", None) == "zynq7000":
            kwargs["integrated_sram_size"] = 0
            kwargs["with_uart"]            = False  # Console uses the PS UART0 (see below).
        SoCCore.__init__(self, platform, sys_clk_freq, ident="LiteX SoC on EBAZ4203", **kwargs)

        # Zynq7000 Integration ---------------------------------------------------------------------
        if kwargs.get("cpu_type", None) == "zynq7000":
            self.cpu.set_ps7(name="Zynq", config={
                **platform.ps7_config,
                "PCW_FPGA0_PERIPHERAL_FREQMHZ" : sys_clk_freq / 1e6,
                "PCW_M_AXI_GP0_FREQMHZ"        : sys_clk_freq / 1e6,
            })

            # PS BIOS console: route PS UART0 through EMIO to the DATA3 header (V20/U19) and drive it with
            # the libxil xuartps driver (STDOUT_BASEADDRESS = PS UART0 base address).
            self.cpu.add_uart(0, platform.request("serial"))
            self.cpu.set_libxil({
                "STDOUT_BASEADDRESS"            : "0xE0000000",
                "XPAR_PS7_DDR_0_S_AXI_BASEADDR" : "0x00100000",
                "XPAR_PS7_DDR_0_S_AXI_HIGHADDR" : "0x3FFFFFFF",
            })

            # BIOS / software in the PS DDR3.
            self.bus.add_region("sram", SoCRegion(
                origin = self.cpu.mem_map["sram"],
                size   = 512 * MEGABYTE - self.cpu.mem_map["sram"])
            )
            self.bus.add_region("rom", SoCRegion(
                origin = self.cpu.mem_map["rom"],
                size   = 256 * MEGABYTE // 8,
                linker = True)
            )
            self.constants["CONFIG_CLOCK_FREQUENCY"] = 666666687

        # Leds -------------------------------------------------------------------------------------
        if with_led_chaser:
            self.leds = LedChaser(
                pads         = platform.request_all("user_led"),
                sys_clk_freq = sys_clk_freq,
                polarity     = 1)  # Leds are active low.

# Build --------------------------------------------------------------------------------------------

def main():
    from litex.build.parser import LiteXArgumentParser
    parser = LiteXArgumentParser(platform=ebaz4203.Platform, description="LiteX SoC on EBAZ4203.")
    parser.add_target_argument("--sys-clk-freq",        default=50e6, type=float, help="System clock frequency.")
    args = parser.parse_args()

    soc = BaseSoC(
        sys_clk_freq = args.sys_clk_freq,
        **parser.soc_argdict
    )
    builder = Builder(soc, **parser.builder_argdict)
    if args.build:
        builder.build(**parser.toolchain_argdict)

    if args.load:
        if args.cpu_type == "zynq7000":
            # A hard-core boot needs ps7_init + BIOS on the ARM, not just a PL load: print the xsdb steps.
            gateware = builder.gateware_dir
            print("Boot the BIOS on the hard-core with xsdb (attach the DATA3-19/20 serial first):")
            print("  connect")
            print("  targets -set -filter {name =~ \"APU\"}")
            print("  rst -system; after 500")
            print("  targets -set -filter {name =~ \"ARM*#0\"}; stop")
            print(f"  source {gateware}/ebaz4203.gen/sources_1/ip/Zynq/ps7_init.tcl")
            print("  ps7_init; ps7_post_config")
            print(f"  fpga {builder.get_bitstream_filename(mode='sram')}")
            print(f"  dow {builder.software_dir}/bios/bios.elf")
            print("  con")
        else:
            prog = soc.platform.create_programmer()
            prog.load_bitstream(builder.get_bitstream_filename(mode="sram"), device=1)

if __name__ == "__main__":
    main()
