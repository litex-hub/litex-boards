#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause

from hashlib import sha256
from importlib import import_module, util
from pathlib import Path
import sys

from migen import Array, Cat, ClockDomain, ClockDomainsRenamer, ClockSignal, If, Instance, Memory, Module, Mux, READ_FIRST, Record, ResetSignal, Signal
from migen.genlib.cdc import MultiReg, PulseSynchronizer

from litex.build.io import SDROutput
from litex.soc.cores.clock import S7MMCM
from litex.soc.cores.cpu.zynq7000.core import Zynq7000
from litex.soc.cores.video import ColorBarsPattern, VideoTimingGenerator
from litex.soc.interconnect import axi, csr_bus
from litex.soc.interconnect.csr import CSRStatus, CSRStorage
from litex_boards.cores.spleen_font import SPLEEN_8X16
from litex_boards.platforms import adapteva_parallella


# Epiphany eLink -----------------------------------------------------------------------------------

def load_elink_gateware(source):
    if source is None:
        try:
            return import_module("litex_parallella")
        except ModuleNotFoundError as error:
            if error.name != "litex_parallella":
                raise
            raise ValueError(
                "Install the litex-parallella package or pass --elink-source with its checkout path."
            ) from error

    entry = Path(source).resolve() / "gateware" / "litex_parallella" / "__init__.py"
    if not entry.is_file():
        raise ValueError(f"Expected a litex-parallella checkout at {source}.")
    # Give each checkout its own package name so an installed version or
    # another checkout cannot override an explicit source selection.
    name = "_litex_parallella_" + sha256(bytes(entry)).hexdigest()
    if name not in sys.modules:
        spec = util.spec_from_file_location(name, entry)
        package = util.module_from_spec(spec)
        sys.modules[name] = package
        try:
            spec.loader.exec_module(package)
        except BaseException:
            for imported in list(sys.modules):
                if imported == name or imported.startswith(name + "."):
                    del sys.modules[imported]
            raise
    return sys.modules[name]


def add_axi_acp_slave(ps):
    bus = axi.AXIInterface(data_width=64, address_width=32, id_width=3, version="axi3",
                           clock_domain="ps7", aw_user_width=5, ar_user_width=5)
    ps.add_ps7_config({
        "PCW_USE_S_AXI_ACP": 1,
        "PCW_USE_DEFAULT_ACP_USER_VAL": 0,
        "PCW_S_AXI_ACP_FREQMHZ": 100,
    })
    ps.cpu_params["i_S_AXI_ACP_ACLK"] = ClockSignal("ps7")
    for name, inputs, outputs in (
        ("aw", "valid addr burst len size id lock prot cache qos user", "ready"),
        ("w",  "valid last id data strb", "ready"),
        ("b",  "ready", "valid id resp"),
        ("ar", "valid addr burst len size id lock prot cache qos user", "ready"),
        ("r",  "ready", "valid last id resp data"),
    ):
        channel = getattr(bus, name)
        for direction, fields in (("i", inputs), ("o", outputs)):
            for field in fields.split():
                ps.cpu_params[f"{direction}_S_AXI_ACP_{name.upper()}{field.upper()}"] = getattr(channel, field)
    return bus


# HDMI ---------------------------------------------------------------------------------------------

HDMI_MODES = {
    "720p60": "1280x720@60Hz",
    "1080p60": "1920x1080@60Hz",
}
HDMI_TEXT_BASES = (0x40008000, 0x40010000)
HDMI_TEXT_FLIP_SIGNATURE = 0x464c4950
HDMI_TEXT_SIZE = 0x8000
HDMI_TEXT_SIGNATURE = 0x54585431


