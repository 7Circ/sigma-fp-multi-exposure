#!/usr/bin/env python3
"""Offline check of srcprobe_hook.S.

Proves both hooks log the expected words, preserve the registers the replaced
instructions need, and resume at the original continuation addresses.
"""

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
        UC_ARM_REG_R4,
        UC_ARM_REG_R5,
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

CODE = 0xC0700000
SLOT = 0xC072EC90
SITE1 = 0xC037DA3C
SITE2 = 0xC042EC90
JOB = 0xC352405C
COMP = 0xC3522000
DESC = 0xC3523000
RAW = 0x5F900000
YUV = 0x53800680
STACK = 0x40003000
STOP = 0x40001000
CALL = 0xC0423C48
RESUME1 = 0xC037DA4C
RESUME2 = 0xC042EC98


def main():
    defs = [
        f"SLOT=0x{SLOT:08X}",
        f"HOOK1=0x{CODE:08X}",
        f"HOOK2=0x{CODE + 0x200:08X}",
        f"SITE1=0x{SITE1:08X}",
        f"SITE2=0x{SITE2:08X}",
    ]
    blob = assemble(HERE / "srcprobe_hook.S", defs)
    syms = symbols(HERE / "srcprobe_hook.S", defs)

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (
        0xC0370000,
        0xC0420000,
        0xC0700000,
        0xC0720000,
        0xC3520000,
        0x40000000,
        0x53800000,
        0x5F900000,
    ):
        mu.mem_map(base, 0x10000)

    mu.mem_write(CODE, blob)
    mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(
        CALL, struct.pack("<II", 0xE3A00042, 0xE12FFF1E)
    )  # mov r0,#0x42; bx lr
    mu.mem_write(RESUME1, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(RESUME2, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(SLOT, b"\x00" * 0x200)
    mu.mem_write(SLOT, struct.pack("<I", 0x50435253))

    job = bytearray(0x1200)
    struct.pack_into("<I", job, 0x04, 8)
    struct.pack_into("<I", job, 0x10, 6064)
    struct.pack_into("<I", job, 0x14, 4042)
    struct.pack_into("<I", job, 0x138, 0xC3521000)
    struct.pack_into("<I", job, 0xFDC, YUV)
    struct.pack_into("<I", job, 0xFD0, RAW)
    mu.mem_write(JOB, bytes(job))
    mu.mem_write(YUV, struct.pack("<II", 0x5D795D86, 0x5D795D87))
    mu.mem_write(RAW, struct.pack("<II", 0x067F0681, 0x067F0682))
    mu.mem_write(COMP + 0x0C, struct.pack("<I", 0x5D500880))
    mu.mem_write(DESC, struct.pack("<8I", 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7))

    # --- site 1: emulates bl 0xC0423C48 ; mov r2,r0 ; then 0xC037DA44
    entry = CODE + syms["srcprobe_site1"]
    mu.reg_write(UC_ARM_REG_R2, 0x42)
    mu.reg_write(UC_ARM_REG_R4, JOB)
    mu.reg_write(UC_ARM_REG_R5, 0x11111111)
    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_LR, STOP)
    mu.reg_write(UC_ARM_REG_PC, entry)
    mu.emu_start(entry, RESUME1, count=1_000_000)
    assert mu.reg_read(UC_ARM_REG_PC) == RESUME1, hex(mu.reg_read(UC_ARM_REG_PC))
    assert mu.reg_read(UC_ARM_REG_R2) == 0x42, hex(mu.reg_read(UC_ARM_REG_R2))
    assert mu.reg_read(UC_ARM_REG_R1) == 0xC3521000, hex(mu.reg_read(UC_ARM_REG_R1))
    assert mu.reg_read(UC_ARM_REG_R4) == JOB
    assert mu.reg_read(UC_ARM_REG_R5) == 0x11111111

    hdr = struct.unpack("<5I", mu.mem_read(SLOT, 20))
    assert hdr[0] == 0x50435253, [hex(x) for x in hdr]
    assert hdr[1] == 1 and hdr[3] == 1 and hdr[4] == 0, hdr
    rec = struct.unpack("<16I", mu.mem_read(SLOT + 0x40, 64))
    assert rec[0] == 1 and rec[6] == JOB and rec[7] == 0x11111111, [hex(x) for x in rec]
    assert rec[8] == YUV and rec[9] == RAW, [hex(x) for x in rec[8:10]]
    assert rec[10] == 8 and rec[11] == 6064 and rec[12] == 4042, rec[10:13]
    assert rec[13] == 0x5D795D86 and rec[14] == 0x067F0681, [hex(x) for x in rec[13:15]]

    # --- site 2: logs the JPEG source and emulates the original prologue
    entry = CODE + syms["srcprobe_site2"]
    for reg, val in (
        (UC_ARM_REG_R0, COMP),
        (UC_ARM_REG_R1, DESC),
        (UC_ARM_REG_R2, 80),
        (UC_ARM_REG_R4, 0x44),
        (UC_ARM_REG_R5, 0x55),
    ):
        mu.reg_write(reg, val)
    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_LR, STOP)
    mu.reg_write(UC_ARM_REG_PC, entry)
    mu.emu_start(entry, RESUME2, count=1_000_000)
    assert mu.reg_read(UC_ARM_REG_PC) == RESUME2, hex(mu.reg_read(UC_ARM_REG_PC))
    assert mu.reg_read(UC_ARM_REG_SP) == STACK - 0xA0, hex(mu.reg_read(UC_ARM_REG_SP))
    assert mu.reg_read(UC_ARM_REG_R4) == 0x44 and mu.reg_read(UC_ARM_REG_R5) == 0x55

    hdr = struct.unpack("<5I", mu.mem_read(SLOT, 20))
    assert hdr[1] == 2 and hdr[4] == 1, hdr
    rec = struct.unpack("<16I", mu.mem_read(SLOT + 0x80, 64))
    assert rec[0] == 3 and rec[2] == COMP and rec[3] == DESC, [
        hex(x) for x in rec[:4]
    ]
    assert rec[6] == 0x44 and rec[7] == 0x55, [hex(x) for x in rec[6:8]]
    assert list(rec[8:16]) == [0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7], [
        hex(x) for x in rec[8:16]
    ]

    print("srcprobe_hook: site1/site2 log, call, register and resume checks pass")


if __name__ == "__main__":
    main()
