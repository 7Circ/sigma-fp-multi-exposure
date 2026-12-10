#!/usr/bin/env python3
"""Count-ring tests for the resident hook (src/mexp_hook_sup.S).

1. Count body ring: count/head/cap and ring[((n-1)&7)] cache slots, plus the
   state gate (only ARMED records) and the lazy post-merge re-arm: the first
   save while the slot is DONE starts a fresh sequence (state 1, count/ring
   cleared) and records that save as capture 1.
2. File-open body: a write open of \\...\\FPnnnnnn.JPG fills the ring slot for
   the current capture; read/MULTI/SS__/disarmed opens leave it alone; the
   stock prologue and resume are preserved.  The file-open hook never re-arms.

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
FILE = 0xC3600000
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

SENTINEL = 0xDEAD0000
FILE_OBJ = 0x12345678

# Slot words the re-arm must never touch: the merge count, the accumulator and
# its allocator handle, the published output number, the Phase-0 UI anchors, the
# playback message and the merge-task fields.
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

    def slot_r(self, off):
        return struct.unpack("<I", self.mu.mem_read(self.slot + off, 4))[0]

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
        want = seed_sentinels(m)
        m.run(m.count_off, r1=JOB)
        assert m.slot_r(S_STATE) == state, (state, m.slot_r(S_STATE))
        assert m.slot_r(S_COUNT) == 4, (state, m.slot_r(S_COUNT))
        assert m.slot_r(S_RING_COUNT) == 4, (state, m.slot_r(S_RING_COUNT))
        assert m.slot_r(S_RING_HEAD) == 4, (state, m.slot_r(S_RING_HEAD))
        for i in range(4):
            assert m.slot_r(S_RING + 4 * i) == 101 + i, (state, i)
        assert_untouched(m, want)
    print("count gate: states 0/2/4/5/6/7 record nothing")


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
    want = seed_sentinels(m)

    # count hook: claim 3 -> 1, clear count/ring, then record this save as 1
    m.run(m.count_off, r1=JOB)
    assert m.slot_r(S_STATE) == 1, hex(m.slot_r(S_STATE))
    assert m.slot_r(S_COUNT) == 1, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING_COUNT) == 1, m.slot_r(S_RING_COUNT)
    assert m.slot_r(S_RING_HEAD) == 1, m.slot_r(S_RING_HEAD)
    assert [m.slot_r(S_RING + 4 * i) for i in range(8)] == [0] * 8
    assert_untouched(m, want)

    # file-open hook: the re-armed slot is ARMED, so it fills ring[0]
    run_fopen(m, r"\DCIM\110SIGMA\FP000201.JPG")
    assert m.slot_r(S_STATE) == 1, hex(m.slot_r(S_STATE))
    assert m.slot_r(S_COUNT) == 1, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING) == 201, m.slot_r(S_RING)
    assert_untouched(m, want)

    # the second save is a plain state-1 record
    m.run(m.count_off, r1=JOB)
    run_fopen(m, r"\DCIM\110SIGMA\FP000202.JPG")
    assert m.slot_r(S_COUNT) == 2, m.slot_r(S_COUNT)
    assert m.slot_r(S_RING_COUNT) == 2, m.slot_r(S_RING_COUNT)
    assert m.slot_r(S_RING_HEAD) == 2, m.slot_r(S_RING_HEAD)
    assert m.slot_r(S_RING) == 201, m.slot_r(S_RING)
    assert m.slot_r(S_RING + 4) == 202, m.slot_r(S_RING + 4)
    assert_untouched(m, want)
    print("re-arm: DONE + save -> state 1, count 1, ring cleared, sentinels kept")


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


def fopen_case(m, path, mode=7, count=1, state=1):
    m.reset_slot()
    m.slot_w(S_STATE, state)
    m.slot_w(S_COUNT, count)
    for i in range(8):
        m.slot_w(S_RING + 4 * i, SENTINEL + i)
    run_fopen(m, path, mode)
    return (count - 1) & 7 if count > 0 else None


def test_fopen():
    m = Machine([f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    assert equ("SLOT_OFF") == 0x2000
    assert equ("HOOK_BSS_OFF") == 0x1000
    assert equ("HOOK_BSS_OFF") + equ("SLOT_OFF") + equ("SLOT_WORDS") * 4 <= 0x4000
    assert m.body_size <= 0x1FE0
    assert m.syms["fopen_start"] < m.syms["body_end"]

    idx = fopen_case(m, r"\DCIM\110SIGMA\FP006672.JPG")
    assert idx == 0
    assert m.slot_r(S_RING) == 6672, m.slot_r(S_RING)

    # mode 1 (read) must not touch the ring
    m.reset_slot()
    m.slot_w(S_STATE, 1)
    m.slot_w(S_COUNT, 1)
    m.slot_w(S_RING, SENTINEL)
    run_fopen(m, r"\DCIM\110SIGMA\FP006672.JPG", mode=1)
    assert m.slot_r(S_RING) == SENTINEL

    # count=2 targets ring[1]
    idx = fopen_case(m, r"\DCIM\110SIGMA\FP006672.JPG", count=2)
    assert idx == 1
    assert m.slot_r(S_RING + 4) == 6672
    assert m.slot_r(S_RING) == SENTINEL

    # non-FP names, mode-1 read opens, disarmed/count=0 states: none may fill
    # any capture-ring slot.
    for path, mode, count, state in (
        (r"\DCIM\110SIGMA\MULTI_0001.JPG", 0x402, 1, 1),
        (r"\DCIM\110SIGMA\MULTI_0001.JPG", 7, 1, 1),
        (r"\DCIM\110SIGMA\SS__0001.JPG", 7, 1, 1),
        (r"\DCIM\110SIGMA\FP006672.JPG", 1, 1, 1),
        (r"\DCIM\110SIGMA\FP006672.JPG", 7, 1, 0),
        (r"\DCIM\110SIGMA\FP000001.JPG", 7, 0, 1),
        (r"\DCIM\110SIGMA\FP.JPG", 7, 1, 1),
        (r"\DCIM\110SIGMA\FP1234567.JPG", 7, 1, 1),
        (r"\DCIM\110SIGMA\FP12 34.JPG", 7, 1, 1),
    ):
        m.reset_slot()
        m.slot_w(S_STATE, state)
        m.slot_w(S_COUNT, count)
        for i in range(8):
            m.slot_w(S_RING + 4 * i, SENTINEL + i)
        run_fopen(m, path, mode)
        for i in range(8):
            assert m.slot_r(S_RING + 4 * i) == SENTINEL + i, (path, mode, i)

    # The file-open hook only ever records into an ARMED slot.  Every other
    # state leaves the ring alone; 3 is included because the lazy re-arm is the
    # count hook's job (test_done_rearm), so a write open alone cannot start a
    # new sequence.
    for state in (0, 2, 3, 4, 5, 6, 7):
        m.reset_slot()
        m.slot_w(S_STATE, state)
        m.slot_w(S_COUNT, 4)
        for i in range(8):
            m.slot_w(S_RING + 4 * i, SENTINEL + i)
        run_fopen(m, r"\DCIM\110SIGMA\FP000201.JPG")
        assert m.slot_r(S_STATE) == state, (state, m.slot_r(S_STATE))
        assert m.slot_r(S_COUNT) == 4, (state, m.slot_r(S_COUNT))
        for i in range(8):
            assert m.slot_r(S_RING + 4 * i) == SENTINEL + i, (state, i)

    # 6 digits, lowercase extension, no backslash, long path
    for path, want in (
        (r"\DCIM\110SIGMA\FP123456.JPG", 123456),
        (r"\DCIM\110SIGMA\FP001234.jpg", 1234),
        (r"FP42.JPG", 42),
        (r"\DCIM\110SIGMA\A_VERY_LONG_DIRECTORY_NAME\FP000042.JPG", 42),
    ):
        idx = fopen_case(m, path)
        assert m.slot_r(S_RING + 4 * idx) == want, (path, m.slot_r(S_RING))

    print("fopen: FP number -> ring, read/MULTI/SS__/disarmed ignored, prologue kept")


def main():
    blob = assemble(SRC, [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    syms = symbols(SRC, [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    body_size = syms["body_end"] - syms["body_start"]
    slot_off = equ("SLOT_OFF")
    assert slot_off == 0x2000, hex(slot_off)
    assert equ("SLOT_WORDS") == 0x80
    assert equ("HOOK_BSS_OFF") == 0x1000
    assert equ("S_MSG") == 0xBC
    assert body_size <= slot_off - 0x20 == 0x1FE0, hex(body_size)
    assert equ("HOOK_BSS_OFF") + slot_off + equ("SLOT_WORDS") * 4 <= 0x4000
    assert syms["task_entry"] == syms["body_start"]

    test_ring_product()
    test_count_state_gate()
    test_done_rearm()
    test_done_rearm_race()
    test_fopen()
    print(f"hook ring: body {body_size} B, slot @{slot_off:#x}")


if __name__ == "__main__":
    main()
