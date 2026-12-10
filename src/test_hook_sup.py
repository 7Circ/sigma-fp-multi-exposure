#!/usr/bin/env python3
"""Offline check of the resident hook in the combined one-bin layout.

The hook is no longer a separate sup: its ARM install entry is placed at
combined file offset 0x4000.  The install copies the resident body from the
combined file into this same loaded block's BSS at block + align8(file_len) +
HOOK_BSS_OFF, zeroes the body's slot, patches the three stock sites to the body
and publishes MHF2.  There is no cave_alloc: the test points svc->cave_alloc at
a function that returns 0, so any accidental call would fail the install.

This test builds a fake combined block (FSB4 header, the assembled hook blob at
+0x4000), runs the install, checks the body copy / site veneers / slot / return,
then exercises the count body and the first two merge transforms (copy +
average).  The ring/auto-advance details live in test_mexp_hook_ring.py; the
encoder path is in test_mexp_hook_multi.py.
"""

import pathlib
import re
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

SRC = HERE / "src" / "mexp_hook_sup.S"
BIN = HERE / "out" / "MultiExposure_v0.9.0.BIN"
BUILD_H = HERE / "out" / "mexp_build.h"
HOOK_INSTALL_OFF = 0x4000  # the combined file holds the hook install entry here
HOOK_BSS_OFF = 0x1000  # body = block + align8(file_len) + HOOK_BSS_OFF
BSS = 0x4000
FILE_LEN = 0x8000  # fake FSB4 payload length used by the install test
BLOCK = 0xC0740000  # combined block base
BODY = BLOCK + FILE_LEN + HOOK_BSS_OFF  # BLOCK + 0x9000
SVC = 0xC0752000
SITE_COUNT = 0xC037D8F0
SITE_MERGE = 0xC0427854
SITE_FOPEN = 0xC0365FB0
POST = 0xC03A0798
JOB = 0xC352405C
FULL = 0x50002000
FULL2 = 0x50003000
ACC = 0x57000000
STACK = 0x40003000
STOP = 0x40001000
SIZE = 0x1000
MAGIC = 0x3246484D
S_COUNT, S_MERGE, S_STATE = 0x04, 0x08, 0x0C
S_BLEND, S_ACC, S_HANDLE = 0x14, 0x18, 0x2C
S_LASTDEST = 0x38
S_RING_COUNT, S_RING_HEAD, S_RING = 0x3C, 0x40, 0x44
S_SEL_COUNT, S_SEL_FP = 0x70, 0x74
S_TARGET_FP, S_JUMPING, S_RETRIES = 0x9C, 0x98, 0xA0
S_ENTRY_DONE, S_CONSUMED, S_MSG = 0xA8, 0xAC, 0xBC


def equ(name):
    text = SRC.read_text()
    m = re.search(rf"^\.equ\s+{name},\s*([0-9A-Fa-fx]+)", text, re.M)
    assert m, name
    return int(m.group(1), 0)


def build_defines():
    """ME_UI_PACK_OFF/SIZE that build.py compiled into the C entry."""
    text = BUILD_H.read_text()

    def one(name):
        m = re.search(rf"#define\s+{name}\s+(0x[0-9A-Fa-f]+|\d+)", text)
        assert m, name
        return int(m.group(1), 0)

    return one("ME_UI_PACK_OFF"), one("ME_UI_PACK_SIZE")


def align_up(value, unit):
    return (value + unit - 1) & ~(unit - 1)


