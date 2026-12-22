#!/bin/sh
# SPDX-License-Identifier: BSD-2-Clause
set -eu

case "${1:-}" in
    ""|*[!0-9]*) echo "Usage: $0 I2C_BUS_NUMBER [--audio]" >&2; exit 2 ;;
esac
bus=$1
case "${2:-}" in
    ""|--audio) ;;
    *) echo "Usage: $0 I2C_BUS_NUMBER [--audio]" >&2; exit 2 ;;
esac

chip_id=$(i2ctransfer -y "$bus" w1@0x39 0xf5 r2)
if [ "$chip_id" != "0x75 0x11" ]; then
    printf 'Unexpected ADV7513 ID on i2c-%s: %s\n' "$bus" "$chip_id" >&2
    exit 1
fi

# ADV7513 programming guide. Keep the configuration across hot-plug events.
# Input is 16-bit YCbCr 4:2:2, style 1, with separate positive sync signals.
# Output follows the detected 720p60 or 1080p60 input in YCbCr 4:2:2
# (BT.709, 16:9), with audio disabled by default and HDCP off.
while read -r register value; do
    i2ctransfer -y "$bus" w2@0x39 "$register" "$value"
done <<'REGISTERS'
0xd6 0xc0
0x41 0x10
0x98 0x03
0x9a 0xe0
0x9c 0x30
0x9d 0x61
0xa2 0xa4
0xa3 0xa4
0xe0 0xd0
0xf9 0x00
0x15 0x01
0x16 0xb8
0x17 0x02
0x18 0x46
0x40 0x00
0x48 0x00
0xba 0x60
0x55 0x20
0x56 0xa0
0x44 0x12
0xaf 0x16
REGISTERS

if [ "${2:-}" = --audio ]; then
    # 48 kHz stereo S/PDIF, N=6144 and automatic CTS from the incoming clock.
    # Keep the default MCLK ratio and the fixed bits in the audio receiver register.
    # Enable audio clock regeneration, samples and the stereo audio infoframe.
    while read -r register value; do
        i2ctransfer -y "$bus" w2@0x39 "$register" "$value"
    done <<'REGISTERS'
0x01 0x00
0x02 0x18
0x03 0x00
0x0a 0x11
0x0b 0x8e
0x0c 0x80
0x14 0x02
0x15 0x21
0x73 0x01
0x76 0x00
0x44 0x7a
REGISTERS
fi
