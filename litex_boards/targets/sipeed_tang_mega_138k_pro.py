#!/usr/bin/env python3

#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2022-2023 Icenowy Zheng <uwu@icenowy.me>
# Copyright (c) 2022-2024 Florent Kermarrec <florent@enjoy-digital.fr>
# Copyright (c) 2023-2024 Gwenhael Goavec-Merou <gwenhael@enjoy-digital.fr>
# SPDX-License-Identifier: BSD-2-Clause

from migen import *
from migen.genlib.cdc import MultiReg
from migen.genlib.resetsync import AsyncResetSynchronizer

from litex.gen import *

from litex.soc.cores.clock.gowin_gw5a import GW5APLL
from litex.soc.integration.soc import *
from litex.soc.integration.builder import *
from litex.soc.cores.led import LedChaser, WS2812
from litex.soc.cores.gpio import GPIOIn
from litex.soc.cores.pwm import PWM
from litex.soc.cores.video import *

from liteeth.phy.gw5rgmii import LiteEthPHYRGMII

from litepcie.phy.gw5apciephy import GW5APCIEPHY

from litedram.modules import AS4C32M16, H5TQ4G63EFR, W9825G6KH6
from litedram.phy import GENSDRPHY, HalfRateGENSDRPHY
from litedram.phy import GW5DDRPHY
from litex.build.io import DDROutput

from litex_boards.platforms import sipeed_tang_mega_138k_pro

# CRG ----------------------------------------------------------------------------------------------

