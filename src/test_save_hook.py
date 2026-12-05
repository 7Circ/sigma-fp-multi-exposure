#!/usr/bin/env python3
"""Offline test for save_hook.S under Unicorn.

Fakes the two ARM save routines at 0xC0382710 / 0xC03829F8, places the caller
inside the dngSave LR filter, and checks both entries, stack arguments,
manager/request copies, install and restore.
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

SITE1 = 0xC0382710
SITE2 = 0xC03829F8
HOOK = 0xC0700000
SLOT = 0xC0702000
MANAGER = 0x40001000
REQUEST = 0x40001100
DONE = 0x40002000
CALLER = 0xC03C9D00

ORIG1 = bytes.fromhex("f0 4d 2d e9 4a df 4d e2")
ORIG2 = bytes.fromhex("f0 4d 2d e9 1c d0 4d e2")
EPI1 = bytes.fromhex("4a df 8d e2 f0 8d bd e8")
EPI2 = bytes.fromhex("1c d0 8d e2 f0 8d bd e8")


def build_caller(install, restore):
    src = HERE / "_save_hook_caller.S"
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
.macro ARGS
    LDA r0, 0x{MANAGER:08X}
    LDA r1, 0x{REQUEST:08X}
    mov r2, #2
    mov r3, #3
    mov r4, #0x11
    push {{r4}}
    mov r4, #0x22
    push {{r4}}
    mov r4, #0x33
    push {{r4}}
    mov r4, #0x44
    push {{r4}}
.endm
_start:
    LDA r12, 0x{install:08X}
    blx r12
    LDA r5, 0x{DONE + 4:08X}
    str r0, [r5]

    ARGS
    LDA r12, 0x{SITE1:08X}
    blx r12
    add sp, sp, #16

    ARGS
    LDA r12, 0x{SITE2:08X}
    blx r12
    add sp, sp, #16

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
    hook = assemble(HERE / "save_hook.S", defs)
    syms = symbols(HERE / "save_hook.S", defs)
    install = HOOK + syms["save_install"]
    restore = HOOK + syms["save_restore"]
    caller = build_caller(install, restore)

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(0xC0000000, 0x400000)
    mu.mem_map(0xC0700000, 0x4000)
    mu.mem_map(0x40000000, 0x4000)

    mu.mem_write(HOOK, hook)
    mu.mem_write(SITE1, ORIG1)
    mu.mem_write(SITE1 + 8, EPI1)
    mu.mem_write(SITE2, ORIG2)
    mu.mem_write(SITE2 + 8, EPI2)
    mu.mem_write(0xC000EABC, struct.pack("<I", 0xE12FFF1E))
    mu.mem_write(MANAGER, bytes([(0x80 + i) & 0xFF for i in range(0x40)]))
    mu.mem_write(REQUEST, bytes([(0x40 + i) & 0xFF for i in range(0x40)]))
    mu.mem_write(REQUEST + 0x0C, struct.pack("<I", 0x40001200))
    mu.mem_write(0x40001200, bytes([(0xC0 + i) & 0xFF for i in range(0x40)]))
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

    magic, count, first_lr, last_lr, first_r1, last_r1 = struct.unpack(
        "<6I", mu.mem_read(SLOT, 24)
    )
    assert magic == 0x444E4733, hex(magic)
    assert count == 2, count
    assert first_r1 == REQUEST and last_r1 == REQUEST
    assert 0xC03C9CF0 <= first_lr < 0xC03C9E90, hex(first_lr)
    assert 0xC03C9CF0 <= last_lr < 0xC03C9E90, hex(last_lr)

    want_request = bytearray((0x40 + j) & 0xFF for j in range(0x40))
    struct.pack_into("<I", want_request, 0x0C, 0x40001200)
    for i in range(2):
        e = list(struct.unpack_from("<59I", mu.mem_read(SLOT + 0x18 + i * 0xEC, 0xEC)))
        assert e[0] == i, e[0]
        assert e[1] == MANAGER and e[2] == REQUEST
        assert e[3] == 2 and e[4] == 3
        assert e[5:9] == [0x44, 0x33, 0x22, 0x11], e[5:9]
        assert e[9] == (first_lr if i == 0 else last_lr)
        assert bytes(struct.pack("<16I", *e[10:26])) == bytes(want_request)
        assert bytes(struct.pack("<16I", *e[26:42])) == bytes(
            [(0x80 + j) & 0xFF for j in range(0x40)]
        )
        assert e[42] == 0x40001200, hex(e[42])
        assert bytes(struct.pack("<16I", *e[43:59])) == bytes(
            [(0xC0 + j) & 0xFF for j in range(0x40)]
        )

    assert bytes(mu.mem_read(SITE1, 8)) == ORIG1, "site1 not restored"
    assert bytes(mu.mem_read(SITE2, 8)) == ORIG2, "site2 not restored"
    print(
        "save_hook: install, 2 entries, stack args and copies, restore, caller intact"
    )


if __name__ == "__main__":
    main()
