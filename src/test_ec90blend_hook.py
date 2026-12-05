#!/usr/bin/env python3
"""Offline check of ec90blend_hook.S (JPEG source at 0xC042EC90)."""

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
        UC_ARM_REG_R1,
        UC_ARM_REG_R2,
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

CODE = 0xC0700000
SLOT = 0xC072EC90
SITE = 0xC042EC90
DESC = 0xC3601000
SRC = 0x50002000
ACC = 0x57000000
STACK = 0x40003000
STOP = 0x40001000
RESUME = 0xC042EC98
SIZE = 0x1000


def main():
    defs = [f"SLOT=0x{SLOT:08X}", f"HOOK=0x{CODE:08X}", f"SITE=0x{SITE:08X}"]
    blob = assemble(HERE / "ec90blend_hook.S", defs)
    syms = symbols(HERE / "ec90blend_hook.S", defs)
    entry = CODE + syms["ec90blend_hook"]

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (
        0xC0420000,
        0xC0700000,
        0xC0720000,
        0xC3600000,
        0x40000000,
        0x50000000,
        0x57000000,
    ):
        mu.mem_map(base, 0x10000)

    mu.mem_write(CODE, blob)
    mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(RESUME, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(
        SLOT,
        struct.pack("<12I", 0x454C424D, 0, ACC, 1, SIZE, 2, 0, 0, 0, 0, 0, 0),
    )
    desc = bytearray(0x40)
    struct.pack_into("<I", desc, 0x08, SRC)
    struct.pack_into("<I", desc, 0x0C, 6000)
    struct.pack_into("<I", desc, 0x10, 4000)
    mu.mem_write(DESC, bytes(desc))
    mu.mem_write(SRC, b"\x11" * SIZE)
    mu.mem_write(ACC, b"\x00" * SIZE)

    def run(width=6000):
        d = bytearray(mu.mem_read(DESC, 0x40))
        struct.pack_into("<I", d, 0x08, SRC)
        struct.pack_into("<I", d, 0x0C, width)
        struct.pack_into("<I", d, 0x10, 4000)
        mu.mem_write(DESC, bytes(d))
        mu.reg_write(UC_ARM_REG_R0, 0xC3B19618)
        mu.reg_write(UC_ARM_REG_R1, DESC)
        mu.reg_write(UC_ARM_REG_R2, 0xC3B195BC)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, entry)
        mu.emu_start(entry, RESUME, count=2_000_000)
        assert mu.reg_read(UC_ARM_REG_PC) == RESUME
        assert mu.reg_read(UC_ARM_REG_SP) == STACK - 0xA0

    # frame 0: copy, no redirect
    run()
    assert mu.mem_read(ACC, 16) == b"\x11" * 16
    assert struct.unpack_from("<I", mu.mem_read(DESC + 8, 4))[0] == SRC
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 1

    # frame 1: average, redirect
    mu.mem_write(SRC, b"\x33" * SIZE)
    run()
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(DESC + 8, 4))[0] == ACC
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 2

    # count limit
    mu.mem_write(SRC, b"\x77" * SIZE)
    run()
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 2

    # add mode
    mu.mem_write(SLOT + 4, struct.pack("<I", 1))
    mu.mem_write(SLOT + 0x0C, struct.pack("<I", 0))
    mu.mem_write(ACC, b"\x80\x40" * (SIZE // 2))
    mu.mem_write(SRC, b"\x40\x80" * (SIZE // 2))
    run()
    assert mu.mem_read(ACC, 4) == bytes((0xC0, 0x60, 0xC0, 0x60)), mu.mem_read(ACC, 4)
    assert struct.unpack_from("<I", mu.mem_read(DESC + 8, 4))[0] == ACC

    # brightest mode
    mu.mem_write(SLOT + 4, struct.pack("<I", 1))
    mu.mem_write(SLOT + 0x0C, struct.pack("<I", 2))
    mu.mem_write(ACC, b"\x80\x40" * (SIZE // 2))
    mu.mem_write(SRC, b"\x40\x80" * (SIZE // 2))
    run()
    assert mu.mem_read(ACC, 4) == bytes((0x80, 0x60, 0x80, 0x60)), mu.mem_read(ACC, 4)
    assert struct.unpack_from("<I", mu.mem_read(DESC + 8, 4))[0] == ACC

    # wrong width: no change
    mu.mem_write(SLOT + 4, struct.pack("<I", 0))
    mu.mem_write(ACC, b"\x22" * 16)
    run(width=5999)
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 0

    print("ec90blend_hook: source, copy, average, add, brightest, redirect, guard")


if __name__ == "__main__":
    main()