def main():
    defines = [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"]
    blob = assemble(SRC, defines)
    syms = symbols(SRC, defines)
    install_off = syms["hook_install"]
    body_off = syms["body_start"]
    body_size = syms["body_end"] - body_off
    slot_off = equ("SLOT_OFF")
    slot_words = equ("SLOT_WORDS")
    slot_bytes = slot_words * 4

    # Shared layout (spec section 1) and the block-BSS body/slot window.
    assert install_off == 0
    assert body_off > 0, hex(body_off)
    assert slot_off == 0x2000, hex(slot_off)
    assert slot_words == 0x80, slot_words
    assert body_size <= slot_off - 0x20 == 0x1FE0, hex(body_size)
    assert syms["task_entry"] == body_off, "task_entry must be body_start"
    assert equ("HOOK_BSS_OFF") == HOOK_BSS_OFF, hex(equ("HOOK_BSS_OFF"))
    assert HOOK_BSS_OFF + slot_off + slot_bytes <= BSS, (
        hex(HOOK_BSS_OFF + slot_off + slot_bytes),
        hex(BSS),
    )
    assert len(blob) >= body_off + body_size, hex(len(blob))
    assert equ("S_MSG") == 0xBC

    # --- combined one-bin layout -----------------------------------------
    sup = BIN.read_bytes()
    (
        magic,
        header,
        file_len,
        block_size,
        _entry,
        _sup_id,
        _version,
        min_svc,
        flags,
        _dma0,
        _dma1,
        name_off,
    ) = struct.unpack_from("<12I", sup, 0)
    assert magic == 0x34425346, hex(magic)  # "FSB4"
    assert header == 48, header
    assert file_len == len(sup), (hex(file_len), hex(len(sup)))
    assert flags & 0x1, hex(flags)  # SL_F_CACHED_OK: the block is the alias
    assert min_svc <= 7, min_svc

    # build.py assembles the hook with the .S defaults; the runtime blob above
    # overrides SIZE/COPYBLK so unicorn copies 4 KiB instead of ~48 MB.
    file_blob = assemble(SRC, [])
    assert len(file_blob) == len(blob), (len(file_blob), len(blob))
    assert sup[HOOK_INSTALL_OFF : HOOK_INSTALL_OFF + len(file_blob)] == file_blob, (
        "hook blob is not at 0x4000"
    )

    name = b"Multi Exposure"
    assert name_off == HOOK_INSTALL_OFF + len(file_blob), (
        hex(name_off),
        hex(HOOK_INSTALL_OFF + len(file_blob)),
    )
    assert sup[name_off : name_off + len(name) + 1] == name + b"\0"

    pack_off, pack_size = build_defines()
    assert pack_off > name_off + len(name) + 1, (hex(pack_off), hex(name_off))
    state_off = align_up(file_len, 8)
    assert state_off >= pack_off + pack_size, (
        hex(state_off),
        hex(pack_off + pack_size),
    )
    assert state_off + BSS <= block_size, (hex(state_off + BSS), hex(block_size))
    assert block_size == align_up(file_len + BSS, 64)

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (
        0xC000E000,
        0xC0360000,
        0xC0370000,
        0xC0420000,
        0xC0740000,
        0xC0750000,
        0xC3520000,
        0xC03A0000,
        0x40000000,
        0x50000000,
        0x57000000,
    ):
        mu.mem_map(base, 0x10000)

    # Fake combined block: FSB4 header (file_len 0x8000) + the hook at +0x4000.
    hdr = struct.pack(
        "<12I",
        0x34425346,  # FSB4
        48,
        FILE_LEN,
        0xC000,  # block_size = align_up(file_len + BSS, 64)
        0,  # entry
        0x5058454D,  # "MEXP"
        2,  # version
        6,  # min_svc
        1,  # SL_F_CACHED_OK
        0,
        0,
        0,  # name_off
    )
    mu.mem_write(BLOCK, hdr)
    mu.mem_write(BLOCK + HOOK_INSTALL_OFF, blob)
    mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
    mu.mem_write(0xC000EABC, struct.pack("<I", 0xE12FFF1E))  # bx lr
    mu.mem_write(POST, struct.pack("<I", 0xE12FFF1E))  # bx lr
    # resume points of the three sites
    mu.mem_write(SITE_COUNT + 8, struct.pack("<I", 0xE12FFF1E))
    mu.mem_write(SITE_MERGE + 8, struct.pack("<I", 0xE12FFF1E))
    mu.mem_write(SITE_FOPEN + 0x10, struct.pack("<I", 0xE12FFF1E))

    # svc->cave_alloc returns 0 (must NEVER be called now); provide returns 0.
    svc = bytearray(0x100)
    struct.pack_into("<I", svc, 20, 0xC0750100)
    struct.pack_into("<I", svc, 56, 0xC0750180)
    mu.mem_write(SVC, bytes(svc))
    # mov r0,#0; bx lr
    mu.mem_write(0xC0750100, struct.pack("<II", 0xE3A00000, 0xE12FFF1E))
    mu.mem_write(0xC0750180, struct.pack("<II", 0xE3A00000, 0xE12FFF1E))

    # original worker/file-open entries, and a return at the resume points
    mu.mem_write(SITE_COUNT, struct.pack("<II", 0xE92D4170, 0xE24DD010))
    mu.mem_write(SITE_MERGE, struct.pack("<II", 0xE59D1044, 0xE3510000))
    mu.mem_write(
        SITE_FOPEN,
        struct.pack("<IIII", 0xE92D4070, 0xE1A04000, 0xE1A05001, 0xE1A06002),
    )

    def install():
        mu.reg_write(UC_ARM_REG_R0, BLOCK)
        mu.reg_write(UC_ARM_REG_R1, SVC)
        mu.reg_write(UC_ARM_REG_R2, 0)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, BLOCK + HOOK_INSTALL_OFF + install_off)
        mu.emu_start(BLOCK + HOOK_INSTALL_OFF + install_off, STOP, count=2_000_000)

    install()

    count_off = syms["count_start"] - body_off
    merge_off = syms["merge_start"] - body_off
    fopen_off = syms["fopen_start"] - body_off
    assert mu.reg_read(UC_ARM_REG_R0) == BODY, hex(mu.reg_read(UC_ARM_REG_R0))
    site = struct.unpack("<II", mu.mem_read(SITE_COUNT, 8))
    assert site == (0xE51FF004, BODY + count_off), [hex(x) for x in site]
    site = struct.unpack("<II", mu.mem_read(SITE_MERGE, 8))
    assert site == (0xE51FF004, BODY + merge_off), [hex(x) for x in site]
    site = struct.unpack("<II", mu.mem_read(SITE_FOPEN, 8))
    assert site == (0xE51FF004, BODY + fopen_off), [hex(x) for x in site]
    copy = bytes(mu.mem_read(BODY, body_size))
    src = bytes(mu.mem_read(BLOCK + HOOK_INSTALL_OFF + body_off, body_size))
    assert copy == src, "hook body not copied into the block BSS"

    slot = BODY + slot_off
    slot_bytes_read = bytes(mu.mem_read(slot, slot_bytes))
    assert struct.unpack("<I", slot_bytes_read[:4])[0] == MAGIC
    assert slot_bytes_read[4:] == b"\0" * (slot_bytes - 4)

    def run(code_off, r1):
        mu.reg_write(UC_ARM_REG_R0, 0)
        mu.reg_write(UC_ARM_REG_R1, r1)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, BODY + code_off)
        mu.emu_start(BODY + code_off, STOP, count=4_000_000)

    def w(off, value):
        mu.mem_write(slot + off, struct.pack("<I", value))

    def r(off):
        return struct.unpack("<I", mu.mem_read(slot + off, 4))[0]

    # Warm install: count already points at BODY and the slot magic is ours, so
    # the install must reuse the in-block body (no recopy, no relocation) and
    # clear the stale slot.  Poisoning the file copy at body_start proves it: a
    # recopy would replace BODY's first word with the sentinel.  A cave_alloc
    # returning 0 proves the allocator is never used.
    w(S_STATE, 5)
    w(S_COUNT, 7)
    first = struct.unpack("<I", mu.mem_read(BODY, 4))[0]
    src0 = BLOCK + HOOK_INSTALL_OFF + body_off
    mu.mem_write(src0, struct.pack("<I", 0x5A5A5A5A))
    install()
    assert mu.reg_read(UC_ARM_REG_R0) == BODY, hex(mu.reg_read(UC_ARM_REG_R0))
    assert r(S_STATE) == 0, r(S_STATE)
    assert r(S_COUNT) == 0, r(S_COUNT)
    assert struct.unpack("<I", mu.mem_read(BODY, 4))[0] == first, (
        "warm install recopied the body from the file"
    )
    assert struct.unpack("<I", mu.mem_read(src0, 4))[0] == 0x5A5A5A5A
    site = struct.unpack("<II", mu.mem_read(SITE_COUNT, 8))
    assert site == (0xE51FF004, BODY + count_off), [hex(x) for x in site]

    # ---- count body: dimensions + a file pointer that must not be dereferenced
    job = bytearray(0x2000)
    struct.pack_into("<I", job, 0x10, 6064)
    struct.pack_into("<I", job, 0x14, 4042)
    struct.pack_into("<I", job, 0x138, 0xDEAD0000)  # unmapped: no deref allowed
    mu.mem_write(JOB, bytes(job))

    w(0, MAGIC)
    w(S_STATE, 1)
    run(syms["count_start"] - body_off, JOB)
    assert r(S_COUNT) == 1, r(S_COUNT)
    assert r(S_RING_COUNT) == 1, r(S_RING_COUNT)
    assert r(S_RING_HEAD) == 1, r(S_RING_HEAD)
    assert r(S_RING) == 0, "product build must store 0 for the number"
    for _ in range(8):
        run(syms["count_start"] - body_off, JOB)
    assert r(S_COUNT) == 9, r(S_COUNT)
    assert r(S_RING_COUNT) == 8, r(S_RING_COUNT)
    assert r(S_RING_HEAD) == 1, r(S_RING_HEAD)

    # state guard: a disarmed slot does not count
    w(S_STATE, 0)
    run(syms["count_start"] - body_off, JOB)
    assert r(S_COUNT) == 9, r(S_COUNT)

    # ---- merge body: entry is selection[0] -> frame 0 copy, then one average
    for off, value in (
        (S_STATE, 5),
        (S_BLEND, 1),
        (S_ACC, ACC),
        (S_HANDLE, 0),
        (S_MERGE, 0),
        (S_LASTDEST, 0),
        (S_ENTRY_DONE, 0),
        (S_JUMPING, 0),
        (S_CONSUMED, 0),
        (S_RETRIES, 0),
        (S_COUNT, 1),
        (S_RING, 100),  # the playback entry is this last capture
        (S_SEL_COUNT, 3),
        (S_SEL_FP + 0, 100),
        (S_SEL_FP + 4, 200),
        (S_SEL_FP + 8, 300),
    ):
        w(off, value)
    mu.mem_write(slot + S_MSG, b"\0" * 0xBC)
    mu.mem_write(FULL, b"\x11" * SIZE)
    mu.mem_write(FULL2, b"\x33" * SIZE)
    mu.mem_write(ACC, b"\x00" * SIZE)

    # merge reads r11+0x48; r11 = sp after stmdb of 14 regs (r0-r12, lr)
    args = STACK + 0x10

    def transform(src, dest):
        block = struct.pack(
            "<10I",
            (src - 0x40000000) >> 2,
            (dest - 0x40000000) >> 2,
            6000,
            4000,
            6000,
            4000,
            0,
            0,
            2048,
            1364,
        )
        mu.mem_write(args, block)

    def msg_words():
        return struct.unpack("<47I", mu.mem_read(slot + S_MSG, 0xBC))

    transform(FULL, 0x50100000)
    run(syms["merge_start"] - body_off, 0)
    assert mu.mem_read(ACC, 16) == b"\x11" * 16
    assert r(S_MERGE) == 1, r(S_MERGE)
    assert r(S_STATE) == 2, r(S_STATE)
    assert r(S_ENTRY_DONE) == 1, r(S_ENTRY_DONE)
    assert r(S_LASTDEST) == 0, r(S_LASTDEST)
    words = msg_words()
    assert (words[0], words[1], words[4], words[6]) == (0x27, 1, 3, 100), words
    assert all(v == 0 for i, v in enumerate(words) if i not in (0, 1, 4, 6))
    assert r(S_TARGET_FP) == 200, r(S_TARGET_FP)
    assert r(S_JUMPING) == 1, r(S_JUMPING)

    transform(FULL2, 0x50110000)
    run(syms["merge_start"] - body_off, 0)
    assert mu.mem_read(ACC, 16) == b"\x22" * 16
    assert r(S_MERGE) == 2, r(S_MERGE)
    assert r(S_STATE) == 2, r(S_STATE)
    words = msg_words()
    assert (words[0], words[1], words[4], words[6]) == (0x27, 1, 3, 100), words
    assert r(S_TARGET_FP) == 300, r(S_TARGET_FP)

    # dedupe: the same decode dest must not advance the merge count
    transform(FULL2, 0x50110000)
    run(syms["merge_start"] - body_off, 0)
    assert r(S_MERGE) == 2, r(S_MERGE)
    assert r(S_STATE) == 2, r(S_STATE)
    assert r(S_TARGET_FP) == 300, r(S_TARGET_FP)

    print(
        f"hook one-bin: in-block install @+{body_off:#x}, body {body_size} B, "
        f"slot @+{slot_off:#x}, count/ring, entry/copy/average/message"
    )


if __name__ == "__main__":
    main()
