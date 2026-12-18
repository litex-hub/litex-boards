# Adapteva Parallella

The platform supports the Parallella-I pinout on the XC7Z010-CLG400 and
XC7Z020-CLG400. Select the part before building. The 7010 exposes 12 expansion
GPIO pairs and the 7020 exposes 24. Use `gpio:p0` and `gpio:n0` through the
last pair in a platform extension with the I/O standard for your hardware.

| Platform resource | Signals |
| --- | --- |
| `epiphany_reset_n`, `epiphany_clk` | Epiphany reset and FPGA-generated differential reference clock |
| `elink_rx` | Eight Epiphany-to-FPGA data pairs, link clock and frame |
| `elink_tx_rd_wait`, `elink_tx_wr_wait` | Epiphany-to-FPGA backpressure |
| `elink_tx` | Eight FPGA-to-Epiphany data pairs, link clock and frame |
| `elink_rx_wait` | FPGA-to-Epiphany read and write backpressure |
| `hdmi` | Parallel transmitter input and interrupt, where fitted |
| `ps_i2c`, `turbo_mode`, `prog_io` | Board control signals |

The eLink resources describe the physical interface. An eLink controller
needs differential buffers and source-synchronous timing constraints. The
default CSR build leaves the PL board pins unused and uses the board's existing PS
boot configuration for DDR and MIO.

