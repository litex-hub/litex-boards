#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause

import argparse
import mmap
import os
import struct


CSR_BASE = 0x40000000
TEXT_BASES = (0x40008000, 0x40010000)
FLIP_SIGNATURE = 0x464C4950
TEXT_SIZE = 0x8000
TEXT_SIGNATURE = 0x54585431


def main():
    parser = argparse.ArgumentParser(description="Write text to the Parallella HDMI character buffer.")
    parser.add_argument("text", nargs="?", help="Printable ASCII text, optionally with line breaks.")
    parser.add_argument("--row", type=int, default=0, help="Zero-based starting row.")
    parser.add_argument("--column", type=int, default=0, help="Zero-based starting column.")
    parser.add_argument("--foreground", type=int, choices=range(16), default=15)
    parser.add_argument("--background", type=int, choices=range(16), default=0)
    parser.add_argument("--clear", action="store_true", help="Clear the screen before writing.")
    args = parser.parse_args()
    if args.text is None and not args.clear:
        parser.error("supply text or --clear")

    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    try:
        with mmap.mmap(fd, mmap.PAGESIZE, prot=mmap.PROT_READ, offset=CSR_BASE) as csr:
            signature, columns, rows = struct.unpack_from("<IHH", csr, 0x80)
            flip_signature, front = struct.unpack_from("<II", csr, 0x88)
        base = TEXT_BASES[front & 1] if flip_signature == FLIP_SIGNATURE else TEXT_BASES[0]
        if signature != TEXT_SIGNATURE or not 0 < columns * rows <= TEXT_SIZE // 2:
            parser.exit(1, "Load the Parallella HDMI text bitstream before writing text.\n")
        if not (0 <= args.row < rows and 0 <= args.column < columns):
            parser.error(f"starting position must fit the {columns}x{rows} screen")

        attributes = args.foreground << 8 | args.background << 12
        lines = [line.encode("ascii", errors="replace") for line in (args.text or "").splitlines()]
        if len(lines) > rows - args.row or any(len(line) > columns - args.column for line in lines):
            parser.error(f"text does not fit the {columns}x{rows} screen at that position")
        with mmap.mmap(fd, 2 * columns * rows, offset=base) as screen, memoryview(screen).cast("H") as cells:
            if args.clear:
                for index in range(columns * rows):
                    cells[index] = attributes | ord(" ")
            for row, line in enumerate(lines, args.row):
                start = row * columns + args.column
                for index, character in enumerate(line, start):
                    cells[index] = attributes | (character if 32 <= character <= 126 else ord("?"))
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