class _CRG(LiteXModule):
    def __init__(self, platform, sys_clk_freq, cpu_clk_freq=0,
        with_sdram     = False, sdram_rate="1:2",
        with_ddr3      = False, ddr3_rate="1:2",
        with_video_pll = False,
        with_lcd_pll   = False,
        with_pcie      = False,
        ):
        self.rst    = Signal()
        self.cd_sys = ClockDomain()
        if cpu_clk_freq:
            self.cd_cpu = ClockDomain()
        self.cd_por = ClockDomain()
        if with_sdram:
            if sdram_rate == "1:2":
                self.cd_sys2x    = ClockDomain()
                self.cd_sys2x_ps = ClockDomain()
            else:
                self.cd_sys_ps = ClockDomain()

        if with_ddr3:
            self.cd_init = ClockDomain()

            ddr3_nphases = int(ddr3_rate[-1])
            cd_ddr       = ClockDomain(f"sys{ddr3_nphases}x")
            cd_ddr_i     = ClockDomain(f"sys{ddr3_nphases}x_i")
            setattr(self, f"cd_sys{ddr3_nphases}x",   cd_ddr)
            setattr(self, f"cd_sys{ddr3_nphases}x_i", cd_ddr_i)

            self.stop  = Signal()
            self.reset = Signal()

        if with_pcie:
            self.cd_crg_pcie = ClockDomain()

        # Clk
        clk50 = platform.request("clk50")

        # Power on reset
        por_count = Signal(16, reset=2**16-1)
        por_done  = Signal()
        self.comb += self.cd_por.clk.eq(clk50)
        self.comb += por_done.eq(por_count == 0)
        # SoC reset request (rst: sys pulse, toggle to por): restart the power-on reset, the PLLs are
        # held in reset as after power-up (a sys pulse is too short for the GW5A PLLs).
        rst_toggle = Signal(reset_less=True)
        rst_por    = Signal()
        rst_por_d  = Signal()
        self.sync += If(self.rst, rst_toggle.eq(~rst_toggle))
        self.specials += MultiReg(rst_toggle, rst_por, "por")
        self.sync.por += [
            rst_por_d.eq(rst_por),
            If(rst_por != rst_por_d,
                por_count.eq(2**16-1),
            ).Elif(~por_done,
                por_count.eq(por_count - 1),
            ),
        ]

        # PLL
        self.pll = pll = GW5APLL(devicename=platform.devicename, device=platform.device, name="PLL")
        # GW5AST-138 PLL limits (Gowin UG306, section 2.3).
        pll.vco_freq_range = (650e6, 1300e6)
        # Note: the SoM reset button (rst, U4) is not used: it resets the FPGA itself, and U4 doesn't
        # read reliably next to the DDR3 IOs (bank 7), which held the PLL in reset.
        self.comb += pll.reset.eq(~por_done)
        pll.register_clkin(clk50, 50e6)
        if with_ddr3:
            # Keep the system and DDR clocks phase-aligned across the PHY stop/reset sequence.
            pll.create_clkout(cd_ddr_i, ddr3_nphases*sys_clk_freq)
        else:
            pll.create_clkout(self.cd_sys, sys_clk_freq)
        if cpu_clk_freq:
            pll.create_clkout(self.cd_cpu, cpu_clk_freq, with_reset=False)
        platform.toolchain.additional_cst_commands.append("INS_LOC \"PLL\" PLL_R[0]") # Magic incantation for Gowin-AE350 CPU :)

        # SDRAM clock
        if with_sdram:
            if sdram_rate == "1:2":
                pll.create_clkout(self.cd_sys2x,    2*sys_clk_freq)
                pll.create_clkout(self.cd_sys2x_ps, 2*sys_clk_freq, phase=180)
                sdram_clk = ClockSignal("sys2x_ps")
            else:
                pll.create_clkout(self.cd_sys_ps, sys_clk_freq, phase=90)
                sdram_clk = ClockSignal("sys_ps")
            self.specials += DDROutput(1, 0, platform.request("sdram_clock"), sdram_clk)

        # DDR3 clock
        if with_ddr3:
            self.specials += [
                Instance("DHCE",
                    i_CLKIN  = cd_ddr_i.clk,
                    i_CEN    = self.stop,
                    o_CLKOUT = cd_ddr.clk
                ),
                Instance("CLKDIV",
                    p_DIV_MODE = str(ddr3_nphases),
                    i_CALIB    = 0,
                    i_HCLKIN   = cd_ddr.clk,
                    i_RESETN   = ~self.reset,
                    o_CLKOUT   = self.cd_sys.clk
                ),
                AsyncResetSynchronizer(self.cd_sys, ~pll.locked | self.reset),
            ]
            # Init clock domain
            self.comb += self.cd_init.clk.eq(clk50)
            self.comb += self.cd_init.rst.eq(pll.reset)

        if with_video_pll:
            self.cd_hdmi   = ClockDomain()
            self.cd_hdmi5x = ClockDomain()
            pll.create_clkout(self.cd_hdmi5x, 125e6, margin=1e-3)
            self.specials += Instance("CLKDIV",
                p_DIV_MODE = "5",
                i_HCLKIN   = self.cd_hdmi5x.clk,
                i_RESETN   = 1, # Disable reset signal.
                i_CALIB    = 0, # No calibration.
                o_CLKOUT   = self.cd_hdmi.clk
            )
        if with_lcd_pll:
            # 800x480 RGB LCD pixel clock (same VCO as DDR3 sys2x and HDMI 125MHz).
            self.cd_lcd = ClockDomain()
            pll.create_clkout(self.cd_lcd, 100e6/3, margin=1e-3)
        if with_pcie:
            pll.create_clkout(self.cd_crg_pcie, 125e6, with_reset=False)

        if with_ddr3:
            # Preserve the PLL/CLKDIV relationship for timing analysis.
            config  = pll.compute_config()
            ddr_clk = pll.clkouts[0].clk
            platform.add_generated_clock_constraint(ddr_clk, clk50,
                multiply_by = config["fdiv"]*config["mdiv"],
                divide_by   = config["idiv"]*config["odiv0"])
            platform.add_generated_clock_constraint(self.cd_sys.clk, ddr_clk,
                divide_by = ddr3_nphases)

# BaseSoC ------------------------------------------------------------------------------------------