Pin references are the [common XDC](https://github.com/parallella/parallella-hw/blob/a6bcdf844c56366525bef73d3355c75bba19e3f5/archive/constraints/parallella_z70x0_loc.xdc)
and the [7020 GPIO supplement](https://github.com/parallella/parallella-hw/blob/a6bcdf844c56366525bef73d3355c75bba19e3f5/archive/constraints/parallella_z7020_loc.xdc).

## Build and check the CSR target

Use Vivado with the selected part installed and put `bootgen` on PATH for
the PCAP binary.

```sh
python -m litex_boards.targets.adapteva_parallella --variant z7010 --build
```

The target writes `build/parallella-z7010/parallella.bit` and, with bootgen,
`parallella.bit.bin`. The PS GP0 AXI port exposes an ID register at
`0x40000000` (value `0x4c545850`) and a writable scratch register at
`0x40000004` (reset value `0x12345678`).

## Linux image and FPGA loading

Build a Parallella SD card image with Debian 13 userspace and a Linux 6.18
LTS kernel for either Zynq variant. [fpga-linux](https://github.com/boondocklabs/fpga-linux)

From a running Linux system, use `sudo parallella-fpga-load parallella.bit.bin`
to program the Zynq FPGA. To load the generated bitstream at boot, configure
U-Boot to program the FPGA before it starts Linux.

## Enable HDMI output

On a board fitted with the ADV7513 and micro-HDMI connector, add
`--with-hdmi` for a 1280×720 at 60 Hz color-bar test pattern. Add
`--hdmi-mode 1080p60` for 1920×1080 at 60 Hz with a 148.5 MHz pixel clock. The option
works with either Zynq variant and can be combined with the eLink options.
The FPGA drives the ADV7513's 16-bit YCbCr 4:2:2 input. Linux configures
the transmitter at address `0x39` on the board's PS I²C0 bus
(`e0004000.i2c`), which is also used by the Epiphany power regulator.

```sh
python -m litex_boards.targets.adapteva_parallella --variant z7010 \
    --with-hdmi --build --output-dir build/parallella-hdmi
```

Copy `parallella.bit.bin` and
`litex_boards/prog/parallella_hdmi_init.sh` to the board. With the display
connected and PL clients stopped, load the bitstream and configure the
transmitter. The script uses `i2ctransfer` from `i2c-tools` and the Linux
`i2c-dev` interface. Use the bus number for `e0004000.i2c` shown by
`i2cdetect -l`. This example uses bus 0.

```sh
sudo parallella-fpga-load parallella.bit.bin
sudo modprobe i2c-dev
i2cdetect -l
sudo sh parallella_hdmi_init.sh 0
```

The display should show eight vertical bars from white at the left to
black at the right. The signaling and setup follow the
[ADV7513 programming guide](https://www.analog.com/media/en/technical-documentation/user-guides/adv7513_programming_guide.pdf).

### Hardware text display

Use `--with-hdmi-text --hdmi-mode 1080p60` to build a 240×67 text display.
At 720p60 it is 160×45. The FPGA renders the
[Spleen 8×16 font](https://github.com/fcambus/spleen) at its native size.
It scans character and color data directly from dual-port block RAM
while Linux writes through the PS GP0 AXI port.

After loading the bitstream and initializing the ADV7513 as above, copy
`litex_boards/prog/parallella_hdmi_text.py` to the board and write a line:

```sh
sudo python3 parallella_hdmi_text.py --row 3 --column 4 --foreground 14 'Hello from Linux'
```

The two character pages at `0x40008000` and `0x40010000` each occupy a 32 KiB MMIO window. Cells
are packed in row-major order as little-endian 16-bit values. Bits 7:0
hold printable ASCII. Bits 11:8 and 15:12 hold the foreground and
background palette indices, respectively. The palette follows the
16 ANSI colors, with black at 0 and white at 15. The 32-bit
register at `0x40000080` reads `0x54585431` for text builds. The register
at `0x40000084` holds columns in bits 15:0 and rows in bits 31:16.
The `FLIP` signature at `0x40000088` identifies double-buffered gateware.
Read the current front page from bit 0 at `0x4000008c`, fill the other
page, and write its index to `0x40000090`. Scanout switches at the start
of vertical blanking. Wait for the new front page before reusing the old
one. The [Rust text driver](https://github.com/boondocklabs/litex-parallella/tree/main/hdmi-driver)
provides a character device for this interface.

### HDMI audio

Add `--with-hdmi-audio` to enable 48 kHz, 16-bit stereo playback through
the LiteX `PCM` core and `SPDIFTransmitter`.
[LiteX S/PDIF core](https://github.com/enjoy-digital/litex/blob/master/litex/soc/cores/audio/spdif.py)

Audio works with the text screen or color bars. The Parallella PCB routes
S/PDIF from the FPGA to the ADV7513. The transmitter's I²S inputs are tied low.

After loading the audio-enabled bitstream, initialize the ADV7513 with
`sudo sh parallella_hdmi_init.sh 0 --audio`. Copy
`litex_boards/prog/parallella_hdmi_audio.py` to the board and play a stereo
16-bit 48 kHz PCM WAV with `sudo python3 parallella_hdmi_audio.py sample.wav`.

The audio CSRs start at `0x400000a0`. The four words are the `PCM1`
signature, the stereo sample (left in the low 16 bits), the FIFO-ready
flag, and a wrapping count of stereo frames consumed by the transmitter.

## Linux driver and benchmark tools

The Rust kernel module and Linux tools live in the standalone
`litex-parallella` repository. For the shared build host checkout, use
`/data/fpga/litex-parallella`. Build the `parallella` Rust CLI using the instructions in that repository.
Its `elink-driver/` directory contains the kernel module.

## Enable Epiphany eLink

The optional [litex-parallella package](https://github.com/boondocklabs/litex-parallella)
provides the native Migen eLink controller and DMA engines. The controller
uses Xilinx I/O and clock primitives. Enable it with:

```sh
python -m litex_boards.targets.adapteva_parallella --variant z7010 --build \
    --with-elink --output-dir build/parallella-elink
```

Install the package checkout in the LiteX environment
with `python -m pip install -e /path/to/litex-parallella` before using
`--with-elink`. Alternatively, pass `--elink-source /path/to/litex-parallella`
to select a particular checkout and enable eLink directly. The basic CSR
target needs neither the package nor an eLink option.

The native PHY defaults to 400 MHz TX and 300 MHz RX, with the 600 MHz
Epiphany reference generated by an MMCM and BUFIO. Select 300 MHz TX with
`--elink-tx-frequency 300`. TX and RX support sequential 64-bit write
bursts. TX sends a full packet to start a burst, then keeps FRAME asserted
to send only the payload for each consecutive write. Backpressure ends
the burst after the current payload. Consecutive full packets, including
read requests, use the low FRAME pair at the start of each header to
separate packets without an additional idle group.
Dual-clock packet FIFOs carry traffic into and out of the PS domain. Early
backpressure reserves 48 receive FIFO slots for packets already in flight.

The design uses the board's 100 MHz PS FCLK0. GP0 continues to serve the LiteX
CSRs. GP1 serves the eLink control registers at `0x810f0200` and the Epiphany
address space beginning at `0x80800000`. Host MMIO can access Epiphany cores.
Epiphany access to the reserved DDR window is available with `--with-elink-ddr`.

On the Parallella Linux image, stop PL users and program the generated
`parallella.bit.bin` with `sudo parallella-fpga-load parallella.bit.bin`.
Use `sudo parallella control test` to verify a 32-bit read/write
round trip to the idle Epiphany core at row 32, column 8. The test restores
the original SRAM word. Run the test before starting any Epiphany program.

The GP0 status CSR at `0x40000008` reports RX ready in bit 0 and Epiphany
out of reset in bit 1. The smoke test requires both bits before accessing GP1.

The diagnostic CSR at `0x4000000c` reports TX MMCM lock in bit 0,
IDELAYCTRL readiness in bit 1, and a Gray-coded RX clock edge counter
in bits 9:2. The eLink build connects PS I2C0 via EMIO to the board's
power controller. The chip reset/enable register at GP1 `0x810f0200`
retains the Linux driver ABI. Write 3 to assert reset, then 0 to enable.

The archived board net names use the Epiphany perspective. The LiteX
resources follow the FPGA port directions in the working Parabuntu design.
The FPGA receives on K17/K18 and transmits on F16/F17. CCLK remains on
H16/H17 and Epiphany reset remains on G14.

On the Zynq-7010, Linux FPGA Manager loaded the corrected design on a running
Debian kernel. RX locked, Linux read core ID `0x808`, and two SRAM write/read
patterns passed at `0x80807ffc`. The test restored the original SRAM word.

## Benchmark eLink DMA

Add `--with-elink-dma` to the eLink build command and load the resulting PCAP
binary with `parallella-fpga-load`. The DMA engine copies 1 to 4096 32-bit words
between FPGA staging RAM at `0x40004000` and the upper 16 KiB of local SRAM
on core `0x808` at `0x80804000`. It shares the eLink AXI slave with GP1.
The engine uses single-word AXI transactions and does not access PS DDR.

Set the word count at `0x40000014`, then write 1 to `0x40000010` to read from
the core or 3 to write to it. Status at `0x40000018` reports busy in bit 0,
error in bit 1, and idle in bit 2. Serialize access to the staging buffer and
avoid accessing the target SRAM concurrently. Use an idle Epiphany core.

Run `sudo parallella bench staging`. The benchmark checks each DMA round trip and restores the original
core SRAM contents. It reports command-to-completion and host rates. The
host write rate includes filling staging RAM. The host read rate includes
reading and checking the staging RAM contents.

## DMA between DDR and Epiphany SRAM

Build with `--with-elink-hp-dma --vivado-route-directive Explore` in place of
`--with-elink-dma`. This variant uses the boot-configured 64-bit HP0 port.
The HP0 engine issues up to sixteen 64-bit beats per burst. A 32-entry
FIFO overlaps DDR bursts with eLink packets carrying 64-bit payloads.
DDR reads for host-to-Epiphany transfers can have four bursts outstanding.
The engine issues addresses independently of the ordered read data channel.
The DMA frontend allows sixteen tagged read requests in flight and retires
responses in order. A final 32-bit word uses a 32-bit packet. GP1 keeps its
32-bit MMIO frontend. The Rust driver uses the same coherent DDR buffer ABI.

Build the module in `elink-driver` with the same Rust-enabled kernel
build tree, architecture, and toolchain used for the running kernel. Load the
HP0 bitstream first, then insert `parallella_elink_hp.ko`. Close the device and
remove the module before changing bitstreams.

The root-only `/dev/parallella-elink-hp` device provides one exclusive
16 KiB coherent DDR allocation, mapped with `mmap` at offset zero. The
`_IOW('E', 1, uint32_t)` and `_IOW('E', 2, uint32_t)` ioctls take a byte
count and transfer to and from core `0x808` SRAM at `0x80804000`.
Keep the Epiphany core idle during the benchmark.

Run `sudo parallella bench mapped`. The
host rates include filling the mapped DDR buffer for writes and checking
it for reads. The test independently checks Epiphany SRAM over GP1 and
restores the original contents outside the timed interval.

For CPU consumption of read data, `_IOW('E', 3, uint32_t[2])` accepts a
byte count followed by an ARM userspace destination address. The driver
DMAs into private cacheable DDR pages, synchronizes DMA ownership, and
copies the result into the caller's buffer. The coherent mmap and existing
ioctls remain available. The benchmark defaults to the cacheable mmap path below.
Use `bench copy` for the copy ioctl or `bench coherent` for the original mmap path.
The read ioctl rate includes any cache maintenance and copy in that ioctl.

Map 16 KiB at byte offset `0x4000` using `PROT_READ` and `MAP_SHARED`.
Then pass a pointer to the byte count to `_IOW('E', 4, uint32_t)`.
The driver synchronizes the cached pages for HP0 before submission and for
the CPU after completion. Read the mapping after the ioctl returns
successfully and finish consuming it before issuing another cached read.
The next cached read replaces the data. The mapping is read-only.

For double-buffered reads, map two 16 KiB read-only shared slots at offsets
`0x4000` and `0x8000`. Submit a read with `_IOW('E', 5, uint32_t[2])`,
passing the slot number (0 or 1) and byte count. Wait with
`_IOW('E', 6, uint32_t)`, passing the pending slot number. The driver
synchronizes that slot for the CPU before wait returns successfully.
Keep access to a slot outside its submit-to-wait interval. Finish consuming
a slot before submitting it again. A read to the other slot can run while
the CPU consumes the completed slot. Only one transfer can be in flight.

Run `sudo parallella bench double` for double-buffering or
`sudo parallella bench single` for a serial baseline using the same ioctls. Both modes time read
submission, completion and full data verification. They prepare and
restore the SRAM source outside the timed intervals.

HP0 accepts up to four outstanding DDR write bursts. Read completion
waits for all write responses. The last Epiphany-to-DDR transfer leaves
these counters at offsets from the LiteX CSR base `0x40000000`.
Read them after completion and before submitting another read.

| Offset | Counter |
| --- | --- |
| 0x20 | Active read cycles |
| 0x24 | Cycles waiting for the next eLink response to retire |
| 0x28 | Cycles when a ready response could not enter the DDR FIFO |
| 0x2c | Cycles with HP0 write address valid and not ready |
| 0x30 | Cycles with HP0 write data valid and not ready |
| 0x34 | Cycles waiting for write responses after the final data beat, excluding response handshakes |
| 0x38 | Peak accepted write bursts awaiting responses |

Cycle counts are at 100 MHz and stall categories can overlap.

In-order eLink replies can bypass the reorder buffer into the DDR FIFO.
Retiring a reply returns an outstanding-read credit in the same cycle.
Out-of-order replies still use the tagged reorder buffer.

| Offset | Additional read counter |
| --- | --- |
| 0x3c | Cycles blocked by transmit packet backpressure |
| 0x40 | Cycles at the outstanding-read limit with requests left to issue |
| 0x44 | Cycles with a read outstanding and no response arriving |
| 0x48 | Accepted responses arriving ahead of the next tag to retire |

Run `sudo parallella bench push` to use core 0x808 DMA0.
The Rust driver arms the selected cacheable slot with
`_IOW('E', 7, uint32_t[2])` using the same slot and byte count layout as
the pull submit ioctl. Push lengths must be multiples of eight bytes.
The benchmark then starts DMA0 using a descriptor in local SRAM.
The FPGA accepts sequential 64-bit writes starting at eLink address
`0x8e000000` and writes them into the armed DDR buffer through HP0.
The destination on the eLink packet never becomes a PS DDR address.
The existing wait ioctl synchronizes the cache after all HP0 writes complete.
The benchmark requires an idle core and idle DMA channels, and restores
the descriptor and source SRAM after testing.

## Cache-coherent DDR DMA through the Zynq ACP

Use `--with-elink-acp-dma` in place of `--with-elink-hp-dma`. This routes the
same DMA engine to the 64-bit ACP at 100 MHz. Coherent writes use four-beat
cache-line bursts and split a partial final word when required by the ACP.
The ACP uses secure AXI transactions to match the Parallella Linux boot
configuration. The optional external DDR aperture still uses HP1.

When the selected eLink package supports split panel DMA, the target also
connects HP0 for panel reads. The coherent path still uses ACP, and the
panel HP0 capability is reported by the CSR at offset `0x78`.

The CSR at offset `0x54` reports `0x41435031` for ACP gateware. The Rust
driver uses that signature to configure coherent allocations and omit
explicit cache synchronization. The two read slots still have separate CPU
and DMA ownership. Use the existing `parallella bench` modes to compare ACP
with HP0. Unload the module before switching between the two bitstreams.

## External DDR for Epiphany programs

Build the DDR DMA target with `--with-elink-ddr` and either DMA port option.
The optional HP1 path translates eLink addresses `0x8e000000–0x8fffffff`
to the Zynq DDR carve-out at `0x3e000000–0x3fffffff`. Use the Parallella
Linux device tree with System RAM ending at `0x3dffffff`.

The GP0 CSR at offset `0x4c` reports the capability signature `0x44445231`.
Offset `0x50`, bit 0, enables the external DDR path. The path starts disabled.
The `parallella run` command checks the running memory map, loads the ELF,
then enables the path before starting the workgroup. While enabled, incoming
writes in the DDR window go to HP1. `parallella control reset` disables this
route so the existing HP0 push benchmark can use the same eLink address.

## Native controller validation

The native Migen controller was checked on a Parallella Zynq-7010 using
Vivado 2026.1 at both 300 MHz TX / 300 MHz RX and 400 MHz TX / 300 MHz RX. A four-core ELF workgroup at
`0x808`, `0x809`, `0x848`, and `0x849` read initialized shared DDR and
zero-filled BSS, then wrote distinct results back through HP1. SRAM and
DDR contents were restored and verified. Linux kept the same boot ID.
The existing Rust driver also passed mapped, double-buffered, and
Epiphany-initiated push DMA checks through HP0.

Build that configuration with the `litex-parallella` package installed.

```sh
python -m litex_boards.targets.adapteva_parallella --variant z7010 --build \
    --with-elink --with-elink-hp-dma --with-elink-ddr --elink-tx-frequency 400 \
    --vivado-place-directive ExtraTimingOpt --vivado-route-directive Explore \
    --output-dir build/parallella-native
```

Protocol simulations cover complete packets, burst continuations, FIFO
ordering/backpressure across independent clocks, and atomic word stores
to Epiphany control registers:

```sh
python -m pytest -q test/test_parallella_elink.py
```
