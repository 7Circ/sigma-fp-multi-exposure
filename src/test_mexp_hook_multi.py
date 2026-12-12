#!/usr/bin/env python3
"""Merge-state-machine tests for the resident hook (src/mexp_hook_sup.S).

The hook no longer reads PB_FileNumbering: the playback entry is the last
capture from the ring, and every decode after a relative jump is trusted to be
the pending target.

  * entry target == last capture -> blend the entry as frame 0
  * entry target != last capture -> skip it and jump to selection[0]
  * arbitrary / backward selection order and exact relative deltas
  * N=2/3/4 average math, N=2/3/4 add/brightest/darkest (max 4 selected)
  * add/brightest/darkest pixel math at N=2/4 (Y and chroma lanes checked separately)
  * duplicate-decode dedupe, consumed/exhausted handling, guard errors
  * resource handling: one F_FREE(handle) on success/error/stale not_merging,
    S_ACC/S_HANDLE zeroed, no second free after DONE, no F_CLOSE
"""

import pathlib
import re
import struct
import sys
from fractions import Fraction

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell"))

from armasm import assemble, symbols  # noqa: E402

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
    from unicorn.arm_const import (
        UC_ARM_REG_LR,
        UC_ARM_REG_PC,
        UC_ARM_REG_R0,
        UC_ARM_REG_R1,
        UC_ARM_REG_SP,
    )
except ImportError:
    sys.exit("needs unicorn")

SRC = HERE / "src" / "mexp_hook_sup.S"
CAVE = 0xC0730000
# The C's struct me_state is slot-0x3000, i.e. body-0x1000: place the fake C
# state immediately before the cave that holds the body.
STATE = CAVE - 0x1000
STACK = 0x40003000
STOP = 0x40001000
ACC = 0x57000000
POST = 0xC03A0798
POST_MGR = 0xC358E2C0
SITE_MERGE = 0xC0427854
MAGIC = 0x3246484D

S_COUNT, S_MERGE, S_STATE, S_FRAMES, S_BLEND = 0x04, 0x08, 0x0C, 0x10, 0x14
S_ACC, S_HANDLE = 0x18, 0x2C
S_FILENO = 0x34
S_LASTDEST = 0x38
S_RING = 0x44
S_SEL_COUNT, S_SEL_FP = 0x70, 0x74
S_CUR_FP, S_CUR_IDX = 0x8C, 0x90
S_NEXT_IDX, S_JUMPING, S_TARGET_FP = 0x94, 0x98, 0x9C
S_RETRIES, S_LAST_FP, S_ENTRY_DONE = 0xA0, 0xA4, 0xA8
S_CONSUMED, S_MSG = 0xAC, 0xBC
S_NAME, S_FOLDER, S_SEL_PATH, S_OUT_PATH = 0x1A4, 0x1C4, 0x1CC, 0x1DC
MSG_BYTES = 0xBC
MSG_WORDS = MSG_BYTES // 4
OUTBUF = 0x52E01000
HANDLE = 0x5A000000  # a nonzero session-allocator handle inside ACC's range

# The C publishes the exact output path into its own state window; the hook
# increments the four digits at 19..22 in place before every open.
DEFAULT_OUT = "\\DCIM\\110SIGMA\\FP000000.JPG"

# firmware helpers, stubbed at scratch pages
F_ALLOC, F_GET, F_FREE = 0xC001CF78, 0xC001D038, 0xC001D2B8
F_MGR, F_OBJ, F_NEWCOMP = 0xC0423C48, 0xC0423E08, 0xC0424128
F_DESC50, F_SIZE = 0xC0380FB0, 0xC0424180
F_CORE1, F_CORE2 = 0xC042E920, 0xC042EC90
F_FMGR, F_VOL = 0xC0444658, 0xC0444698
F_CTOR, F_OPEN, F_WRITE = 0xC0365E90, 0xC0365FB0, 0xC03660E8
F_CLOSE, F_DTOR = 0xC0366020, 0xC0365ED0

MANAGER = 0xC3620000
OBJ = 0xC3620100
FMGR = 0xC3620300


def equ(name):
    text = SRC.read_text()
    m = re.search(rf"^\.equ\s+{name},\s*([0-9A-Fa-fx]+)", text, re.M)
    assert m, name
    return int(m.group(1), 0)


def movw_movt_bx(reg, value):
    lo, hi = value & 0xFFFF, (value >> 16) & 0xFFFF
    movw = 0xE3000000 | ((lo & 0xF000) << 4) | (lo & 0xFFF) | (reg << 12)
    movt = 0xE3400000 | ((hi & 0xF000) << 4) | (hi & 0xFFF) | (reg << 12)
    return [movw, movt, 0xE12FFF1E]