class BaseSoC(SoCCore):
    def __init__(self, sys_clk_freq=50e6,
        with_ethernet       = True,
        with_etherbone      = False,
        eth_phy             = "rgmii",
        eth_sfp             = 0,
        eth_ip              = "192.168.1.50",
        remote_ip           = "",
        eth_dynamic_ip      = False,
        with_video_terminal = False,
        with_hdmi_out_terminal  = False,
        with_hdmi_out_colorbars = False,
        with_lcd_terminal   = False,
        with_lcd_colorbars  = False,
        with_ddr3           = True,
        ddr3_rate           = "1:2",
        with_sdram          = False,
        sdram_model         = "sipeed",
        sdram_rate          = "1:2",
        with_pcie           = False,
        with_led_chaser     = True,
        with_rgb_led        = False,
        with_fan_pwm        = True,
        with_buttons        = True,
        dock                = "standard",
        with_ae350_jtag     = False,
        with_ae350_leds     = False,
        with_ae350_buttons  = False,
        with_ae350_uart2    = False,
        with_spi_flash      = False,
        spi_flash_offset    = 0x000000,
        spi_flash_size      = 0xa00000,
        rom_boot_address    = None,
        **kwargs):
        assert ddr3_rate in ("1:2", "1:4")
        ddr3_nphases = int(ddr3_rate[-1])

        platform = sipeed_tang_mega_138k_pro.Platform(dock=dock, toolchain="gowin")
        if dock is None:
            with_buttons = False # Buttons/Fan are on the dock.
            with_fan_pwm = False

        ae350_gpio_pads = {}

        # Memory configuration ---------------------------------------------------------------------
        integrated_main_ram_size = kwargs.get("integrated_main_ram_size", 0)

        with_ddr3  = with_ddr3 and not (with_sdram or integrated_main_ram_size)
        with_sdram = with_sdram and not integrated_main_ram_size

        assert not with_sdram or (sdram_model in ["sipeed", "mister"])

        if with_sdram:
            platform.add_extension({
                "sipeed": sipeed_tang_mega_138k_pro.sipeedSDRAM(),
                "mister": sipeed_tang_mega_138k_pro.misterSDRAM()}[sdram_model]
            )

        # CRG --------------------------------------------------------------------------------------
        cpu_clk_freq = int(800e6) if kwargs["cpu_type"] == "gowin_ae350" else 0
        self.crg = _CRG(platform, sys_clk_freq, cpu_clk_freq,
            with_sdram     = with_sdram,
            with_ddr3      = with_ddr3,
            ddr3_rate      = ddr3_rate,
            with_video_pll = with_video_terminal or with_hdmi_out_terminal or with_hdmi_out_colorbars,
            with_lcd_pll   = with_lcd_terminal or with_lcd_colorbars,
            with_pcie      = with_pcie,
        )
        # SoCCore ----------------------------------------------------------------------------------
        if with_ae350_uart2 and kwargs.get("uart_name", "serial") == "serial":
            kwargs["uart_name"] = "stub" # LiteX UART stays, but the serial pads go to the AE350 UART2.
        SoCCore.__init__(self, platform, sys_clk_freq, ident="LiteX SoC on Tang Mega 138K Pro", **kwargs)
        if cpu_clk_freq:
            self.add_config("CPU_CLK_FREQ", cpu_clk_freq)
        if rom_boot_address is not None:
            self.add_constant("ROM_BOOT_ADDRESS", rom_boot_address)

        # SPI Flash --------------------------------------------------------------------------------
        if with_spi_flash:
            from litespi import LiteSPI, LiteSPIPHY
            from litespi.opcodes import SpiNorFlashOpCodes as Codes
            from litespi.modules import W25Q128JV

            pads = platform.request("spiflash")
            self.comb += [pads.wp_n.eq(1), pads.hold_n.eq(1)]
            phy = LiteSPIPHY(pads, W25Q128JV(Codes.READ_1_1_1), device=platform.device, default_divisor=2, rate="1:1")
            self.spiflash = LiteSPI(phy, mmap_endianness=self.cpu.endianness, with_master=False)
            self.spiflash.add_module(name="phy", module=phy)
            self.add_constant("SPIFLASH_MODULE_NAME", "W25Q128JV")
            # XIP: map the CPU ROM window to the firmware offset in flash. With an integrated ROM
            # (BIOS) at the CPU reset address, the flash window follows it, on the next boundary
            # its size allows (bus regions are aligned on their size).
            spi_flash_origin = self.cpu.mem_map["rom"]
            if self.integrated_rom_size:
                align = 1 << (spi_flash_size - 1).bit_length()
                spi_flash_origin = (self.bus.regions["rom"].origin + self.bus.regions["rom"].size_pow2 + align - 1) // align * align
            self.bus.add_slave(name="spiflash", slave=self.spiflash.bus,
                region=SoCRegion(origin=spi_flash_origin, size=spi_flash_size, mode="rx", cached=True),
                dst_region=SoCRegion(origin=spi_flash_offset, size=spi_flash_size))
            # Add ROM linker region over the mapped flash window.
            if not self.integrated_rom_size:
                self.bus.add_region("rom", SoCRegion(
                    origin = self.bus.regions["spiflash"].origin,
                    size   = spi_flash_size,
                    mode   = "rx",
                    linker = True)
                )

        # DDR3 SDRAM -------------------------------------------------------------------------------
        if with_ddr3:
            # At CK <= 125 MHz, use DDR3 DLL-off mode (CL6/CWL6, no ODT).
            self.ddrphy = GW5DDRPHY(
                pads         = platform.request("ddram"),
                sys_clk_freq = sys_clk_freq,
                dll_off      = (ddr3_nphases*sys_clk_freq <= 125e6),
                nphases      = ddr3_nphases,
            )
            self.ddrphy.settings.rtt_nom = "disabled"
            self.comb += self.crg.stop.eq(self.ddrphy.init.stop)
            self.comb += self.crg.reset.eq(self.ddrphy.init.reset)
            self.add_sdram("sdram",
                phy           = self.ddrphy,
                module        = H5TQ4G63EFR(sys_clk_freq, ddr3_rate),
                l2_cache_size = kwargs.get("l2_size", 8192)
            )

        # Video ------------------------------------------------------------------------------------
        if with_video_terminal:
            hdmi_pads = platform.request("hdmi_in") # yes DVI_RX because DVI_TX seems not working
            self.comb += hdmi_pads.hdp.eq(1)
            self.videophy = VideoGowinHDMIPHY(hdmi_pads, clock_domain="hdmi")
            #self.add_video_colorbars(phy=self.videophy, timings="640x480@60Hz", clock_domain="hdmi")
            self.add_video_terminal(phy=self.videophy, timings="640x480@75Hz", clock_domain="hdmi")

        # HDMI Out ---------------------------------------------------------------------------------
        if with_hdmi_out_terminal or with_hdmi_out_colorbars:
            hdmi_out_pads = platform.request("hdmi_out")
            self.comb += hdmi_out_pads.hdp.eq(1)
            self.hdmi_out_phy = VideoGowinHDMIPHY(hdmi_out_pads, clock_domain="hdmi")
            if with_hdmi_out_terminal:
                self.add_video_terminal(phy=self.hdmi_out_phy, timings="640x480@60Hz", clock_domain="hdmi")
            if with_hdmi_out_colorbars:
                self.add_video_colorbars(phy=self.hdmi_out_phy, timings="640x480@60Hz", clock_domain="hdmi")

        # LCD (800x480 RGB LCD on the Dock's LCD connector) ----------------------------------------
        if with_lcd_terminal or with_lcd_colorbars:
            lcd_timings = ("800x480@52Hz", {
                "pix_clk"       : 100e6/3,
                "h_active"      : 800,
                "h_blanking"    : 392,
                "h_sync_offset" : 210,
                "h_sync_width"  : 20,
                "v_active"      : 480,
                "v_blanking"    : 53,
                "v_sync_offset" : 22,
                "v_sync_width"  : 10,
            })
            # DE mode: the panel only uses DE, HS/VS are not driven.
            self.lcdphy = VideoLCDPHY(platform.request("lcd"), clock_domain="lcd", with_sync=False)
            if with_lcd_terminal:
                self.add_video_terminal(name="lcd_terminal", phy=self.lcdphy, timings=lcd_timings, clock_domain="lcd")
            if with_lcd_colorbars:
                self.add_video_colorbars(name="lcd_colorbars", phy=self.lcdphy, timings=lcd_timings, clock_domain="lcd")

        # Same mapping as the Gowin ae350_demo reference design: GPIO[2:0] = LED1..3, GPIO[5:3] = S0..S2.
        if with_ae350_leds:
            ae350_gpio_pads.update({i: platform.request("led_n", i + 1) for i in range(0, 3)})

        if with_ae350_buttons:
            ae350_gpio_pads.update({3 + i: platform.request("btn_n", i) for i in range(0, 3)})

        if ae350_gpio_pads:
            self.cpu.connect_gpio(ae350_gpio_pads)

        # Leds -------------------------------------------------------------------------------------
        if with_led_chaser:
            self.leds = LedChaser(
                pads         = platform.request_remaining("led_n"), # Whatever the AE350 GPIO did not take.
                sys_clk_freq = sys_clk_freq,
                polarity     = 1, # Active low.
            )

        # Buttons ---------------------------------------------------------------------------------
        if with_buttons:
            # Active low: invert so that a set bit means pressed. Whatever the AE350 GPIO did not take.
            self.buttons = GPIOIn(~Cat(platform.request_remaining("btn_n")))

        # WS2812 -----------------------------------------------------------------------------------
        if with_rgb_led:
            self.ws2812 = WS2812(platform.request("led_ws2812"), nleds=1, sys_clk_freq=sys_clk_freq)
            self.bus.add_slave(name="ws2812", slave=self.ws2812.bus, region=SoCRegion(
                origin = 0x2000_0000,
                size   = 4,
            ))

        # Fan --------------------------------------------------------------------------------------
        if with_fan_pwm:
            self.fan = PWM(
                pwm            = platform.request("fan").pwm,
                with_csr       = True,
                default_enable = 1,
                default_width  = 1000,
                default_period = 2000,
            )

        # Ethernet / Etherbone ---------------------------------------------------------------------
        if with_ethernet or with_etherbone:
            if eth_phy == "rgmii":
                self.ethphy = LiteEthPHYRGMII(
                    clock_pads = self.platform.request("eth_clocks"),
                    pads       = self.platform.request("eth"),
                    tx_delay   = 2e-9,
                    rx_delay   = 2e-9)
                clk50_half = Signal()
                self.specials += Instance("CLKDIV",
                    p_DIV_MODE = "2",
                    i_HCLKIN   = platform.lookup_request("clk50"),
                    i_RESETN   = 1,
                    i_CALIB    = 0,
                    o_CLKOUT   = clk50_half)
                self.specials += DDROutput(1, 0, platform.request("ephy_clk"), clk50_half)
            elif eth_phy == "1000basex":
                if with_pcie:
                    raise ValueError("1000BASE-X and PCIe require a combined SerDes configuration.")
                from liteeth.phy.gw5_1000basex import GW5_1000BASEX
                sfp_pads = platform.request("sfp", eth_sfp)
                self.comb += sfp_pads.tx_disable.eq(0)
                self.ethphy = GW5_1000BASEX(platform, lane=eth_sfp)
            elif eth_phy == "10gbaser":
                if with_pcie:
                    raise ValueError("10GBASE-R and PCIe require a combined SerDes configuration.")
                from liteeth.phy import GW5_10G_BASER
                sfp_pads = platform.request("sfp", eth_sfp)
                self.comb += sfp_pads.tx_disable.eq(0)
                self.ethphy = GW5_10G_BASER(platform, lane=eth_sfp)
            else:
                raise ValueError(f"Unsupported Ethernet PHY: {eth_phy}")
            if with_etherbone:
                self.add_etherbone(phy=self.ethphy, ip_address=eth_ip, with_ethmac=with_ethernet, data_width=32)
            if with_ethernet:
                self.add_ethernet(phy=self.ethphy, dynamic_ip=eth_dynamic_ip, local_ip=eth_ip, remote_ip=remote_ip, data_width=32)

        # SDR SDRAM --------------------------------------------------------------------------------
        if with_sdram:
            module_cls = {
                "sipeed": W9825G6KH6,
                "mister": AS4C32M16}[sdram_model]
            if sdram_rate == "1:2":
                sdrphy_cls = HalfRateGENSDRPHY
            else:
                sdrphy_cls = GENSDRPHY
            self.sdrphy = sdrphy_cls(platform.request("sdram"), sys_clk_freq)
            self.add_sdram("sdram",
                phy           = self.sdrphy,
                module        = module_cls(sys_clk_freq, sdram_rate),
                l2_cache_size = kwargs.get("l2_size", 8192)
            )

        # PCIe -------------------------------------------------------------------------------------
        if with_pcie:
            self.pcie_phy = GW5APCIEPHY(platform, platform.request("pcie"), nlanes=4, cd="sys")
            self.add_pcie(phy=self.pcie_phy, ndmas=1, data_width=256)

        # AE350 JTAG -------------------------------------------------------------------------------
        if with_ae350_jtag:
            if with_sdram:
                raise ValueError("AE350 JTAG and SDR SDRAM share pins on J23 and cannot be enabled together.")
            self.cpu.connect_jtag(platform.request("ae350_jtag"))

        # AE350 UART2
        if with_ae350_uart2:
            self.cpu.connect_uart(2, platform.request("serial"))

