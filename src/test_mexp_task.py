#!/usr/bin/env python3
"""Offline test of the parked menu merge task (Phase B2).

The hook body is assembled with a small SIZE/COPYBLK and copied to a cave, then
task_poll is run: it claims slot state 6 as 7 and calls task_run, the engine
that reads the selected JPEGs, decodes them, blends, encodes and writes the
result, publishing progress through S_T_PROG (the C's page tick posts the
visible bar) and the completion text through slot 0xB4.

The task reads the C-owned exact source paths at S_SEL_PATH, validates each
pointer against the C state window (slot-0x3000, 0x1000 bytes) and writes the
C-owned output path at S_OUT_PATH (four digits at 19..22), so a fake C state is
mapped just before the body and seeded with exact paths.  The numeric S_SEL_FP
array is no longer read: tail 0000 is a valid capture, and the output basename
follows the source prefix (_FP00053 -> _FP00054).

The firmware calls are stubs behind a unicorn code hook.  They record the
allocation order (budget sizes), the frees (handle + pointer), the file paths
and modes, the read/size/decode results, the encoder chain and the writer.  A
memory hook records every S_T_PROG value the task writes; the task must never
call the GUI post (F_POST), so the posts list stays empty.  The engine must own
only the S_T_* buffer pairs; the legacy S_ACC/S_HANDLE pair must never be
touched.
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
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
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

SRC = HERE / "src" / "mexp_hook_sup.S"
CAVE = 0xC0730000
# The C's struct me_state is slot-0x3000, i.e. body-0x1000: place the fake C
# state immediately before the cave that holds the body.
STATE = CAVE - 0x1000
WORK = 0xC3400000
ACC = 0xC3500000
JPEG = 0xC3600000
AUX = 0xC3610000  # text buffer, progress name
MANAGER = 0xC3620000
OBJ = 0xC3620100
STACK = 0x40003000
STOP = 0x40001000
SIZE = 0x40
ASIZE = 49021376
MAGIC = 0x3246484D

# firmware addresses
F_ALLOC, F_GET, F_FREE = 0xC001CF78, 0xC001D038, 0xC001D2B8
F_FILE_MGR, F_VOLUME = 0xC0444658, 0xC0444698
F_CTOR, F_OPEN, F_WRITE, F_CLOSE, F_DTOR = (
    0xC0365E90,
    0xC0365FB0,
    0xC03660E8,
    0xC0366020,
    0xC0365ED0,
)
F_FSIZE, F_READ = 0xC0366680, 0xC0366060
F_POOL, F_DCOMP, F_DECODE = 0xC0426828, 0xC0425F60, 0xC042EC18
F_SIGDTOR = 0xC0426B00  # scalar deleting dtor: returns the 0x50 block to the pool
POOL_GLOB = 0xC2F21240
F_MGR, F_OBJ, F_NEWCOMP = 0xC0423C48, 0xC0423E08, 0xC0424128
F_DESC50, F_ENCSIZE = 0xC0380FB0, 0xC0424180
F_CORE1, F_CORE2 = 0xC042E920, 0xC042EC90
F_POST = 0xC0593F30

HANDLES = [0x5A000001, 0x5A000002, 0x5A000003]
JPEGMAX = 0x1800000
PTRS = {0x5000000: WORK, ASIZE: ACC, JPEGMAX: JPEG}

# The OpNew Sigpro pool holds 8 cells of 0x50 bytes.  decode_jpeg claims one and
# hands it back through F_SIGDTOR; a leaked claim exhausts the pool on the 9th
# decode and the next F_POOL returns NULL.  Slots live in mapped pool memory.
POOL_SLOTS = 8
POOL_BASE = 0xC2F21900
POOL_STRIDE = 0x100


def equ(name):
    text = SRC.read_text()
    m = re.search(rf"^\.equ\s+{name},\s*([0-9A-Fa-fx]+)", text, re.M)
    assert m, name
    return int(m.group(1), 0)


S_COUNT, S_MERGE, S_STATE, S_BLEND = 0x04, 0x08, 0x0C, 0x14
S_OUTSIZE, S_FILENO = 0x24, 0x34
S_ACC, S_HANDLE = 0x18, 0x2C
LEGACY_ACC = 0x11111111
LEGACY_HANDLE = 0x22222222
S_SEL_COUNT, S_SEL_FP = 0x70, 0x74
S_SEL_PATH, S_OUT_PATH = equ("S_SEL_PATH"), equ("S_OUT_PATH")
S_PROG_NAME, S_TEXT_PTR = 0xB0, 0xB4
S_T_STAGE, S_T_FRAME, S_T_ERR = equ("S_T_STAGE"), equ("S_T_FRAME"), equ("S_T_ERR")
S_T_WORK, S_T_WORKH = equ("S_T_WORK"), equ("S_T_WORKH")
S_T_ACC, S_T_ACCH = equ("S_T_ACC"), equ("S_T_ACCH")
S_T_JPEG, S_T_JPEGH = equ("S_T_JPEG"), equ("S_T_JPEGH")
S_T_HB, S_T_PROG = equ("S_T_HB"), equ("S_T_PROG")


DEFAULT_OUT = "\\DCIM\\110SIGMA\\FP000000.JPG"


def default_path(fp, folder="110", prefix="FP00"):
    """Exact camera path for a 4-digit tail: <prefix><4 digits>.JPG."""
    return f"\\DCIM\\{folder}SIGMA\\{prefix}{fp:04d}.JPG"


class Task:
    """One slot + body with fresh firmware state."""

    def __init__(self, sel, blend=1, paths=None, out_path=DEFAULT_OUT):
        assert 0 <= len(sel) <= 5
        defines = [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"]
        self.blob = assemble(SRC, defines)
        self.syms = symbols(SRC, defines)
        b0 = self.syms["body_start"]
        self.body_size = self.syms["body_end"] - b0
        self.mu = mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for base, length in (
            (STATE, 0x1000),  # fake C state: exact paths, output path
            (CAVE, 0x10000),
            (WORK, 0x1000),
            (ACC, 0x1000),
            (JPEG, 0x1000),
            (AUX, 0x1000),
            (MANAGER, 0x10000),
            (0x40000000, 0x10000),
            (0xC000E000, 0x20000),  # allocator
            (0xC0360000, 0x10000),  # file API
            (0xC0380000, 0x10000),  # descriptor
            (0xC0420000, 0x10000),  # encoder + codec
            (0xC0440000, 0x10000),  # file manager/volume
            (0xC0590000, 0x10000),  # FPUI_POST_INT
            (0xC2F21000, 0x2000),  # pool global
        ):
            mu.mem_map(base, length)
        mu.mem_write(CAVE, self.blob[b0 : b0 + self.body_size])
        mu.mem_write(STOP, struct.pack("<I", 0xEAFFFFFE))
        self.slot = CAVE + equ("SLOT_OFF")

        # Exact source/output paths live in the mapped C state window; the slot
        # only carries their pointers, exactly as the C publishes them.  The C
        # always publishes four source records, so pad a short selection.
        self.out_path = STATE + 0x300
        self.path_base = STATE + 0x100
        base_paths = (
            list(paths) if paths is not None else [default_path(fp) for fp in sel]
        )
        assert len(base_paths) == len(sel), (len(base_paths), len(sel))
        self.all_paths = base_paths + [
            default_path(i + 1) for i in range(4 - len(base_paths))
        ]
        for i, path in enumerate(self.all_paths):
            data = path.encode("latin1") + b"\0"
            assert len(data) <= 28, (path, len(data))
            mu.mem_write(self.path_base + 0x40 * i, data)
        data = out_path.encode("latin1") + b"\0"
        assert len(data) <= 28, (out_path, len(data))
        mu.mem_write(self.out_path, data)

        # allocator state
        self.allocs = []  # (size, handle)
        self.alloc_types = []  # F_ALLOC's type, in order
        self.gets = []  # (handle, size, align, r3, s0, s1)
        self.frees = []  # (handle, ptr)
        self.alloc_fail_at = None
        self.get_fail_at = None

        # file state
        self.opens = []  # (mode, path)
        self.events = []  # (op, mode, obj) in call order
        self.open_objects = set()  # read objects currently open
        self.open_conflicts = 0
        self.dtors = 0
        self.closes = 0
        self.size_len, self.size_hi = 100, 0
        self.read_result = 1
        self.read_open = 1  # F_OPEN mode-1 result
        self.write_opens = []  # queued 0x402 results
        self.write_default = 1
        self.writes = []  # (src, len)
        self.write_result = 1

        # codec/encoder state
        self.decode_calls = 0
        self.decode_result = 1
        self.core2_result = 0
        self.outsize = SIZE
        self.mgr_result = 1

        # Sigpro object pool model (OpNew, 8 cells).  decode_jpeg claims one
        # 0x50 block per frame and must release it; live tracks the slots still
        # claimed.  A peak above 1 or a balanced alloc/release mismatch means a
        # decode leaked or double-freed the block.
        self.sigpro_live = set()
        self.sigpro_alloc = 0
        self.sigpro_release = 0
        self.sigpro_peak = 0
        self.pool_exhausted = False
        self.sigpro_double_free = 0
        self.sigpro_bad_release = 0
        self.sigpro_release_args = []  # (obj, r1) for every F_SIGDTOR call

        self.posts = []  # the task must never post to the GUI (F_POST)
        self.prog_writes = []  # every S_T_PROG value the task stores
        self.name = AUX + 0x100
        self.text = AUX + 0x200

        mu.mem_write(MANAGER + 0x10, struct.pack("<I", OBJ + 0x100))
        mu.mem_write(self.name, b"MX_Prog\0")
        mu.mem_write(JPEG, b"\xff\xd8" + b"\0" * (SIZE - 2))
        mu.mem_write(POOL_GLOB, struct.pack("<I", 0xC2F21800))
        mu.mem_write(0xC2F21800, struct.pack("<I", 0xC2F21810))
        mu.mem_write(0xC2F21810, struct.pack("<4I", 0, 0, 0, 0xCAFE))

        self._reset_slot(sel, blend)
        mu.hook_add(UC_HOOK_CODE, self._hook)
        mu.hook_add(
            UC_HOOK_MEM_WRITE,
            self._prog_write,
            begin=self.slot + S_T_PROG,
            end=self.slot + S_T_PROG + 3,
        )

    def _reset_slot(self, sel, blend):
        mu = self.mu
        mu.mem_write(self.slot, b"\0" * (equ("SLOT_WORDS") * 4))
        self._w(0, MAGIC)
        self._w(S_STATE, 6)
        self._w(S_BLEND, blend)
        self._w(S_SEL_COUNT, len(sel))
        for i, fp in enumerate(sel):
            self._w(S_SEL_FP + 4 * i, fp)
        self.sel_paths = self.all_paths[: len(sel)]
        for i in range(4):
            ptr = self.path_base + 0x40 * i if i < len(sel) else 0
            self._w(S_SEL_PATH + 4 * i, ptr)
        self._w(S_OUT_PATH, self.out_path)
        self._w(S_PROG_NAME, self.name)
        self._w(S_TEXT_PTR, self.text)
        # sentinels: the task must own only the S_T_* pairs
        self._w(S_ACC, LEGACY_ACC)
        self._w(S_HANDLE, LEGACY_HANDLE)

    def _w(self, off, value):
        self.mu.mem_write(self.slot + off, struct.pack("<I", value))

    def r(self, off):
        return struct.unpack("<I", self.mu.mem_read(self.slot + off, 4))[0]

    def text_str(self):
        data = bytes(self.mu.mem_read(self.text, 32))
        return data.split(b"\0")[0].decode("latin1")

    def _prog_write(self, mu, access, address, size, value, user_data):
        """Record one store into S_T_PROG; the sequence is the task's only
        progress output now that the GUI post is gone."""
        self.prog_writes.append(value & 0xFFFFFFFF)

    def _ret(self, addr, value):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)
        mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))

    def _hook(self, mu, addr, size, data):
        if addr >= 0xC0600000:  # the hook body in the cave, not firmware
            return
        if addr == F_ALLOC:
            self.alloc_types.append(mu.reg_read(UC_ARM_REG_R0))
            if self.alloc_fail_at == len(self.allocs):
                self._ret(addr, 0)
                return
            handle = 0x5A000001 + len(self.allocs)
            self.allocs.append((None, handle))  # size learned in F_GET
            self._ret(addr, handle)
        elif addr == F_GET:
            handle = mu.reg_read(UC_ARM_REG_R0)
            sz = mu.reg_read(UC_ARM_REG_R1)
            sp = mu.reg_read(UC_ARM_REG_SP)
            s0, s1 = struct.unpack("<2I", mu.mem_read(sp, 8))
            self.gets.append(
                (
                    handle,
                    sz,
                    mu.reg_read(UC_ARM_REG_R2),
                    mu.reg_read(UC_ARM_REG_R3),
                    s0,
                    s1,
                )
            )
            self.allocs[len(self.gets) - 1] = (sz, handle)
            if self.get_fail_at == len(self.gets) - 1:
                self._ret(addr, 0)
            else:
                self._ret(addr, PTRS[sz])
        elif addr == F_FREE:
            self.frees.append((mu.reg_read(UC_ARM_REG_R0), mu.reg_read(UC_ARM_REG_R1)))
            self._ret(addr, 0)
        elif addr == F_FILE_MGR:
            self._ret(addr, 1)
        elif addr == F_VOLUME:
            self._ret(addr, 1)
        elif addr == F_CTOR:
            self.events.append(("ctor", None, mu.reg_read(UC_ARM_REG_R0)))
            self._ret(addr, 0)
        elif addr in (F_NEWCOMP, F_DESC50, F_ENCSIZE, F_CORE1):
            self._ret(addr, 0)
        elif addr == F_OPEN:
            obj = mu.reg_read(UC_ARM_REG_R0)
            path = bytes(mu.mem_read(mu.reg_read(UC_ARM_REG_R1), 40)).split(b"\0")[0]
            mode = mu.reg_read(UC_ARM_REG_R2)
            self.opens.append((mode, path.decode("latin1")))
            self.events.append(("open", mode, obj))
            if mode == 1:
                if obj in self.open_objects:
                    # the previous read left this object open: the firmware
                    # would refuse the next open on the same object
                    self.open_conflicts += 1
                    self._ret(addr, 0)
                    return
                self.open_objects.add(obj)
                self._ret(addr, self.read_open)
            else:
                result = (
                    self.write_opens.pop(0) if self.write_opens else self.write_default
                )
                self._ret(addr, result)
        elif addr == F_FSIZE:
            mu.reg_write(UC_ARM_REG_R0, self.size_len)
            mu.reg_write(UC_ARM_REG_R1, self.size_hi)
            mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))
        elif addr == F_READ:
            self.events.append(("read", None, mu.reg_read(UC_ARM_REG_R0)))
            self._ret(addr, self.read_result)
        elif addr == F_DTOR:
            self.events.append(("dtor", None, mu.reg_read(UC_ARM_REG_R0)))
            self.dtors += 1
            self._ret(addr, 0)
        elif addr == F_CLOSE:
            obj = mu.reg_read(UC_ARM_REG_R0)
            self.events.append(("close", None, obj))
            self.open_objects.discard(obj)
            self.closes += 1
            self._ret(addr, 0)
        elif addr == F_WRITE:
            self.events.append(("write", None, mu.reg_read(UC_ARM_REG_R0)))
            self.writes.append((mu.reg_read(UC_ARM_REG_R1), mu.reg_read(UC_ARM_REG_R2)))
            self._ret(addr, self.write_result)
        elif addr == F_POOL:
            free = [s for s in range(POOL_SLOTS) if s not in self.sigpro_live]
            if not free:
                # The 9th claim on the 8-cell pool: the real F_POOL fatal-halts.
                # Record it and return NULL so the hook reports a decode failure
                # instead of spinning; every test asserts this never happens.
                self.pool_exhausted = True
                self._ret(addr, 0)
            else:
                slot = free[0]
                self.sigpro_live.add(slot)
                self.sigpro_alloc += 1
                self.sigpro_peak = max(self.sigpro_peak, len(self.sigpro_live))
                self._ret(addr, POOL_BASE + slot * POOL_STRIDE)
        elif addr == F_DCOMP:
            obj = mu.reg_read(UC_ARM_REG_R0)
            mu.mem_write(
                obj,
                struct.pack("<9I", 6000, 4000, 0, 0, 0, 0, 0, 6000, 4000),
            )
            self._ret(addr, 0)
        elif addr == F_SIGDTOR:
            # scalar deleting dtor: void call, frees the claimed pool slot.  The
            # hook passes r1 = 3 (bit0 = return storage to the pool).
            obj = mu.reg_read(UC_ARM_REG_R0)
            self.sigpro_release_args.append((obj, mu.reg_read(UC_ARM_REG_R1)))
            self.sigpro_release += 1
            offset = obj - POOL_BASE
            if offset < 0 or offset % POOL_STRIDE:
                self.sigpro_bad_release += 1
            else:
                slot = offset // POOL_STRIDE
                if slot in self.sigpro_live:
                    self.sigpro_live.discard(slot)
                else:
                    self.sigpro_double_free += 1
            self._ret(addr, 0)
        elif addr == F_DECODE:
            self.decode_calls += 1
            mu.mem_write(mu.reg_read(UC_ARM_REG_R1), bytes([self.decode_calls]) * SIZE)
            self._ret(addr, self.decode_result)
        elif addr == F_MGR:
            self._ret(addr, MANAGER if self.mgr_result else 0)
        elif addr == F_OBJ:
            self._ret(addr, OBJ)
        elif addr == F_CORE2:
            mu.mem_write(
                mu.reg_read(UC_ARM_REG_R2) + 4, struct.pack("<I", self.outsize)
            )
            self._ret(addr, self.core2_result)
        elif addr == F_POST:
            self.posts.append(mu.reg_read(UC_ARM_REG_R2))
            self._ret(addr, 0)
        else:
            raise AssertionError(f"unexpected firmware call {addr:#x}")

    def run(self):
        mu = self.mu
        self.posts = []
        self.prog_writes = []
        self.decode_calls = 0
        pc = CAVE + (self.syms["task_poll"] - self.syms["body_start"])
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, STOP)
        mu.reg_write(UC_ARM_REG_PC, pc)
        mu.emu_start(pc, STOP, count=8_000_000)
        return self


def expect_pool_balanced(t):
    """The Sigpro pool model must hold at every task run boundary: one release
    per claim, at most one live 0x50 block, and the 8-cell pool never exhausted.
    A missing release leaks a slot; a double call frees one twice."""
    assert t.sigpro_alloc == t.sigpro_release, (t.sigpro_alloc, t.sigpro_release)
    assert not t.sigpro_live, t.sigpro_live
    assert t.sigpro_peak <= 1, t.sigpro_peak
    assert not t.pool_exhausted, "Sigpro pool exhausted: a decode leaked its 0x50 block"
    assert t.sigpro_double_free == 0, t.sigpro_double_free
    assert t.sigpro_bad_release == 0, t.sigpro_bad_release
    assert all(r1 == 3 for _obj, r1 in t.sigpro_release_args), t.sigpro_release_args


def expect_success(t, blend, fp=1, out=None):
    """Assert the full success contract for one N/blend combination."""
    n = len(t.sel_paths)
    t.run()
    assert t.r(S_STATE) == 3, hex(t.r(S_STATE))
    assert t.r(S_MERGE) == n, (n, t.r(S_MERGE))
    assert t.r(S_FILENO) == fp, hex(t.r(S_FILENO))
    assert t.r(S_T_STAGE) == 7, hex(t.r(S_T_STAGE))
    assert t.r(S_T_ERR) == 0, hex(t.r(S_T_ERR))
    assert t.r(S_T_PROG) == 100, hex(t.r(S_T_PROG))
    assert t.text_str() == "Merged", t.text_str()
    assert t.r(S_ACC) == LEGACY_ACC and t.r(S_HANDLE) == LEGACY_HANDLE

    # budget order: work and acc from the type-9 pool, the JPEG source from
    # the file-buffer class 0xB (the stillPlay file buffer's class)
    assert t.alloc_types == [9, 9, 0xB], t.alloc_types
    assert [a[0] for a in t.allocs] == [0x5000000, ASIZE, JPEGMAX], t.allocs
    assert [g[1] for g in t.gets] == [0x5000000, ASIZE, JPEGMAX], t.gets
    assert all(g[2] == 0x1000 for g in t.gets), t.gets
    assert all(g[3] == 0 and g[4] == 0 and g[5] == 0 for g in t.gets), t.gets

    # acc, work, jpeg, each exactly once
    assert t.frees == [
        (HANDLES[1], ACC),
        (HANDLES[0], WORK),
        (HANDLES[2], JPEG),
    ], [(hex(h), hex(p)) for h, p in t.frees]

    # the task's S_T_* pairs are cleared, the legacy pair untouched
    for off in (S_T_WORK, S_T_WORKH, S_T_ACC, S_T_ACCH, S_T_JPEG, S_T_JPEGH):
        assert t.r(off) == 0, (hex(off), hex(t.r(off)))

    # one close per read frame, ordered before its dtor; the writer never
    # closes.  The open stub refuses a second open on an object left open, so
    # a missing close would have failed the second frame above.
    per = [("ctor", None), ("open", 1), ("read", None), ("close", None), ("dtor", None)]
    write = [("ctor", None), ("open", 0x402), ("write", None), ("dtor", None)]
    seq = [(op, mode) for op, mode, _ in t.events]
    assert seq == per * n + write, seq
    assert t.open_conflicts == 0, t.open_conflicts
    assert t.closes == n, t.closes
    write_obj = next(
        obj for op, mode, obj in t.events if op == "open" and mode == 0x402
    )
    assert not any(op == "close" and obj == write_obj for op, _, obj in t.events), (
        "the write path must not close"
    )

    # source paths in selection order, then the write open(s)
    reads = [p for m, p in t.opens if m == 1]
    assert reads == list(t.sel_paths), reads
    writes = [p for m, p in t.opens if m == 0x402]
    assert writes, "no write open"
    if out is not None:
        assert writes == [out], writes

    # exactly one write of the encoded size; the writer's dtor is the only
    # dtor after the reads (one per read + one for the write)
    assert len(t.writes) == 1, t.writes
    assert t.writes[0] == (WORK, t.r(S_OUTSIZE)), (t.writes, hex(t.r(S_OUTSIZE)))
    assert t.r(S_OUTSIZE) == SIZE
    assert t.dtors == n + 1, t.dtors

    # progress: the task only stores S_T_PROG (0 at run start, one value per
    # blended frame, 95 after encode, 100 after the write).  It must never call
    # the GUI post; the C's page tick relays S_T_PROG to the visible bar.
    per_frame = {
        2: [40, 90],
        3: [30, 60, 90],
        4: [25, 50, 75, 90],
    }[n]
    assert t.prog_writes == [0] + per_frame + [95, 100], t.prog_writes
    assert t.posts == [], t.posts

    # one Sigpro pool claim and release per decoded frame, never more than one
    # live 0x50 block, and the pool never exhausts
    expect_pool_balanced(t)
    assert t.sigpro_alloc == n, (n, t.sigpro_alloc)


def test_success_matrix():
    for blend in (0, 1, 2, 3):
        for sel in ([2001, 2002], [2001, 2002, 2003], [2001, 2002, 2003, 2004]):
            expect_success(Task(sel, blend), blend)
    print("task: N=2/3/4 x add/average/brightest/darkest succeed")


def expect_error(t, err, text, frees=()):
    t.run()
    assert t.r(S_STATE) == 4, hex(t.r(S_STATE))
    assert t.r(S_T_ERR) == err, (err, hex(t.r(S_T_ERR)))
    assert t.text_str() == text, (text, t.text_str())
    assert t.r(S_T_STAGE) != 7, hex(t.r(S_T_STAGE))
    # The task stores S_T_PROG=0 at run start and never reaches 100 on a
    # failure; it makes no GUI post at all (the C tick relays S_T_PROG).
    assert t.posts == [], t.posts
    assert t.prog_writes and t.prog_writes[0] == 0, t.prog_writes
    assert 100 not in t.prog_writes, t.prog_writes
    assert t.frees == list(frees), [(hex(h), hex(p)) for h, p in t.frees]
    assert t.writes == [], t.writes
    assert t.r(S_ACC) == LEGACY_ACC and t.r(S_HANDLE) == LEGACY_HANDLE
    assert t.open_conflicts == 0, t.open_conflicts
    expect_pool_balanced(t)


def test_bad_request():
    for sel in ([2001], [2001, 2002, 2003, 2004, 2005]):
        t = Task(sel)
        expect_error(t, 1, "Bad request")
        assert t.allocs == [] and t.opens == []
    print("task: bad count -> err 1, nothing allocated")


def test_exact_paths():
    """The task reads the C-owned exact paths, not a numeric template."""
    # SDIM/auto-reset style names: the numeric S_SEL_FP tails are unrelated to
    # the names and the 0000 tail is a valid capture (never a bad request).
    paths = [
        "\\DCIM\\111SIGMA\\SDIM9263.JPG",
        "\\DCIM\\112SIGMA\\ABCD0000.JPG",
    ]
    t = Task([9263, 0], paths=paths, out_path="\\DCIM\\111SIGMA\\FP000000.JPG")
    expect_success(t, 1)
    assert t.r(S_FILENO) == 1
    writes = [p for m, p in t.opens if m == 0x402]
    assert writes == ["\\DCIM\\111SIGMA\\FP000001.JPG"], writes

    # duplicate tail across folders: same number, different exact files, and
    # the numeric array is ignored even when it matches neither name
    paths = [
        "\\DCIM\\111SIGMA\\SDIM1234.JPG",
        "\\DCIM\\112SIGMA\\ABCD1234.JPG",
    ]
    t = Task([9999, 8888], paths=paths)
    expect_success(t, 1)
    reads = [p for m, p in t.opens if m == 1]
    assert reads == paths, reads
    # the end-user File Name `_FP0****` with File Numbering Auto Reset: the
    # exact `_FP00053` stems in a 100SIGMA folder are read verbatim, and the
    # output path starts from that folder with the FP prefix
    paths = [
        "\\DCIM\\100SIGMA\\_FP00053.JPG",
        "\\DCIM\\100SIGMA\\_FP00054.JPG",
    ]
    t = Task([53, 54], paths=paths, out_path="\\DCIM\\100SIGMA\\FP000000.JPG")
    expect_success(t, 1)
    reads = [p for m, p in t.opens if m == 1]
    assert reads == paths, reads
    writes = [p for m, p in t.opens if m == 0x402]
    assert writes == ["\\DCIM\\100SIGMA\\FP000001.JPG"], writes

    # The C seeds the last used tail in the first source's prefix; the writer's
    # pre-open increment produces the next free name and publishes its tail.
    paths = [
        "\\DCIM\\100SIGMA\\_FP00053.JPG",
        "\\DCIM\\112SIGMA\\SDIM9263.JPG",
    ]
    t = Task([53, 9263], paths=paths, out_path="\\DCIM\\100SIGMA\\_FP00053.JPG")
    expect_success(t, 1, fp=54, out="\\DCIM\\100SIGMA\\_FP00054.JPG")
    saved = bytes(t.mu.mem_read(t.out_path, 28)).split(b"\0")[0].decode("latin1")
    assert saved == "\\DCIM\\100SIGMA\\_FP00054.JPG", saved
    print(
        "task: exact paths are read in order; SDIM/0000/duplicate tails, "
        "`_FP0****` and source-prefixed output work"
    )


def test_pointer_bounds():
    """A zero or out-of-window path pointer is a clean Bad request."""
    # zero S_SEL_PATH entry
    t = Task([2001, 2002])
    t._w(S_SEL_PATH + 4, 0)
    expect_error(t, 1, "Bad request")
    assert t.allocs == [] and t.opens == []

    # below the C state window
    t = Task([2001, 2002])
    t._w(S_SEL_PATH, STATE - 4)
    expect_error(t, 1, "Bad request")
    assert t.allocs == [] and t.opens == []

    # the first byte outside the window's exclusive upper bound
    t = Task([2001, 2002])
    t._w(S_SEL_PATH + 4, CAVE)
    expect_error(t, 1, "Bad request")
    assert t.allocs == [] and t.opens == []

    # the slot itself (inside the hook body's memory, outside the C state)
    t = Task([2001, 2002])
    t._w(S_SEL_PATH, CAVE + equ("SLOT_OFF"))
    expect_error(t, 1, "Bad request")
    assert t.allocs == [] and t.opens == []

    # a zero S_OUT_PATH fails the write cleanly after the merge engine ran
    t = Task([2001, 2002])
    t._w(S_OUT_PATH, 0)
    expect_error(
        t,
        11,
        "Write failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    assert t.prog_writes == [0, 40, 90, 95], t.prog_writes
    assert sum(1 for m, _p in t.opens if m == 0x402) == 0

    # an out-of-window S_OUT_PATH fails the same way, without touching the card
    t = Task([2001, 2002])
    t._w(S_OUT_PATH, STATE - 4)
    expect_error(
        t,
        11,
        "Write failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    assert sum(1 for m, _p in t.opens if m == 0x402) == 0
    print("task: zero/out-of-window S_SEL_PATH -> err 1; S_OUT_PATH -> err 11")


def test_alloc_failures():
    # flavour: (index of the third call that fails).  frees are acc, work, jpeg,
    # so only the buffers allocated before the failure appear, in that order.
    order = [(1, HANDLES[1], ACC), (0, HANDLES[0], WORK), (2, HANDLES[2], JPEG)]
    for idx in (0, 1, 2):
        t = Task([2001, 2002])
        t.alloc_fail_at = idx
        want = [(h, p) for i, h, p in order if i < idx]
        expect_error(t, 3, "Alloc failed", want)
    # the mapping call can fail after the allocator succeeded too
    t = Task([2001, 2002])
    t.get_fail_at = 1
    expect_error(
        t,
        3,
        "Alloc failed",
        [(HANDLES[0], WORK)],
    )
    print("task: alloc/map failure at each buffer -> err 3, live buffers freed")


READ_SEQ = [
    ("ctor", None),
    ("open", 1),
    ("read", None),
    ("close", None),
    ("dtor", None),
]
WRITE_SEQ = [("ctor", None), ("open", 0x402), ("write", None), ("dtor", None)]


def test_file_failures():
    # The open-failure path is the loader's read_file_obj shape: ctor, open,
    # dtor -- there is nothing to close.
    t = Task([2001, 2002])
    t.read_open = 0
    expect_error(
        t,
        4,
        "Open/Read failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    assert [(op, mode) for op, mode, _ in t.events] == [
        ("ctor", None),
        ("open", 1),
        ("dtor", None),
    ], t.events
    assert t.closes == 0 and t.writes == []

    # After a successful open every other failure closes before the dtor.
    for mutate in (
        lambda x: setattr(x, "size_hi", 1),
        lambda x: setattr(x, "size_len", 0),
        lambda x: setattr(x, "read_result", 0),
    ):
        t = Task([2001, 2002])
        mutate(t)
        expect_error(
            t,
            4,
            "Open/Read failed",
            [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
        )
        ops = [op for op, _mode, _obj in t.events]
        assert ops[:2] == ["ctor", "open"], ops
        assert ops[-2:] == ["close", "dtor"], ops
        assert t.closes == 1 and t.dtors == 1, (t.closes, t.dtors)
        assert t.writes == []
    # the read-failure case is the full read discipline
    t = Task([2001, 2002])
    t.read_result = 0
    expect_error(
        t,
        4,
        "Open/Read failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    assert [(op, mode) for op, mode, _ in t.events] == [
        ("ctor", None),
        ("open", 1),
        ("read", None),
        ("close", None),
        ("dtor", None),
    ], t.events
    print("task: open/size/read failures -> err 4, close before dtor, buffers freed")


def test_size_cap():
    """The camera's 6064x4042 stills run to ~14.8 MB; the task reads up to
    24 MiB (0x1800000) from the 0xB file-buffer class."""
    # 14.8 MB and exactly the cap both pass (the old 8 MiB cap rejected them)
    for length in (0xE1F000, JPEGMAX):
        t = Task([2001, 2002])
        t.size_len = length
        t.run()
        assert t.r(S_STATE) == 3, (hex(length), hex(t.r(S_STATE)))
        assert t.r(S_T_ERR) == 0, hex(t.r(S_T_ERR))
        assert t.r(S_FILENO) == 1
        assert t.closes == 2  # one per read frame

    # one byte over the cap: its own code and text, not an open/read failure
    t = Task([2001, 2002])
    t.size_len = JPEGMAX + 1
    expect_error(
        t,
        5,
        "Bad size",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    ops = [op for op, _m, _o in t.events]
    assert ops == ["ctor", "open", "close", "dtor"], ops
    assert t.writes == [] and t.closes == 1 and t.dtors == 1
    print("task: 14.8 MB and cap-length files pass; over-cap -> err 5 Bad size")


def test_decode_failure():
    t = Task([2001, 2002])
    t.decode_result = 0
    expect_error(
        t,
        8,
        "Decode failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    print("task: decode failure -> err 8, all buffers freed")


def test_encode_failures():
    t = Task([2001, 2002])
    t.mgr_result = 0
    expect_error(
        t,
        9,
        "Encode failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    t = Task([2001, 2002])
    t.outsize = 0
    expect_error(
        t,
        9,
        "Encode failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    t = Task([2001, 2002])
    t.outsize = SIZE + 1
    expect_error(
        t,
        10,
        "Encode failed",
        [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)],
    )
    print("task: encoder chain/size failures -> err 9/10, all buffers freed")


def test_write_failure():
    t = Task([2001, 2002])
    t.write_default = 0
    t.run()
    assert t.r(S_STATE) == 4, hex(t.r(S_STATE))
    assert t.r(S_T_ERR) == 11, hex(t.r(S_T_ERR))
    assert t.text_str() == "Write failed"
    assert t.prog_writes == [0, 40, 90, 95], t.prog_writes  # stops before 100
    assert t.posts == [], t.posts
    assert sum(1 for m, _ in t.opens if m == 0x402) == 1000, t.opens
    assert t.writes == []
    assert t.frees == [(HANDLES[1], ACC), (HANDLES[0], WORK), (HANDLES[2], JPEG)]
    print("task: 1000 write collisions -> err 11, all buffers freed")


def test_write_collision_once():
    t = Task([2001, 2002])
    t.write_opens = [0]  # the first create fails, the retry succeeds
    t.run()
    assert t.r(S_STATE) == 3 and t.r(S_FILENO) == 2, (hex(t.r(S_STATE)), t.r(S_FILENO))
    writes = [p for m, p in t.opens if m == 0x402]
    assert writes == [
        "\\DCIM\\110SIGMA\\FP000001.JPG",
        "\\DCIM\\110SIGMA\\FP000002.JPG",
    ], writes
    assert len(t.writes) == 1
    print("task: one write collision retries FP000002 and publishes S_FILENO=2")


def test_blend_guard():
    """The engine's k is 1..3, so average (divisor k+1) cannot fail from
    task_run; the routine still has to reject a divisor outside 2..4 for its
    own contract (and the engine's task_blend_fail handler maps it to 8)."""
    t = Task([2001, 2002])
    mu = t.mu
    b0 = t.syms["body_start"]
    pc = CAVE + (t.syms["blend_frame"] - b0)
    mu.reg_write(UC_ARM_REG_R0, 1)  # average
    mu.reg_write(UC_ARM_REG_R1, 4)  # k=4 -> divisor 5: refused
    mu.reg_write(UC_ARM_REG_R2, WORK)
    mu.reg_write(UC_ARM_REG_R3, ACC)
    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_LR, STOP)
    mu.reg_write(UC_ARM_REG_PC, pc)
    mu.emu_start(pc, STOP, count=100000)
    assert mu.reg_read(UC_ARM_REG_R0) == 0
    print("task: blend_frame refuses an out-of-range average divisor")