class Machine:
    def __init__(self, defines, size):
        self.size = size
        self.blob = assemble(SRC, defines)
        self.syms = symbols(SRC, defines)
        self.body_off = self.syms["body_start"]
        self.body_size = self.syms["body_end"] - self.body_off
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for base, length in (
            (STATE, 0x1000),  # fake C state: the output path the hook rewrites
            (0xC000E000, 0x20000),
            (0xC0360000, 0x10000),
            (0xC0370000, 0x10000),
            (0xC0380000, 0x10000),
            (0xC03A0000, 0x1000),
            (0xC0420000, 0x10000),
            (0xC0440000, 0x10000),
            (0xC0730000, 0x10000),
            (0xC3520000, 0x10000),
            (0xC3620000, 0x10000),
            (0x40000000, 0x10000),
            (0x50000000, 0x10000),
            (0x57000000, 0x2000),
        ):
            self.mu.mem_map(base, length)
        self.mu.mem_write(
            CAVE, self.blob[self.body_off : self.body_off + self.body_size]
        )
        self.mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
        self.mu.mem_write(POST, struct.pack("<I", 0xE12FFF1E))
        self.mu.mem_write(SITE_MERGE + 8, struct.pack("<I", 0xE12FFF1E))
        self.slot = CAVE + equ("SLOT_OFF")
        self.slot_bytes = equ("SLOT_WORDS") * 4
        self.out_path = STATE + 0x300
        self.write_out_path(DEFAULT_OUT)
        self.merge_off = self.syms["merge_start"] - self.body_off
        self.posts = []
        self.writes = []
        self.opens = []  # path cstrings passed to F_OPEN
        self.open_results = []  # queued F_OPEN return values (0 fails)
        self.open_default = 1
        self.frees = []  # r0 (handle) passed to F_FREE
        self.closes = []  # the hook must never close the file object
        self.mu.hook_add(UC_HOOK_CODE, self._hook)

    def _read_cstr(self, addr, limit=128):
        data = bytearray()
        for i in range(limit):
            ch = self.mu.mem_read(addr + i, 1)
            if ch == b"\0":
                break
            data += ch
        return data.decode("ascii", "replace")

    def _hook(self, mu, addr, size, data):
        if addr == POST:
            self.posts.append((mu.reg_read(UC_ARM_REG_R0), mu.reg_read(UC_ARM_REG_R1)))
        elif addr == F_OPEN:
            # intercept the write path: record r1 and return success/failure
            # without running the firmware stub.
            self.opens.append(self._read_cstr(mu.reg_read(UC_ARM_REG_R1)))
            result = (
                self.open_results.pop(0) if self.open_results else self.open_default
            )
            mu.reg_write(UC_ARM_REG_R0, result)
            mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))
        elif addr == F_WRITE:
            self.writes.append(mu.reg_read(UC_ARM_REG_R1))
        elif addr == F_FREE:
            # record the handle, then run the stub (returns 0)
            self.frees.append(mu.reg_read(UC_ARM_REG_R0))
        elif addr == F_CLOSE:
            self.closes.append(mu.reg_read(UC_ARM_REG_R0))

    def w(self, addr, value):
        self.mu.mem_write(addr, struct.pack("<I", value))

    def slot_w(self, off, value):
        self.w(self.slot + off, value)

    def slot_r(self, off):
        return struct.unpack("<I", self.mu.mem_read(self.slot + off, 4))[0]

    def write_out_path(self, path):
        data = path.encode("latin1") + b"\0"
        assert len(data) <= 28, (path, len(data))
        self.mu.mem_write(self.out_path, data)

    def read_out_path(self):
        return self._read_cstr(self.out_path, 28)

    def reset_slot(self):
        self.mu.mem_write(self.slot, b"\0" * self.slot_bytes)
        self.slot_w(0, MAGIC)

    def run(self, off, r1=0, sp=STACK):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_R0, 0)
        mu.reg_write(UC_ARM_REG_R1, r1)
        mu.reg_write(UC_ARM_REG_SP, sp)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, CAVE + off)
        mu.emu_start(CAVE + off, STOP, count=4_000_000)

    def stub(self, addr, words):
        self.mu.mem_write(addr, b"".join(struct.pack("<I", w) for w in words))

    def stub_ret(self, addr, value):
        self.stub(addr, movw_movt_bx(0, value))

    def msg(self):
        return struct.unpack(
            f"<{MSG_WORDS}I", self.mu.mem_read(self.slot + S_MSG, MSG_BYTES)
        )

    def acc_bytes(self):
        return bytes(self.mu.mem_read(ACC, self.size))


def setup_encoder(m):
    m.stub_ret(F_FREE, 0)
    m.stub_ret(F_MGR, MANAGER)
    m.stub_ret(F_OBJ, OBJ)
    m.stub(F_NEWCOMP, [0xE12FFF1E])  # bx lr
    m.stub(F_DESC50, [0xE12FFF1E])
    m.stub(F_SIZE, movw_movt_bx(0, 0))
    m.stub(F_CORE1, [0xE12FFF1E])
    # status: *(r2+4) = 0x1000; return 0
    # status: *(r2+4) = 0x10 (a plausible encoded size <= the test SIZE);
    # return 0.  The production hook rejects outsize > SIZE.
    m.stub(F_CORE2, [0xE3A00000, 0xE3A01010, 0xE5821004, 0xE12FFF1E])
    m.stub_ret(F_FMGR, FMGR)
    m.stub_ret(F_VOL, 1)
    m.stub(F_CTOR, [0xE12FFF1E])
    m.stub(F_OPEN, [0xE12FFF1E])  # bx lr: the code hook returns with r0 set
    m.stub_ret(F_WRITE, 1)
    m.stub(F_CLOSE, [0xE12FFF1E])  # never called: the hook only dtors
    m.stub(F_DTOR, [0xE12FFF1E])
    m.w(MANAGER + 0x10, OBJ + 0x100)