# Build --------------------------------------------------------------------------------------------

def main():
    from litex.build.parser import LiteXArgumentParser
    parser = LiteXArgumentParser(platform=sipeed_tang_mega_138k_pro.Platform, description="LiteX SoC on Tang Mega 138K Pro.")
    parser.add_target_argument("--flash",               action="store_true",      help="Flash bitstream.")
    parser.add_target_argument("--prog-kit",            default="openfpgaloader", help="Programmer select from Gowin/openFPGALoader.")
    parser.add_target_argument("--sys-clk-freq",        default=50e6, type=float, help="System clock frequency.")
    parser.add_target_argument("--dock",                default="standard",       choices=[*sipeed_tang_mega_138k_pro.docks, "none"], help="Dock (standard or none for SoM only).")
    parser.add_target_argument("--with-sdram",          action="store_true",      help="Use the optional SDRAM module instead of DDR3.")
    parser.add_target_argument("--sdram-model",         default="sipeed",
        choices=[
            "sipeed",
            "mister"
    ], help="SDRAM module model.")
    parser.add_target_argument("--without-ddr3",        action="store_true",      help="Disable DDR3 SDRAM.")
    parser.add_target_argument("--ddr3-rate",           default="1:2", choices=["1:2", "1:4"],
        help="DDR3 PHY clock ratio. For 1:4, use --sys-clk-freq=25e6 (DLL-off) or 100e6 (DLL-on).")
    parser.add_target_argument("--with-video-terminal", action="store_true",     help="Enable Video Terminal (HDMI).")
    parser.add_target_argument("--with-hdmi-out-terminal",  action="store_true", help="Enable HDMI Out Video Terminal.")
    parser.add_target_argument("--with-hdmi-out-colorbars", action="store_true", help="Enable HDMI Out Video Colorbars.")
    parser.add_target_argument("--with-lcd-terminal",   action="store_true",     help="Enable Video Terminal (LCD).")
    parser.add_target_argument("--with-lcd-colorbars",  action="store_true",     help="Enable Video Colorbars (LCD).")
    ethopts = parser.target_group.add_mutually_exclusive_group()
    ethopts.add_argument("--with-ethernet",  action="store_true", help="Enable Ethernet support.")
    ethopts.add_argument("--with-etherbone", action="store_true", help="Enable Etherbone support.")
    parser.add_target_argument("--eth-phy", default="rgmii", choices=["rgmii", "1000basex", "10gbaser"],
        help="Ethernet PHY: RGMII, 1000BASE-X on SFP (100 MHz REFCLK1) or 10GBASE-R on SFP (125 MHz REFCLK0).")
    parser.add_target_argument("--eth-sfp", default=0, type=int, choices=[0, 1], help="Ethernet SFP.")
    parser.add_target_argument("--eth-dynamic-ip", action="store_true",     help="Enable dynamic Ethernet IP assignment.")
    parser.add_target_argument("--remote-ip",      default="192.168.1.100", help="Remote IP address of TFTP server.")
    parser.add_target_argument("--eth-ip", "--local-ip", dest="eth_ip", default="192.168.1.50", help="Ethernet/Etherbone IP address.")
    parser.add_target_argument("--with-pcie",      action="store_true",     help="Enable PCIe support.")
    parser.add_target_argument("--with-rgb-led",   action="store_true",     help="Enable WS2812 RGB Led.")
    parser.add_target_argument("--without-fan",    action="store_true",     help="Disable Fan PWM.")
    parser.add_target_argument("--without-leds",   action="store_true",     help="Disable LED Chaser.")
    parser.add_target_argument("--without-buttons", action="store_true",    help="Disable Buttons.")
    parser.add_target_argument("--with-ae350-jtag", action="store_true",    help="Enable AE350 JTAG.")
    parser.add_target_argument("--with-ae350-leds", action="store_true",    help="Use LED1..3 by AE350 GPIO[2:0]).")
    parser.add_target_argument("--with-ae350-buttons", action="store_true", help="Use Button S0..S2 by AE350 GPIO[5:3]).")
    parser.add_target_argument("--with-ae350-uart2",  action="store_true",  help="Use serial pads by AE350 UART2.")
    parser.add_target_argument("--with-spi-flash",  action="store_true",    help="Enable SPI flash.")
    parser.add_target_argument("--spi-flash-offset", default=0x000000, type=lambda x: int(x, 0),
        help="Flash offset mapped at 0x80000000 (after the integrated ROM when there is one).")
    parser.add_target_argument("--spi-flash-size",   default=0xa00000, type=lambda x: int(x, 0), help="Size of the SPI flash window.")
    parser.add_target_argument("--rom-boot-address", default=None, type=lambda x: int(x, 0),
        help="Application CPU address for the BIOS ROM boot method.")
    args = parser.parse_args()
    if args.cpu_type != "gowin_ae350" and (args.with_ae350_jtag or args.with_ae350_leds or args.with_ae350_buttons or args.with_ae350_uart2):
        parser.error("--with-ae350-* options require --cpu-type=gowin_ae350.")

    assert not (args.with_etherbone and args.eth_dynamic_ip)

    soc = BaseSoC(
        sys_clk_freq        = args.sys_clk_freq,
        dock                = None if args.dock == "none" else args.dock,
        with_video_terminal = args.with_video_terminal,
        with_hdmi_out_terminal  = args.with_hdmi_out_terminal,
        with_hdmi_out_colorbars = args.with_hdmi_out_colorbars,
        with_lcd_terminal   = args.with_lcd_terminal,
        with_lcd_colorbars  = args.with_lcd_colorbars,
        with_ddr3           = not args.without_ddr3,
        ddr3_rate           = args.ddr3_rate,
        with_sdram          = args.with_sdram,
        sdram_model         = args.sdram_model,
        with_pcie           = args.with_pcie,
        with_rgb_led        = args.with_rgb_led,
        with_fan_pwm        = not args.without_fan,
        with_led_chaser     = not args.without_leds,
        with_buttons        = not args.without_buttons,
        with_ethernet       = args.with_ethernet,
        with_etherbone      = args.with_etherbone,
        eth_phy             = args.eth_phy,
        eth_sfp             = args.eth_sfp,
        eth_ip              = args.eth_ip,
        remote_ip           = args.remote_ip,
        eth_dynamic_ip      = args.eth_dynamic_ip,
        with_ae350_jtag     = args.with_ae350_jtag,
        with_ae350_leds     = args.with_ae350_leds,
        with_ae350_buttons  = args.with_ae350_buttons,
        with_ae350_uart2    = args.with_ae350_uart2,
        with_spi_flash      = args.with_spi_flash,
        spi_flash_offset    = args.spi_flash_offset,
        spi_flash_size      = args.spi_flash_size,
        rom_boot_address    = args.rom_boot_address,
        **parser.soc_argdict
    )

    builder = Builder(soc, **parser.builder_argdict)
    if args.build:
        builder.build(**parser.toolchain_argdict)

    if args.load:
        prog = soc.platform.create_programmer(kit=args.prog_kit)
        prog.load_bitstream(builder.get_bitstream_filename(mode="sram"))

    if args.flash:
        prog = soc.platform.create_programmer(kit=args.prog_kit)
        prog.flash(0, builder.get_bitstream_filename(mode="flash", ext=".fs"), external=True)

if __name__ == "__main__":
    main()
