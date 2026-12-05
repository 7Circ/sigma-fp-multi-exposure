#!/usr/bin/env python3
"""Offline ABI/layout test for devexec_probe.S under Unicorn.

Stubs the firmware singleton, dngInitialize, dngPreview, dngFinalize, the
volume getter and the two memory helpers.  Proves the probe:

  - builds the fake file-info at sequence+0xCC (type 5, path, volume)
  - builds playseq+0x30 == 5 and +0x3F == 1
  - passes `this, this+8, playseq` to all three developer calls
  - records the descriptors and samples the destination buffer
  - calls dngFinalize even when preview returns
  - restores the borrowed file-info and +0x190 state

It does not emulate the real developer; the camera run is the real test.
"""

import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell"))

from armasm import assemble, symbols

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
    from unicorn.arm_const import (
        UC_ARM_REG_LR,
        UC_ARM_REG_PC,
        UC_ARM_REG_R0,
        UC_ARM_REG_R1,
        UC_ARM_REG_R2,
        UC_ARM_REG_R3,
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

CODE = 0xC0700000
SLOT = 0xC0720000
SEQ = 0xC35CDE28
DEST = 0x50000000
SRC = 0x50001000
STACK = 0x40000000
STOP = 0x40001000
VOLUME = 0xC1234567

SINGLETON = 0xC03C8298
DNG_INIT = 0xC03C8350
DNG_PREV = 0xC03C9558
DNG_FIN = 0xC03C94B0
FILE_MGR = 0xC0444658
VOLUME_FN = 0xC0444698
F_CTOR = 0xC0365E90
F_OPEN = 0xC0365FB0
F_READ = 0xC0366060
F_CLOSE = 0xC0366020
F_DTOR = 0xC0365ED0
GET_PATH = 0xC069B9B8
GET_VOL = 0xC069B930
STILL_MGR = 0xC0381728
MEMSET = 0xC0015058
MEMCPY = 0xC001510C


def w(mu, addr):
    return struct.unpack("<I", mu.mem_read(addr, 4))[0]


def main():
    blob = assemble(HERE / "devexec_probe.S", [f"SLOT=0x{SLOT:08X}"])
    syms = symbols(HERE / "devexec_probe.S", [f"SLOT=0x{SLOT:08X}"])
    entry = CODE + syms["devexec_probe"]

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0xC0000000, 0x20000)
    mu.mem_map(0xC0360000, 0x10000)
    mu.mem_map(0xC0380000, 0x10000)
    mu.mem_map(0xC03C0000, 0x40000)
    mu.mem_map(0xC0690000, 0x10000)
    mu.mem_map(0xC0440000, 0x10000)
    mu.mem_map(0xC0700000, 0x30000)
    mu.mem_map(0xC35C0000, 0x10000)
    mu.mem_map(0x40000000, 0x4000)
    mu.mem_map(0x50000000, 0x4000)

    mu.mem_write(CODE, blob)
    mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))  # b .

    # Borrowed state: recognizable patterns so restoration is provable.
    mu.mem_write(SEQ + 0xCC, bytes([0xA5] * 0xB4))
    mu.mem_write(SEQ + 0x190, struct.pack("<I", 0x12345678))
    mu.mem_write(SEQ + 0x50, struct.pack("<I", 0xCAFEBABE))

    calls = {"init": 0, "prev": 0, "fin": 0}
    captured = {}

    def ret(mu_, value):
        mu_.reg_write(UC_ARM_REG_R0, value)
        mu_.reg_write(UC_ARM_REG_PC, mu_.reg_read(UC_ARM_REG_LR))

    def memcpy(mu_, dst, src, n):
        mu_.mem_write(dst, bytes(mu_.mem_read(src, n)))
        mu_.reg_write(UC_ARM_REG_R0, dst)
        mu_.reg_write(UC_ARM_REG_PC, mu_.reg_read(UC_ARM_REG_LR))

    def hook(mu_, addr, size, data):
        if addr == STOP:
            mu_.emu_stop()
        elif addr == SINGLETON:
            ret(mu_, SEQ)
        elif addr == FILE_MGR:
            ret(mu_, 0)
        elif addr == VOLUME_FN:
            assert mu_.reg_read(UC_ARM_REG_R1) == 0
            ret(mu_, VOLUME)
        elif addr == F_CTOR:
            ret(mu_, 0)
        elif addr == F_OPEN:
            ret(mu_, 1)
        elif addr == F_READ:
            buf = mu_.reg_read(UC_ARM_REG_R1)
            actual = mu_.reg_read(UC_ARM_REG_R3)
            mu_.mem_write(buf, b"TEST")
            mu_.mem_write(actual, struct.pack("<I", 4))
            ret(mu_, 1)
        elif addr in (F_CLOSE, F_DTOR):
            ret(mu_, 0)
        elif addr == GET_PATH:
            ret(mu_, SEQ + 0x12E)
        elif addr == GET_VOL:
            ret(mu_, VOLUME)
        elif addr == STILL_MGR:
            ret(mu_, 0x12345678)
        elif addr == MEMSET:
            dst = mu_.reg_read(UC_ARM_REG_R0)
            val = mu_.reg_read(UC_ARM_REG_R1) & 0xFF
            n = mu_.reg_read(UC_ARM_REG_R2)
            mu_.mem_write(dst, bytes([val]) * n)
            mu_.reg_write(UC_ARM_REG_R0, dst)
            mu_.reg_write(UC_ARM_REG_PC, mu_.reg_read(UC_ARM_REG_LR))
        elif addr == MEMCPY:
            memcpy(
                mu_,
                mu_.reg_read(UC_ARM_REG_R0),
                mu_.reg_read(UC_ARM_REG_R1),
                mu_.reg_read(UC_ARM_REG_R2),
            )
        elif addr in (DNG_INIT, DNG_PREV, DNG_FIN):
            this = mu_.reg_read(UC_ARM_REG_R0)
            req = mu_.reg_read(UC_ARM_REG_R1)
            play = mu_.reg_read(UC_ARM_REG_R2)
            assert this == SEQ, hex(this)
            assert req == SEQ + 8, hex(req)
            assert w(mu_, play + 0x30) == 5
            assert mu_.mem_read(play + 0x3F, 1)[0] == 1

            if addr == DNG_INIT:
                calls["init"] += 1
                # The fake file-info must be in place for the path-open branch.
                assert w(mu_, SEQ + 0xCC + 0x1C) == 5
                assert (
                    bytes(mu_.mem_read(SEQ + 0xCC + 0x62, 27))
                    == b"\\DCIM\\110SIGMA\\FP006432.DNG"
                )
                assert w(mu_, SEQ + 0xCC + 0x94) == VOLUME
                assert w(mu, SEQ + 0x190) == 0
                # Dummy geometry/descriptors: dest at +0x54, source at +0x9C.
                mu.mem_write(SEQ + 0x54, struct.pack("<II", 6000, 4000) + bytes(0x40))
                mu.mem_write(SEQ + 0x9C, struct.pack("<II", 6064, 4042) + bytes(0x40))
                mu.mem_write(SEQ + 0x90, struct.pack("<I", DEST))
                mu.mem_write(SEQ + 0xB8, struct.pack("<I", SRC))
                captured["init_called"] = True
                ret(mu_, 1)
            elif addr == DNG_PREV:
                calls["prev"] += 1
                mu.mem_write(DEST, bytes([0x11, 0x22, 0x33, 0x44] * 16))
                ret(mu_, 1)
            else:
                calls["fin"] += 1
                ret(mu_, 1)

    mu.hook_add(UC_HOOK_CODE, hook)
    mu.reg_write(UC_ARM_REG_SP, STACK + 0x3000)
    mu.reg_write(UC_ARM_REG_LR, STOP)
    mu.reg_write(UC_ARM_REG_PC, entry)
    try:
        mu.emu_start(entry, 0, count=20000)
    except Exception as exc:
        print(f"fault at pc=0x{mu.reg_read(UC_ARM_REG_PC):08X}: {exc}")
        raise

    assert calls == {"init": 1, "prev": 1, "fin": 1}, calls
    assert mu.reg_read(UC_ARM_REG_PC) == STOP

    magic, init_ret, prev_ret, fin_ret, seq, dest = struct.unpack(
        "<6I", mu.mem_read(SLOT, 24)
    )
    assert magic == 0x31584544, hex(magic)
    assert seq == SEQ
    assert init_ret == 1 and prev_ret == 1 and fin_ret == 1
    assert dest == DEST
    assert w(mu, SLOT + 0xA8) == SRC
    assert mu.mem_read(SLOT + 0x1B0, 0x40) == bytes([0x11, 0x22, 0x33, 0x44] * 16)

    # Borrowed state must be exactly as it was.
    assert mu.mem_read(SEQ + 0xCC, 0xB4) == bytes([0xA5] * 0xB4)
    assert w(mu, SEQ + 0x190) == 0x12345678
    assert w(mu, SEQ + 0x50) == 0xCAFEBABE

    print("devexec_probe: fake file-info, playseq, init/preview/finalize ABI, restore")


if __name__ == "__main__":
    main()