class Case:
    """One fresh machine with an encoder stub and a prepared selection."""

    def __init__(self, fps, blend=0, state=5, size=0x20, last=None, count=1, handle=0):
        self.size = size
        defines = [f"SIZE=0x{size:X}", f"COPYBLK=0x{size // 32:X}"]
        self.m = m = Machine(defines, size)
        setup_encoder(m)
        m.reset_slot()
        for off, value in (
            (S_BLEND, blend),
            (S_STATE, state),
            (S_ACC, ACC),
            (S_HANDLE, handle),
            (S_MERGE, 0),
            (S_LASTDEST, 0),
            (S_ENTRY_DONE, 0),
            (S_JUMPING, 0),
            (S_CONSUMED, 0),
            (S_RETRIES, 0),
            (S_COUNT, count),
            (S_FRAMES, len(fps)),
            (S_SEL_COUNT, len(fps)),
            (S_OUT_PATH, m.out_path),
        ):
            m.slot_w(off, value)
        for i, fp in enumerate(fps):
            m.slot_w(S_SEL_FP + 4 * i, fp)
        self.last = fps[0] if last is None else last
        m.slot_w(S_RING + 4 * ((count - 1) & 7), self.last)
        m.mu.mem_write(m.slot + S_MSG, b"\0" * MSG_BYTES)
        m.mu.mem_write(ACC, b"\0" * size)
        self.args = STACK + 0x10  # r11 = sp after the 14-reg push; r6 = r11+0x48

    def transform(self, i, dest=None, byte=None, word=None):
        m = self.m
        src = 0x50002000 + i * 0x1000
        dest = 0x50100000 + i * 0x1000 if dest is None else dest
        if word is not None:
            # repeat one 4-byte YUYV word across the whole source buffer
            assert self.size % 4 == 0, self.size
            pattern = struct.pack("<I", word & 0xFFFFFFFF)
            m.mu.mem_write(src, pattern * (self.size // 4))
        else:
            value = 0x10 * (i + 1) if byte is None else byte
            m.mu.mem_write(src, bytes([value]) * self.size)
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
        m.mu.mem_write(self.args, block)

    def run(self):
        self.m.run(self.m.merge_off, 0)

    def acc_bytes(self):
        return self.m.acc_bytes()

    @property
    def state(self):
        return self.m.slot_r(S_STATE)

    @property
    def merge(self):
        return self.m.slot_r(S_MERGE)

    def last_msg(self):
        w = self.m.msg()
        return w[0], w[1], w[4], w[6]

    def assert_message(self, op, delta):
        w = self.m.msg()
        assert (w[0], w[1], w[4], w[6]) == (0x27, 1, op, delta & 0xFFFFFFFF), [
            hex(x) for x in w[:8]
        ]
        assert all(v == 0 for i, v in enumerate(w) if i not in (0, 1, 4, 6)), [
            hex(x) for x in w
        ]
        assert all(r0 == POST_MGR for r0, _ in self.m.posts)
        assert all(r1 == self.m.slot + S_MSG for _, r1 in self.m.posts)


def test_layout():
    blob = assemble(SRC, ["SIZE=0x20", "COPYBLK=1"])
    syms = symbols(SRC, ["SIZE=0x20", "COPYBLK=1"])
    body_size = syms["body_end"] - syms["body_start"]
    assert equ("SLOT_OFF") == 0x2000, hex(equ("SLOT_OFF"))
    assert equ("SLOT_WORDS") == 0x80
    assert equ("HOOK_BSS_OFF") == 0x1000
    assert equ("S_MSG") == 0xBC
    assert equ("S_BLEND") == 0x14
    assert equ("S_SEL_COUNT") == 0x70
    assert equ("S_SEL_FP") == 0x74
    # captured identity + C-owned paths inside the existing 0x200-byte slot
    assert equ("S_NAME") == 0x1A4 and equ("S_FOLDER") == 0x1C4
    assert equ("S_SEL_PATH") == 0x1CC and equ("S_OUT_PATH") == 0x1DC
    assert equ("S_NAME") + 4 * 8 == equ("S_FOLDER")
    assert equ("S_FOLDER") + 4 * 2 == equ("S_SEL_PATH")
    assert equ("S_SEL_PATH") + 4 * 4 == equ("S_OUT_PATH")
    assert equ("S_OUT_PATH") + 4 == 0x1E0
    assert body_size <= 0x1FE0, hex(body_size)
    assert syms["task_entry"] == syms["body_start"]
    assert equ("HOOK_BSS_OFF") + equ("SLOT_OFF") + equ("SLOT_WORDS") * 4 <= 0x4000
    assert equ("FILE_TRIES") == 1000, equ("FILE_TRIES")
    assert "msg_next" not in syms
    assert "pb_resolve" not in syms
    assert equ("S_MSG") % 4 == 0
    assert equ("S_MSG") + MSG_BYTES <= equ("SLOT_WORDS") * 4
    assert blob
    print(f"multi: layout ok, body {body_size} B (<= 0x1FE0)")


def test_entry_blend():
    # target == last capture: blend the entry as frame 0
    c = Case([2001, 2003, 2005], last=2001)
    c.transform(0)
    c.run()
    assert (c.state, c.merge) == (2, 1), (c.state, c.merge)
    assert c.m.slot_r(S_CONSUMED) == 0b001
    assert c.m.slot_r(S_CUR_IDX) == 0
    assert c.m.slot_r(S_CUR_FP) == 2001
    assert c.m.slot_r(S_LASTDEST) == 0
    assert c.m.slot_r(S_ENTRY_DONE) == 1
    assert c.m.slot_r(S_TARGET_FP) == 2003
    assert c.m.slot_r(S_JUMPING) == 1
    assert c.assert_message(3, 2) is None
    assert c.acc_bytes() == bytes([0x10]) * c.size
    assert len(c.m.posts) == 1

    c.transform(1)  # trusted target 2003
    c.run()
    assert (c.state, c.merge) == (2, 2), (c.state, c.merge)
    assert c.m.slot_r(S_CONSUMED) == 0b011
    assert c.assert_message(3, 2) is None
    assert c.m.slot_r(S_TARGET_FP) == 2005

    c.transform(2)  # trusted target 2005 -> encode
    c.run()
    assert (c.state, c.merge) == (3, 3), (c.state, c.merge)
    assert len(c.m.posts) == 2
    assert len(c.m.writes) == 1
    print("multi: entry == selection[0] -> frame 0, 2 posts, state 3")


def test_entry_jump():
    # target != last capture: skip the entry and jump to selection[0]
    c = Case([2001, 2003, 2005], last=2006)
    c.transform(0)
    c.run()
    assert (c.state, c.merge) == (2, 0), (c.state, c.merge)
    assert c.m.slot_r(S_CONSUMED) == 0
    assert c.m.slot_r(S_CUR_FP) == 2006
    assert c.m.slot_r(S_LASTDEST) == 0
    assert c.m.slot_r(S_ENTRY_DONE) == 1
    assert c.m.slot_r(S_TARGET_FP) == 2001
    assert c.m.slot_r(S_JUMPING) == 1
    c.assert_message(4, -5)
    assert c.acc_bytes() == b"\0" * c.size
    assert len(c.m.posts) == 1

    c.transform(1)  # trusted target 2001 -> frame 0 copy
    c.run()
    assert (c.state, c.merge) == (2, 1), (c.state, c.merge)
    assert c.m.slot_r(S_CONSUMED) == 0b001
    c.assert_message(3, 2)
    assert c.m.slot_r(S_TARGET_FP) == 2003

    c.transform(2)
    c.run()
    c.transform(3)
    c.run()
    assert (c.state, c.merge) == (3, 3), (c.state, c.merge)
    assert len(c.m.posts) == 3
    assert len(c.m.writes) == 1
    print("multi: entry != selection[0] -> skip + 3 posts, state 3")


def test_arbitrary_order():
    c = Case([2005, 2001, 2003], last=2006)
    c.transform(0)
    c.run()
    c.assert_message(4, -1)
    c.transform(1)  # trusted 2005 -> copy
    c.run()
    c.assert_message(4, -4)
    c.transform(2)  # trusted 2001
    c.run()
    c.assert_message(3, 2)
    c.transform(3)  # trusted 2003 -> encode
    c.run()
    assert (c.state, c.merge) == (3, 3), (c.state, c.merge)
    assert len(c.m.posts) == 3
    assert len(c.m.writes) == 1
    print("multi: arbitrary/backward order, op+delta per jump")


def avg_expected(values):
    acc = values[0]
    steps = []
    for k, new in enumerate(values[1:], start=1):
        div = k + 1
        acc = (acc * k + new + (k - 1)) // div
        steps.append(acc)
    return steps


def yuyv(y0, u, y1, v):
    """Pack one YUYV pixel pair the way the hook loads it (little endian)."""
    return (y0 & 0xFF) | ((u & 0xFF) << 8) | ((y1 & 0xFF) << 16) | ((v & 0xFF) << 24)


def split_lanes(data):
    """ACC bytes -> (Y0, U, Y1, V) lane lists, one entry per 4-byte word."""
    return list(data[0::4]), list(data[1::4]), list(data[2::4]), list(data[3::4])


def model_add(frames):
    """madd_setup: Y0/Y1 per-byte saturating add (cap 255); U/V rounded mean."""
    y0, u, y1, v = frames[0]
    for ny0, nu, ny1, nv in frames[1:]:
        y0 = min(y0 + ny0, 255)  # usat16 r3, #8
        y1 = min(y1 + ny1, 255)
        u = (u + nu + 1) >> 1  # (acc + new + 1) >> 1
        v = (v + nv + 1) >> 1
    return y0, u, y1, v


def model_bright(frames):
    """m_bright: Y0/Y1 per-byte unsigned max (usub8/sel); U/V rounded mean."""
    y0, u, y1, v = frames[0]
    for ny0, nu, ny1, nv in frames[1:]:
        y0 = max(y0, ny0)
        y1 = max(y1, ny1)
        u = (u + nu + 1) >> 1
        v = (v + nv + 1) >> 1
    return y0, u, y1, v


def model_dark(frames):
    """m_darkest: Y0/Y1 per-byte unsigned min (usub8/sel); U/V rounded mean."""
    y0, u, y1, v = frames[0]
    for ny0, nu, ny1, nv in frames[1:]:
        y0 = min(y0, ny0)
        y1 = min(y1, ny1)
        u = (u + nu + 1) >> 1
        v = (v + nv + 1) >> 1
    return y0, u, y1, v


def chroma_weights(n):
    """Ideal (rounding-free) U/V weights of the hook's pairwise recursion.

    The hook keeps only a running accumulator and does
        acc_k = (acc_{k-1} + x_k + 1) >> 1
    so it is *not* an equal N-frame mean: frame 0 and frame 1 each end up with
    1/2^(n-1), and frame j >= 2 with 1/2^(n-j).  For n = 5 that is
    1/16, 1/16, 1/8, 1/4, 1/2 (the newest frame dominates).  The +1 rounding
    bias means the exact integer result is checked via the model, not this.
    """
    if n == 1:
        return [Fraction(1)]
    return [Fraction(1, 2 ** (n - 1))] * 2 + [
        Fraction(1, 2 ** (n - j)) for j in range(2, n)
    ]


def run_blend(fps, blend, words):
    """Drive a full N-frame merge with distinct per-frame YUYV words."""
    c = Case(fps, blend=blend, last=fps[0])
    for i, word in enumerate(words):
        c.transform(i, word=word)
        c.run()
    n = len(fps)
    assert (c.state, c.merge) == (3, n), (blend, c.state, c.merge)
    assert len(c.m.posts) == n - 1, (blend, len(c.m.posts))
    assert len(c.m.writes) == 1, (blend, len(c.m.writes))
    assert c.m.closes == [], c.m.closes
    assert c.m.slot_r(S_CONSUMED) == (1 << n) - 1, hex(c.m.slot_r(S_CONSUMED))
    return c


def assert_acc(c, exp):
    """Assert the ACC is the repeated expected YUYV word, lane by lane."""
    e0, u, e1, v = exp
    n = c.size // 4
    raw = c.acc_bytes()
    word = yuyv(e0, u, e1, v)
    assert raw == struct.pack("<I", word) * n, (exp, raw.hex())
    lanes = split_lanes(raw)
    assert lanes[0] == [e0] * n, ("Y0", lanes[0], e0)
    assert lanes[1] == [u] * n, ("U", lanes[1], u)
    assert lanes[2] == [e1] * n, ("Y1", lanes[2], e1)
    assert lanes[3] == [v] * n, ("V", lanes[3], v)


def test_average_math():
    for n in (2, 3, 4):
        fps = [2001 + i for i in range(n)]
        c = Case(fps, blend=1, last=fps[0])
        values = [10 * (i + 1) for i in range(n)]
        expected = avg_expected(values)
        c.transform(0, byte=values[0])
        c.run()
        assert c.acc_bytes() == bytes([values[0]]) * c.size
        for i in range(1, n):
            c.transform(i, byte=values[i])
            c.run()
            assert c.acc_bytes() == bytes([expected[i - 1]]) * c.size, (
                n,
                i,
                expected,
                set(c.acc_bytes()),
            )
        assert (c.state, c.merge) == (3, n), (n, c.state, c.merge)
        assert len(c.m.posts) == n - 1, (n, len(c.m.posts))
        assert len(c.m.writes) == 1, (n, len(c.m.writes))
    print("multi: average N=2/3/4 math, N-1 posts, one write")


def test_darkest_math():
    for n in (2, 3, 4):
        fps = [2001 + i for i in range(n)]
        c = Case(fps, blend=3, last=fps[0])
        values = [10 * (i + 1) for i in range(n)]
        c.transform(0, byte=values[0])
        c.run()
        assert c.acc_bytes() == bytes([values[0]]) * c.size
        for i in range(1, n):
            c.transform(i, byte=values[i])
            c.run()
            # uniform-byte frames: Y0/Y1 take the byte min, U/V the pairwise mean
            step = model_dark([(v, v, v, v) for v in values[: i + 1]])
            assert_acc(c, step)
        assert (c.state, c.merge) == (3, n), (n, c.state, c.merge)
        assert len(c.m.posts) == n - 1, (n, len(c.m.posts))
        assert len(c.m.writes) == 1, (n, len(c.m.writes))
    print("multi: darkest N=2/3/4 math, N-1 posts, one write")


def test_four_frames():
    for blend, name in ((0, "add"), (2, "brightest"), (3, "darkest")):
        fps = [2001 + i for i in range(4)]
        c = Case(fps, blend=blend, last=fps[0])
        for i in range(4):
            c.transform(i, byte=1)
            c.run()
        assert (c.state, c.merge) == (3, 4), (name, c.state, c.merge)
        assert len(c.m.posts) == 3, (name, len(c.m.posts))
        assert len(c.m.writes) == 1, (name, len(c.m.writes))
    print("multi: N=4 add/brightest/darkest -> 3 posts, state 3")


def test_add_two_frames_pixels():
    fps = [2001, 2003]
    frames = [
        (200, 10, 50, 20),
        (100, 200, 60, 100),
    ]
    c = run_blend(fps, 0, [yuyv(*f) for f in frames])
    exp = model_add(frames)
    # Y0 200+100 saturates at 255; Y1 50+60 = 110 exact; U/V pair means.
    assert exp == (255, 105, 110, 60), exp
    assert_acc(c, exp)
    print("multi: add N=2 pixels -> Y0 255 (sat), Y1 110, U 105, V 60")


def test_add_four_frames_pixels():
    fps = [2001, 2002, 2003, 2004]
    frames = [
        (100, 100, 40, 0),
        (100, 0, 40, 0),
        (100, 0, 40, 0),
        (100, 0, 40, 200),
    ]
    c = run_blend(fps, 0, [yuyv(*f) for f in frames])
    exp = model_add(frames)
    # Y0: 100,200,255,255 -> clips and stays 255 (no 8-bit wrap).
    # Y1: 40,80,120,160 -> exact.  U/V use the pairwise recursion.
    assert exp == (255, 13, 160, 100), exp
    assert_acc(c, exp)
    w = chroma_weights(4)
    assert w == [
        Fraction(1, 8),
        Fraction(1, 8),
        Fraction(1, 4),
        Fraction(1, 2),
    ], w
    assert sum(w) == 1
    print(
        f"multi: add N=4 pixels -> Y0 clip 255 no wrap, Y1 160, "
        f"U/V weights 1/8,1/8,1/4,1/2 -> U 13, V 100"
    )


def test_brightest_two_frames_pixels():
    fps = [2001, 2003]
    frames = [
        (10, 10, 200, 30),
        (200, 100, 50, 200),
    ]
    c = run_blend(fps, 2, [yuyv(*f) for f in frames])
    exp = model_bright(frames)
    # per-byte max is cross-lane: Y0 from frame 1, Y1 from frame 0.
    assert exp == (200, 55, 200, 115), exp
    assert_acc(c, exp)
    print("multi: brightest N=2 pixels -> Y0 200, Y1 200, U 55, V 115")


def test_brightest_four_frames_pixels():
    fps = [2001, 2002, 2003, 2004]
    frames = [
        (10, 200, 240, 0),
        (250, 0, 20, 0),
        (30, 0, 100, 200),
        (200, 0, 10, 0),
    ]
    c = run_blend(fps, 2, [yuyv(*f) for f in frames])
    exp = model_bright(frames)
    # Y0 max 250, Y1 max 240; U (200,0,0,0) -> 25,
    # V (0,0,200,0) -> 50 under the pairwise recursion.
    assert exp == (250, 25, 240, 50), exp
    assert_acc(c, exp)
    print("multi: brightest N=4 pixels -> Y0 250, Y1 240, U 25, V 50")


def test_darkest_two_frames_pixels():
    fps = [2001, 2003]
    frames = [
        (200, 10, 50, 20),
        (100, 200, 60, 100),
    ]
    c = run_blend(fps, 3, [yuyv(*f) for f in frames])
    exp = model_dark(frames)
    # Y0 min 100, Y1 min 50; U (10,200) -> 105, V (20,100) -> 60.
    assert exp == (100, 105, 50, 60), exp
    assert_acc(c, exp)
    print("multi: darkest N=2 pixels -> Y0 100, Y1 50, U 105, V 60")


def test_darkest_four_frames_pixels():
    fps = [2001, 2002, 2003, 2004]
    frames = [
        (10, 200, 240, 0),
        (250, 0, 20, 0),
        (30, 0, 100, 200),
        (200, 0, 10, 0),
    ]
    c = run_blend(fps, 3, [yuyv(*f) for f in frames])
    exp = model_dark(frames)
    # Y0 min 10, Y1 min 10; U (200,0,0,0) -> 25,
    # V (0,0,200,0) -> 50 under the pairwise recursion.
    assert exp == (10, 25, 10, 50), exp
    assert_acc(c, exp)
    print("multi: darkest N=4 pixels -> Y0 10, Y1 10, U 25, V 50")


def test_dedupe():
    c = Case([2001, 2003, 2005], last=2001)
    c.transform(0)
    c.run()
    assert (c.state, c.merge) == (2, 1)
    c.transform(1, dest=0x50110000)
    c.run()
    assert (c.state, c.merge) == (2, 2)
    assert c.m.slot_r(S_TARGET_FP) == 2005
    assert len(c.m.posts) == 2
    # same decode destination: dedupe, no second blend/jump
    c.transform(1, dest=0x50110000)
    c.run()
    assert (c.state, c.merge) == (2, 2), (c.state, c.merge)
    assert c.m.slot_r(S_TARGET_FP) == 2005
    assert len(c.m.posts) == 2
    print("multi: repeated decode dest does not blend or post")


def test_consumed_exhausted():
    c = Case([2001, 2003], state=2, last=2001)
    c.m.slot_w(S_MERGE, 2)
    c.m.slot_w(S_CONSUMED, 0b11)
    c.m.slot_w(S_TARGET_FP, 2003)
    c.m.slot_w(S_CUR_FP, 2001)
    c.transform(0)
    c.run()
    assert c.state == 4, c.state
    assert c.m.posts == []
    print("multi: consumed target with no selection left -> state 4")


def assert_guard_error(c):
    c.transform(0)
    c.run()
    assert c.state == 4, c.state
    assert c.m.posts == [], c.m.posts
    assert c.m.writes == [], c.m.writes
    assert c.merge == 0, c.merge
    assert c.acc_bytes() == b"\0" * c.size


def test_errors():
    for blend in (0, 1, 2, 3):
        assert_guard_error(Case([2001], blend=blend))
        assert_guard_error(Case([2001, 2002, 2003, 2004, 2005, 2006], blend=blend))
        assert_guard_error(Case([2001, 0, 2003], blend=blend))
        assert_guard_error(Case([2001, 2001], blend=blend))

    # entry ring last capture is unknown -> error before any blend
    assert_guard_error(Case([2001, 2003], last=0))
    print("multi: guard/ring errors state=4, no posts/writes/blend")


def run_two_frame_merge(path=None):
    """Fresh machine, N=2 add merge through encode -> one F_OPEN.

    The output path lives in the fake C state window; a seeded path proves the
    four-digit parse/carry, the default proves the 0 -> 1 increment.
    """
    c = Case([2001, 2002], blend=0, last=2001)
    if path is not None:
        c.m.write_out_path(path)
    c.transform(0, byte=1)
    c.run()
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    assert c.m.closes == [], c.m.closes
    return c


def test_output_name():
    # A fresh merge opens the low FP number and publishes it numerically.
    c = run_two_frame_merge()
    assert c.m.opens == [r"\DCIM\110SIGMA\FP000001.JPG"], c.m.opens
    assert c.m.slot_r(S_FILENO) == 1, hex(c.m.slot_r(S_FILENO))
    print("multi: merge opens FP000001.JPG, S_FILENO = 1 (numeric)")


def test_output_name_collision():
    # First F_OPEN fails, the retry increments to FP000002 and republishes.
    c = Case([2001, 2002], blend=0, last=2001)
    c.m.open_results = [0, 1]
    c.transform(0, byte=1)
    c.run()
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    assert c.m.opens == [
        r"\DCIM\110SIGMA\FP000001.JPG",
        r"\DCIM\110SIGMA\FP000002.JPG",
    ], c.m.opens
    assert c.m.slot_r(S_FILENO) == 2, hex(c.m.slot_r(S_FILENO))
    assert c.m.closes == [], c.m.closes
    print("multi: collision -> FP000002.JPG, S_FILENO = 2")


def test_output_name_many_collisions():
    # Twelve consecutive collisions exhaust the card's FP000001..FP000012; the
    # loop must keep going (1000-try budget) and open FP000013.
    c = Case([2001, 2002], blend=0, last=2001)
    c.m.open_results = [0] * 12
    c.transform(0, byte=1)
    c.run()
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    expected = [rf"\DCIM\110SIGMA\FP{i:06d}.JPG" for i in range(1, 14)]
    assert c.m.opens == expected, c.m.opens
    assert c.m.slot_r(S_FILENO) == 13, hex(c.m.slot_r(S_FILENO))
    assert c.m.writes == [OUTBUF], [hex(a) for a in c.m.writes]
    assert c.m.closes == [], c.m.closes
    print("multi: 12 collisions -> FP000001..FP000013, S_FILENO = 13")


def test_output_name_tail():
    # Seeded path: only the 4-digit tail moves; the 4-char prefix is fixed.
    # FP12 + 3454 -> FP12 + 3455, and S_FILENO publishes the 3455 tail.
    c = run_two_frame_merge(r"\DCIM\110SIGMA\FP123454.JPG")
    assert c.m.opens == [r"\DCIM\110SIGMA\FP123455.JPG"], c.m.opens
    assert c.m.slot_r(S_FILENO) == 3455, hex(c.m.slot_r(S_FILENO))

    c = run_two_frame_merge(r"\DCIM\110SIGMA\FP000099.JPG")
    assert c.m.opens == [r"\DCIM\110SIGMA\FP000100.JPG"], c.m.opens
    assert c.m.slot_r(S_FILENO) == 100, hex(c.m.slot_r(S_FILENO))

    # End-user naming: the 4-char prefix `_FP0` stays and 0053 -> 0054.
    c = run_two_frame_merge(r"\DCIM\100SIGMA\_FP00053.JPG")
    assert c.m.opens == [r"\DCIM\100SIGMA\_FP00054.JPG"], c.m.opens
    assert c.m.slot_r(S_FILENO) == 54, hex(c.m.slot_r(S_FILENO))
    print("multi: FP12/3454 tail carry, FP000099 -> FP000100, _FP00053 -> _FP00054")


def rearm(c, handle=HANDLE):
    """Reset the merge slot to a fresh arming, keeping the same body and the
    C-owned output path."""
    m = c.m
    for off, value in (
        (S_BLEND, 0),
        (S_STATE, 5),
        (S_ACC, ACC),
        (S_HANDLE, handle),
        (S_MERGE, 0),
        (S_LASTDEST, 0),
        (S_ENTRY_DONE, 0),
        (S_JUMPING, 0),
        (S_CONSUMED, 0),
        (S_RETRIES, 0),
        (S_COUNT, 1),
    ):
        m.slot_w(off, value)
    m.slot_w(S_RING, 2001)


def test_output_name_continuity():
    """Same machine: a second merge continues past the first output number.

    S_OUT_PATH points into the C state window and the hook increments its four
    digits in place, so after a merge that opened FP000001 the next merge must
    open FP000002, not restart at FP000001.  Two captures are merged twice on
    one hook body.
    """
    c = Case([2001, 2002], blend=0, last=2001, handle=HANDLE)
    c.transform(0, byte=1)
    c.run()
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    assert c.m.opens == [r"\DCIM\110SIGMA\FP000001.JPG"], c.m.opens

    rearm(c)
    c.transform(0, byte=1)
    c.run()
    assert (c.state, c.merge) == (2, 1), (c.state, c.merge)
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    assert c.m.opens == [
        r"\DCIM\110SIGMA\FP000001.JPG",
        r"\DCIM\110SIGMA\FP000002.JPG",
    ], c.m.opens
    assert c.m.slot_r(S_FILENO) == 2, hex(c.m.slot_r(S_FILENO))
    assert c.m.read_out_path() == r"\DCIM\110SIGMA\FP000002.JPG", c.m.read_out_path()
    assert c.m.writes == [OUTBUF, OUTBUF], [hex(a) for a in c.m.writes]
    assert c.m.frees == [HANDLE, HANDLE], [hex(h) for h in c.m.frees]
    assert c.m.closes == [], c.m.closes
    print("multi: same machine second merge -> FP000002, S_FILENO = 2")


def test_success_frees():
    """The successful write path frees the accumulator and clears the slot.

    S_HANDLE is nonzero as it is on the camera after alloc_acc, so the hook
    must F_FREE exactly once (with that handle), then zero S_ACC/S_HANDLE and
    publish state 3.  The file object is only destroyed, never closed.
    """
    c = Case([2001, 2002], blend=0, last=2001, handle=HANDLE)
    c.transform(0, byte=1)
    c.run()
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    assert c.m.frees == [HANDLE], [hex(h) for h in c.m.frees]
    assert c.m.slot_r(S_ACC) == 0, hex(c.m.slot_r(S_ACC))
    assert c.m.slot_r(S_HANDLE) == 0, hex(c.m.slot_r(S_HANDLE))
    assert c.m.opens == [r"\DCIM\110SIGMA\FP000001.JPG"], c.m.opens
    assert c.m.writes == [OUTBUF], [hex(a) for a in c.m.writes]
    assert c.m.closes == [], c.m.closes
    print("multi: merge success -> one F_FREE(handle), S_ACC/S_HANDLE zeroed")


def test_error_frees():
    """A merge error with a live handle frees it and zeroes S_ACC/S_HANDLE."""
    c = Case([2001], blend=0, handle=HANDLE)  # one selection -> guard error
    c.transform(0, byte=1)
    c.run()
    assert c.state == 4, c.state
    assert c.m.frees == [HANDLE], [hex(h) for h in c.m.frees]
    assert c.m.slot_r(S_ACC) == 0, hex(c.m.slot_r(S_ACC))
    assert c.m.slot_r(S_HANDLE) == 0, hex(c.m.slot_r(S_HANDLE))
    assert c.m.posts == [] and c.m.writes == [] and c.m.opens == []
    assert c.m.closes == [], c.m.closes
    print("multi: merge error -> one F_FREE(handle), S_ACC/S_HANDLE zeroed")


def test_not_merging_frees_stale():
    """A transform outside a merge frees a handle left by an aborted merge."""
    c = Case([2001, 2002], state=3, last=2001, handle=HANDLE)
    c.transform(0)
    c.run()
    assert c.state == 3, c.state
    assert c.m.frees == [HANDLE], [hex(h) for h in c.m.frees]
    assert c.m.slot_r(S_ACC) == 0, hex(c.m.slot_r(S_ACC))
    assert c.m.slot_r(S_HANDLE) == 0, hex(c.m.slot_r(S_HANDLE))
    assert c.m.posts == [] and c.m.writes == [] and c.m.opens == []
    print("multi: not_merging -> stale handle freed once, slot cleared")


def test_done_does_not_free_again():
    """After state 3 the handle is gone, so a later transform frees nothing."""
    c = Case([2001, 2002], blend=0, last=2001, handle=HANDLE)
    c.transform(0, byte=1)
    c.run()
    c.transform(1, byte=1)
    c.run()
    assert (c.state, c.merge) == (3, 2), (c.state, c.merge)
    assert c.m.frees == [HANDLE], [hex(h) for h in c.m.frees]

    c.transform(2)  # playback keeps transforming after DONE
    c.run()
    assert c.state == 3, c.state
    assert c.m.frees == [HANDLE], [hex(h) for h in c.m.frees]
    assert c.m.slot_r(S_ACC) == 0 and c.m.slot_r(S_HANDLE) == 0
    assert len(c.m.posts) == 1 and len(c.m.writes) == 1, (c.m.posts, c.m.writes)
    print("multi: post-DONE transform does not free again")


def main():
    test_layout()
    test_entry_blend()
    test_entry_jump()
    test_arbitrary_order()
    test_average_math()
    test_darkest_math()
    test_four_frames()
    test_add_two_frames_pixels()
    test_add_four_frames_pixels()
    test_brightest_two_frames_pixels()
    test_brightest_four_frames_pixels()
    test_darkest_two_frames_pixels()
    test_darkest_four_frames_pixels()
    test_dedupe()
    test_consumed_exhausted()
    test_errors()
    test_output_name()
    test_output_name_collision()
    test_output_name_many_collisions()
    test_output_name_tail()
    test_output_name_continuity()
    test_success_frees()
    test_error_frees()
    test_not_merging_frees_stale()
    test_done_does_not_free_again()
    print("hook multi: all merge-state tests passed")


if __name__ == "__main__":
    main()
