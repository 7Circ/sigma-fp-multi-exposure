#!/usr/bin/env python3
"""Count-ring and capture-identity tests for the resident hook
(src/mexp_hook_sup.S).

1. Count body ring: count/head/cap and ring[((n-1)&7)] cache slots, plus the
   state gate (only ARMED records) and the lazy post-merge re-arm: the first
   save while the slot is DONE starts a fresh sequence (state 1, count/ring/
   names/folders cleared) and records that save as capture 1.  A normal capture
   also clears its own name/folder record so a missing or rejected open cannot
   inherit a stale identity.
2. File-open body: a write open of an exact 12-char basename (8-char stem +
   .JPG/.jpg) fills the current capture's 8-char name, its <nnn> folder and the
   numeric playback ring tail; read/disarmed opens and every other basename
   leave all three alone.  The stock prologue and resume are preserved.  The
   file-open hook never re-arms.

The merge state machine lives in test_mexp_hook_multi.py.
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
    from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM
    from unicorn.arm_const import (
        UC_ARM_REG_LR,
        UC_ARM_REG_PC,
        UC_ARM_REG_R0,
        UC_ARM_REG_R1,
        UC_ARM_REG_R2,
        UC_ARM_REG_R4,
        UC_ARM_REG_R5,
        UC_ARM_REG_R6,
        UC_ARM_REG_R7,
        UC_ARM_REG_R8,
        UC_ARM_REG_R9,
        UC_ARM_REG_R10,
        UC_ARM_REG_R11,
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

SRC = HERE / "src" / "mexp_hook_sup.S"
CAVE = 0xC0730000
STACK = 0x40003000
STOP = 0x40001000
JOB = 0xC352405C
SITE_COUNT = 0xC037D8F0
SIZE = 0x1000
MAGIC = 0x3246484D
PATH = 0xC3608000
FOPEN_RESUME = 0xC0365FC0

S_COUNT, S_MERGE, S_STATE = 0x04, 0x08, 0x0C
S_RING_COUNT, S_RING_HEAD, S_RING = 0x3C, 0x40, 0x44
S_ACC, S_HANDLE, S_FILENO = 0x18, 0x2C, 0x34
S_PROG_NAME, S_TEXT_PTR, S_TASK, S_MSG = 0xB0, 0xB4, 0xB8, 0xBC
S_T_STAGE, S_T_PROG = 0x178, 0x1A0
S_NAME, S_FOLDER = 0x1A4, 0x1C4
S_SEL_PATH, S_OUT_PATH = 0x1CC, 0x1DC

SENTINEL = 0xDEAD0000
FILE_OBJ = 0x12345678

# Slot words the re-arm must never touch: the merge count, the accumulator and
# its allocator handle, the published output number, the Phase-0 UI anchors, the
# playback message, the merge-task fields and the C-owned path pointers.
UNTOUCHED = (
    S_MERGE,
    S_ACC,
    S_HANDLE,
    S_FILENO,
    S_PROG_NAME,
    S_TEXT_PTR,
    S_TASK,
    S_MSG,
    S_T_STAGE,
    S_T_PROG,
    S_SEL_PATH,
    S_SEL_PATH + 4,
    S_SEL_PATH + 8,
    S_SEL_PATH + 12,
    S_OUT_PATH,
)


def equ(name):
    text = SRC.read_text()
    m = re.search(rf"^\.equ\s+{name},\s*([0-9A-Fa-fx]+)", text, re.M)
    assert m, name
    return int(m.group(1), 0)


class Machine:
    def __init__(self, defines):
        self.blob = assemble(SRC, defines)
        self.syms = symbols(SRC, defines)
        self.body_off = self.syms["body_start"]
        self.body_size = self.syms["body_end"] - self.body_off
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for base, size in (
            (0xC0360000, 0x10000),
            (0xC0370000, 0x10000),
            (0xC0730000, 0x10000),
            (0xC3600000, 0x10000),
            (0xC3520000, 0x10000),
            (0x40000000, 0x10000),
        ):
            self.mu.mem_map(base, size)
        self.mu.mem_write(
            CAVE, self.blob[self.body_off : self.body_off + self.body_size]
        )
        self.mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
        self.mu.mem_write(SITE_COUNT + 8, struct.pack("<I", 0xE12FFF1E))
        # stock resume trampoline: bx lr
        self.mu.mem_write(FOPEN_RESUME, struct.pack("<I", 0xE12FFF1E))
        self.slot = CAVE + equ("SLOT_OFF")
        self.slot_bytes = equ("SLOT_WORDS") * 4
        self.count_off = self.syms["count_start"] - self.body_off
        self.fopen_off = self.syms["fopen_start"] - self.body_off

    def slot_w(self, off, value):
        self.mu.mem_write(self.slot + off, struct.pack("<I", value))

    def slot_h(self, off, value):
        self.mu.mem_write(self.slot + off, struct.pack("<H", value))

    def slot_r(self, off):
        return struct.unpack("<I", self.mu.mem_read(self.slot + off, 4))[0]

    def slot_name(self, idx):
        return bytes(self.mu.mem_read(self.slot + S_NAME + idx * 8, 8))

    def slot_folder(self, idx):
        return struct.unpack("<H", self.mu.mem_read(self.slot + S_FOLDER + idx * 2, 2))[
            0
        ]

    def reset_slot(self):
        self.mu.mem_write(self.slot, b"\0" * self.slot_bytes)
        self.slot_w(0, MAGIC)

    def run(self, off, r0=0, r1=0, r2=0, sp=STACK, regs=None):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_R0, r0)
        mu.reg_write(UC_ARM_REG_R1, r1)
        mu.reg_write(UC_ARM_REG_R2, r2)
        mu.reg_write(UC_ARM_REG_SP, sp)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, CAVE + off)
        for reg, value in (regs or {}).items():
            mu.reg_write(reg, value)
        mu.emu_start(CAVE + off, STOP, count=4_000_000)


def count_job(m, file_ptr):
    job = bytearray(0x2000)
    struct.pack_into("<I", job, 0x10, 6064)
    struct.pack_into("<I", job, 0x14, 4042)
    struct.pack_into("<I", job, 0x138, file_ptr)
    m.mu.mem_write(JOB, bytes(job))


def seed_sentinels(m):
    """Distinct sentinel in every slot word the re-arm must leave alone."""
    want = {off: SENTINEL | off for off in UNTOUCHED}
    for off, value in want.items():
        m.slot_w(off, value)
    return want


def assert_untouched(m, want):
    for off, value in want.items():
        assert m.slot_r(off) == value, (hex(off), hex(m.slot_r(off)), hex(value))


def seed_identity(m):
    """Non-zero name/folder records so a missed clear or a rejected open shows."""
    for i in range(4):
        m.mu.mem_write(m.slot + S_NAME + 8 * i, bytes([0x40 + i] * 8))
        m.slot_h(S_FOLDER + 2 * i, 0xAA00 + i)


def assert_identity_untouched(m):
    for i in range(4):
        assert m.slot_name(i) == bytes([0x40 + i] * 8), (i, m.slot_name(i))
        assert m.slot_folder(i) == 0xAA00 + i, (i, m.slot_folder(i))


def test_ring_product():
    defines = [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"]
    m = Machine(defines)
    m.reset_slot()
    m.slot_w(S_STATE, 1)
    count_job(m, 0xDEAD0000)  # unmapped on purpose: the count body must not read it
    for n in range(1, 11):
        m.run(m.count_off, r1=JOB)
        assert m.slot_r(S_COUNT) == n, (n, m.slot_r(S_COUNT))
        assert m.slot_r(S_RING_COUNT) == min(n, 8), (n, m.slot_r(S_RING_COUNT))
        assert m.slot_r(S_RING_HEAD) == (n & 7), (n, m.slot_r(S_RING_HEAD))
        assert m.slot_r(S_RING + ((n - 1) & 7) * 4) == 0
    for i in range(8):
        assert m.slot_r(S_RING + i * 4) == 0
    print("ring: count body counts/heads/caps, no file dereference")


def test_count_state_gate():
    """Only ARMED (1) and DONE (3) are a capture; the rest record nothing."""
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    count_job(m, 0xDEAD0000)
    for state in (0, 2, 4, 5, 6, 7):
        m.reset_slot()
        m.slot_w(S_STATE, state)
        m.slot_w(S_COUNT, 4)
        m.slot_w(S_RING_COUNT, 4)
        m.slot_w(S_RING_HEAD, 4)
        for i in range(4):
            m.slot_w(S_RING + 4 * i, 101 + i)
        seed_identity(m)
        want = seed_sentinels(m)
        m.run(m.count_off, r1=JOB)
        assert m.slot_r(S_STATE) == state, (state, m.slot_r(S_STATE))
        assert m.slot_r(S_COUNT) == 4, (state, m.slot_r(S_COUNT))
        assert m.slot_r(S_RING_COUNT) == 4, (state, m.slot_r(S_RING_COUNT))
        assert m.slot_r(S_RING_HEAD) == 4, (state, m.slot_r(S_RING_HEAD))
        for i in range(4):
            assert m.slot_r(S_RING + 4 * i) == 101 + i, (state, i)
        assert_identity_untouched(m)
        assert_untouched(m, want)
    print("count gate: states 0/2/4/5/6/7 record nothing")


def test_count_clears_current_identity():
    """A normal save clears only the record it is about to overwrite."""
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    count_job(m, 0xDEAD0000)
    m.reset_slot()
    m.slot_w(S_STATE, 1)
    m.slot_w(S_COUNT, 2)  # this save is capture 3: name index 2, ring index 2
    seed_identity(m)
    m.run(m.count_off, r1=JOB)
    assert m.slot_r(S_COUNT) == 3, m.slot_r(S_COUNT)
    for i in range(4):
        if i == 2:
            assert m.slot_name(i) == b"\0" * 8, m.slot_name(i)
            assert m.slot_folder(i) == 0, m.slot_folder(i)
        else:
            assert m.slot_name(i) == bytes([0x40 + i] * 8), (i, m.slot_name(i))
            assert m.slot_folder(i) == 0xAA00 + i, (i, m.slot_folder(i))
    assert m.slot_r(S_RING + 2 * 4) == 0
    print("count: the current name/folder record is cleared for the open hook")


def test_done_rearm():
    """The first save after a merge re-arms DONE and starts a fresh sequence."""
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    count_job(m, 0xDEAD0000)

    m.reset_slot()
    m.slot_w(S_STATE, 3)
    m.slot_w(S_COUNT, 4)
    m.slot_w(S_RING_COUNT, 4)
    m.slot_w(S_RING_HEAD, 4)
    for i in range(4):
        m.slot_w(S_RING + 4 * i, 101 + i)  # FP000101..FP000104
    for i in range(4, 8):
        m.slot_w(S_RING + 4 * i, SENTINEL + i)  # stale words the re-arm clears
    seed_identity(m)
    want = seed_sentinels(m)

    # count hook: claim 3 -> 1, clear count/ring/names, record this save as 1
    m.run(m.count_off, r1=JOB)
    assert m.slot_r(S_STATE) == 1, hex(m.slot_r(S_STATE))
    assert m.slot_r(S_COUNT) == 1, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING_COUNT) == 1, m.slot_r(S_RING_COUNT)
    assert m.slot_r(S_RING_HEAD) == 1, m.slot_r(S_RING_HEAD)
    assert [m.slot_r(S_RING + 4 * i) for i in range(8)] == [0] * 8
    for i in range(4):
        assert m.slot_name(i) == b"\0" * 8, (i, m.slot_name(i))
        assert m.slot_folder(i) == 0, (i, m.slot_folder(i))
    assert_untouched(m, want)

    # file-open hook: the re-armed slot is ARMED, so it fills name/folder/ring 0
    run_fopen(m, r"\DCIM\110SIGMA\FP009262.JPG")
    assert m.slot_r(S_STATE) == 1, hex(m.slot_r(S_STATE))
    assert m.slot_r(S_COUNT) == 1, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING) == 9262, m.slot_r(S_RING)
    assert m.slot_name(0) == b"FP009262", m.slot_name(0)
    assert m.slot_folder(0) == 110, m.slot_folder(0)
    assert_untouched(m, want)

    # the second save is a plain state-1 record
    m.run(m.count_off, r1=JOB)
    run_fopen(m, r"\DCIM\111SIGMA\SDIM9263.JPG")
    assert m.slot_r(S_COUNT) == 2, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING_COUNT) == 2, m.slot_r(S_RING_COUNT)
    assert m.slot_r(S_RING_HEAD) == 2, m.slot_r(S_RING_HEAD)
    assert m.slot_r(S_RING) == 9262, m.slot_r(S_RING)
    assert m.slot_r(S_RING + 4) == 9263, m.slot_r(S_RING + 4)
    assert m.slot_name(0) == b"FP009262", m.slot_name(0)
    assert m.slot_name(1) == b"SDIM9263", m.slot_name(1)
    assert m.slot_folder(0) == 110 and m.slot_folder(1) == 111
    assert_untouched(m, want)
    print("re-arm: DONE + save -> state 1, count 1, ring/names cleared, sentinels kept")


def test_done_rearm_race():
    """A concurrent Merge/Reset that leaves DONE wins the exclusive claim."""
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    count_job(m, 0xDEAD0000)

    m.reset_slot()
    m.slot_w(S_STATE, 3)
    m.slot_w(S_COUNT, 4)
    m.slot_w(S_RING_COUNT, 4)
    m.slot_w(S_RING_HEAD, 4)
    for i in range(4):
        m.slot_w(S_RING + 4 * i, 101 + i)
    seed_identity(m)
    want = seed_sentinels(m)

    claim = CAVE + m.syms["count_claim"] - m.body_off
    fired = []

    def steal(mu, addr, _size, _data):
        # the loser's write lands between the guard's read and the claim
        if not fired:
            fired.append(addr)
            mu.mem_write(m.slot + S_STATE, struct.pack("<I", 2))

    m.mu.hook_add(UC_HOOK_CODE, steal, begin=claim, end=claim + 4)
    m.run(m.count_off, r1=JOB)
    assert fired, "the exclusive claim was never reached"
    assert m.slot_r(S_STATE) == 2, hex(m.slot_r(S_STATE))
    assert m.slot_r(S_COUNT) == 4, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING_COUNT) == 4, m.slot_r(S_RING_COUNT)
    assert m.slot_r(S_RING_HEAD) == 4, m.slot_r(S_RING_HEAD)
    for i in range(4):
        assert m.slot_r(S_RING + 4 * i) == 101 + i, i
    assert_identity_untouched(m)
    assert_untouched(m, want)
    print("re-arm race: a concurrent state change wins, the save is uncounted")


def run_fopen(m, path, mode=7):
    data = path.encode("ascii") + b"\0"
    m.mu.mem_write(PATH, data)
    regs = {
        UC_ARM_REG_R4: 0x44,
        UC_ARM_REG_R5: 0x55,
        UC_ARM_REG_R6: 0x66,
        UC_ARM_REG_R7: 0x77,
        UC_ARM_REG_R8: 0x88,
        UC_ARM_REG_R9: 0x99,
        UC_ARM_REG_R10: 0xAA,
        UC_ARM_REG_R11: 0xBB,
    }
    m.run(m.fopen_off, r0=FILE_OBJ, r1=PATH, r2=mode, regs=regs)
    mu = m.mu
    # stock prologue: r4/r5/r6 set from the arguments, frame pushed
    assert mu.reg_read(UC_ARM_REG_R4) == FILE_OBJ
    assert mu.reg_read(UC_ARM_REG_R5) == PATH
    assert mu.reg_read(UC_ARM_REG_R6) == mode
    assert mu.reg_read(UC_ARM_REG_SP) == STACK - 16
    assert struct.unpack("<I", mu.mem_read(STACK - 16, 4))[0] == 0x44
    assert struct.unpack("<I", mu.mem_read(STACK - 12, 4))[0] == 0x55
    assert struct.unpack("<I", mu.mem_read(STACK - 8, 4))[0] == 0x66
    assert struct.unpack("<I", mu.mem_read(STACK - 4, 4))[0] == STOP
    # parsing uses callee-saved r7-r11; they must come back
    for reg, value in (
        (UC_ARM_REG_R7, 0x77),
        (UC_ARM_REG_R8, 0x88),
        (UC_ARM_REG_R9, 0x99),
        (UC_ARM_REG_R10, 0xAA),
        (UC_ARM_REG_R11, 0xBB),
    ):
        assert mu.reg_read(reg) == value


def prime_capture(m, count=1, state=1):
    m.reset_slot()
    m.slot_w(S_STATE, state)
    m.slot_w(S_COUNT, count)
    for i in range(8):
        m.slot_w(S_RING + 4 * i, SENTINEL + i)
    seed_identity(m)


def fopen_case(m, path, mode=7, count=1, state=1):
    prime_capture(m, count, state)
    run_fopen(m, path, mode)
    return (count - 1) & 7 if count > 0 else None


def test_fopen():
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    assert equ("SLOT_OFF") == 0x2000
    assert equ("HOOK_BSS_OFF") == 0x1000
    assert equ("HOOK_BSS_OFF") + equ("SLOT_OFF") + equ("SLOT_WORDS") * 4 <= 0x4000
    assert m.body_size <= 0x1FE0
    assert m.syms["fopen_start"] < m.syms["body_end"]

    # exact capture identity: any 4-char prefix, 4-digit tail, folder <nnn>
    for path, tail, name, folder in (
        (r"\DCIM\110SIGMA\FP009262.JPG", 9262, b"FP009262", 110),
        (r"\DCIM\111SIGMA\SDIM9263.JPG", 9263, b"SDIM9263", 111),
        (r"\DCIM\100SIGMA\ABCD0000.JPG", 0, b"ABCD0000", 100),
        (r"\DCIM\112SIGMA\SDIM1234.JPG", 1234, b"SDIM1234", 112),
        (r"\DCIM\007FOO\QZ9X0042.JPG", 42, b"QZ9X0042", 7),
        (r"\DCIM\110SIGMA\SS__0001.JPG", 1, b"SS__0001", 110),  # any prefix
        (r"FP009262.JPG", 9262, b"FP009262", 0),  # no path components
        (r"\DCIM\NONSENSE\FP009262.JPG", 9262, b"FP009262", 0),  # non-numeric
        (r"\DCIM\11\FP009262.JPG", 9262, b"FP009262", 0),  # too-short folder
        (r"\DCIM\110SIGMA\FP009262.jpg", 9262, b"FP009262", 110),  # low ext
        (r"\DCIM\110SIGMA\fp009262.JpG", 9262, b"fp009262", 110),  # mixed ext
    ):
        idx = fopen_case(m, path)
        assert idx == 0
        assert m.slot_r(S_RING) == tail, (path, m.slot_r(S_RING))
        assert m.slot_name(0) == name, (path, m.slot_name(0))
        assert m.slot_folder(0) == folder, (path, m.slot_folder(0))
        # only record 0 was written; the other three keep their seed
        for i in range(1, 4):
            assert m.slot_name(i) == bytes([0x40 + i] * 8), (path, i)
            assert m.slot_folder(i) == 0xAA00 + i, (path, i)

    # mode 1 (read) must not touch anything
    prime_capture(m)
    run_fopen(m, r"\DCIM\110SIGMA\FP009262.JPG", mode=1)
    assert m.slot_r(S_RING) == SENTINEL
    assert_identity_untouched(m)

    # count=2 targets name/folder/ring index 1
    idx = fopen_case(m, r"\DCIM\111SIGMA\SDIM1234.JPG", count=2)
    assert idx == 1
    assert m.slot_r(S_RING + 4) == 1234
    assert m.slot_r(S_RING) == SENTINEL
    assert m.slot_name(1) == b"SDIM1234", m.slot_name(1)
    assert m.slot_folder(1) == 111
    assert m.slot_name(0) == bytes([0x40] * 8), m.slot_name(0)
    assert m.slot_folder(0) == 0xAA00

    # the newest-four index wraps at 4 while the numeric ring wraps at 8
    prime_capture(m, count=6)
    run_fopen(m, r"\DCIM\111SIGMA\SDIM1234.JPG")
    assert m.slot_name(1) == b"SDIM1234", m.slot_name(1)
    assert m.slot_r(S_RING + 5 * 4) == 1234

    # rejected basenames: 7/9-char stems, wrong extension, non-digit tail,
    # 5-digit tail, empty name; none may fill ring/name/folder
    for path, mode, count, state in (
        (r"\DCIM\110SIGMA\FP00123.JPG", 7, 1, 1),  # 7-char stem
        (r"\DCIM\110SIGMA\FP0000123.JPG", 7, 1, 1),  # 9-char stem
        (r"\DCIM\110SIGMA\FP009262.DNG", 7, 1, 1),  # wrong extension
        (r"\DCIM\110SIGMA\FP009262.JPEG", 7, 1, 1),  # 5-char extension
        (r"\DCIM\110SIGMA\FP00ABCD.JPG", 7, 1, 1),  # non-digit tail
        (r"\DCIM\110SIGMA\FP0000012.JPG", 7, 1, 1),  # 5-digit tail
        (r"\DCIM\110SIGMA\FP009262.JPG.bak", 7, 1, 1),
        (r"\DCIM\110SIGMA\FP009262.JPGX", 7, 1, 1),  # 4 wrong ext bytes
        ("\\DCIM\\110SIGMA\\", 7, 1, 1),
        (r"", 7, 1, 1),
        (r"\DCIM\110SIGMA\MULTI_0001.JPG", 0x402, 1, 1),  # 10-char stem
        (r"\DCIM\110SIGMA\FP009262.JPG", 1, 1, 1),  # read open
        (r"\DCIM\110SIGMA\FP009262.JPG", 7, 1, 0),  # disarmed
        (r"\DCIM\110SIGMA\FP009262.JPG", 7, 0, 1),  # no capture pending
    ):
        prime_capture(m, count, state)
        run_fopen(m, path, mode)
        for i in range(8):
            assert m.slot_r(S_RING + 4 * i) == SENTINEL + i, (path, mode, i)
        assert_identity_untouched(m)

    # The file-open hook only ever records into an ARMED slot.  Every other
    # state leaves the ring alone; 3 is included because the lazy re-arm is the
    # count hook's job (test_done_rearm), so a write open alone cannot start a
    # new sequence.
    for state in (0, 2, 3, 4, 5, 6, 7):
        prime_capture(m, count=4, state=state)
        run_fopen(m, r"\DCIM\110SIGMA\FP000201.JPG")
        assert m.slot_r(S_STATE) == state, (state, m.slot_r(S_STATE))
        assert m.slot_r(S_COUNT) == 4, (state, m.slot_r(S_COUNT))
        for i in range(8):
            assert m.slot_r(S_RING + 4 * i) == SENTINEL + i, (state, i)
        assert_identity_untouched(m)

    # 0000 is a valid name tail (numeric 0); the numeric ring stores 0 but the
    # name and folder are still exact
    idx = fopen_case(m, r"\DCIM\110SIGMA\SDIM0000.JPG")
    assert idx == 0
    assert m.slot_r(S_RING) == 0
    assert m.slot_name(0) == b"SDIM0000", m.slot_name(0)
    assert m.slot_folder(0) == 110

    print("fopen: exact name/folder/tail, bad names ignored, prologue kept")


def test_fopen_enduser_name():
    """The end-user File Name `_FP0****`: a leading underscore in the 4-char
    prefix.  File Numbering Auto Reset numbers captures from 1, and the camera
    writes e.g. `_FP00053.JPG` in a 100SIGMA folder; the hook accepts any
    8-char stem, so the underscore must survive into name/folder/ring.
    """
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])

    idx = fopen_case(m, r"\DCIM\100SIGMA\_FP00053.JPG")
    assert idx == 0
    assert m.slot_r(S_RING) == 53, m.slot_r(S_RING)
    assert m.slot_name(0) == b"_FP00053", m.slot_name(0)
    assert m.slot_folder(0) == 100, m.slot_folder(0)

    # tail 0000 is numeric 0 but the name record is still a real capture
    idx = fopen_case(m, r"\DCIM\100SIGMA\_FP00000.JPG")
    assert idx == 0
    assert m.slot_r(S_RING) == 0, m.slot_r(S_RING)
    assert m.slot_name(0) == b"_FP00000", m.slot_name(0)
    assert m.slot_folder(0) == 100, m.slot_folder(0)
    print("fopen: end-user `_FP0****` names (tail 53, tail 0) accepted")


def test_fopen_mixed_ring():
    """One ring of mixed prefixes and folders, including duplicate tails."""
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    m.reset_slot()
    m.slot_w(S_STATE, 1)
    count_job(m, 0xDEAD0000)
    shots = (
        (r"\DCIM\110SIGMA\FP009262.JPG", b"FP009262", 110, 9262),
        (r"\DCIM\113SIGMA\ZZ990000.JPG", b"ZZ990000", 113, 0),
        (r"\DCIM\114SIGMA\SDIM0001.JPG", b"SDIM0001", 114, 1),
        (r"\DCIM\100SIGMA\_FP00053.JPG", b"_FP00053", 100, 53),
        (r"\DCIM\111SIGMA\SDIM1234.JPG", b"SDIM1234", 111, 1234),
        (r"\DCIM\112SIGMA\ABCD1234.JPG", b"ABCD1234", 112, 1234),
    )
    for n, (path, name, folder, tail) in enumerate(shots, 1):
        m.run(m.count_off, r1=JOB)
        run_fopen(m, path)
        idx = (n - 1) & 3
        assert m.slot_name(idx) == name, (n, m.slot_name(idx))
        assert m.slot_folder(idx) == folder, (n, m.slot_folder(idx))
        assert m.slot_r(S_RING + ((n - 1) & 7) * 4) == tail, n

    # newest four (sequences 3..6) survive: FP009262 and ZZ990000 aged out
    assert m.slot_name(2) == b"SDIM0001" and m.slot_folder(2) == 114
    assert m.slot_name(3) == b"_FP00053" and m.slot_folder(3) == 100
    assert m.slot_name(0) == b"SDIM1234" and m.slot_folder(0) == 111
    assert m.slot_name(1) == b"ABCD1234" and m.slot_folder(1) == 112
    # duplicate tail 1234 lives in two folders and stays distinguishable by name
    assert m.slot_r(S_RING + 4 * 4) == m.slot_r(S_RING + 5 * 4) == 1234
    assert m.slot_name(0) != m.slot_name(1)
    # the end-user underscore stem keeps its numeric tail and folder
    assert m.slot_r(S_RING + 3 * 4) == 53
    print("fopen: mixed prefixes/folders and duplicate tails fill one ring")


def main():
    blob = assemble(SRC, [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    syms = symbols(SRC, [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    body_size = syms["body_end"] - syms["body_start"]
    slot_off = equ("SLOT_OFF")
    assert slot_off == 0x2000, hex(slot_off)
    assert equ("SLOT_WORDS") == 0x80
    assert equ("HOOK_BSS_OFF") == 0x1000
    assert equ("S_MSG") == 0xBC
    # fixed captured-identity layout inside the existing 0x200-byte slot
    assert equ("S_NAME") == 0x1A4 and equ("S_FOLDER") == 0x1C4
    assert equ("S_SEL_PATH") == 0x1CC and equ("S_OUT_PATH") == 0x1DC
    assert equ("S_NAME") + 4 * 8 == equ("S_FOLDER")
    assert equ("S_FOLDER") + 4 * 2 == equ("S_SEL_PATH")
    assert equ("S_SEL_PATH") + 4 * 4 == equ("S_OUT_PATH")
    assert equ("S_OUT_PATH") + 4 == 0x1E0
    assert body_size <= slot_off - 0x20 == 0x1FE0, hex(body_size)
    assert equ("HOOK_BSS_OFF") + slot_off + equ("SLOT_WORDS") * 4 <= 0x4000
    assert syms["task_entry"] == syms["body_start"]

    test_ring_product()
    test_count_state_gate()
    test_count_clears_current_identity()
    test_done_rearm()
    test_done_rearm_race()
    test_fopen()
    test_fopen_enduser_name()
    test_fopen_mixed_ring()
    print(f"hook ring: body {body_size} B, slot @{slot_off:#x}")


if __name__ == "__main__":
    main()
