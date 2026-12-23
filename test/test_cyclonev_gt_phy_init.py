# SPDX-License-Identifier: BSD-2-Clause

import shutil
import subprocess
from types import SimpleNamespace

import pytest

from litex_boards.targets.altera_cyclonev_gt_devkit import (
    _ETH_PHY_INIT_C, _ETH_PHY_INIT_MAKEFILE, add_eth_phy_init,
)


def test_phy_init_package_registration(tmp_path):
    packages, libraries = [], []
    builder = SimpleNamespace(
        soc=SimpleNamespace(cpu_type="vexriscv"),
        software_dir=str(tmp_path / "custom-software"),
        add_software_package=lambda *args, **kwargs: packages.append((args, kwargs)),
        add_software_library=lambda *args, **kwargs: libraries.append((args, kwargs)),
    )
    add_eth_phy_init(builder)
    source = tmp_path / "custom-software" / "libc5gt_eth"
    assert (source / "phy.c").read_text() == _ETH_PHY_INIT_C
    assert (source / "Makefile").read_text() == _ETH_PHY_INIT_MAKEFILE
    assert packages == [(("libc5gt_eth",), {"src_dir": str(source)})]
    assert libraries == [(("libc5gt_eth",), {"always_link": True})]


def test_cpu_less_build_does_not_register_bios_package(tmp_path):
    builder = SimpleNamespace(soc=SimpleNamespace(cpu_type=None), output_dir=str(tmp_path))
    add_eth_phy_init(builder)
    assert list(tmp_path.iterdir()) == []


@pytest.fixture(scope="module")
def phy_init_model(tmp_path_factory):
    cc = shutil.which("cc")
    if cc is None:
        pytest.skip("A host C compiler is required for the BIOS initialization model")
    root = tmp_path_factory.mktemp("c5gt_phy_init")
    (root / "bios").mkdir()
    (root / "libliteeth").mkdir()
    (root / "bios" / "init.h").write_text("#define define_init_func(f)\n")
    (root / "libliteeth" / "mdio.h").write_text(
        "int mdio_read(int phy, int reg);\nvoid mdio_write(int phy, int reg, int value);\n")
    (root / "system.h").write_text("void busy_wait(unsigned int ms);\n")
    (root / "phy.c").write_text(_ETH_PHY_INIT_C)
    (root / "model.c").write_text(r'''
#include <assert.h>
#include <stdlib.h>
#include "phy.c"

static unsigned short regs[32];
static int scenario, phy_addr, writes, reset_reads;
static unsigned int waited;

int mdio_read(int phy, int reg)
{
    if (scenario == 2 || phy != phy_addr)
        return 0xffff;
    if (reg == 2)
        return 0x0141;
    if (reg == 3)
        return scenario == 3 ? 0xdead : 0x0cc2;
    if (reg == 0 && (regs[0] & 0x8000)) {
        reset_reads++;
        if (scenario != 4)
            regs[0] &= ~0x8000;
    }
    return regs[reg];
}

void mdio_write(int phy, int reg, int value)
{
    assert(phy == phy_addr);
    writes++;
    regs[reg] = value;
}

void busy_wait(unsigned int ms)
{
    waited += ms;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = atoi(argv[1]);
    phy_addr = scenario == 1 ? 7 : scenario == 5 ? 31 : 0;
    regs[4] = 0x01e1;
    regs[9] = 0x0f00;
    regs[20] = 0x0c60;
    regs[27] = 0x848b;
    cyclonev_gt_eth_init();
    if (scenario == 2 || scenario == 3) {
        assert(writes == 0);
        assert(waited == 50);
    } else {
        assert(regs[22] == 0);
        assert(regs[20] == 0x0ce2);
        assert(regs[27] == 0x048b);
        if (scenario == 4) {
            assert(writes == 4);
            assert(reset_reads == 500);
            assert(waited == 550);
            assert(regs[4] == 0x01e1 && regs[9] == 0x0f00);
        } else {
            assert(writes == 7);
            assert(reset_reads == 1);
            assert(waited == 50);
            assert(regs[4] == 0x0001);
            assert(regs[9] == 0x0e00);
            assert(regs[0] == 0x1200);
        }
    }
    return 0;
}
''')
    binary = root / "model"
    subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-I", str(root), str(root / "model.c"), "-o", str(binary)], check=True)
    return binary


@pytest.mark.parametrize("scenario", range(6), ids=[
    "phy-address-0", "phy-address-7", "missing-phy", "wrong-model",
    "reset-timeout", "phy-address-31",
])
def test_phy_init_register_sequence(phy_init_model, scenario):
    result = subprocess.run([str(phy_init_model), str(scenario)],
                            text=True, capture_output=True, check=True)
    if scenario == 2 or scenario == 3:
        assert "not found" in result.stdout
    elif scenario == 4:
        assert "reset timed out" in result.stdout
    else:
        assert "RGMII-ID 1000/full" in result.stdout