class HDMIColorBars(Module):
    def __init__(self, mode="720p60"):
        self.submodules.timing = timing = VideoTimingGenerator(HDMI_MODES[mode])
        self.submodules.pattern = pattern = ColorBarsPattern()
        pixel = pattern.source
        self.de = pixel.de
        self.hsync = pixel.hsync
        self.vsync = pixel.vsync
        self.data = Signal(16)

        # Limited-range BT.709 values indexed by the RGB bits of the eight bars.
        y  = Array([ 16,  32, 173, 188,  63,  78, 219, 235])
        cb = Array([128, 240,  42, 154, 102, 214,  16, 128])
        cr = Array([128, 118,  26,  16, 240, 230, 138, 128])
        color = Cat(pixel.b[7], pixel.g[7], pixel.r[7])
        odd_pixel = Signal()
        self.sync += If(pixel.de, odd_pixel.eq(~odd_pixel)).Else(odd_pixel.eq(0))
        # ADV7513 input ID 1, style 1: luma on D[15:8], Cb then Cr on D[23:16].
        self.comb += [
            timing.source.connect(pattern.vtg_sink),
            pixel.ready.eq(1),
            self.data.eq(Mux(pixel.de, Cat(y[color], Mux(odd_pixel, cr[color], cb[color])), 0x8010)),
        ]


def rgb_to_ycbcr(rgb):
    r, g, b = ((rgb >> shift & 0xff) / 255 for shift in (16, 8, 0))
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    y = round(16 + 219 * luma)
    cb = round(128 + 112 * (b - luma) / (1 - 0.0722))
    cr = round(128 + 112 * (r - luma) / (1 - 0.2126))
    return y | cb << 8 | cr << 16


