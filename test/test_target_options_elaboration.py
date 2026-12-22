#
# This file is part of LiteX-Boards.
#
# SPDX-License-Identifier: BSD-2-Clause

"""Check that the options of the targets elaborate.

test_targets.py only builds the targets with their default options. Here, each option of each target
enabling/disabling a feature is elaborated on its own: the main() of the target is executed with a
Builder that only finalizes the SoC (no software, no Verilog, no toolchain).
"""

import importlib
import os
import sys

from unittest.mock import Mock

import pytest

from test.test_targets import efinity_available, efinity_target_names
from test.test_target_options_used import get_target_names, get_target_options

OPTION_PREFIXES = ("--with-", "--without-", "--no-", "--enable-", "--use-")

# Targets that can't be elaborated with the packages installed by litex_setup.py.
TARGET_EXCLUSIONS = {
    "antmicro_ddr5_test_board"    : "Requires a LiteDRAM checkout with litedram.phy.ddr5.",
    "antmicro_ddr5_tester"        : "Requires a LiteDRAM checkout with litedram.phy.ddr5.",
    "antmicro_sodimm_ddr5_tester" : "Requires a LiteDRAM checkout with litedram.phy.ddr5.",
}

# Options that need an external tool or download sources during the elaboration.
OPTION_EXCLUSIONS = {
    "altera_cyclonev_gt_devkit" : ["--with-ddr3a", "--with-ddr3b", "--with-pcie"], # Quartus.
    "digilent_arty"             : ["--with-can"],                                  # Clones CTU-CAN-FD.
    "digilent_genesys2"         : ["--with-can"],                                  # Clones CTU-CAN-FD.
    "digilent_nexys_video"      : ["--with-usb"],                                  # Downloads sources.
    "terasic_c5g"               : ["--with-lpddr2"],                               # Quartus.
}

# Arguments required by some options (or by all the options of the target when None).
OPTION_ARGS = {
    "modretro_m64" : {
        "--with-video-colorbars" : ["--video-refclk-freq=148.5e6"],
        "--with-video-terminal"  : ["--video-refclk-freq=148.5e6"],
    },
    "ocp_tap_timecard"    : {"--with-smas":   ["--with-pcie"]},
    "puzhi_p7_starlite"   : {"--with-ps-ddr": ["--cpu-type=vexriscv"]},
    "qmtech_10cl006"      : {None: ["--with-daughterboard"]},
    "qmtech_5cefa2"       : {None: ["--with-daughterboard"]},
    "qmtech_5cefa5"       : {None: ["--with-daughterboard"]},
    "qmtech_artix7_fbg484": {None: ["--with-daughterboard"]},
    "qmtech_artix7_fgg676": {
        option : ["--with-daughterboard"] for option in [
            "--with-ethernet", "--with-etherbone", "--with-spi-sdcard", "--with-sdcard",
            "--with-video-terminal", "--with-video-framebuffer",
        ]
    },
    "qmtech_ep4cex5"      : {None: ["--with-daughterboard"]},
    "qmtech_ep4cgx150"    : {None: ["--with-daughterboard"]},
    "qmtech_xc7a35t"      : {None: ["--with-daughterboard"]},
    "qmtech_xc7k325t"     : {None: ["--with-daughterboard"]},
    "sipeed_tang_console" : {"--with-pcie": ["--device=GW5AST-138C"]},
    "sipeed_tang_mega_138k_pro" : {
        "--with-ae350-buttons" : ["--cpu-type=gowin_ae350"],
        "--with-ae350-jtag"    : ["--cpu-type=gowin_ae350"],
        "--with-ae350-leds"    : ["--cpu-type=gowin_ae350"],
        "--with-ae350-uart2"   : ["--cpu-type=gowin_ae350"],
    },
    "sipeed_tang_nano_4k" : {None: ["--cpu-variant=minimal"], "--with-video-framebuffer": ["--with-hyperram"]},
    "sqrl_fk33"           : {"--with-hbm":       ["--sys-clk-freq=250e6"]},
    "terasic_c5g"         : {"--with-audio-dma": ["--with-audio"]},
    "xilinx_zybo_z7"      : {"--with-ps7":       ["--variant=z7-20"]},
    "ztex213"             : {None: ["--expansion=sbus"]},
}

# Subset of the targets to test ("1/3": first of 3), to split the test over several jobs.
SHARD = os.getenv("LITEX_BOARDS_SHARD", "1/1")

# Helpers ------------------------------------------------------------------------------------------

def get_feature_options(name):
    return [option for option, (_, action) in get_target_options(name).items()
        if option.startswith(OPTION_PREFIXES) and action in ["store_true", "store_false"]]

def get_names():
    index, count = (int(n) for n in SHARD.split("/"))
    return [name for name in get_target_names() if get_feature_options(name)][index - 1::count]

def elaborate(monkeypatch, tmp_path, name, args):
    target  = importlib.import_module(f"litex_boards.targets.{name}")
    builder = Mock(output_dir=str(tmp_path), software_dir=str(tmp_path), gateware_dir=str(tmp_path))

    def get_builder(soc, *args, **kwargs):
        def build(*args, **kwargs):
            soc.platform.output_dir = str(tmp_path)
            soc.finalize()
        builder.soc = soc
        builder.build.side_effect = build
        return builder

    with monkeypatch.context() as context:
        context.chdir(tmp_path)
        context.setattr(target, "Builder", get_builder)
        context.setattr(sys, "argv", [name, "--build", *args])
        target.main()
    assert builder.build.called

# Tests --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", get_names())
def test_target_options_elaborate(monkeypatch, tmp_path, name):
    if name in TARGET_EXCLUSIONS:
        pytest.skip(TARGET_EXCLUSIONS[name])
    if name in efinity_target_names() and not efinity_available():
        pytest.skip("Efinity toolchain not available.")
    errors = []
    for option in get_feature_options(name):
        if option in OPTION_EXCLUSIONS.get(name, {}):
            continue
        extra = OPTION_ARGS.get(name, {})
        args  = [option, *extra.get(None, []), *extra.get(option, [])]
        try:
            elaborate(monkeypatch, tmp_path, name, args)
        except (Exception, SystemExit) as e:
            errors.append(f"{' '.join(args)}: {type(e).__name__}: {e}")
    assert not errors, "\n".join(errors)
