#!/usr/bin/env python3
"""Offline check of blend2_hook.S (post-develop site)."""

import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell"))

from armasm import assemble, symbols  # noqa: E402

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
    from unicorn.arm_const import (
        UC_ARM_REG_LR,
        UC_ARM_REG_PC,
        UC_ARM_REG_R0,
        UC_ARM_REG_R4,
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

CODE = 0xC0700000
SLOT = 0xC072EA90
SITE = 0xC0382920
JOB = 0xC352405C
SRC = 0x50000000
ACC = 0x57000000
STACK = 0x40003000
STOP = 0x40001000
SIZE = 0x1000


def main():
    defs = [f"SLOT=0x{SLOT:08X}", f"HOOK=0x{CODE:08X}", f"SITE=0x{SITE:08X}"]
    blob = assemble(HERE / "blend2_hook.S", defs)
    syms = symbols(HERE / "blend2_hook.S", defs)
    entry = CODE + syms["blend2_hook"]

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (
        0xC0380000,
        0xC0700000,
        0xC3520000,
        0xC0720000,
        0x40000000,
        0x50000000,
        0x57000000,
    ):
        mu.mem_map(base, 0x10000)

    mu.mem_write(CODE, blob)
    mu.mem_write(SITE + 8, struct.pack("<I", 0xE12FFF1E))
    mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(SLOT, struct.pack("<7I", 0x324E4C42, 0, ACC, 0, SIZE, 2, 0))
    job = bytearray(0x1000)
    struct.pack_into("<I", job, 0x04, 8)
    struct.pack_into("<I", job, 0x10, 0x17B0)
    struct.pack_into("<I", job, 0x14, 0x0FCA)
    struct.pack_into("<I", job, 0xFDC, SRC)
    mu.mem_write(JOB, bytes(job))
    mu.mem_write(SRC, b"\x11" * SIZE)
    mu.mem_write(ACC, b"\x00" * SIZE)

    def run():
        mu.reg_write(UC_ARM_REG_R0, 0)
        mu.reg_write(UC_ARM_REG_R4, JOB)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, entry)
        mu.emu_start(entry, 0, count=2_000_000)

    run()
    assert mu.mem_read(ACC, 16) == b"\x11" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 1
    mu.mem_write(SRC, b"\x33" * SIZE)
    run()
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert mu.mem_read(SRC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 2
    mu.mem_write(SRC, b"\x77" * SIZE)
    run()
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 2
    print("blend2_hook: job buffer copy, average, count limit")


if __name__ == "__main__":
    main()
