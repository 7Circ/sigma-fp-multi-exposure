#!/usr/bin/env python3
"""Offline check of fullblend_hook.S (JPEG worker entry, full image pointer)."""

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
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

CODE = 0xC0700000
SLOT = 0xC072EA90
SITE = 0xC037D8F0
JOB = 0xC352405C
FILE = 0xC3600000
DESC = 0xC3601000
THUMB = 0xC3602000
FULL = 0x50002000
ACC = 0x57000000
STACK = 0x40003000
STOP = 0x40001000
SIZE = 0x1000


def main():
    defs = [f"SLOT=0x{SLOT:08X}", f"HOOK=0x{CODE:08X}", f"SITE=0x{SITE:08X}"]
    blob = assemble(HERE / "fullblend_hook.S", defs)
    syms = symbols(HERE / "fullblend_hook.S", defs)
    entry = CODE + syms["fullblend_hook"]

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (
        0xC0370000,
        0xC0700000,
        0xC0720000,
        0xC3520000,
        0xC3600000,
        0x40000000,
        0x50000000,
        0x57000000,
    ):
        mu.mem_map(base, 0x10000)

    mu.mem_write(CODE, blob)
    mu.mem_write(SITE + 8, struct.pack("<I", 0xE12FFF1E))  # bx lr
    mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(
        SLOT,
        struct.pack(
            "<16I", 0x444C4246, 0, ACC, 1, SIZE, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
        ),
    )
    job = bytearray(0x2000)
    struct.pack_into("<I", job, 0x04, 8)
    struct.pack_into("<I", job, 0x10, 0x17B0)
    struct.pack_into("<I", job, 0x14, 0x0FCA)
    struct.pack_into("<I", job, 0x138, FILE)
    struct.pack_into("<I", job, 0xFDC, THUMB)
    mu.mem_write(JOB, bytes(job))
    mu.mem_write(FILE, struct.pack("<I", DESC))
    desc = bytearray(0x100)
    struct.pack_into("<I", desc, 0x1C, FULL)
    mu.mem_write(DESC, bytes(desc))
    mu.mem_write(THUMB, b"\xaa" * 0x1000)
    mu.mem_write(FULL, b"\x11" * SIZE)
    mu.mem_write(ACC, b"\x00" * SIZE)

    def run(job_type=8):
        j = bytearray(mu.mem_read(JOB, 0x2000))
        struct.pack_into("<I", j, 0x04, job_type)
        mu.mem_write(JOB, bytes(j))
        mu.reg_write(UC_ARM_REG_R0, 0xC352023C)
        mu.reg_write(UC_ARM_REG_R1, JOB)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, entry)
        mu.emu_start(entry, 0, count=2_000_000)

    # frame 0: copy full -> acc and back
    run()
    assert mu.mem_read(ACC, 16) == b"\x11" * 16
    assert mu.mem_read(FULL, 16) == b"\x11" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 1
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 0x18, 4))[0] == FULL

    # frame 1: average
    mu.mem_write(FULL, b"\x33" * SIZE)
    run()
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert mu.mem_read(FULL, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 2

    # count limit
    mu.mem_write(FULL, b"\x77" * SIZE)
    run()
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 2

    # wrong job type: no change
    mu.mem_write(SLOT + 4, struct.pack("<I", 0))
    run(job_type=7)
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert struct.unpack_from("<I", mu.mem_read(SLOT + 4, 4))[0] == 0

    # add mode: 0x80 + 0x40 -> 0xC0 Y, U/V average 0x40/0x80 -> 0x60
    mu.mem_write(SLOT + 4, struct.pack("<I", 1))
    mu.mem_write(SLOT + 0x0C, struct.pack("<I", 0))
    mu.mem_write(ACC, b"\x80\x40" * (SIZE // 2))
    mu.mem_write(FULL, b"\x40\x80" * (SIZE // 2))
    run()
    assert mu.mem_read(FULL, 4) == bytes((0xC0, 0x60, 0xC0, 0x60)), mu.mem_read(FULL, 4)

    # brightest mode: 0x80 / 0x40 -> 0x80 Y, U/V average
    mu.mem_write(SLOT + 4, struct.pack("<I", 1))
    mu.mem_write(SLOT + 0x0C, struct.pack("<I", 2))
    mu.mem_write(ACC, b"\x80\x40" * (SIZE // 2))
    mu.mem_write(FULL, b"\x40\x80" * (SIZE // 2))
    run()
    assert mu.mem_read(FULL, 4) == bytes((0x80, 0x60, 0x80, 0x60)), mu.mem_read(FULL, 4)

    print("fullblend_hook: full-image pointer, copy, average, add, brightest, guard")


if __name__ == "__main__":
    main()
