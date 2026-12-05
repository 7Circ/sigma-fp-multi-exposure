#!/usr/bin/env python3
"""Offline test for dng2_hook.S under Unicorn.

Fakes the Thumb-2 codec at 0xC01B5C88, places the caller inside the dngPreview
range so the LR filter matches, and checks the 288-byte descriptor capture,
the original prologue/epilogue, install and restore.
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
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP
except ImportError:
    sys.exit("needs unicorn")

SITE = 0xC01B5C88
HOOK = 0xC0700000
SLOT = 0xC0702000
DESC = 0x40001000
DONE = 0x40002000
CALLER = 0xC03C9600  # inside the dngPreview LR filter range

ORIG = bytes.fromhex("2d e9 f0 4c 8e b0 04 46")
EPILOGUE = bytes.fromhex("0d f1 38 0d bd e8 f0 8c")


def build_caller(install, restore):
    src = HERE / "_dng2_hook_caller.S"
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
    mov r4, #10
    LDA r12, 0x{install:08X}
    blx r12
    LDA r5, 0x{DONE + 4:08X}
    str r0, [r5]

1:
    LDA r0, 0x{DESC:08X}
    LDA r12, 0x{SITE + 1:08X}
    blx r12
    subs r4, r4, #1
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
    defs = [f"SLOT=0x{SLOT:08X}", f"HOOK=0x{HOOK:08X}", "MAXENT=8"]
    hook = assemble(HERE / "dng2_hook.S", defs)
    syms = symbols(HERE / "dng2_hook.S", defs)
    install = HOOK + syms["dng2_install"]
    restore = HOOK + syms["dng2_restore"]
    caller = build_caller(install, restore)

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0xC0000000, 0x400000)
    mu.mem_map(0xC0700000, 0x4000)
    mu.mem_map(0x40000000, 0x4000)

    mu.mem_write(HOOK, hook)
    mu.mem_write(SITE, ORIG)
    mu.mem_write(SITE + 8, EPILOGUE)
    mu.mem_write(0xC000EABC, struct.pack("<I", 0xE12FFF1E))
    mu.mem_write(DESC, bytes([(0x40 + i) & 0xFF for i in range(288)]))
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
    assert struct.unpack_from("<I", mu.mem_read(DONE + 4, 4))[0] == 1, "install failed"
    assert struct.unpack_from("<I", mu.mem_read(DONE + 8, 4))[0] == 1, "restore failed"
    assert mu.reg_read(UC_ARM_REG_SP) == 0x40003000, hex(mu.reg_read(UC_ARM_REG_SP))

    magic, count, first_lr, last_lr, first_r0, last_r0 = struct.unpack(
        "<6I", mu.mem_read(SLOT, 24)
    )
    assert magic == 0x444E4732, hex(magic)
    assert count == 10, count
    assert first_r0 == DESC and last_r0 == DESC
    assert first_lr == last_lr and first_lr != 0xDEADBEEF
    assert 0xC03C9558 <= first_lr < 0xC03C9CF0, hex(first_lr)

    for i in range(8):
        got = bytes(mu.mem_read(SLOT + 0x18 + i * 0x120, 288))
        want = bytes([(0x40 + j) & 0xFF for j in range(288)])
        assert got == want, f"entry {i} differs"

    assert bytes(mu.mem_read(SITE, 8)) == ORIG, "site not restored"
    print(
        "dng2_hook: install, 10 filtered calls, 8 descriptors, restore, caller intact"
    )


if __name__ == "__main__":
    main()