class HDMIText(Module):
    """Scan out 16-bit character cells from dual-port block RAM."""

    def __init__(self, mode):
        self.submodules.timing = timing = VideoTimingGenerator(HDMI_MODES[mode])
        self.columns = columns = timing.video_timings["h_active"] // 8
        self.rows = rows = timing.video_timings["v_active"] // 16
        pixel = timing.source
        self.comb += pixel.ready.eq(1)

        blank_cell = 0x0f20
        cells = [blank_cell] * (columns * rows)
        title = b"LiteX Parallella HDMI text"
        cells[:len(title)] = [0x0b00 | char for char in title]
        initial = [cells[i] | cells[i + 1] << 16 for i in range(0, len(cells), 2)]
        self.pages = [Memory(32, HDMI_TEXT_SIZE // 4, init=initial, name=f"hdmi_text_page{i}")
                      for i in range(2)]
        page_ports = [page.get_port(mode=READ_FIRST) for page in self.pages]
        font = Memory(8, len(SPLEEN_8X16), init=list(SPLEEN_8X16), name="hdmi_font")
        glyph = font.get_port(mode=READ_FIRST)
        self.specials += [*page_ports, font, glyph]

        self.page_request = Signal()
        self.page_active = Signal()
        requested = Signal()
        active = Signal()
        self.specials += MultiReg(self.page_request, requested, odomain="sys")
        self.specials += MultiReg(active, self.page_active, odomain="ps7")
        # This module's sys domain is renamed to hdmi by ParallellaHDMI.
        # Latch the request at the start of vertical blanking, after the active raster.
        self.sync += If(pixel.valid & (pixel.hcount == 1) &
                        (pixel.vcount == timing.video_timings["v_active"] + 1),
            active.eq(requested)
        )

        x = Signal.like(pixel.hcount)
        y = Signal.like(pixel.vcount)
        inside = Signal()
        self.comb += [
            x.eq(pixel.hcount - 1),
            y.eq(pixel.vcount - 1),
            inside.eq(pixel.valid & pixel.de & (y < rows * 16)),
        ]

        # Delay the raster and glyph coordinates by the same number of cycles as the RAM reads.
        # LiteX starts active video at count 1.
        raster = [Record([("de", 1), ("hsync", 1), ("vsync", 1), ("inside", 1), ("odd", 1)])
                  for _ in range(7)]
        coords = [Record([("half", 1), ("row", 4), ("bit", 3)]) for _ in range(4)]
        self.sync += [port.adr.eq(y[4:] * (columns // 2) + x[4:]) for port in page_ports]
        self.sync += [
            raster[0].raw_bits().eq(Cat(pixel.valid & pixel.de, pixel.hsync, pixel.vsync, inside, x[0])),
            coords[0].raw_bits().eq(Cat(x[3], y[:4], x[:3])),
        ]
        for stages in (raster, coords):
            self.sync += [stage.eq(previous) for previous, stage in zip(stages, stages[1:])]

        word = Signal(32)
        selected = Signal(16)
        char = Signal(7)
        self.comb += [
            word.eq(Mux(active, page_ports[1].dat_r, page_ports[0].dat_r)),
            selected.eq(Mux(coords[1].half, word[16:], word[:16])),
            char.eq(Mux(selected[7], ord("?"), selected[:7])),
        ]
        attr = [Signal(8), Signal(8)]
        self.sync += [
            glyph.adr.eq(Cat(coords[1].row, char)),
            attr[0].eq(selected[8:]),
            attr[1].eq(attr[0]),
        ]
        mask = Array(glyph.dat_r[i] for i in reversed(range(8)))
        color = Signal(4)
        paired_color = Signal(4)
        palette = Array(rgb_to_ycbcr(rgb) for rgb in (
            0x000000, 0xaa0000, 0x00aa00, 0xaa5500, 0x0000aa, 0xaa00aa, 0x00aaaa, 0xaaaaaa,
            0x555555, 0xff5555, 0x55ff55, 0xffff55, 0x5555ff, 0xff55ff, 0x55ffff, 0xffffff,
        ))
        ycbcr = Signal(24)
        paired_ycbcr = Signal(24)
        luma = Signal(8)
        chroma = Signal(8)
        paired_chroma = Signal(8)
        self.data = Signal(16)
        self.comb += [ycbcr.eq(palette[color]), paired_ycbcr.eq(palette[paired_color])]
        self.sync += [
            color.eq(Mux(mask[coords[3].bit], attr[1][:4], attr[1][4:])),
            paired_color.eq(Mux(mask[coords[3].bit ^ 1], attr[1][:4], attr[1][4:])),
            luma.eq(ycbcr[:8]),
            chroma.eq(Mux(raster[4].odd, ycbcr[16:], ycbcr[8:16])),
            paired_chroma.eq(Mux(raster[4].odd, paired_ycbcr[16:], paired_ycbcr[8:16])),
            # 4:2:2 shares the averaged Cb and Cr of both pixels while retaining each pixel's luma.
            self.data.eq(Mux(raster[5].inside, Cat(luma, (chroma + paired_chroma)[1:9]), 0x8010)),
        ]
        self.de, self.hsync, self.vsync = raster[6].de, raster[6].hsync, raster[6].vsync


class ParallellaHDMI(Module):
    def __init__(self, platform, mode, with_text=False, with_audio=False):
        pads = platform.request("hdmi")
        self.clock_domains.cd_hdmi = ClockDomain("hdmi")
        pattern = HDMIText(mode) if with_text else HDMIColorBars(mode)
        self.submodules.pattern = ClockDomainsRenamer("hdmi")(pattern)
        self.submodules.mmcm = mmcm = S7MMCM(speedgrade=-1)
        mmcm.register_clkin(ClockSignal("ps7"), 100e6)
        mmcm.create_clkout(self.cd_hdmi, pattern.timing.video_timings["pix_clk"], margin=2e-4)
        self.comb += mmcm.reset.eq(ResetSignal("ps7"))
        if with_audio:
            from litex.soc.cores.audio.pcm import PCM
            try:
                from litex.soc.cores.audio.spdif import SPDIFTransmitter
            except ModuleNotFoundError as error:
                if error.name == "litex.soc.cores.audio.spdif":
                    raise ValueError("--with-hdmi-audio requires the LiteX S/PDIF transmitter. "
                                     "See docs/adapteva_parallella.md.") from error
                raise

            self.clock_domains.cd_audio = ClockDomain("audio")
            self.submodules.audio_mmcm = audio_mmcm = S7MMCM(speedgrade=-1)
            audio_mmcm.register_clkin(ClockSignal("ps7"), 100e6)
            audio_mmcm.create_clkout(self.cd_audio, 256 * 48_000, margin=50e-6)
            self.submodules.pcm = pcm = ClockDomainsRenamer("ps7")(
                PCM(sample_width=16, clock_domain="audio", fifo_depth=1024))
            self.submodules.spdif = spdif_tx = SPDIFTransmitter()
            self.submodules.played = played = PulseSynchronizer("audio", "ps7")
            self.audio_frames = Signal(32)
            self.comb += [
                audio_mmcm.reset.eq(ResetSignal("ps7")),
                pcm.playback.connect(spdif_tx.sink),
                pads.spdif.eq(spdif_tx.output),
                played.i.eq(spdif_tx.sink.valid & spdif_tx.sink.ready),
            ]
            self.sync.ps7 += If(played.o, self.audio_frames.eq(self.audio_frames + 1))
        else:
            self.comb += pads.spdif.eq(0)
        for name in ("data", "de", "hsync", "vsync"):
            source, output = getattr(pattern, name), getattr(pads, name)
            for bit in range(len(output)):
                self.specials += SDROutput(source[bit], output[bit], self.cd_hdmi.clk)

        # Launch data on the rising edge and forward the inverted pixel clock.
        self.specials += Instance("ODDR", name="hdmi_clock_out",
            i_C=self.cd_hdmi.clk, i_CE=1, i_D1=0, i_D2=1, i_R=0, i_S=0, o_Q=pads.clk)
        platform.add_platform_command(
            "create_generated_clock -name hdmi_out -source [get_pins hdmi_clock_out/C] "
            "-divide_by 1 -invert [get_ports {clk}]", clk=pads.clk)
        # Keep data and sync launch registers in the I/O blocks beside the forwarded clock.
        video_ports = "[get_ports {{{data}[*] {de} {hsync} {vsync}}}]"
        video_pads = dict(data=pads.data, de=pads.de, hsync=pads.hsync, vsync=pads.vsync)
        platform.add_platform_command(f"set_property IOB TRUE {video_ports}", **video_pads)
        # ADV7513 setup is 1.8 ns and hold is 1.3 ns. Allow 0.3 ns for PCB skew.
        for limit, delay in (("max", 2.1), ("min", -1.6)):
            platform.add_platform_command(
                f"set_output_delay -clock [get_clocks hdmi_out] -{limit} {delay} {video_ports}",
                **video_pads)


# PS GP0 to CSR smoke test -------------------------------------------------------------------------

class BaseSoC(Module):
    """PS-hosted LiteX CSRs at 0x40000000, using the board bootloader's PS setup."""

    def __init__(self, variant="z7010", toolchain="vivado", elink_source=None, build_dir="build", with_elink_dma=False, with_elink_hp_dma=False, with_elink_ddr=False, with_elink=False, elink_tx_frequency=400, with_elink_acp_dma=False, with_hdmi=False, hdmi_mode="720p60", with_hdmi_text=False, with_hdmi_audio=False):
        with_hdmi = with_hdmi or with_hdmi_text or with_hdmi_audio
        elink_enabled = with_elink or elink_source is not None
        with_ddr_dma = with_elink_hp_dma or with_elink_acp_dma
        if with_elink_ddr and not with_ddr_dma:
            raise ValueError("--with-elink-ddr requires --with-elink-hp-dma or --with-elink-acp-dma.")
        if (with_elink_dma or with_ddr_dma) and not elink_enabled:
            raise ValueError("eLink DMA requires --with-elink or --elink-source.")
        elink_gateware = load_elink_gateware(elink_source) if elink_enabled else None

        self.platform = platform = adapteva_parallella.Platform(variant=variant, toolchain=toolchain)
        self.submodules.ps = ps = Zynq7000(platform, "standard")
        # This port is absent from the PS7 IP in Vivado 2017.2.
        ps.cpu_params.pop("i_USB0_VBUS_PWRFAULT", None)
        ps.set_ps7(name="parallella_ps", config={
            "PCW_EN_CLK0_PORT": 1,
            "PCW_EN_RST0_PORT": 1,
            "PCW_FPGA0_PERIPHERAL_FREQMHZ": 100,
        })

        # Reserve HP0 for panel reads or when the external DDR aperture uses HP1.
        panel_hp = with_elink_acp_dma and getattr(elink_gateware.ELinkHPDMA, "supports_split_hp", False)
        hp = ps.add_axi_hp_slave(data_width=64, clock_freq=100e6) if (
            with_elink_hp_dma or with_elink_ddr or panel_hp
        ) else None
        dma_port = add_axi_acp_slave(ps) if with_elink_acp_dma else hp
        external = ps.add_axi_hp_slave(data_width=64, clock_freq=100e6) if with_elink_ddr else None
        external_enable = CSRStorage(1, name="external_enable") if with_elink_ddr else None
        if elink_enabled or with_hdmi:
            # PS I2C0 reaches the VDD_DSP regulator and ADV7513 through PL.
            ps.add_ps7_config({
                "PCW_I2C0_PERIPHERAL_ENABLE": 1,
                "PCW_I2C0_I2C0_IO": "EMIO",
                "PCW_I2C0_RESET_ENABLE": 0,
            })
            pads = platform.request("ps_i2c")
            for line in ("scl", "sda"):
                drive, sample, tristate = Signal(), Signal(), Signal()
                self.specials += Instance("IOBUF", i_I=drive, o_O=sample,
                                          i_T=tristate, io_IO=getattr(pads, line))
                port = f"I2C0_{line.upper()}"
                ps.cpu_params.update({
                    f"i_{port}_I": sample,
                    f"o_{port}_O": drive,
                    f"o_{port}_T": tristate,
                })
        if with_hdmi:
            self.submodules.hdmi = ParallellaHDMI(platform, hdmi_mode, with_hdmi_text, with_hdmi_audio)
        if elink_gateware is not None:
            gp1 = ps.add_axi_gp_master()
            link = gp1
            if with_elink_dma:
                link = axi.AXIInterface(data_width=32, address_width=32, id_width=12, version="axi3")
                dma_bus = axi.AXIInterface(data_width=32, address_width=32, id_width=12, version="axi3")
                self.submodules += ClockDomainsRenamer("ps7")(axi.AXIArbiter([gp1, dma_bus], link))
            packet_dma = None
            if with_ddr_dma:
                packet_dma = Record([
                    ("write", 1), ("tx", [("valid", 1), ("ready", 1), ("packet", 104)]),
                    ("rx", [("valid", 1), ("ready", 1), ("packet", 104)]),
                    ("push", [("valid", 1), ("ready", 1), ("packet", 104)]),
                ])
            self.submodules.elink = elink_gateware.EpiphanyELink(
                platform, link, packet_dma, external,
                external_enable.storage if with_elink_ddr else None, elink_tx_frequency,
            )

        lite = axi.AXILiteInterface(data_width=32, address_width=32)
        csr = csr_bus.Interface(data_width=32, address_width=14, alignment=32)
        ident = CSRStatus(32, name="ident")
        scratch = CSRStorage(32, name="scratch", reset=0x12345678)
        self.comb += ident.status.eq(0x4c545850)
        self.submodules += ClockDomainsRenamer("ps7")(axi.AXI2AXILite(ps.pbus, lite))
        csr_lite = lite
        windows = []
        if with_hdmi_text:
            for base, page in zip(HDMI_TEXT_BASES, self.hdmi.pattern.pages):
                text_bus = axi.AXILiteInterface(data_width=32, address_width=32)
                windows.append((base, HDMI_TEXT_SIZE.bit_length() - 1, text_bus))
                self.submodules += ClockDomainsRenamer("ps7")(axi.AXILiteSRAM(page, bus=text_bus))
        if with_elink_dma:
            sram = axi.AXILiteInterface(data_width=32, address_width=32)
            memory = Memory(32, 4096, name="elink_dma_ram")
            windows.append((0x40004000, 14, sram))
            self.submodules += ClockDomainsRenamer("ps7")(axi.AXILiteSRAM(memory, bus=sram))
            ram_port = memory.get_port(write_capable=True, we_granularity=8, clock_domain="ps7")
            self.specials += ram_port
            self.submodules.dma = ClockDomainsRenamer("ps7")(elink_gateware.ELinkDMA(dma_bus, ram_port))
        if windows:
            csr_lite = axi.AXILiteInterface(data_width=32, address_width=32)
            def select_csr(addr):
                selected = 1
                for base, width, _ in windows:
                    selected = selected & (addr[width - 2:] != (base >> width))
                return selected
            decoders = [(lambda addr, base=base, width=width: addr[width - 2:] == (base >> width), bus)
                        for base, width, bus in windows]
            self.submodules += ClockDomainsRenamer("ps7")(
                axi.AXILiteDecoder(lite, [(select_csr, csr_lite), *decoders]))
        if with_ddr_dma:
            panel_options = {"split_hp": hp} if panel_hp else {}
            self.submodules.dma = ClockDomainsRenamer("ps7")(
                elink_gateware.ELinkHPDMA(packet_dma, dma_port, with_elink_acp_dma, **panel_options)
            )
        self.submodules += ClockDomainsRenamer("ps7")(axi.AXILite2CSR(csr_lite, csr))
        registers = [ident, scratch]
        if elink_gateware is not None:
            status = CSRStatus(32, name="elink_status")
            self.comb += status.status.eq(Cat(self.elink.active, self.elink.chip_nreset))
            diag = CSRStatus(32, name="elink_diagnostics")
            self.comb += diag.status.eq(self.elink.rx_diagnostics)
            registers.extend((status, diag))
        if with_elink_dma or with_ddr_dma:
            registers.extend((self.dma.command, self.dma.words, self.dma.status))
        if with_ddr_dma:
            registers.extend([self.dma.base, *self.dma.counters])
        if with_elink_ddr:
            signature = CSRStatus(32, name="external_ddr_signature")
            self.comb += signature.status.eq(0x44445231)
            registers.extend((signature, external_enable))
        if with_elink_acp_dma:
            if not with_elink_ddr:
                registers.extend((CSRStatus(32, name="external_ddr_signature"),
                                  CSRStatus(32, name="external_enable")))
            signature = CSRStatus(32, name="dma_coherent_signature")
            self.comb += signature.status.eq(0x41435031)
            registers.append(signature)
        if with_ddr_dma and hasattr(self.dma, "target"):
            # Keep the targeted DMA ABI at 0x58 even when DDR or ACP is absent.
            while len(registers) < 0x58 // 4:
                registers.append(CSRStatus(32, name=f"reserved_{len(registers):02x}"))
            registers.extend((self.dma.target_signature, self.dma.target))
            if hasattr(self.dma, "split_signature"):
                registers.extend((self.dma.split_signature, self.dma.second_base))
            if hasattr(self.dma, "panel_read_config"):
                registers.extend((self.dma.panel_read_config, self.dma.panel_cycles,
                                  self.dma.panel_starved, self.dma.panel_tx_wait))
            if hasattr(self.dma, "panel_hp_signature"):
                registers.append(self.dma.panel_hp_signature)
        if with_hdmi_text:
            while len(registers) < 0x80 // 4:
                registers.append(CSRStatus(32, name=f"reserved_{len(registers):02x}"))
            text_geometry = self.hdmi.pattern.columns | (self.hdmi.pattern.rows << 16)
            active = CSRStatus(1, name="hdmi_text_front")
            request = CSRStorage(1, name="hdmi_text_present")
            self.comb += [
                active.status.eq(self.hdmi.pattern.page_active),
                self.hdmi.pattern.page_request.eq(request.storage),
            ]
            registers.extend((
                CSRStatus(32, reset=HDMI_TEXT_SIGNATURE, name="hdmi_text_signature"),
                CSRStatus(32, reset=text_geometry, name="hdmi_text_geometry"),
                CSRStatus(32, reset=HDMI_TEXT_FLIP_SIGNATURE, name="hdmi_text_flip_signature"),
                active,
                request,
            ))
        if with_hdmi_audio:
            while len(registers) < 0xa0 // 4:
                registers.append(CSRStatus(32, name=f"reserved_{len(registers):02x}"))
            frames = CSRStatus(32, name="hdmi_audio_frames")
            self.comb += frames.status.eq(self.hdmi.audio_frames)
            registers.extend((CSRStatus(32, reset=0x50434d31, name="hdmi_audio_signature"),
                              self.hdmi.pcm.sample, self.hdmi.pcm.ready, frames))
        self.submodules += ClockDomainsRenamer("ps7")(csr_bus.CSRBank(registers, bus=csr))


# Build --------------------------------------------------------------------------------------------

def main():
    from litex.build.parser import LiteXArgumentParser

    parser = LiteXArgumentParser(platform=adapteva_parallella.Platform,
                                 description="PS-hosted LiteX CSR test on Adapteva Parallella.")
    parser.add_target_argument("--variant", default="z7010", choices=("z7010", "z7020"),
                               help="Select the Zynq device on the board.")
    parser.add_target_argument("--elink-source", type=Path,
                               help="Enable eLink from a local litex-parallella checkout.")
    dma_options = parser.target_group.add_mutually_exclusive_group()
    dma_options.add_argument("--with-elink-hp-dma", action="store_true", help="Add the HP0 DDR DMA engine.")
    dma_options.add_argument("--with-elink-acp-dma", action="store_true", help="Add the cache-coherent ACP DDR DMA engine.")
    dma_options.add_argument("--with-elink-dma", action="store_true", help="Add the SRAM staging DMA engine.")
    parser.add_target_argument("--with-elink-ddr", action="store_true",
                               help="Add bounded Epiphany access to reserved DDR through HP1.")
    parser.add_target_argument("--with-elink", action="store_true",
                               help="Enable eLink from the installed litex-parallella package.")
    parser.add_target_argument("--elink-tx-frequency", type=int, choices=(300, 400), default=400,
                               help="FPGA eLink TX clock in MHz; RX remains at 300 MHz.")
    parser.add_target_argument("--with-hdmi", action="store_true",
                               help="Enable color bars on the on-board ADV7513 HDMI transmitter.")
    parser.add_target_argument("--with-hdmi-text", action="store_true",
                               help="Enable HDMI with an AXI-accessible hardware text buffer.")
    parser.add_target_argument("--with-hdmi-audio", action="store_true",
                               help="Enable 48 kHz stereo LiteX PCM playback over HDMI.")
    parser.add_target_argument("--hdmi-mode", choices=tuple(HDMI_MODES), default="720p60",
                               help="Select the HDMI mode for color bars or text.")
    args = parser.parse_args()
    if args.load:
        parser.error("Program the bitstream from Linux with parallella-fpga-load.")
    if args.build:
        builder_args = parser.builder_argdict
        build_dir = builder_args["output_dir"] or f"build/parallella-{args.variant}"
        try:
            soc = BaseSoC(
                variant=args.variant, toolchain=args.toolchain, elink_source=args.elink_source,
                build_dir=build_dir, with_elink_dma=args.with_elink_dma,
                with_elink_hp_dma=args.with_elink_hp_dma, with_elink_ddr=args.with_elink_ddr,
                with_elink=args.with_elink, elink_tx_frequency=args.elink_tx_frequency,
                with_elink_acp_dma=args.with_elink_acp_dma,
                with_hdmi=args.with_hdmi, hdmi_mode=args.hdmi_mode, with_hdmi_text=args.with_hdmi_text,
                with_hdmi_audio=args.with_hdmi_audio,
            )
        except ValueError as error:
            parser.error(str(error))
        soc.platform.build(soc, build_name="parallella", run=builder_args["compile_gateware"],
                           build_dir=build_dir,
                           **parser.toolchain_argdict)


if __name__ == "__main__":
    main()
