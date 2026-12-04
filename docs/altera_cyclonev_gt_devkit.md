# Cyclone V GT Development Kit Ethernet

The target supports the kit's Marvell 88E1111 in copper RGMII mode. Its RGMII
datapath uses fixed 125 MHz clocks, so the PHY must advertise 1000BASE-T full
duplex and provide both RX and TX clock delays. A physical link alone does not
confirm that the PHY's MAC-side interface matches the gateware.

When Ethernet or Etherbone is enabled in a CPU/BIOS build, the target generates
a small board-specific library in the build directory and registers its
initialization function with the stock LiteX BIOS. It discovers the Marvell PHY,
selects copper RGMII, enables the RX/TX delays, performs a bounded software reset,
and restarts autonegotiation with gigabit/full-duplex advertisement. Unrelated
register bits are preserved. No LiteX source modifications or host MDIO commands
are required.

The initialization reports a missing PHY or a reset timeout instead of hanging
the BIOS. It does not wait indefinitely for a cable or link partner. CPU-less
designs and firmware that replaces the BIOS must perform the equivalent MDIO
configuration themselves.

## Build and verify

For a 32-bit hardware Ethernet/IP stack at a static address, with PCIe:

~~~sh
python3 -m litex_boards.targets.altera_cyclonev_gt_devkit \
    --build --cpu-type vexriscv --uart-name stub \
    --integrated-main-ram-size 0x10000 \
    --without-ddr3a --without-ddr3b \
    --with-pcie --with-etherbone --etherbone-ip 192.168.10.10
~~~

Use Quartus Prime Lite 25.1std for this target. Program the generated SRAM image
with the kit's USB-Blaster II, then allow autonegotiation and the attached
network's forwarding state to settle before checking:

~~~sh
ping 192.168.10.10
~~~

The hardware IP stack answers ping after the BIOS configures the PHY. This
example uses a headless UART; if selecting JTAG UART, attach a console so that
BIOS output can drain and initialization can complete.
The --with-ethernet option instead exposes the software Ethernet MAC; its local
address is selected with --eth-ip. To enable both interfaces, use both options and
choose distinct --eth-ip and --etherbone-ip addresses.

If reading the PHY through PCIe for diagnostics, use explicit native 32-bit MMIO
loads and stores. Byte-oriented serialization operations such as
struct.pack_into are unsuitable for driving the MDIO CSR: additional subword
writes can produce unintended clock transitions. The standard BIOS MDIO helpers
already use the generated CSR accessors.

For PCIe hot-enumeration, rescan only the FPGA's bus, not the root port's parent
bus or the whole PCI tree. Userspace BAR diagnostics also require an active root
port; runtime suspend can make BAR reads fail despite a healthy FPGA link.