def test_second_run_reuses_slot():
    t = Task([2001, 2002])
    t.run()
    assert t.r(S_STATE) == 3 and t.r(S_FILENO) == 1
    # re-arm: the C writes the request again with state 6
    t._reset_slot([2001, 2002], 1)
    t.run()
    assert t.r(S_STATE) == 3, hex(t.r(S_STATE))
    assert t.r(S_FILENO) == 2, hex(t.r(S_FILENO))
    assert len(t.allocs) == 6, t.allocs
    assert len(t.frees) == 6, t.frees
    # the second run allocated the same three budgets again, and no handles leak
    assert [a[0] for a in t.allocs] == [0x5000000, ASIZE, JPEGMAX] * 2
    assert t.alloc_types == [9, 9, 0xB] * 2, t.alloc_types
    # four decoded frames in one boot: four pool claims and four releases
    expect_pool_balanced(t)
    assert t.sigpro_alloc == 4, t.sigpro_alloc
    print("task: re-armed slot allocates/frees again, S_FILENO continues")


def test_repeated_merges():
    """Ten sequential merges on one Task (one boot) must keep the per-merge
    contract: the static filename counter climbs, the engine re-allocates and
    re-frees its three buffers each time, and closing/opening stays balanced."""
    ns = (2, 3, 4, 3, 2, 4, 2, 3, 4, 2)
    blends = (0, 1, 2, 3, 0, 1, 2, 3, 0, 1)
    t = Task([2001, 2002])
    sel_all = [2001, 2002, 2003, 2004]
    for k, (n, blend) in enumerate(zip(ns, blends), 1):
        sel = sel_all[:n]
        # re-arm the request with state 6, exactly as the C does per merge
        t._reset_slot(sel, blend)
        t.run()
        # success state, no error, complete progress, filename one higher
        assert t.r(S_STATE) == 3, (k, hex(t.r(S_STATE)))
        assert t.r(S_T_ERR) == 0, (k, hex(t.r(S_T_ERR)))
        assert t.r(S_T_STAGE) == 7, (k, hex(t.r(S_T_STAGE)))
        assert t.r(S_T_PROG) == 100, (k, hex(t.r(S_T_PROG)))
        assert t.r(S_FILENO) == k, (k, hex(t.r(S_FILENO)))
        assert t.r(S_MERGE) == n, (k, n, t.r(S_MERGE))
        assert t.text_str() == "Merged", (k, t.text_str())
        # the task's S_T_* buffer pairs are cleared; the legacy pair is re-armed
        # by _reset_slot and must survive every merge
        for off in (S_T_WORK, S_T_WORKH, S_T_ACC, S_T_ACCH, S_T_JPEG, S_T_JPEGH):
            assert t.r(off) == 0, (k, hex(off), hex(t.r(off)))
        assert t.r(S_ACC) == LEGACY_ACC and t.r(S_HANDLE) == LEGACY_HANDLE, (
            k,
            hex(t.r(S_ACC)),
            hex(t.r(S_HANDLE)),
        )
        # cumulative: three allocs/frees per merge, same budget order and types
        assert len(t.allocs) == 3 * k, (k, t.allocs)
        assert len(t.frees) == 3 * k, (k, t.frees)
        assert [a[0] for a in t.allocs] == [0x5000000, ASIZE, JPEGMAX] * k, (
            k,
            [a[0] for a in t.allocs],
        )
        assert t.alloc_types == [9, 9, 0xB] * k, (k, t.alloc_types)
        # no object left open between merges, one close per read frame, one
        # write per merge, and a dtor for each read frame plus the writer
        assert t.open_conflicts == 0, (k, t.open_conflicts)
        assert t.closes == sum(ns[:k]), (k, t.closes, sum(ns[:k]))
        assert len(t.writes) == k, (k, t.writes)
        assert t.dtors == sum(ns[:k]) + k, (k, t.dtors)
        # the Sigpro pool never holds more than one 0x50 block and every claim
        # was released: alloc count tracks the decoded frames across the boot
        expect_pool_balanced(t)
        assert t.sigpro_alloc == sum(ns[:k]), (k, sum(ns[:k]), t.sigpro_alloc)
    assert t.sigpro_alloc == sum(ns) == 29, t.sigpro_alloc
    print("task: 10 repeated merges in one boot hold the per-merge contract")


