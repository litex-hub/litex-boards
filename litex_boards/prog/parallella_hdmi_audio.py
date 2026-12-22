#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause

import argparse
import mmap
import os
import struct
import time
import wave


def play(wav):
    if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (2, 2, 48000):
        raise ValueError("WAV must be signed 16-bit stereo PCM at 48 kHz")

    fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
    try:
        with mmap.mmap(fd, mmap.PAGESIZE, offset=0x40000000) as csr, memoryview(csr).cast("I") as regs:
            if regs[0xa0 // 4] != 0x50434d31:
                raise ValueError("load the bitstream built with --with-hdmi-audio first")
            initial = regs[0xac // 4]
            sent = 0
            while frames := wav.readframes(1024):
                for (frame,) in struct.iter_unpack("<I", frames):
                    if not regs[0xa8 // 4] & 1:
                        deadline = time.monotonic() + 0.25
                        while not regs[0xa8 // 4] & 1:
                            if time.monotonic() >= deadline:
                                raise TimeoutError("PCM playback FIFO did not drain")
                    regs[0xa4 // 4] = frame
                    sent += 1
            deadline = time.monotonic() + 0.25
            while (regs[0xac // 4] - initial) & 0xffffffff < sent:
                if time.monotonic() >= deadline:
                    raise TimeoutError("PCM frame counter did not reach the number sent")
                time.sleep(0.001)
            return sent
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description="Play a 48 kHz, signed 16-bit stereo PCM WAV over HDMI.")
    parser.add_argument("wav")
    args = parser.parse_args()
    try:
        with wave.open(args.wav, "rb") as wav:
            played = play(wav)
    except (OSError, ValueError, wave.Error, EOFError, struct.error) as error:
        parser.exit(1, f"{error}\n")
    print(f"Played {played} stereo frames")


if __name__ == "__main__":
    main()
