# SPDX-License-Identifier: BSD-2-Clause

import sys
from types import ModuleType

import pytest
from migen import ClockDomainsRenamer, Module
from migen.sim import run_simulation

from litex.soc.interconnect import axi
from litex_boards.targets import adapteva_parallella as target


def test_board_without_elink_needs_no_optional_package(monkeypatch):
    def unexpected_import(source):
        pytest.fail("The CSR-only target must not import eLink gateware")

    monkeypatch.setattr(target, "load_elink_gateware", unexpected_import)
    assert not hasattr(target.BaseSoC(), "elink")


def test_hdmi_only_uses_ps_i2c_without_loading_elink(monkeypatch):
    def unexpected_import(source):
        pytest.fail("The HDMI-only target must not import eLink gateware")

    monkeypatch.setattr(target, "load_elink_gateware", unexpected_import)
    soc = target.BaseSoC(with_hdmi=True)
    assert hasattr(soc, "hdmi")
    assert "i_I2C0_SDA_I" in soc.ps.cpu_params
    assert "i_I2C0_SCL_I" in soc.ps.cpu_params


@pytest.mark.parametrize("mode,active,total,clock", [
    ("720p60", 1280, 1650, 74.25e6),
    ("1080p60", 1920, 2200, 148.5e6),
])
def test_hdmi_color_bars_pack_luma_and_alternating_chroma(mode, active, total, clock):
    pattern = target.HDMIColorBars(mode)
    assert pattern.timing.video_timings["pix_clk"] == clock
    colors = [
        (235, 128, 128), (219, 16, 138), (188, 154, 16), (173, 42, 26),
        (78, 214, 230), (63, 102, 240), (32, 240, 118), (16, 128, 128),
    ]
    expected_line = [
        y | (chroma << 8) for y, cb, cr in colors for chroma in (cb, cr) * (active // 16)
    ]

    def capture():
        pixels = []
        lines = 0
        for _ in range(4 * total):
            if (yield pattern.de):
                pixels.append((yield pattern.data))
            elif pixels:
                assert pixels == expected_line
                pixels.clear()
                lines += 1
            yield
        assert lines >= 2

    run_simulation(pattern, capture())


@pytest.fixture
def small_hdmi_mode(monkeypatch):
    timings = dict(
        pix_clk=25e6,
        h_active=32, h_blanking=16, h_sync_offset=4, h_sync_width=4,
        v_active=16, v_blanking=4, v_sync_offset=1, v_sync_width=1,
    )
    monkeypatch.setitem(target.HDMI_MODES, "test", timings)
    return timings


def test_hdmi_text_updates_glyphs_and_colors_from_axi(small_hdmi_mode):
    full_size = target.HDMIText("720p60")
    assert (full_size.columns, full_size.rows) == (160, 45)
    dut = Module()
    dut.submodules.text = text = target.HDMIText("test")
    dut.submodules.sram = sram = axi.AXILiteSRAM(text.pages[0])
    dut.specials += text.pages[1]
    cells = [(ord("A"), 0xff5555, 0x0000aa), (ord("g"), 0x55ffff, 0x000000)]

    def write_text():
        assert (yield from sram.bus.write(0, 0x4941, strb=0b0011)) == 0
        assert (yield from sram.bus.write(0, 0x0e670000, strb=0b1100)) == 0
        assert (yield from sram.bus.read(0)) == (0x0e674941, 0)

    def scan():
        row = 0
        column = 0
        total = small_hdmi_mode["h_active"] + small_hdmi_mode["h_blanking"]
        for _ in range(18 * total):
            if (yield text.de):
                if row < 16 and column < 16:
                    char, fg, bg = cells[column // 8]
                    bits = target.SPLEEN_8X16[16 * char + row]
                    rgb = fg if bits & (0x80 >> (column % 8)) else bg
                    paired_rgb = fg if bits & (0x80 >> ((column % 8) ^ 1)) else bg
                    ycbcr = target.rgb_to_ycbcr(rgb)
                    paired_ycbcr = target.rgb_to_ycbcr(paired_rgb)
                    chroma_shift = 16 if column % 2 else 8
                    chroma = ((ycbcr >> chroma_shift & 0xff) + (paired_ycbcr >> chroma_shift & 0xff)) // 2
                    assert (yield text.data) == ((ycbcr & 0xff) | chroma << 8)
                column += 1
            elif column:
                assert column == small_hdmi_mode["h_active"]
                column = 0
                row += 1
            yield
        assert row >= 16

    run_simulation(dut, [write_text(), scan()], clocks={"sys": 10, "ps7": 8})


def test_hdmi_text_swaps_only_in_vertical_blank(small_hdmi_mode):
    dut = ClockDomainsRenamer("hdmi")(target.HDMIText("test"))
    dut.specials += dut.pages  # The SoC normally registers the RAMs via AXILiteSRAM.
    raster = dut.timing.source

    def check_flips():
        for page in (1, 0):
            for _ in range(2 * 48 * 20):
                if (yield raster.vcount) == 5 and (yield raster.hcount) == 8:
                    break
                yield
            else:
                pytest.fail("active raster did not start")
            yield dut.page_request.eq(page)
            while (yield raster.vcount) <= small_hdmi_mode["v_active"]:
                assert (yield dut.page_active) == 1 - page
                yield
            for _ in range(64):
                if (yield dut.page_active) == page:
                    assert (yield raster.vcount) == small_hdmi_mode["v_active"] + 1
                    assert not (yield raster.de)
                    break
                yield
            else:
                raise AssertionError("page request was not acknowledged in vertical blanking")

    run_simulation(dut, {"hdmi": check_flips()}, clocks={"hdmi": 7, "ps7": 10})


def test_explicit_checkout_overrides_installed_package(monkeypatch, tmp_path):
    installed = ModuleType("litex_parallella")
    monkeypatch.setitem(sys.modules, "litex_parallella", installed)
    assert target.load_elink_gateware(None) is installed

    for checkout in ("first", "second"):
        root = tmp_path / checkout
        package = root / "gateware" / "litex_parallella"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("from .elink import selected\n")
        (package / "elink.py").write_text(f"selected = {checkout!r}\n")
        assert target.load_elink_gateware(root).selected == checkout
    assert sys.modules["litex_parallella"] is installed


def test_missing_optional_package_explains_install(monkeypatch):
    def missing(name):
        raise ModuleNotFoundError(name=name)

    monkeypatch.setattr(target, "import_module", missing)
    with pytest.raises(ValueError, match="Install the litex-parallella package"):
        target.load_elink_gateware(None)


def test_invalid_checkout_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="Expected a litex-parallella checkout"):
        target.load_elink_gateware(tmp_path)