def test_task_poll_claim():
    # task_poll must claim 6->7; a state that is not 6 runs nothing
    t = Task([2001, 2002])
    t._w(S_STATE, 5)
    t.run()
    assert t.r(S_STATE) == 5, hex(t.r(S_STATE))
    assert t.allocs == [] and t.posts == [] and t.prog_writes == []
    print("task: task_poll ignores a non-6 state")


def test_pool_model_negative():
    """Prove the pool model itself catches the old bug.  Without a per-decode
    release the 8-cell OpNew pool is exhausted and the 9th decode's F_POOL
    returns NULL (the firmware spins).  This simulates the pool, not the hook."""
    live = set()
    exhausted = None
    for decode in range(1, 10):
        free = [s for s in range(POOL_SLOTS) if s not in live]
        if not free:
            exhausted = decode
            break
        live.add(free[0])
    assert exhausted == 9, exhausted
    assert len(live) == POOL_SLOTS, len(live)
    print("task: the 8-cell Sigpro pool exhausts at the 9th unreleased decode")


def main():
    text = SRC.read_text()
    body = symbols(SRC, [f"SIZE=0x{SIZE:X}", f"COPYBLK=0x{SIZE // 32:X}"])
    assert body["task_entry"] == body["body_start"]
    assert body["body_end"] - body["body_start"] <= 0x1FE0
    assert "tt_copy" in text and "path_num" not in text
    assert equ("S_SEL_PATH") == 0x1CC and equ("S_OUT_PATH") == 0x1DC

    test_task_poll_claim()
    test_success_matrix()
    test_bad_request()
    test_exact_paths()
    test_pointer_bounds()
    test_alloc_failures()
    test_file_failures()
    test_size_cap()
    test_decode_failure()
    test_encode_failures()
    test_blend_guard()
    test_write_failure()
    test_write_collision_once()
    test_second_run_reuses_slot()
    test_repeated_merges()
    test_pool_model_negative()
    print("hook task: menu merge engine passed")


if __name__ == "__main__":
    main()
