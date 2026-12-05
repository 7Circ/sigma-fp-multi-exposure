#!/usr/bin/env python3
"""Offline test for key2_hook.S under Unicorn."""

import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell"))

from armasm import assemble, symbols

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP
except ImportError:
    sys.exit("needs unicorn")

SITE = 0xC055D780
HOOK = 0xC0700000
SLOT = 0xC0702000
CALLER = 0xC0001000
DONE = 0x40002000
ORIG = bytes.fromhex("f0 40 2d e9 38 d0 4d e2")
EPILOGUE = bytes.fromhex("38 d0 8d e2 f0 80 bd e8")


def build_caller(install, restore):
    src = HERE / "_key2_hook_caller.S"
    src.write_text(
        f"""
.syntax unified
.arm
.text
.global _start
.macro LDA reg, value
    movw \\reg, #:lower16:\\value
    movt \\reg, #:upper16:\\value
.endm
_start:
    mov r4, #0
    LDA r12, 0x{install:08X}
    blx r12
    LDA r5, 0x{DONE + 4:08X}
    str r0, [r5]

1:
    mov r1, r4
    add r2, r4, #0x100
    and r3, r4, #1
    LDA r12, 0x{SITE:08X}
    blx r12
    add r4, r4, #1
    cmp r4, #20
    bne 1b

    LDA r12, 0x{restore:08X}
    blx r12
    LDA r5, 0x{DONE + 8:08X}
    str r0, [r5]

    LDA r0, 0x{DONE:08X}
    mov r1, #0x1234
    str r1, [r0]
2:
    b 2b
"""
    )
    try:
        return assemble(src)
    finally:
        src.unlink()


def main():
    defs = [f"SLOT=0x{SLOT:08X}", f"HOOK=0x{HOOK:08X}"]
    hook = assemble(HERE / "key2_hook.S", defs)
    syms = symbols(HERE / "key2_hook.S", defs)
    install = HOOK + syms["key2_install"]
    restore = HOOK + syms["key2_restore"]
    caller = build_caller(install, restore)

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0xC0000000, 0x600000)
    mu.mem_map(0xC0700000, 0x4000)
    mu.mem_map(0x40000000, 0x4000)

    mu.mem_write(HOOK, hook)
    mu.mem_write(SITE, ORIG)
    mu.mem_write(SITE + 8, EPILOGUE)
    mu.mem_write(0xC000EABC, struct.pack("<I", 0xE12FFF1E))
    mu.mem_write(CALLER, caller)

    mu.reg_write(UC_ARM_REG_SP, 0x40003000)
    mu.reg_write(UC_ARM_REG_LR, 0xDEADBEEF)
    mu.reg_write(UC_ARM_REG_PC, CALLER)

    stop = []

    def hook_code(mu_, addr, size, data):
        if addr == CALLER + len(caller) - 4:
            stop.append(addr)
            mu_.emu_stop()

    mu.hook_add(UC_HOOK_CODE, hook_code)
    mu.emu_start(CALLER, 0, count=8000)

    assert stop, "caller did not reach its stop loop"
    assert struct.unpack_from("<I", mu.mem_read(DONE, 4))[0] == 0x1234
    assert struct.unpack_from("<I", mu.mem_read(DONE + 4, 4))[0] == 1
    assert struct.unpack_from("<I", mu.mem_read(DONE + 8, 4))[0] == 1
    assert mu.reg_read(UC_ARM_REG_SP) == 0x40003000

    magic, count = struct.unpack("<2I", mu.mem_read(SLOT, 8))
    assert magic == 0x444E4735, hex(magic)
    assert count == 20, count

    for i in range(16):
        n = 16 + i if i < 4 else i
        e = struct.unpack_from("<4I", mu.mem_read(SLOT + 0x18 + i * 16, 16))
        assert e[0] == n, (n, e)
        assert e[1] == n + 0x100, (n, e)
        assert e[2] == (n & 1), (n, e)
        assert 0xC0001000 <= e[3] < 0xC0002000, hex(e[3])

    assert bytes(mu.mem_read(SITE, 8)) == ORIG, "site not restored"
    print("key2_hook: install, 20 events, 16-entry ring, restore, caller intact")


if __name__ == "__main__":
    main()
