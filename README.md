
                                  __   _ __      _  __    ___                   __
                                 / /  (_) /____ | |/_/___/ _ )___  ___ ________/ /__
                                / /__/ / __/ -_)>  </___/ _  / _ \/ _ `/ __/ _  (_-<
                               /____/_/\__/\__/_/|_|   /____/\___/\_,_/_/  \_,_/___/

                                              LiteX boards files

                                     Copyright 2012-2026 / LiteX-Hub community

[![](https://github.com/litex-hub/litex-boards/workflows/ci/badge.svg)](https://github.com/litex-hub/litex-boards/actions) ![License](https://img.shields.io/badge/License-BSD%202--Clause-orange.svg) [![Ask DeepWiki](https://img.shields.io/badge/DeepWiki-Ask-blue)](https://deepwiki.com/litex-hub/litex-boards)

[> EBAZ4203 (Zynq-7000 PS7 + Blinky + NAND Boot)
-------------------------------------------------

Notes for building, booting, and verifying LiteX on the Ebang **EBAZ4203** control board (`xc7z010-clg400-1`). Also available at [docs/ebaz4203.md](docs/ebaz4203.md).

### Hardware Summary

| Item | Details |
| --- | --- |
| SoC | Xilinx Zynq-7000 `XC7Z010-CLG400` (dual-core ARM Cortex-A9 @ 666 MHz + Artix-7 PL) |
| PS Clock | 33.333 MHz crystal feeding the PS only (PL pin `N18` is not connected) |
| PL Fallback Clock | `STARTUPE2` `CFGMCLK` (~100 MHz via `BUFG`) when `--cpu-type` is not `zynq7000` |
| PS DDR3 | 512 MiB, single 16-bit chip (`EM6GE16EWXD-12H`, configured as `MT41J256M16 RE-125`, `16 Bit`, 533 MHz) |
| PS NAND Flash | 128 MiB 8-bit SLC NAND (`S34ML01G100TF100`, `MIO 0, 2..14`, default `BOOT=NAND(0x4)`) |
| PS MIO Voltage | Bank 0 & Bank 1 set to `LVCMOS 3.3V` |
| PS BIOS Console | `UART1` on mainboard header **J7** (`MIO 24` = TX, `MIO 25` = RX, 115200 8N1) |
| PL Serial (optional) | `DATA3` header pins 19/20 (`V20` TX, `U19` RX, `LVCMOS33`) |
| LEDs | `user_led0` = `W14` (Red, active-low), `user_led1` = `W13` (Green, active-low) |

> **Note:** `PS UART1` is configured directly in `ps7_config` (`litex_boards/platforms/ebaz4203.py`) rather than via `cpu.add_uart(1, "MIO 24 .. 25")`, letting Vivado set the MIO 24/25 directions, `LVCMOS 3.3V` IO type, slew rate, clock, and 115200 baud registers properly.

### Prerequisites

- AMD/Xilinx **Vivado** (tested with 2025.2) with `vivado` and `xsdb` in `PATH`
- **ARM bare-metal toolchain** (`arm-none-eabi-gcc`) in `PATH` (for `--cpu-type zynq7000` BIOS compilation)
- Serial adapter connected to mainboard header **J7** (`115200 8N1`)
- JTAG adapter (tested with Digilent JTAG-HS2)

```sh
export PATH="/path/to/venv/bin:/path/to/AMD/2025.2/Vivado/bin:/path/to/AMD/2025.2/gnu/aarch32/lin/gcc-arm-none-eabi/bin:$PATH"
```

### Zynq-7000 Hard-Core Mode (`--cpu-type zynq7000`)

In hard-core mode:
- The PS7 `FCLK0` (default 50 MHz) drives the LiteX `sys` clock domain.
- The PS7 `M_AXI_GP0` master bridges to the LiteX Wishbone/CSR bus at `0x40000000`.
- The LiteX BIOS runs on ARM Cortex-A9 from PS DDR3 (`0x00100000`–`0x1FFFFFFF`).
- `LedChaser` drives `W14`/`W13` autonomously in `_CHASER_MODE` after configuration.

Build:

```sh
python3 -m litex_boards.targets.ebaz4203 --cpu-type zynq7000 --build
```

Outputs include `build/ebaz4203/gateware/ebaz4203.bit`, `build/ebaz4203/gateware/ebaz4203.gen/sources_1/ip/Zynq/ps7_init.tcl`, and `build/ebaz4203/software/bios/bios.elf`.

> If `ps7_config` or `set_libxil()` parameters change, clean stale `build/ebaz4203/gateware` and `build/ebaz4203/software/{libxil,libbase,bios}/*.{o,d,a,elf,bin}` before rebuilding (keep `build/ebaz4203/software/libxil/embeddedsw` to avoid re-cloning).

Boot & load bitstream over JTAG:

```sh
python3 -m litex_boards.targets.ebaz4203 --cpu-type zynq7000 --load
```

This generates `build/ebaz4203/gateware/ps7_boot.tcl` and invokes `xsdb` with:

```tcl
connect
targets -set -filter {name =~ "APU"}
rst -system
after 500
targets -set -filter {name =~ "ARM*#0"}
stop
rst -processor
source build/ebaz4203/gateware/ebaz4203.gen/sources_1/ip/Zynq/ps7_init.tcl
ps7_init
fpga build/ebaz4203/gateware/ebaz4203.bit
ps7_post_config
dow build/ebaz4203/software/bios/bios.elf
con
disconnect
```

Two ordering details matter on Zynq-7000:
1. **`rst -processor`** runs after `stop` to clear any MMU/cache configuration left by NAND boot firmware; otherwise `dow` fails with `MMU section translation fault`.
2. **`fpga`** runs **after `ps7_init` and before `ps7_post_config`** so PS–PL level shifters and `FCLK_RESET0_N` stay enabled.

Verify console & PL CSRs on J7 (`115200 8N1`, e.g. `litex_term /dev/ttyUSB1`):

```text
mem_read 0x40000800 64          # identifier_mem ("LiteX SoC on EBAZ4203")
mem_write 0x40000004 0x12345678 # ctrl_scratch
mem_read 0x40000004             # expects 0x12345678
mem_read 0x40000008             # ctrl_bus_errors (expects 0x00000000)
mem_read 0x40001000             # leds_out (read-only keeps LedChaser blinking)
```

> Writing to `leds_out` (`0x40001000`) switches `LedChaser` from autonomous blinking (`_CHASER_MODE`) to manual control (`_CONTROL_MODE`).
> The `BIOS CRC failed` message during JTAG boot is expected because `crcfbigen` patches `bios.bin`, not `bios.elf`.

### Standalone NAND Boot (`BOOT.BIN`)

The EBAZ4203 boots from onboard 128 MiB 8-bit SLC NAND (`S34ML01G100TF100`, `BOOT=NAND(0x4)`) by default. `ps7_config` enables the SMC NAND controller on `MIO 0 2.. 14` with 100 MHz timings matching `CYC=0x00449B66`.

Build a Zynq FSBL (`fsbl.elf`) from Xilinx `embeddedsw` (`lib/sw_apps/zynq_fsbl`) with `xnandps`, `devcfg`, `PS7_POST_CONFIG`, and the Vivado-generated `ps7_init.{c,h}` (must fit in the `0x30000` OCM region), then package it with `ebaz4203.bit` and `bios.elf`:

```bif
the_ROM_image:
{
    [bootloader] build/ebaz4203/software/fsbl/fsbl.elf
    build/ebaz4203/gateware/ebaz4203.bit
    build/ebaz4203/software/bios/bios.elf
}
```

```sh
bootgen -arch zynq -image build/ebaz4203/boot.bif -w -o build/ebaz4203/BOOT.BIN
bootgen -arch zynq -read build/ebaz4203/BOOT.BIN
```

Vitis 2025.2 `rdi_zynq_flash` (`program_flash`) fails to run its `mini u-boot` helper when the board is strapped for `BOOT=NAND(0x4)`. Instead, load `BOOT.BIN` to DDR3 (`0x02000000`) via `xsdb dow -data` and run a bare-metal flasher built with Xilinx's `xnandps` driver (same HW ECC and bad-block skipping as Zynq-7000 BootROM and FSBL `NandAccess()`), programming `SMC set_cycles=0x00449B66` before erasing, writing from block 0, and reading back to byte-verify.

After flashing, a full power cycle or `xsdb` system reset (`rst -system`, with no JTAG bitstream/ELF loading) boots directly from NAND:
1. FSBL initializes DDR3 and NAND (`Boot mode is NAND`, `NAND Init Done`).
2. FSBL loads `ebaz4203.bit` via PCAP (`DMA Done !`, `FPGA Done !`) and enables PS–PL level shifters via `ps7_post_config()`.
3. FSBL hands off to `bios.elf` at `0x00100000` (`SUCCESSFUL_HANDOFF`).
4. LiteX BIOS comes up on J7 `UART1` (`115200 8N1`) and `LedChaser` blinks `W14`/`W13`.

### PL-Only Blinky Mode (`--cpu-type null`)

```sh
python3 -m litex_boards.targets.ebaz4203 --cpu-type null --build --load
```

### Troubleshooting & Verified Status

- **`DAP (APB AP transaction error, DAP status 0x30000021)` with no `APU` target in `xsdb`:** A JTAG adapter without `SRST`/`POR` pins (such as JTAG-HS2) cannot clear a wedged DAP state. Power-cycle the board completely (unplug and replug power) and retry.
- **NAND vs. JTAG:** JTAG loading (`--load`) does not modify NAND flash. Flashing `BOOT.BIN` overwrites blocks starting at offset `0x0`. Note that a JTAG session arms the Cortex-A9 reset vector catch, so a warm reset may appear unresponsive until power-cycled.
- **Verified status (Vivado 2025.2):** Timing met (`WNS = +1.005 ns`, `WHS = +0.015 ns`, `WPWS = +9.500 ns`), 512 MiB DDR3 read/write verified without aliasing, `BOOT.BIN` (`2,193,920` bytes, 17 blocks, 0 bad blocks) flashed and byte-verified to NAND, standalone NAND boot verified (FSBL → `ebaz4203.bit` → LiteX BIOS on J7 UART1), AXI GP0 CSR read/write verified, and `LedChaser` blinking `W14`/`W13`.


[> Intro
--------
<figure>
<p align="center">
<img src="https://user-images.githubusercontent.com/1450143/88511626-73792100-cfe5-11ea-8d3e-dbeea6314e15.JPG">
</p>
<figcaption>
<p align="center">
From the very tiny Fomu to large PCIe accelerator boards....
</p>
</figcaption>
</figure>

This repository contains the platforms/targets currently supported by LiteX:

- The platform provides the definition of the board: IOs, constraints, clocks, components + methods to load and flash the bitstream to it.
- The target provides a LiteX base design for the board that allows you to create a SoC (with or without a CPU) and integrate easily all the base components of your board: Ethernet, DRAM, PCIe, SPIFlash, SDCard, Leds, GPIOs, etc...

The targets can be used as a base to build more complex or custom SoCs. They are for example directly reused by the [Linux-on-LiteX-VexRiscv](https://github.com/litex-hub/linux-on-litex-vexriscv) project that is just using a specific configuration (Linux-capable CPU, additional peripherals). Basing your design on provided targets helps reduce code duplication between various projects.

First make sure to install LiteX correctly by following the [installation guide](https://github.com/enjoy-digital/litex/wiki/Installation) and have a look at the [LiteX's wiki](https://github.com/enjoy-digital/litex/wiki) for [tutorials](https://github.com/enjoy-digital/litex/wiki/Tutorials-Resources),  [examples of projects](https://github.com/enjoy-digital/litex/wiki/Projects) and more information to use/build FPGA designs with it.

Each target provides a default configuration with a CPU, ROM, SRAM, UART, DRAM (if available), Ethernet (if available), etc... that can be simply built and loaded to the FPGA with:

    $ python3 -m litex_boards.targets.<board> --build --load

You can then open a terminal on the main UART of the board and interact with the LiteX BIOS:

<p align="center"><img src="https://raw.githubusercontent.com/enjoy-digital/litex/master/doc/bios_screenshot.png"></p>

**Build/Compilation behavior:**
- python3 -m litex_boards.targets.board : Test LiteX/Migen syntax but does not generate anything.
- Add `--build` to generate the SoC/Software headers and run the Software/Gateware compilation.
- Add `--no-compile` to disable the Software/Gateware compilation.
- Add `--no-compile-software` to disable the Software compilation.
- Add `--no-compile-gateware` to disable the Gateware compilation.

But this is just the starting point to create your own hardware! You can then:

- Change the CPU: add `--cpu-type=lm32, microwatt, serv, rocket, etc... `
- Change the Bus standard: add `--bus-standard=wishbone, axi-lite`
- Enable components: add `--with-ethernet --with-etherbone --with-sdcard etc...`
- Plug Pmod modules: add `--pmod pmoda=gpio --pmod pmodb=i2c`, see the [extensions guide](docs/extensions.md) for Pmods, daughterboards, carriers and docks.
- [Load application code to the CPU](https://github.com/enjoy-digital/litex/wiki/Load-Application-Code-To-CPU) over UART/Ethernet/SDCard, etc...
- Create a bridge with your computer to easily [access the main bus of your SoC](https://github.com/enjoy-digital/litex/wiki/Use-Host-Bridge-to-control-debug-a-SoC).
- Add a Logic Analyzer to your SoC to easily [observe/debug your design](https://github.com/enjoy-digital/litex/wiki/Use-LiteScope-To-Debug-A-SoC).
- Simulate your SoC and interact with it at decent speed with [LiteX Sim](https://github.com/enjoy-digital/litex/blob/master/litex/tools/litex_sim.py)/Verilator.
- Integrate external cores/CPU to create your own design.
- etc...

Please use `python3 -m litex_boards.targets.<board> --help` to see the various pre-built possibilities.

For contributions and cleanup work, see the [target/platform style guide](docs/board_target_style.md),
the [extensions guide](docs/extensions.md) and the generated [board inventory](docs/boards_inventory.md).

Hoping you will find this useful and enjoy it, please contribute back if you make improvements that could be useful to others or find issues!

**A question or want to get in touch? Our IRC channel is [#litex at irc.libera.chat](https://web.libera.chat/#litex)**


[> Supported boards
-------------------

LiteX-Boards currently supports > 150 boards from very various FPGA Vendors (Xilinx, Intel, Lattice, Efinix, Gowin, etc...)!
Some of these boards are fully open-hardware boards (Fomu, NeTV2, OrangeCrab, Butterstick, etc...) with FPGAs often supported by the open-source toolchains, some of them are repurposed off-the-shelf hardware (Colorlight 5A/I5/I9, SQRL Acorn CLE 215+, FK33, Siglent SDS1104X-E, Decklink Mini 4k, etc...) and we also of course support popular/regular FPGA dev boards :)


Most of the peripherals present are generally supported: DRAM, UART, Ethernet, SPI-Flash, SDCard, PCIe, SATA, etc... making LiteX-Boards' targets hopefully a good base infrastructure to create your own custom SoCs!

> **Note:** All boards with >= 32MB of memory and enough logic can be considered as Linux Capable, have a look at [Linux-on-LiteX-Vexriscv](https://github.com/litex-hub/linux-on-litex-vexriscv) project to try Linux on your FPGA board!


<figure>
<p align="center">
<img src="https://user-images.githubusercontent.com/1450143/156173620-355c6f1d-87dc-4dda-be45-910bf379ae9a.jpg">
</p>
<figcaption>
<p align="center">
Some of the supported boards, see yours? Give LiteX-Boards a try!
</p>
</figcaption>
</figure>

[> Boards list
---------------
    ├── adi_adrv2crr_fmc
    ├── adi_plutosdr
    ├── adiuvo_forgix
    ├── alchitry_au
    ├── alchitry_au_v2
    ├── alchitry_cu
    ├── alchitry_mojo
    ├── alchitry_pt_v2
    ├── alibaba_vu13p
    ├── alibaba_xcku3p
    ├── alientek_davincipro
    ├── aliexpress_rk_xcku5p
    ├── aliexpress_xc7k420t
    ├── aliexpress_xc7k70t
    ├── alinx_ax7010
    ├── alinx_ax7020
    ├── alinx_ax7035
    ├── alinx_ax7203
    ├── alinx_axau15
    ├── alinx_axu2cga
    ├── altera_agilex5e_065b_premium_devkit
    ├── altera_cyclonev_gt_devkit
    ├── analog_pocket
    ├── antmicro_artix_dc_scm
    ├── antmicro_datacenter_ddr4_test_board
    ├── antmicro_ddr5_test_board
    ├── antmicro_ddr5_tester
    ├── antmicro_lpddr4_test_board
    ├── antmicro_sdi_mipi_video_converter
    ├── antmicro_sodimm_ddr5_tester
    ├── arduino_mkrvidor4000
    ├── arrow_axe5000
    ├── avnet_aesku40
    ├── berkeleylab_marble
    ├── berkeleylab_obsidian
    ├── bochenjingxin_kintex7_basec
    ├── brisbaneSilicon_brs_100_gw1nr9
    ├── camlink_4k
    ├── colognechip_gatemate_evb
    ├── colorlight_5a_75x
    ├── colorlight_i5
    ├── colorlight_i9plus
    ├── decklink_intensity_pro_4k
    ├── decklink_mini_4k
    ├── decklink_quad_hdmi_recorder
    ├── digilent_arty
    ├── digilent_arty_s7
    ├── digilent_arty_z7
    ├── digilent_atlys
    ├── digilent_basys3
    ├── digilent_cmod_a7
    ├── digilent_eclypse_z7
    ├── digilent_genesys2
    ├── digilent_netfpga_sume
    ├── digilent_nexys4
    ├── digilent_nexys4ddr
    ├── digilent_nexys_video
    ├── digilent_pynq_z1
    ├── digilent_zedboard
    ├── ebaz4203
    ├── ebaz4205
    ├── efinix_t120_f576_dev_kit
    ├── efinix_t20_f256_dev_kit
    ├── efinix_t20_mipi_dev_kit
    ├── efinix_t8_f81_dev_kit
    ├── efinix_ti375_c529_dev_kit
    ├── efinix_ti60_f225_dev_kit
    ├── efinix_tz170_j484_dev_kit
    ├── efinix_xyloni_dev_kit
    ├── ego1
    ├── embedfire_rise_pro
    ├── enclustra_mercury_kx2
    ├── enclustra_mercury_xu5
    ├── enclustra_mercury_xu8_pe3
    ├── fairwaves_xtrx
    ├── fpc_iii
    ├── fpgawars_alhambra2
    ├── gadgetfactory_papilio_pro
    ├── gmm7550_usb3
    ├── gsd_butterstick
    ├── gsd_orangecrab
    ├── hackaday_hadbadge
    ├── hseda_xc7a35t
    ├── hyvision_pcie_opt01_revf
    ├── ice_v_wireless
    ├── icebreaker
    ├── icebreaker_bitsy
    ├── icepi_zero
    ├── intergalaktik_ulx5m_gs
    ├── isx_im1283
    ├── jungle_electronics_fireant
    ├── kosagi_fomu
    ├── kosagi_netv2
    ├── krtkl_snickerdoodle
    ├── lambdaconcept_ecpix5
    ├── lattice_certus_nx_versa
    ├── lattice_certuspro_nx_evn
    ├── lattice_certuspro_nx_versa
    ├── lattice_certuspro_nx_vvml
    ├── lattice_crosslink_nx_evn
    ├── lattice_crosslink_nx_vip
    ├── lattice_ecp5_evn
    ├── lattice_ecp5_vip
    ├── lattice_ice40up5k_evn
    ├── lattice_versa_ecp5
    ├── lckfb_ljpi
    ├── lilygo_t_fpga
    ├── limesdr_mini_v2
    ├── linsn_rv901t
    ├── litex_acorn_baseboard
    ├── litex_acorn_baseboard_mini
    ├── logicbone
    ├── machdyne_kolsch
    ├── machdyne_konfekt
    ├── machdyne_kopflos
    ├── machdyne_krote
    ├── machdyne_lakritz
    ├── machdyne_minze
    ├── machdyne_mozart_ml1
    ├── machdyne_mozart_ml2
    ├── machdyne_mozart_mx1
    ├── machdyne_mozart_mx2
    ├── machdyne_noir
    ├── machdyne_schoko
    ├── machdyne_vanille
    ├── machdyne_vivaldi_ml1
    ├── micronova_mercury2
    ├── microphase_a7_lite
    ├── microsoft_catapult_v3
    ├── microsoft_storey_peak
    ├── mist
    ├── mlk_cu07_ku15p
    ├── mlkpai_fs01_dr1v90m
    ├── mnt_rkx7
    ├── modretro_chromatic
    ├── modretro_m64
    ├── muselab_icesugar
    ├── muselab_icesugar_pro
    ├── myir_myc_j7a100t
    ├── myminieye_runber
    ├── newae_cw305
    ├── numato_aller
    ├── numato_mimas_a7
    ├── numato_nereid
    ├── numato_tagus
    ├── ocp_tap_timecard
    ├── olimex_gatemate_a1_evb
    ├── opalkelly_xem8320
    ├── opensourcesdrlab_kintex7
    ├── pano_logic_g2
    ├── puzhi_p7_starlite
    ├── puzhi_pz_a7xxt_kfb
    ├── qmtech_10cl006
    ├── qmtech_5cefa2
    ├── qmtech_5cefa5
    ├── qmtech_artix7_fbg484
    ├── qmtech_artix7_fgg676
    ├── qmtech_cyclone10_starterkit
    ├── qmtech_ep4ce15_starter_kit
    ├── qmtech_ep4cex5
    ├── qmtech_ep4cgx150
    ├── qmtech_kintex7_devboard
    ├── qmtech_wukong
    ├── qmtech_xc7a35t
    ├── qmtech_xc7k325t
    ├── quicklogic_quickfeather
    ├── qwertyembedded_beaglewire
    ├── radiona_ulx3s
    ├── radiona_ulx4m_ld_v2
    ├── radiona_ulx4m_ls_v2
    ├── rcs_arctic_tern_bmc_card
    ├── redpitaya
    ├── rz_easyfpga
    ├── saanlima_pipistrello
    ├── scarabhardware_minispartan6
    ├── seeedstudio_spartan_edge_accelerator
    ├── siglent_sds1104xe
    ├── signaloid_c0_microsd
    ├── simple
    ├── sipeed_slogic16u3
    ├── sipeed_tang_console
    ├── sipeed_tang_mega_138k
    ├── sipeed_tang_mega_138k_pro
    ├── sipeed_tang_mega_60k
    ├── sipeed_tang_nano
    ├── sipeed_tang_nano_20k
    ├── sipeed_tang_nano_4k
    ├── sipeed_tang_nano_9k
    ├── sipeed_tang_primer
    ├── sipeed_tang_primer_20k
    ├── sipeed_tang_primer_25k
    ├── sitlinv_a_e115fb
    ├── sitlinv_stlv7325_v1
    ├── sitlinv_stlv7325_v2
    ├── sitlinv_xc7k420t
    ├── sqrl_acorn
    ├── sqrl_fk33
    ├── sqrl_xcu1525
    ├── terasic_atum_a3_nano
    ├── terasic_c5g
    ├── terasic_de0nano
    ├── terasic_de10lite
    ├── terasic_de10nano
    ├── terasic_de1soc
    ├── terasic_de2_115
    ├── terasic_deca
    ├── terasic_sockit
    ├── tinyfpga_bx
    ├── trellisboard
    ├── trenz_c10lpek
    ├── trenz_c10lprefkit
    ├── trenz_cr00010
    ├── trenz_cyc1000
    ├── trenz_max1000
    ├── trenz_mega65
    ├── trenz_mf001_intel
    ├── trenz_mf_c10lp_001
    ├── trenz_mf_max10_001
    ├── trenz_s7mini
    ├── trenz_smf2000
    ├── trenz_te0710
    ├── trenz_te0711
    ├── trenz_te0725
    ├── trenz_te0741
    ├── trenz_te0890
    ├── trenz_tec0117
    ├── trenz_tel0025
    ├── trenz_tem0006
    ├── tul_pynq_z2
    ├── xilinx_ac701
    ├── xilinx_alveo_u200
    ├── xilinx_alveo_u250
    ├── xilinx_alveo_u280
    ├── xilinx_kc705
    ├── xilinx_kcu105
    ├── xilinx_kcu116
    ├── xilinx_kr260
    ├── xilinx_kv260
    ├── xilinx_sp605
    ├── xilinx_vc707
    ├── xilinx_vcu118
    ├── xilinx_vcu128
    ├── xilinx_zc706
    ├── xilinx_zcu102
    ├── xilinx_zcu104
    ├── xilinx_zcu106
    ├── xilinx_zcu216
    ├── xilinx_zybo_z7
    ├── ypcb_00338_1p1
    └── ztex213
