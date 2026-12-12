#!/usr/bin/env python3
"""Offline test for the Multi Exposure v0.9.1 submenu under the fake v4 UI.

Boots the real loader with UI, the real FPSUP.BIN/SUPMGR.BIN, the combined
one-bin sup and the three-page FT_MEXP/FT_MEPS/FT_MEBL pack embedded in it.
Covers the single-press Multi Exposure toggle (key 42, no popup), the v0.9.1
FT_MEPS picker (rows 1-4 are the newest four capture sequences, row 5 is
retired and never shown, no Select All row), the automatic default selection
of every visible frame with a known name whenever the capture window changes
(a user toggle persists while the window is unchanged), the exact 8-char stems
the file-open hook records (FP009262, SDIM9263, a 0000 tail; "Capture N" only
while the record is all zero; duplicate tails in different folders are
distinct frames), "*" checkmarks, "N selected", the empty and unknown-name
pickers with their footer hints, the exact per-frame source paths and output
path published at Merge, the Blend jump row and its
FT_MEBL picker (Add/Average/Brightest/Darkest, MB_Key 1..4, auto-return), the
Merge guard/slot writes, Developing k/N from merge_total, Reset, the hidden
page-2 slots, the page-geometry/bindings regression, the footer progress bar
(MX_ProgW 0..300 design units bound to the fill's size/rect; the parked task
only writes S_T_PROG and the page tick relays it), the lazy post-merge re-arm (the first save after a
merge re-arms the slot and starts a fresh capture sequence, which resets the
finished bar), and the persisted \\fpSup\\MEXP.CFG (created on first boot, read
at boot, written on toggle, blend pick and Reset).

Page 1 is Multi Exposure, Merge, Select, Blend, Status; page 2 is Reset only
(slot 1, key 42).  Multi Exposure is page-1 slot 1 / key 42; Select stays in
physical slot 3 (the camera-verified popup-free row), Status lives in page-1
slot 5, so Merge is key 43, Select is key 44 and Blend is key 45 (it opens
FT_MEBL).  The blend picker's row keys 1..4 write S_BLEND and reopen FT_MEXP.
The test boots the real combined one-bin sup: the C entry calls the in-place
ARM install, which publishes MHF2 with the resident hook-body pointer.  The
fake firmware maps the stock site prologues so the install can patch them, and
the slot is read at body + 0x2000.

v0.9.1 keeps packing the FT4S page data inside the same FSB4 file and installs
it from the loader block before falling back to fpui_read.  The fake loader map
below deliberately has NO UI file, so the page tests only pass when the
embedded install runs; the combined-layout assertions pin the pack offset/size
and the BSS block the loader publishes.  MEXP.CFG is seeded as an empty file
(the first boot writes defaults); a second camera boot with the captured bytes
proves the persisted enabled/blend survive.
"""

import bisect
import pathlib
import re
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "loader-v4"))
sys.path.insert(0, str(FPSUP / "fpSup" / "uishare" / "tab"))

import build_v4 as B  # noqa: E402
import ft6_page as FP  # noqa: E402
import nbu_format as N  # noqa: E402
import sl_pages as SL  # noqa: E402
import test_ft6 as F6  # noqa: E402
import test_ui_v4 as U  # noqa: E402
import test_v4 as T  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0  # noqa: E402

SRC = HERE / "src" / "multiexp.c"
PAGE = HERE / "out" / "MultiExposure_v0.9.1_UI.BIN"
SUP_NAME = "MultiExposure_v0.9.1.BIN"
SUP_PATH = "\\fpSup\\" + SUP_NAME
PAGE_PATH = "\\fpSup\\UI\\" + SUP_NAME  # kept for the C's fallback; NOT in files

# \fpSup\MEXP.CFG (src/multiexp.c ME_CFG_*): 5 little-endian words.
CFG_PATH = "\\fpSup\\MEXP.CFG"
CFG_MAGIC = 0x3146434D
CFG_VERSION = 1

# The combined sup's install entry provides MHF2 with the resident hook-body
# pointer.  The test maps the stock site prologues so the install can patch
# them, then reads the slot at body + SLOT_OFF.
HOOK_ID = 0x3246484D
SITE_COUNT = 0xC037D8F0
SITE_MERGE = 0xC0427854
SITE_FOPEN = 0xC0365FB0
SLOT_OFF = int(
    re.search(
        r"#define ME_SLOT_OFF\s+(0x[0-9A-Fa-f]+)",
        SRC.read_text(),
    ).group(1),
    0,
)
assert SLOT_OFF == 0x2000, hex(SLOT_OFF)
SLOT = 0  # set to the combined hook body + SLOT_OFF after boot

# Spec section 1, byte offsets from the slot base.
SLOT_MAGIC = 0x00
SLOT_CAPTURE = 0x04
SLOT_MERGE = 0x08
SLOT_STATE = 0x0C
SLOT_FRAMES = 0x10
SLOT_BLEND = 0x14
SLOT_ACC = 0x18
SLOT_HANDLE = 0x2C
SLOT_FILENO = 0x34
SLOT_RING_COUNT = 0x3C
SLOT_RING_HEAD = 0x40
SLOT_RING = 0x44
SLOT_SEL_SEQ = 0x64
SLOT_SEL_NUM = 0x68
SLOT_SEL_VALID = 0x6C
SLOT_SEL_COUNT = 0x70
SLOT_SEL_FP = 0x74
SLOT_PB_PTR = 0x88
SLOT_CUR_FP = 0x8C
SLOT_CUR_IDX = 0x90
SLOT_NEXT_IDX = 0x94
SLOT_JUMPING = 0x98
SLOT_TARGET_FP = 0x9C
SLOT_RETRIES = 0xA0
SLOT_LAST_FP = 0xA4
SLOT_ENTRY_DONE = 0xA8
SLOT_CONSUMED = 0xAC
SLOT_PROG_NAME = 0xB0
SLOT_TEXT_PTR = 0xB4
SLOT_TASK = 0xB8
SLOT_MSG = 0xBC
SLOT_T_STAGE = 0x178
SLOT_T_FRAME = 0x17C
SLOT_T_PROG = 0x1A0
SLOT_NAME = 0x1A4
SLOT_FOLDER = 0x1C4
SLOT_SEL_PATH = 0x1CC
SLOT_OUT_PATH = 0x1DC
MSG_BYTES = 0xBC
HOOK_BSS_OFF = 0x1000

# Pin the whole C slot table to spec section 1 (the hook duplicates it).
SPEC_SLOT = {
    "ME_SLOT_OFF": SLOT_OFF,
    "ME_SLOT_BYTES": 0x200,
    "ME_SLOT_WORDS": 0x80,
    "ME_SLOT_CAPTURE": SLOT_CAPTURE,
    "ME_SLOT_MERGE": SLOT_MERGE,
    "ME_SLOT_STATE": SLOT_STATE,
    "ME_SLOT_FRAMES": SLOT_FRAMES,
    "ME_SLOT_BLEND": SLOT_BLEND,
    "ME_SLOT_ACC": SLOT_ACC,
    "ME_SLOT_HANDLE": SLOT_HANDLE,
    "ME_SLOT_FILENO": SLOT_FILENO,
    "ME_SLOT_RING_COUNT": SLOT_RING_COUNT,
    "ME_SLOT_RING_HEAD": SLOT_RING_HEAD,
    "ME_SLOT_RING": SLOT_RING,
    "ME_SLOT_SEL_SEQ": SLOT_SEL_SEQ,
    "ME_SLOT_SEL_NUM": SLOT_SEL_NUM,
    "ME_SLOT_SEL_VALID": SLOT_SEL_VALID,
    "ME_SLOT_SEL_COUNT": SLOT_SEL_COUNT,
    "ME_SLOT_SEL_FP": SLOT_SEL_FP,
    "ME_SLOT_PB_PTR": SLOT_PB_PTR,
    "ME_SLOT_CUR_FP": SLOT_CUR_FP,
    "ME_SLOT_CUR_IDX": SLOT_CUR_IDX,
    "ME_SLOT_NEXT_IDX": SLOT_NEXT_IDX,
    "ME_SLOT_JUMPING": SLOT_JUMPING,
    "ME_SLOT_TARGET_FP": SLOT_TARGET_FP,
    "ME_SLOT_RETRIES": SLOT_RETRIES,
    "ME_SLOT_LAST_FP": SLOT_LAST_FP,
    "ME_SLOT_ENTRY_DONE": SLOT_ENTRY_DONE,
    "ME_SLOT_CONSUMED": SLOT_CONSUMED,
    "ME_SLOT_PROG_NAME": SLOT_PROG_NAME,
    "ME_SLOT_TEXT_PTR": SLOT_TEXT_PTR,
    "ME_SLOT_TASK": SLOT_TASK,
    "ME_SLOT_MSG": SLOT_MSG,
    "ME_SLOT_T_STAGE": 0x178,
    "ME_SLOT_T_FRAME": 0x17C,
    "ME_SLOT_T_ERR": 0x180,
    "ME_SLOT_T_WORK": 0x184,
    "ME_SLOT_T_WORKH": 0x188,
    "ME_SLOT_T_ACC": 0x18C,
    "ME_SLOT_T_ACCH": 0x190,
    "ME_SLOT_T_JPEG": 0x194,
    "ME_SLOT_T_JPEGH": 0x198,
    "ME_SLOT_T_HB": 0x19C,
    "ME_SLOT_T_PROG": 0x1A0,
    "ME_SLOT_NAME": SLOT_NAME,
    "ME_SLOT_FOLDER": SLOT_FOLDER,
    "ME_SLOT_SEL_PATH": SLOT_SEL_PATH,
    "ME_SLOT_OUT_PATH": SLOT_OUT_PATH,
}
_src = SRC.read_text()
for _name, _want in SPEC_SLOT.items():
    _m = re.search(rf"#define {_name}\s+(0x[0-9A-Fa-f]+)", _src)
    assert _m, _name
    assert int(_m.group(1), 0) == _want, (_name, _m.group(1), hex(_want))
assert SLOT_MSG + MSG_BYTES == 0x178

SETTERS = {
    0xC0057AE8,  # get object
    0xC0059260,  # HDR
    0xC00595F0,  # AE bracket support
    0xC005CF70,  # fill light
    0xC000EABC,  # I-cache flush used by the in-place hook install
}

# uT-Kernel task API stubs: create returns a valid id, start returns E_OK.
TK_CRE, TK_STA = 0xC0016A58, 0xC0016BC0
TK_ID = 7
T_CTSK_TASKATR = 0x41
T_CTSK_PRI = 28
T_CTSK_STK = 0x2000
T_CTSK_NAME = b"MXTask\0\0"


def u32_at(buf, off):
    return struct.unpack_from(">I", buf, off)[0]


BUILD_H = HERE / "out" / "mexp_build.h"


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


def assert_combined_layout():
    """Pin the single-BIN layout the embedded install depends on.

    The FSB4 header, the C body, the resident hook, the FT4S pack and the BSS
    all live in one file: the C installs the pack straight out of the loader's
    cached block, so the pack offset/size must match the header exactly.
    """
    sup = (HERE / "out" / SUP_NAME).read_bytes()
    pack = PAGE.read_bytes()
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
    assert flags & B.SL_F_CACHED_OK, hex(flags)
    assert min_svc <= 7, min_svc

    pack_off, pack_size = build_defines()
    assert pack_size == len(pack), (hex(pack_size), hex(len(pack)))
    assert pack_off % 64 == 0, hex(pack_off)
    # build.py pads the pack to a word, so the file ends at align8(pack end).
    assert align_up(pack_off + pack_size, 8) == file_len, (
        hex(pack_off + pack_size),
        hex(file_len),
    )
    assert pack_off + pack_size <= file_len
    assert sup[pack_off : pack_off + 4] == b"FT4S"
    assert struct.unpack_from("<I", sup, pack_off + 64)[0] == pack_size
    assert sup[pack_off : pack_off + pack_size] == pack, "pack bytes moved"

    # The loader's cached block is the whole file plus the C's 0x4000 BSS;
    # struct me_state starts right after the file.
    assert block_size == align_up(file_len + 0x4000, 64), (
        hex(block_size),
        hex(align_up(file_len + 0x4000, 64)),
    )
    state_off = align_up(file_len, 8)
    assert state_off >= pack_off + pack_size, (
        hex(state_off),
        hex(pack_off + pack_size),
    )
    assert name_off < pack_off, (hex(name_off), hex(pack_off))
    # The fake block must reach the hook body and its 0x2000 slot: the install
    # writes body .. body + SLOT_OFF + SLOT_BYTES inside the block's BSS.
    assert (
        state_off + HOOK_BSS_OFF + SLOT_OFF + SPEC_SLOT["ME_SLOT_BYTES"] <= block_size
    ), (
        hex(state_off + HOOK_BSS_OFF + SLOT_OFF + SPEC_SLOT["ME_SLOT_BYTES"]),
        hex(block_size),
    )


HOOK_SRC = HERE / "src" / "mexp_hook_sup.S"
BUILD_PY = HERE / "build.py"

T_FIELDS = (
    ("ME_SLOT_T_STAGE", "S_T_STAGE"),
    ("ME_SLOT_T_FRAME", "S_T_FRAME"),
    ("ME_SLOT_T_ERR", "S_T_ERR"),
    ("ME_SLOT_T_WORK", "S_T_WORK"),
    ("ME_SLOT_T_WORKH", "S_T_WORKH"),
    ("ME_SLOT_T_ACC", "S_T_ACC"),
    ("ME_SLOT_T_ACCH", "S_T_ACCH"),
    ("ME_SLOT_T_JPEG", "S_T_JPEG"),
    ("ME_SLOT_T_JPEGH", "S_T_JPEGH"),
    ("ME_SLOT_T_HB", "S_T_HB"),
    ("ME_SLOT_T_PROG", "S_T_PROG"),
)


def assert_constant_consistency():
    """The hook table, the C table and build.py must agree byte for byte.

    Three files carry the same layout: the ARM hook (.equ), the C UI
    (#define), and the builder (module constants).  A silent skew would move
    the slot out from under one of them, so parse all three.
    """
    c_src = SRC.read_text()
    hook_src = HOOK_SRC.read_text()
    build_src = BUILD_PY.read_text()

    def cdef(name):
        m = re.search(rf"#define {name}\s+(0x[0-9A-Fa-f]+|\d+)u?\b", c_src)
        assert m, name
        return int(m.group(1), 0)

    def hequ(name):
        m = re.search(rf"^\.equ\s+{name},\s*([0-9A-Fa-fx]+)", hook_src, re.M)
        assert m, name
        return int(m.group(1), 0)

    def bconst(name):
        m = re.search(rf"^{name}\s*=\s*(0x[0-9A-Fa-f]+|\d+)", build_src, re.M)
        assert m, name
        return int(m.group(1), 0)

    # Slot base: C == hook == build.py.
    assert cdef("ME_SLOT_OFF") == hequ("SLOT_OFF") == bconst("SLOT_OFF")
    assert cdef("ME_SLOT_BYTES") == hequ("SLOT_BYTES") == bconst("SLOT_BYTES")
    assert cdef("ME_SLOT_WORDS") * 4 == cdef("ME_SLOT_BYTES")
    assert hequ("SLOT_WORDS") * 4 == cdef("ME_SLOT_BYTES")

    # Block window: C == hook == build.py, and the slot fits inside BSS.
    assert cdef("ME_HOOK_BSS_OFF") == hequ("HOOK_BSS_OFF") == bconst("HOOK_BSS_OFF")
    assert bconst("BSS") == 0x4000
    assert cdef("ME_HOOK_BSS_OFF") + cdef("ME_SLOT_OFF") + cdef(
        "ME_SLOT_BYTES"
    ) <= bconst("BSS")

    # The Phase-A task fields: contiguous 4-byte words from 0x178, same in both.
    for i, (cname, hname) in enumerate(T_FIELDS):
        want = 0x178 + 4 * i
        assert cdef(cname) == hequ(hname) == want, (cname, hequ(hname), hex(want))

    # Capture identity and the exact merge I/O paths.  names[4][8] + folders[4]
    # are the ten contiguous words the hook's lazy re-arm clears; the output
    # path ends inside the 0x200-byte slot.
    for cname, hname, want in (
        ("ME_SLOT_NAME", "S_NAME", 0x1A4),
        ("ME_SLOT_FOLDER", "S_FOLDER", 0x1C4),
        ("ME_SLOT_SEL_PATH", "S_SEL_PATH", 0x1CC),
        ("ME_SLOT_OUT_PATH", "S_OUT_PATH", 0x1DC),
    ):
        assert cdef(cname) == hequ(hname) == want, (cname, hequ(hname), hex(want))
    assert cdef("ME_SLOT_NAME") + 40 == cdef("ME_SLOT_SEL_PATH")
    assert cdef("ME_SLOT_OUT_PATH") + 32 <= cdef("ME_SLOT_BYTES")

    # Menu-only merge: the task path is primary (Phase B2).  The legacy state-5
    # Play flow stays for task_ok=0.
    m = re.search(r"#define ME_TASK_FLOW\s+(\d+)", c_src)
    assert m and int(m.group(1)) == 1, m and m.group(1)

    # The task API addresses this test stubs are the ones the C calls.
    assert re.search(r"FW_TK_CRE_TSK[^\n]*0xC0016A58", c_src)
    assert re.search(r"FW_TK_STA_TSK[^\n]*0xC0016BC0", c_src)
    assert (TK_CRE, TK_STA) == (0xC0016A58, 0xC0016BC0)


def find_ctsk(cam, body):
    """(offset, struct me_state bytes) holding the C's T_CTSK.

    struct me_state starts at body - HOOK_BSS_OFF; its T_CTSK is a 7-word block
    there.  Match the whole descriptor so a stale write cannot pass.
    """
    st = body - HOOK_BSS_OFF
    mem = bytes(cam.mu.mem_read(st, HOOK_BSS_OFF))
    want = (0, T_CTSK_TASKATR, body, T_CTSK_PRI, T_CTSK_STK)
    for off in range(0, HOOK_BSS_OFF - 28 + 1, 4):
        if struct.unpack_from("<5I", mem, off) != want:
            continue
        if mem[off + 20 : off + 28] == T_CTSK_NAME:
            return off, mem
    return None, mem


def pack_page(name):
    """One page's records/components/refs from the built FT4S pack."""
    data = PAGE.read_bytes()
    magic, pack_off, pack_len, strs_off, nstr, nrefs, refs_off = struct.unpack_from(
        "<7I", data, 0
    )
    assert magic == 0x53345446, hex(magic)

    def cstr(at):
        return data[at : data.index(b"\0", at)].decode("latin1")

    strings = [struct.unpack_from("<I", data, strs_off + 4 * i)[0] for i in range(nstr)]
    refs = {}
    for i in range(nrefs):
        o, s = struct.unpack_from("<II", data, refs_off + 8 * i)
        refs[o] = cstr(strings[s])

    pack = data[pack_off : pack_off + pack_len]
    rows = {n: off for n, off, _h in SL.native_rows(pack)}
    starts = sorted(rows.values())
    off = rows[name]
    pos = starts.index(off)
    end = starts[pos + 1] if pos + 1 < len(starts) else len(pack)
    recs = N.split(pack[off:end])
    raw = [bytearray(r.to_bytes()) for r in recs]
    img, pool = FP.stock_pool()
    return {
        "recs": recs,
        "raw": raw,
        "by": FP.by_object(raw),
        "objs": FP.SZ.objects(recs, pool),
        "img": img,
        "pool": pool,
        "refs": {o - off: nm for o, nm in refs.items() if off <= o < end},
        "off": off,
    }


def mexp_page():
    """The built FT_MEXP page's records, objects and private ref names."""
    return pack_page("FT_MEXP")


def assert_value_field(ref):
    """A popup-free row's value (MX_A3 Select, MX_A4 Blend) must use the
    setting rows' right column and not sit under the stock "..." indicator."""
    view = mexp_page()
    raw, by, objs, pool = view["raw"], view["by"], view["objs"], view["pool"]
    schemas = FP.P.load_schemas(view["img"])

    starts = []
    at = 0
    for r in view["recs"]:
        starts.append(at)
        at += len(r.to_bytes())

    def record_at(page_off):
        return bisect.bisect_right(starts, page_off) - 1

    def component(oid, name):
        return next(raw[i] for i in by[oid] if pool.text(u32_at(raw[i], 8)) == name)

    def image_name(oid):
        try:
            draw = component(oid, "drawImage")
        except StopIteration:
            return None
        return next(
            (
                pool.text(u32_at(draw, o))
                for o, kind in FP.P.typed_fields(bytes(draw), pool, schemas)
                if kind in ("str", "text") and o > 28
            ),
            None,
        )

    hits = [o for o, name in view["refs"].items() if name == ref]
    assert len(hits) == 1, (ref, hits)
    binding = record_at(hits[0])
    owner = next(oid for oid, idxs in by.items() if binding in idxs)
    assert objs[owner]["name"] == "IconText01", objs[owner]

    base = component(owner, "objectBase")
    assert u32_at(base, 28) & 1, "value has no rect"
    assert struct.unpack_from(">4f", base, 32) == (460.0, 20.0, 404.0, 40.0)

    text = component(owner, "drawText")
    # home4_page.setting_row's value form: label_text(size 32, grey, 404 x 40),
    # then right-aligned.  The camera engine renders this form; extending the
    # donor 53-byte record with an alignment field leaves pack text blank.
    assert u32_at(text, 28) == 0x40002017, hex(u32_at(text, 28))
    assert len(text) == 69, len(text)
    assert u32_at(text, 41) == 32, hex(u32_at(text, 41))
    assert u32_at(text, 45) == 3, "value is not right-aligned"
    assert u32_at(text, 49) == 0x9A9A9AFF, hex(u32_at(text, 49))
    assert struct.unpack_from(">2f", text, len(text) - 8) == (404.0, 40.0)

    dots = [
        oid
        for oid in by
        if oid != owner
        and objs[oid]["parent"] == objs[owner]["parent"]
        and image_name(oid) == "font_G_3dot"
    ]
    assert len(dots) == 1, dots
    dots_base = component(dots[0], "objectBase")
    assert u32_at(dots_base, 28) & 1
    assert struct.unpack_from(">f", dots_base, 32)[0] == 3000.0, (
        "the three-dot indicator still overlaps the value"
    )


def assert_menu_return(page_name):
    """`page_name`'s MENU action must be the pack's controlAppState "Return"."""
    view = pack_page(page_name)
    raw, by, pool = view["raw"], view["by"], view["pool"]
    menus, returns = 0, 0
    for _oid, idxs in by.items():
        for i in idxs:
            rec = raw[i]
            if len(rec) < 12:
                continue
            name = pool.text(u32_at(rec, 8))
            if name == "keyEvent" and len(rec) >= 24:
                if pool.text(u32_at(rec, 20)) == "Menu":
                    menus += 1
            elif name == "controlAppState" and len(rec) >= 40:
                if pool.text(u32_at(rec, 36)) == "Return":
                    returns += 1
    assert menus >= 1, f"{page_name} has no Menu keyEvent"
    assert returns >= 1, f'{page_name} Menu does not request "Return"'


def assert_mexp_bindings():
    """Slots 1, 3 and 4 are popup-free jump rows: no popup item bindings, and
    every Jump property is bound so the sup can drive the arrows."""
    refs = set(pack_page("FT_MEXP")["refs"].values())
    for k in (1, 4):
        for part in "abc":
            assert f"MX_I{k}{part}" not in refs, (
                k,
                part,
                sorted(n for n in refs if n.startswith(f"MX_I{k}")),
            )
    # src/multiexp.c's refresh() posts V_JUMP = 1 for R_TOGGLE (slot 1),
    # R_SELECT (slot 3) and R_BLEND (slot 4); select_row() must bind the arrows.
    for k in (1, 3, 4):
        assert f"MX_Jump{k}" in refs, (
            f"FT_MEXP does not bind MX_Jump{k}; Jump refs: "
            + repr(sorted(n for n in refs if "Jump" in n))
        )


def assert_progress_bar():
    """Page 1's visible footer bar, under Footer 72.

    The fill object "ProgressBar" starts at zero width and binds MX_ProgW
    (0..300 design units) to objectBase size[0] and drawRect rect[2] (the
    FT_TabWidth sub-index form).  The track object "Bar" is a plain 300 x 16
    rectangle with no bindings.  Both paint on top of the footer backdrop BG:
    their records precede the BG head record, front-to-back sibling order.
    """
    view = mexp_page()
    raw, by, objs = view["raw"], view["by"], view["objs"]
    refs, pool = view["refs"], view["pool"]
    starts, at = [], 0
    for r in view["recs"]:
        starts.append(at)
        at += len(r.to_bytes())

    def record_at(page_off):
        return bisect.bisect_right(starts, page_off) - 1

    def component(oid, name):
        return next(raw[i] for i in by[oid] if pool.text(u32_at(raw[i], 8)) == name)

    # The visible bar binds MX_ProgW, not the task's S_T_PROG (0..100) value.
    assert "MX_Prog" not in refs.values(), "the bar still binds MX_Prog"
    hits = [record_at(off) for off, name in refs.items() if name == "MX_ProgW"]
    assert len(hits) == 2, hits
    props = set()
    comps = set()
    owners = set()
    for i in hits:
        rec = raw[i]
        assert u32_at(rec, 0) == 0x10006, hex(u32_at(rec, 0))
        assert len(rec) == 62, len(rec)
        assert pool.text(u32_at(rec, 8)) == "appVariableEvent"
        assert u32_at(rec, 32) == 0x3F, hex(u32_at(rec, 32))  # sub-index form
        assert u32_at(rec, 36) == 0, "MX_ProgW binding is not A2P"
        props.add((pool.text(u32_at(rec, 49)), u32_at(rec, 54)))
        comps.add(u32_at(rec, 45))
        owners.add(next(oid for oid, idxs in by.items() if i in idxs))
    assert props == {("size", 0), ("rect", 2)}, props
    assert len(owners) == 1, owners
    owner = owners.pop()
    assert objs[owner]["name"] == "ProgressBar", objs[owner]
    assert objs[owner]["parent"] == 72, objs[owner]
    assert objs[owner]["parent"] != FP.ROWS_PARENT, objs[owner]

    base = component(owner, "objectBase")
    assert u32_at(base, 28) & 3 == 3, hex(u32_at(base, 28))
    assert struct.unpack_from(">4f", base, 32) == (570.0, 42.0, 0.0, 16.0), (
        struct.unpack_from(">4f", base, 32)
    )
    draw = component(owner, "drawRect")
    assert struct.unpack_from(">4f", draw, 40) == (0.0, 0.0, 0.0, 16.0), (
        struct.unpack_from(">4f", draw, 40)
    )
    # size[0] targets objectBase (component 0), rect[2] targets drawRect (1).
    assert comps == {u32_at(base, 24), u32_at(draw, 24)}, comps

    # The track: a plain 300 x 16 rectangle, no MX_ProgW bindings.
    track = next(
        oid for oid, v in objs.items() if v["parent"] == 72 and v["name"] == "Bar"
    )
    track_recs = set(by[track])
    assert not [
        n for off, n in refs.items() if n == "MX_ProgW" and record_at(off) in track_recs
    ], "the track carries an MX_ProgW binding"
    tbase = component(track, "objectBase")
    assert u32_at(tbase, 28) & 3 == 3, hex(u32_at(tbase, 28))
    assert struct.unpack_from(">4f", tbase, 32) == (570.0, 42.0, 300.0, 16.0), (
        struct.unpack_from(">4f", tbase, 32)
    )
    tdraw = component(track, "drawRect")
    assert u32_at(tdraw, 32) == 0x222222FF, hex(u32_at(tdraw, 32))
    assert struct.unpack_from(">4f", tdraw, 40) == (0.0, 0.0, 300.0, 16.0), (
        struct.unpack_from(">4f", tdraw, 40)
    )

    # Record order inside Footer 72: fill < track < backdrop BG.
    footer = objs[owner]["parent"]
    assert objs[footer]["name"] == "Footer", objs[footer]
    bg = next(
        oid for oid, v in objs.items() if v["parent"] == footer and v["name"] == "BG"
    )
    subtree = {footer}
    grew = True
    while grew:
        grew = False
        for oid, v in objs.items():
            if v["parent"] in subtree and oid not in subtree:
                subtree.add(oid)
                grew = True
    span_lo = objs[footer]["idx"]
    span_hi = max(max(by[oid]) for oid in subtree) + 1
    fill_first, track_first, bg_head = min(by[owner]), min(by[track]), objs[bg]["idx"]
    assert span_lo <= fill_first < track_first < bg_head < span_hi, (
        span_lo,
        fill_first,
        track_first,
        bg_head,
        span_hi,
    )
    assert objs[footer]["n"] == 7, objs[footer]


def assert_variable_order():
    """The pack's variable table must match src/multiexp.c's V_ order."""
    data = PAGE.read_bytes()
    nvars, vars_off = struct.unpack_from("<II", data, 4 * 7)
    assert nvars == 160, nvars

    def name(i):
        no = struct.unpack_from("<I", data, vars_off + 12 * i + 4)[0]
        return data[no : data.index(b"\0", no)].decode("latin1")

    assert name(125) == "MX_TabWidth7", name(125)
    assert name(126) == "MS_Key", name(126)
    assert name(145) == "MB_Key", name(145)
    assert name(156) == "MB_A4", name(156)
    assert name(157) == "MX_Prog", name(157)
    prog = struct.unpack_from("<3I", data, vars_off + 12 * 157)
    assert prog[0] == 0 and prog[2] == 0, prog  # int type, initial 0
    assert name(158) == "MX_Tick", name(158)
    tick = struct.unpack_from("<3I", data, vars_off + 12 * 158)
    assert tick[0] == 0 and tick[2] == 0, tick  # int type, initial 0
    assert name(159) == "MX_ProgW", name(159)
    progw = struct.unpack_from("<3I", data, vars_off + 12 * 159)
    assert progw[0] == 0 and progw[2] == 0, progw  # int type, initial 0
    # src/multiexp.c's V_PROG / V_PROG_W must name the same indices.
    m = re.search(r"#define V_PROG\s+(\d+)u", SRC.read_text())
    assert m and int(m.group(1)) == 157, m.group(1) if m else None
    m = re.search(r"#define V_PROG_W\s+(\d+)u", SRC.read_text())
    assert m and int(m.group(1)) == 159, m.group(1) if m else None


def assert_timer_tick():
    """The page root owns a 200 ms repeating timerEvent that writes MX_Tick=1
    through the notifying setter, and a change event that writes 0 back so the
    next tick is another 0 -> 1 change (a sup fpui_watch fires each tick)."""
    view = mexp_page()
    raw, pool, refs = view["raw"], view["pool"], view["refs"]
    offs, at = [], 0
    for rec in view["recs"]:
        offs.append(at)
        at += len(rec.to_bytes())
    root = next(o for o, v in view["objs"].items() if v["parent"] == 0)

    def find(klass, owner, extra=None):
        hits = []
        for i, rec in enumerate(raw):
            if u32_at(rec, 0) == 0x10006 and pool.text(u32_at(rec, 8)) == klass:
                if u32_at(rec, 24) == owner and (extra is None or extra(i, rec)):
                    hits.append(i)
        return hits

    timers = find("timerEvent", root)
    assert len(timers) == 1, timers
    i = timers[0]
    timer = raw[i]
    assert u32_at(timer, 32) == 3, hex(u32_at(timer, 32))  # timeout + repeat
    assert u32_at(timer, 36) == 200, u32_at(timer, 36)
    assert u32_at(timer, 40) == 1, u32_at(timer, 40)  # repeating
    assert u32_at(timer, 16) == 1, u32_at(timer, 16)
    tick = raw[i + 1]
    assert pool.text(u32_at(tick, 8)) == "controlAppVariable"
    assert (u32_at(tick, 20), u32_at(tick, 24)) == (root, u32_at(timer, 28))
    assert refs.get(offs[i + 1] + 36) == "MX_Tick", offs[i + 1] + 36
    assert pool.text(u32_at(tick, 41)) == "1", pool.text(u32_at(tick, 41))

    changes = find(
        "appVariableChangeEvent",
        root,
        lambda j, _r: refs.get(offs[j] + 36) == "MX_Tick",
    )
    assert len(changes) == 1, changes
    j = changes[0]
    change = raw[j]
    assert u32_at(change, 16) == 1, u32_at(change, 16)
    clear = raw[j + 1]
    assert pool.text(u32_at(clear, 8)) == "controlAppVariable"
    assert (u32_at(clear, 20), u32_at(clear, 24)) == (root, u32_at(change, 28))
    assert refs.get(offs[j + 1] + 36) == "MX_Tick", offs[j + 1] + 36
    assert pool.text(u32_at(clear, 41)) == "0", pool.text(u32_at(clear, 41))

    cts = []
    for k, rec in enumerate(raw):
        if u32_at(rec, 0) == 0x10009 and pool.text(u32_at(rec, 8)) == "controlTimer":
            mask, cur = u32_at(rec, 32), 36
            oid = op = None
            if mask & 1:
                oid = u32_at(rec, cur)
                cur += 4
            if mask & 2:
                op = u32_at(rec, cur)
                cur += 4
            cts.append((k, mask, oid, op))
    started = [c for c in cts if c[1] == 3]  # ours; MainY5 has object-id-only ones
    assert len(started) == 1, started  # no onscreenleave in MainY5: Start only
    k, mask, oid, op = started[0]
    assert (mask, oid, op) == (3, root, 0), (mask, oid, op)  # object-id + Start
    ct = raw[k]
    owner, event = u32_at(ct, 20), u32_at(ct, 24)
    screens = [
        s
        for s, rec in enumerate(raw)
        if u32_at(rec, 0) == 0x10006
        and pool.text(u32_at(rec, 8)) == "screenEvent"
        and (u32_at(rec, 24), u32_at(rec, 28)) == (owner, event)
    ]
    assert len(screens) == 1, screens
    scr = raw[screens[0]]
    assert any(
        pool.text(u32_at(raw[x], 8)) == "controlFocus"
        and refs.get(offs[x] + 40) == "MX_Focus"
        for x in range(screens[0] + 1, screens[0] + 1 + u32_at(scr, 16))
    ), "controlTimer is not on the page-entry screenEvent"


def assert_blend_page():
    """FT_MEBL: four rows, MB_N/MB_A bindings and a MENU Return action."""
    view = pack_page("FT_MEBL")
    refs = set(view["refs"].values())
    for k in range(1, 5):
        assert f"MB_N{k}" in refs, (
            k,
            sorted(n for n in refs if n.startswith("MB_N")),
        )
        assert f"MB_A{k}" in refs, (
            k,
            sorted(n for n in refs if n.startswith("MB_A")),
        )
    assert "MB_Key" in refs, sorted(refs)
    assert "MB_Focus" in refs, sorted(refs)
    assert view["objs"][FP.ROWS_PARENT]["n"] == 4, view["objs"].get(FP.ROWS_PARENT)
    assert_menu_return("FT_MEBL")


def assert_select_binding():
    """FT_MEPS's value column must bind MS_A<k>, the variables the sup posts.

    The clone names the column FT_S<k>; sel_rename() has to strip the four
    characters of "FT_S", not three, or the page binds MS_S<k> and the camera
    shows no "*" checkmark.  v0.9.1 retired the Select All row, so the pack
    text table must not carry its label either.
    """
    data = PAGE.read_bytes()
    assert b"Select All" not in data, "the pack still carries the Select All text"
    refs = set(pack_page("FT_MEPS")["refs"].values())
    for k in range(1, 6):
        assert f"MS_A{k}" in refs, (k, sorted(n for n in refs if n.startswith("MS_")))
        assert f"MS_S{k}" not in refs, (k, sorted(refs))


def watcher(cam, name):
    for _obj, n, fn in cam.subs:
        if n == name:
            return fn
    raise AssertionError(f"no watcher for {name}")


def fire(cam, name, value):
    fn = watcher(cam, name)
    desc = F6.FAKE + 0xE000
    cam.put(desc + 8, value)
    ret, _ = cam.call(fn & ~1, r0=desc, thumb=bool(fn & 1))
    return ret


def cfg_of(blob):
    """(enabled, blend) from the 5-word MEXP.CFG payload; checks magic/version."""
    magic, enabled, blend, version, check = struct.unpack("<5I", blob)
    assert magic == CFG_MAGIC, hex(magic)
    assert version == CFG_VERSION, hex(version)
    assert check == (magic ^ enabled ^ blend ^ version), hex(check)
    return enabled, blend


def pack_cfg(enabled, blend):
    """The exact bytes src/multiexp.c cfg_write stores."""
    return struct.pack(
        "<5I",
        CFG_MAGIC,
        enabled,
        blend,
        CFG_VERSION,
        CFG_MAGIC ^ enabled ^ blend ^ CFG_VERSION,
    )


def main():
    assert_constant_consistency()
    assert_combined_layout()
    assert_value_field("MX_A1")
    assert_value_field("MX_A3")
    assert_value_field("MX_A4")
    assert_menu_return("FT_MEPS")
    assert_select_binding()
    assert_mexp_bindings()
    assert_progress_bar()
    assert_variable_order()
    assert_timer_tick()
    assert_blend_page()

    b = U.built()
    sup = (HERE / "out" / SUP_NAME).read_bytes()
    # No PAGE_PATH here: the embedded pack must install from the combined
    # block, and the fpui_read fallback finds nothing in this fake loader.
    # MEXP.CFG starts empty so the C's first boot writes the defaults; the
    # firmware's own file API (F_OPEN/F_WRITE) records the bytes in cam.written.
    files = {
        "\\fpSup\\LOADER.BIN": b["vbin"],
        U.UI_PATH: b["data"],
        U.SM_PATH: b["smdata"],
        SUP_PATH: sup,
        CFG_PATH: b"",
    }
    ents = [
        ("LOADER.BIN", 0x20, len(b["vbin"])),
        ("UI", 0x10, 0),
        (SUP_NAME, 0x20, len(sup)),
    ]

    def boot_cam(extra=None, task_fail=False):
        """One boot of the real loader + combined sup; returns (cam, seen).

        The combined sup's C entry calls the ARM install at block+0x4000.  Map
        the stock site prologues and return from the firmware helpers before
        booting so the install patches successfully in the fake firmware.  The
        fake firmware already returns id 7 from tk_cre_tsk and 0 from
        tk_sta_tsk and records the T_CTSK entry/stksz (cam.tasks,
        cam.task_stacks); main() checks the full descriptor in the C state.
        With task_fail the create return is forced to 0 (after the loader's own
        stub), so the C keeps task_ok=0 and merge_start must use state 5.
        """
        f = dict(files)
        if extra:
            f.update(extra)
        c = U.Cam(f, {"\\fpSup": ents})
        # The fake firmware's F_WRITE expects a write record; mode 0x402 is a
        # read open in test_v3, so seed the record with the file's bytes.  A
        # real rewrite then lands in c.written[CFG_PATH].
        c.written[CFG_PATH] = f.get(CFG_PATH, b"")
        c.mu.mem_write(SITE_COUNT, struct.pack("<II", 0xE92D4170, 0xE24DD010))
        c.mu.mem_write(SITE_MERGE, struct.pack("<II", 0xE59D1044, 0xE3510000))
        c.mu.mem_write(
            SITE_FOPEN,
            struct.pack("<IIII", 0xE92D4070, 0xE1A04000, 0xE1A05001, 0xE1A06002),
        )
        s = []

        def hook(mu, addr, size, data):
            if task_fail and addr == TK_CRE:
                # the loader's own stub already set r0=7 and PC=lr; force the
                # create result to 0 so task_create refuses.
                mu.reg_write(UC_ARM_REG_R0, 0)
                return
            if addr in SETTERS:
                s.append(addr)
                mu.reg_write(UC_ARM_REG_R0, 0x12345678 if addr == 0xC0057AE8 else 0)
                mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))

        c.mu.hook_add(T.UC_HOOK_CODE, hook)
        c.boot()
        return c, s

    cam, seen = boot_cam()

    body = cam.callsvc("find", HOOK_ID)
    assert body, "combined sup did not provide MHF2"
    global SLOT
    SLOT = body + SLOT_OFF
    assert SLOT != 0

    # Phase 0, right after boot: sup_entry published the UI anchors after the
    # pack install.  0xB0 names MX_Prog in the resident pack, 0xB4 is the
    # word-aligned 32-byte completion buffer, 0xB8 is the parked task id.
    boot_name = struct.unpack("<I", cam.mu.mem_read(SLOT + SLOT_PROG_NAME, 4))[0]
    boot_text = struct.unpack("<I", cam.mu.mem_read(SLOT + SLOT_TEXT_PTR, 4))[0]
    boot_task = struct.unpack("<I", cam.mu.mem_read(SLOT + SLOT_TASK, 4))[0]
    assert boot_name and bytes(cam.mu.mem_read(boot_name, 8)) == b"MX_Prog\0", hex(
        boot_name
    )
    assert boot_text and boot_text & 3 == 0, hex(boot_text)
    assert len(bytes(cam.mu.mem_read(boot_text, 32))) == 32
    # sup_entry created and started the parked merge task, then re-published so
    # the slot carries its id.  The fake firmware returns id 7 from tk_cre_tsk
    # and 0 from tk_sta_tsk; task_ok (and so slot 0xB8) is only set when both
    # succeeded with that id.  cam.tasks records the descriptor entry, and the
    # full T_CTSK lives in the C state at body + HOOK_BSS_OFF below the body.
    assert body in cam.tasks, [hex(t) for t in cam.tasks]
    assert cam.task_stacks[cam.tasks.index(body)] == T_CTSK_STK, cam.task_stacks
    assert boot_task == TK_ID, boot_task
    ctsk_off, st_mem = find_ctsk(cam, body)
    assert ctsk_off is not None, "T_CTSK not found in struct me_state"
    ctsk = st_mem[ctsk_off : ctsk_off + 28]
    assert struct.unpack("<5I", ctsk[:20]) == (
        0,
        T_CTSK_TASKATR,
        body,
        T_CTSK_PRI,
        T_CTSK_STK,
    ), [hex(v) for v in struct.unpack("<5I", ctsk[:20])]
    assert ctsk[20:28] == T_CTSK_NAME, ctsk[20:28]
    # task_ctsk[] is followed by task_id and task_ok (src/multiexp.c).
    assert struct.unpack_from("<I", st_mem, ctsk_off + 28)[0] == TK_ID
    assert struct.unpack_from("<i", st_mem, ctsk_off + 32)[0] == 1

    for name in ("MX_Key", "MS_Key", "MB_Key"):
        watcher(cam, name)
    # The popup watchers are retired: no MX_Choice<k> is registered.
    subs_now = {n for _o, n, _f in cam.subs}
    for k in range(1, 6):
        assert f"MX_Choice{k}" not in subs_now, (k, sorted(subs_now))
    # the pack's 200 ms tick variable is watched: it is the UI-thread driver
    # for the parked task, which only writes S_T_PROG; the tick relays it.
    assert "MX_Tick" in subs_now, sorted(subs_now)

    # First boot: the empty MEXP.CFG is replaced with the defaults (Off,
    # Average) and the write goes through the camera's file API.
    assert CFG_PATH in cam.written, sorted(cam.written)
    assert cfg_of(cam.written[CFG_PATH]) == (0, 1), cam.written[CFG_PATH]

    def slot_write(off, value):
        cam.mu.mem_write(SLOT + off, struct.pack("<I", value))

    def slot_read(off):
        return struct.unpack("<I", cam.mu.mem_read(SLOT + off, 4))[0]

    def slot_bytes(off, n):
        return bytes(cam.mu.mem_read(SLOT + off, n))

    def stem(name):
        """8-char stem of a captured file name ("FP002001.JPG" -> "FP002001")."""
        assert name.endswith(".JPG") and len(name) == 12, name
        return name[:-4]

    def seed(entries, count, ring_count=None):
        """Write the hook's capture records exactly as its two bodies leave them.

        entries = [(seq, name, folder)]: the file-open hook stores the exact
        8-char stem and the <nnn> camera folder for the newest four sequences;
        the count hook stores the numeric tail in the 8-cell ring and reports
        the ring count.
        """
        for seq, name, folder in entries:
            s = stem(name)
            slot_write(SLOT_RING + 4 * ((seq - 1) & 7), int(s[4:8]))
            cam.mu.mem_write(SLOT + SLOT_NAME + 8 * ((seq - 1) & 3), s.encode("ascii"))
            cam.mu.mem_write(
                SLOT + SLOT_FOLDER + 2 * ((seq - 1) & 3),
                struct.pack("<H", folder),
            )
        slot_write(SLOT_RING_COUNT, count if ring_count is None else ring_count)
        slot_write(SLOT_RING_HEAD, count & 7)
        capture(count)

    def set_ring(names, folders=None):
        """Fill the ring and the newest-four name/folder records for `names`."""
        if folders is None:
            folders = [110] * len(names)
        seed(list(zip(range(1, len(names) + 1), names, folders)), len(names))

    def start(names, folders=None):
        """Enable (slot_config clears the ring), then present the hook's ring,
        names, folders and capture count exactly as saves would."""
        enable(True)
        set_ring(names, folders)

    def ptr_cstr(off):
        """NUL-terminated string behind the pointer published at a slot offset."""
        ptr = slot_read(off)
        assert ptr, (hex(off), ptr)
        data = bytearray()
        for i in range(64):
            ch = bytes(cam.mu.mem_read(ptr + i, 1))
            if ch == b"\0":
                break
            data += ch
        return data.decode("latin1")

    def set_out_path(path):
        """Rewrite the C-owned output path, as a seeded/saved name would be."""
        ptr = slot_read(SLOT_OUT_PATH)
        assert ptr, hex(SLOT_OUT_PATH)
        data = path.encode("latin1") + b"\0"
        assert len(data) <= 28, (path, len(data))
        cam.mu.mem_write(ptr, data)

    def hook_advance():
        """Emulate write_output's pre-open increment of digits 19..22 and
        publish the resulting 4-digit tail to S_FILENO."""
        ptr = slot_read(SLOT_OUT_PATH)
        assert ptr, hex(SLOT_OUT_PATH)
        data = bytearray(cam.mu.mem_read(ptr, 28))
        for i in range(22, 18, -1):
            if data[i] == 0x39:
                data[i] = 0x30
                continue
            data[i] += 1
            break
        cam.mu.mem_write(ptr, bytes(data))
        num = int(bytes(data[19:23]).decode("ascii"))
        slot_write(SLOT_FILENO, num)
        return num

    def page(p):
        want = "1 / 2" if p == 1 else "2 / 2"
        if cam.vars["MX_PageText"][1] != want:
            fire(cam, "MX_Key", 10 if p == 1 else 11)
        assert cam.vars["MX_PageText"][1] == want

    def enable(on=True):
        """Single-press toggle: page-1 key 42 flips MX_A1 immediately."""
        page(1)
        cur = cam.vars["MX_A1"][1] == "On"
        if cur != on:
            fire(cam, "MX_Key", 42)
        assert cam.vars["MX_A1"][1] == ("On" if on else "Off"), cam.vars["MX_A1"]

    def reset():
        page(2)
        fire(cam, "MX_Key", 42)
        page(1)

    def capture(n):
        slot_write(SLOT_CAPTURE, n)

    def open_picker():
        """Page-1 key 44 opens FT_MEPS; entry focus is always row 1."""
        fire(cam, "MX_Key", 44)
        assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]
        assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]

    def refresh_status():
        """Force a refresh cycle and land on page 1, where Status is MX_A5."""
        page(2)
        page(1)

    def blend(n):
        """Open FT_MEBL with page-1 key 45 and pick row n (0 Add .. 3 Darkest).

        The picker auto-returns to FT_MEXP, so the helper checks both screens
        and the slot's S_BLEND field on every call.
        """
        fire(cam, "MX_Key", 45)
        assert cam.shown[-1][1] == "FT_MEBL", cam.shown[-1]
        assert cam.vars["MB_Focus"][1] == 3451, cam.vars["MB_Focus"]
        names = ["Add", "Average", "Brightest", "Darkest"]
        assert [cam.vars[f"MB_N{k}"][1] for k in range(1, 5)] == names, [
            cam.vars[f"MB_N{k}"][1] for k in range(1, 5)
        ]
        current = cam.vars["MX_Default4"][1]
        for k in range(1, 5):
            want = "*" if k == current + 1 else " "
            assert cam.vars[f"MB_A{k}"][1] == want, (k, cam.vars[f"MB_A{k}"])
        assert cam.vars["MB_OK"][1] == "Pick blend", cam.vars["MB_OK"]
        fire(cam, "MB_Key", n + 1)
        assert cam.shown[-1][1] == "FT_MEXP", cam.shown[-1]
        assert cam.vars["MX_A4"][1] == names[n], cam.vars["MX_A4"]
        assert cam.vars["MX_Default4"][1] == n, cam.vars["MX_Default4"]
        assert slot_read(SLOT_BLEND) == n, hex(slot_read(SLOT_BLEND))

    # --- Initial page 1/2 ---------------------------------------------------
    # Phase 0: the visible footer bar's value stays 0 while idle, so the fill
    # rectangle is zero-width until the page tick relays the task's S_T_PROG.
    assert cam.vars["MX_Prog"][1] == 0, cam.vars["MX_Prog"]
    assert cam.vars["MX_ProgW"][1] == 0, cam.vars["MX_ProgW"]
    assert cam.vars["MX_N1"][1] == "Multi Exposure", cam.vars["MX_N1"]
    assert cam.vars["MX_A1"][1] == "Off", cam.vars["MX_A1"]
    # v0.9.1: a jump/key row, not a popup: no max/popup/items, Jump=1.
    assert cam.vars["MX_Max1"][1] == 0
    assert cam.vars["MX_Default1"][1] == 0
    assert cam.vars["MX_PopH1"][1] == 0
    assert cam.vars["MX_Jump1"][1] == 1
    for part in "abc":
        assert cam.vars[f"MX_I1{part}"][1] == " ", cam.vars[f"MX_I1{part}"]
    assert cam.vars["MX_Visible0"][1] == 0
    assert cam.vars["MX_Visible1"][1] == 1
    assert cam.vars["MX_Title"][1] == 1
    assert cam.vars["MX_Version"][1] == "v0.9.1", cam.vars["MX_Version"]
    assert cam.vars["MX_PageText"][1] == "1 / 2"
    assert cam.vars["MX_TabVisible1"][1] == 1
    assert cam.vars["MX_TabVisible2"][1] == 1
    assert cam.vars["MX_TabVisible3"][1] == 0

    assert cam.vars["MX_N2"][1] == "Merge", cam.vars["MX_N2"]
    assert cam.vars["MX_A2"][1] == " ", cam.vars["MX_A2"]
    assert cam.vars["MX_Max2"][1] == 0
    assert cam.vars["MX_Default2"][1] == 0
    assert cam.vars["MX_PopH2"][1] == 0
    assert cam.vars["MX_Jump2"][1] == 0
    assert cam.vars["MX_Visible2"][1] == 1
    assert cam.vars["MX_Lock2"][1] == 0

    assert cam.vars["MX_N3"][1] == "Select", cam.vars["MX_N3"]
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    assert cam.vars["MX_Max3"][1] == 0
    assert cam.vars["MX_PopH3"][1] == 0
    assert cam.vars["MX_Jump3"][1] == 1
    assert cam.vars["MX_Lock3"][1] == 0

    assert cam.vars["MX_N4"][1] == "Blend", cam.vars["MX_N4"]
    assert cam.vars["MX_A4"][1] == "Average", cam.vars["MX_A4"]
    assert cam.vars["MX_Max4"][1] == 0
    assert cam.vars["MX_Default4"][1] == 1
    assert cam.vars["MX_PopH4"][1] == 0
    assert cam.vars["MX_I4a"][1] == " "
    assert cam.vars["MX_I4b"][1] == " "
    assert cam.vars["MX_I4c"][1] == " "
    assert cam.vars["MX_Jump4"][1] == 1
    assert cam.vars["MX_Visible4"][1] == 1
    assert cam.vars["MX_Lock4"][1] == 0

    assert cam.vars["MX_N5"][1] == "Status", cam.vars["MX_N5"]
    assert cam.vars["MX_A5"][1] == "Idle", cam.vars["MX_A5"]
    assert cam.vars["MX_Max5"][1] == 0
    assert cam.vars["MX_PopH5"][1] == 0
    assert cam.vars["MX_Jump5"][1] == 0
    assert cam.vars["MX_Visible5"][1] == 1
    assert cam.vars["MX_Lock5"][1] == 0
    names = [cam.vars[f"MX_N{k}"][1] for k in range(1, 6)]
    assert "Preview" not in names, names
    assert "Frames" not in names, names

    hint = cam.vars["MX_OK"][1]

    # The Blend row is a jump row, not a popup: page-1 key 45 opens FT_MEBL,
    # whose four rows pick Add / Average / Brightest / Darkest and auto-return.
    blend(2)  # Brightest
    blend(1)  # back to Average
    assert cam.vars["MX_A4"][1] == "Average"

    # Multi Exposure is a single-press toggle: key 42 flips it without a popup
    # and writes the persisted choice.  Enable here, then disable again.
    enable(True)
    assert cam.vars["MX_A1"][1] == "On"
    assert cfg_of(cam.written[CFG_PATH]) == (1, 1), cam.written[CFG_PATH]
    enable(False)
    assert cam.vars["MX_A1"][1] == "Off"
    assert cfg_of(cam.written[CFG_PATH]) == (0, 1), cam.written[CFG_PATH]

    # Page 2/2: Reset only in slot 1; slots 2-5 are hidden and there is no
    # Status row.  Reset is page-2 slot 1, so its key is 42.
    fire(cam, "MX_Key", 11)
    assert cam.vars["MX_PageText"][1] == "2 / 2"
    assert cam.vars["MX_N1"][1] == "Reset", cam.vars["MX_N1"]
    assert cam.vars["MX_A1"][1] == " ", cam.vars["MX_A1"]
    assert cam.vars["MX_Max1"][1] == 0
    assert cam.vars["MX_Default1"][1] == 0
    assert cam.vars["MX_PopH1"][1] == 0
    assert cam.vars["MX_Jump1"][1] == 0
    assert cam.vars["MX_Visible1"][1] == 1
    assert cam.vars["MX_Lock1"][1] == 0
    for k in range(2, 6):
        assert cam.vars[f"MX_Visible{k}"][1] == 0, (k, cam.vars[f"MX_Visible{k}"])
        assert cam.vars[f"MX_N{k}"][1] == " ", (k, cam.vars[f"MX_N{k}"])
        assert cam.vars[f"MX_A{k}"][1] == " ", (k, cam.vars[f"MX_A{k}"])
        assert cam.vars[f"MX_Lock{k}"][1] == 1, (k, cam.vars[f"MX_Lock{k}"])
    page2_names = [cam.vars[f"MX_N{k}"][1] for k in range(1, 6)]
    assert page2_names == ["Reset", " ", " ", " ", " "], page2_names
    assert "Preview" not in page2_names, page2_names
    assert "Status" not in page2_names, page2_names
    fire(cam, "MX_Key", 11)  # last page stays
    assert cam.vars["MX_PageText"][1] == "2 / 2"
    fire(cam, "MX_Key", 10)
    assert cam.vars["MX_PageText"][1] == "1 / 2"
    assert cam.vars["MX_N3"][1] == "Select", cam.vars["MX_N3"]
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    assert cam.vars["MX_A5"][1] == "Idle", cam.vars["MX_A5"]

    # Key 44 opens the picker.  With nothing captured row 1 stays visible as
    # the "No frames" focus/MENU anchor, rows 2..5 are hidden, and the footer
    # says "Pick frame".  MENU-return is the pack's static controlAppState
    # "Return" asserted by assert_menu_return().  Every open also writes
    # MS_Focus = row 1: the variable persists from the last picker session,
    # and a hidden row there made MENU dead (camera).
    open_picker()
    assert cam.vars["MS_Visible1"][1] == 1, cam.vars["MS_Visible1"]
    assert cam.vars["MS_N1"][1] == "No frames", cam.vars["MS_N1"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    for k in range(2, 6):
        assert cam.vars[f"MS_Visible{k}"][1] == 0, (k, cam.vars[f"MS_Visible{k}"])
        assert cam.vars[f"MS_N{k}"][1] == " ", (k, cam.vars[f"MS_N{k}"])
        assert cam.vars[f"MS_A{k}"][1] == " ", (k, cam.vars[f"MS_A{k}"])
    assert cam.vars["MS_OK"][1] == "Pick frame", cam.vars["MS_OK"]

    # --- 1. Newest four rows, default selection, toggle persistence --------
    start([f"FP00200{i}.JPG" for i in range(1, 5)])
    assert 0xC0059260 in seen and 0xC00595F0 in seen and 0xC005CF70 in seen
    assert slot_read(SLOT_MAGIC) == HOOK_ID, hex(slot_read(SLOT_MAGIC))
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 6)] == [
        "FP002001",
        "FP002002",
        "FP002003",
        "FP002004",
        " ",
    ]
    assert cam.vars["MS_Visible5"][1] == 0, cam.vars["MS_Visible5"]
    assert cam.vars["MS_N5"][1] == " ", cam.vars["MS_N5"]
    assert cam.vars["MS_A5"][1] == " ", cam.vars["MS_A5"]
    for r in range(1, 5):
        assert cam.vars[f"MS_Visible{r}"][1] == 1, (r, cam.vars[f"MS_Visible{r}"])
        assert cam.vars[f"MS_A{r}"][1] == "*", (r, cam.vars[f"MS_A{r}"])
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_OK"][1] == "OK toggle, MENU back", cam.vars["MS_OK"]

    # A toggle survives a reopen while the capture window is unchanged.
    fire(cam, "MS_Key", 1)
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    open_picker()
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    fire(cam, "MS_Key", 1)  # row 1 back on: 4 selected
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]

    fire(cam, "MS_Key", 2)
    fire(cam, "MS_Key", 4)
    assert cam.vars["MS_A1"][1] == "*", cam.vars["MS_A1"]
    assert cam.vars["MS_A2"][1] == " ", cam.vars["MS_A2"]
    assert cam.vars["MS_A3"][1] == "*", cam.vars["MS_A3"]
    assert cam.vars["MS_A4"][1] == " ", cam.vars["MS_A4"]
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 2)
    fire(cam, "MS_Key", 4)
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]

    # --- 1b. Six captures: rows are the newest four; a window change
    # re-defaults the selection --------------------------------------------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 7)])
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 6)] == [
        "FP002003",
        "FP002004",
        "FP002005",
        "FP002006",
        " ",
    ]
    for r in range(1, 5):
        assert cam.vars[f"MS_A{r}"][1] == "*", (r, cam.vars[f"MS_A{r}"])
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]

    fire(cam, "MS_Key", 2)  # FP002004 off: 3 selected
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A2"][1] == " ", cam.vars["MS_A2"]
    open_picker()  # same window: the toggle persists
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A2"][1] == " ", cam.vars["MS_A2"]

    # A new capture shifts the window to base 4; the default selection is
    # rebuilt from the new rows, discarding the toggle.
    set_ring([f"FP00200{i}.JPG" for i in range(1, 8)])
    capture(7)
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 6)] == [
        "FP002004",
        "FP002005",
        "FP002006",
        "FP002007",
        " ",
    ]
    for r in range(1, 5):
        assert cam.vars[f"MS_A{r}"][1] == "*", (r, cam.vars[f"MS_A{r}"])
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 1)  # FP002004 off: 3 selected
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]

    # --- 1c. Exact hook names, unknown records, duplicate tails -------------
    # The picker shows the 8-char stem the file-open hook recorded, whatever
    # its prefix: FP009262, SDIM9263 and a 0000 tail are all real names.
    reset()
    start(
        ["FP009262.JPG", "SDIM9263.JPG", "FP000000.JPG", "SDIM0001.JPG"],
        folders=[110, 110, 111, 112],
    )
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 5)] == [
        "FP009262",
        "SDIM9263",
        "FP000000",
        "SDIM0001",
    ]
    for r in range(1, 5):
        assert cam.vars[f"MS_A{r}"][1] == "*", (r, cam.vars[f"MS_A{r}"])
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]

    # The task path reads the exact paths and accepts a name whose numeric tail
    # is 0000 (only the Play fallback cannot address it).
    reset()
    start(["FP000000.JPG", "SDIM9263.JPG"], folders=[111, 112])
    open_picker()
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 2, slot_read(SLOT_FRAMES)
    assert [slot_read(SLOT_SEL_SEQ), slot_read(SLOT_SEL_NUM)] == [1, 0]
    p0, p1, po = (
        ptr_cstr(SLOT_SEL_PATH),
        ptr_cstr(SLOT_SEL_PATH + 4),
        ptr_cstr(SLOT_OUT_PATH),
    )
    assert p0 == r"\DCIM\111SIGMA\FP000000.JPG", p0
    assert p1 == r"\DCIM\112SIGMA\SDIM9263.JPG", p1
    assert po == r"\DCIM\111SIGMA\FP000000.JPG", po

    # The end-user File Name `_FP0****`: a leading underscore in the 4-char
    # prefix, a 100SIGMA folder.  The picker row, the exact source path and the
    # output path (first selected folder, FP prefix) all carry it unchanged.
    reset()
    start(["_FP00053.JPG", "SDIM9263.JPG"], folders=[100, 112])
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 3)] == [
        "_FP00053",
        "SDIM9263",
    ]
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 2, slot_read(SLOT_FRAMES)
    assert slot_read(SLOT_SEL_FP) == 53, slot_read(SLOT_SEL_FP)
    assert slot_read(SLOT_SEL_FP + 4) == 9263, slot_read(SLOT_SEL_FP + 4)
    assert ptr_cstr(SLOT_SEL_PATH) == r"\DCIM\100SIGMA\_FP00053.JPG"
    assert ptr_cstr(SLOT_SEL_PATH + 4) == r"\DCIM\112SIGMA\SDIM9263.JPG"
    # The output follows the first source's folder and prefix; the hook's
    # pre-open increment turns the same-prefix max tail 0053 into 0054.
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\100SIGMA\_FP00053.JPG"
    assert hook_advance() == 54
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\100SIGMA\_FP00054.JPG"
    assert slot_read(SLOT_FILENO) == 54, slot_read(SLOT_FILENO)
    slot_write(SLOT_STATE, 3)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved _FP00054.JPG", cam.vars["MX_OK"]

    # Mixed prefixes: the first selected source fixes the 4-char prefix, and
    # the max tail is taken only among selected frames sharing it.  The SDIM
    # name is ignored; 0053/0058 -> the first free _FP0 name is 0059.
    reset()
    start(
        ["_FP00053.JPG", "_FP00058.JPG", "SDIM9263.JPG"],
        folders=[100, 100, 112],
    )
    open_picker()
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 3, slot_read(SLOT_FRAMES)
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\100SIGMA\_FP00058.JPG"
    assert hook_advance() == 59
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\100SIGMA\_FP00059.JPG"
    slot_write(SLOT_STATE, 3)
    refresh_status()
    assert cam.vars["MX_OK"][1] == "Saved _FP00059.JPG", cam.vars["MX_OK"]

    # Two frames with the same four-digit tail in different folders are
    # distinct and independently selectable (the selection is keyed by
    # capture sequence, not by the numeric tail).
    reset()
    start(["FP009262.JPG", "SDIM9262.JPG"], folders=[110, 111])
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 3)] == [
        "FP009262",
        "SDIM9262",
    ]
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 1)  # FP009262 off, SDIM9262 stays
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    assert cam.vars["MS_A2"][1] == "*", cam.vars["MS_A2"]
    fire(cam, "MS_Key", 1)  # back on: order is now (seq 2, seq 1)
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 2
    assert [slot_read(SLOT_SEL_FP + 4 * i) for i in range(2)] == [9262, 9262]
    assert slot_read(SLOT_SEL_FP + 8) == 0
    assert ptr_cstr(SLOT_SEL_PATH) == r"\DCIM\111SIGMA\SDIM9262.JPG"
    assert ptr_cstr(SLOT_SEL_PATH + 4) == r"\DCIM\110SIGMA\FP009262.JPG"
    assert slot_read(SLOT_SEL_PATH + 8) == 0
    assert slot_read(SLOT_SEL_PATH + 12) == 0
    # The output folder and prefix follow the first selected source (seq 2 ->
    # 111, SDIM); the hook opens the next tail (9263) beside it.
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\111SIGMA\SDIM9262.JPG"
    # Every published path pointer must lie in the C state window
    # [body - HOOK_BSS_OFF, body): the hook rejects anything else.
    for off in (SLOT_SEL_PATH, SLOT_SEL_PATH + 4, SLOT_OUT_PATH):
        ptr = slot_read(off)
        assert body - HOOK_BSS_OFF <= ptr < body, (
            hex(off),
            hex(ptr),
            hex(body - HOOK_BSS_OFF),
            hex(body),
        )

    # A count-hook save whose file open left the name record all zero says
    # "Capture N", is never auto-selected, and Merge says "Pick 2-4" once one
    # named frame is selected.
    reset()
    enable(True)
    seed([(3, "SDIM9263.JPG", 111)], 3)
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 4)] == [
        "Capture 1",
        "Capture 2",
        "SDIM9263",
    ]
    assert [cam.vars[f"MS_A{k}"][1] for k in range(1, 4)] == [" ", " ", "*"]
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 3)  # the only named frame off -> none selectable
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 3)
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 1, hex(slot_read(SLOT_STATE))
    assert cam.vars["MX_OK"][1] == "Pick 2-4", cam.vars["MX_OK"]

    # count > 0 but every name record zero: nothing is selectable, and Merge
    # must say "No numbers" (the count/number guard), not "Pick 2-4".
    reset()
    enable(True)
    for i in range(1, 4):
        slot_write(SLOT_RING + 4 * ((i - 1) & 7), 2000 + i)
    slot_write(SLOT_RING_COUNT, 3)
    slot_write(SLOT_RING_HEAD, 3)
    capture(3)
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 4)] == [
        "Capture 1",
        "Capture 2",
        "Capture 3",
    ]
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 1, hex(slot_read(SLOT_STATE))
    assert cam.vars["MX_OK"][1] == "No numbers", cam.vars["MX_OK"]

    # A selection whose sequence left the newest-four window is dropped: a
    # fifth capture shifts the window and the default selection rebuilds from
    # the new rows (selection_revalidate is the safety net for the same step).
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 5)])
    open_picker()
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 4)  # seq 4 off
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    set_ring([f"FP00200{i}.JPG" for i in range(1, 6)])
    capture(5)
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 5)] == [
        "FP002002",
        "FP002003",
        "FP002004",
        "FP002005",
    ]
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]

    # --- 2. Merge guards and slot writes ------------------------------------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 6)])

    assert slot_read(SLOT_FRAMES) == 0, hex(slot_read(SLOT_FRAMES))

    # 1 selected Average -> Error, "Pick 2-4", slot stays armed.
    open_picker()
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 2)
    fire(cam, "MS_Key", 3)
    fire(cam, "MS_Key", 4)
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A1"][1] == "*", cam.vars["MS_A1"]  # FP002002
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 5", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)  # Merge, page-1 slot 2
    assert slot_read(SLOT_STATE) == 1, hex(slot_read(SLOT_STATE))
    assert cam.vars["MX_A5"][1] == "Error", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Pick 2-4", cam.vars["MX_OK"]

    # The four-frame default selection commits straight to the task flow.
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 6)])
    open_picker()
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 4
    assert slot_read(SLOT_SEL_COUNT) == 4
    assert cam.vars["MX_A5"][1] == "Developing 0/4", cam.vars["MX_A5"]

    # 4 selected Add -> armed: the whole request table (newest four with a
    # five-capture window: 2002..2005).
    reset()
    page(1)
    blend(0)  # Add
    assert cam.vars["MX_A4"][1] == "Add"
    start([f"FP00200{i}.JPG" for i in range(1, 6)])
    open_picker()
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 4
    assert slot_read(SLOT_BLEND) == 0
    assert slot_read(SLOT_SEL_COUNT) == 4
    fps = [slot_read(SLOT_SEL_FP + 4 * i) for i in range(4)]
    assert fps == [2002, 2003, 2004, 2005], fps
    assert slot_read(SLOT_SEL_FP + 16) == 0, hex(slot_read(SLOT_SEL_FP + 16))
    # The exact per-frame paths and the output path the parked task reads.
    for i, name in enumerate(("FP002002", "FP002003", "FP002004", "FP002005")):
        assert ptr_cstr(SLOT_SEL_PATH + 4 * i) == rf"\DCIM\110SIGMA\{name}.JPG", i
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\110SIGMA\FP002005.JPG"
    assert slot_read(SLOT_PB_PTR) == 0, hex(slot_read(SLOT_PB_PTR))
    assert slot_read(SLOT_MERGE) == 0
    assert slot_read(SLOT_ENTRY_DONE) == 0
    assert slot_read(SLOT_JUMPING) == 0
    assert slot_read(SLOT_CONSUMED) == 0
    assert slot_read(SLOT_CUR_IDX) == 0xFFFFFFFF
    assert not any(slot_bytes(SLOT_MSG, MSG_BYTES)), slot_bytes(SLOT_MSG, MSG_BYTES)
    assert cam.vars["MX_A5"][1] == "Developing 0/4", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]

    # --- 3. Hook progression: Developing k/N uses merge_total --------------
    reset()
    blend(1)  # back to Average
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    open_picker()
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6
    assert slot_read(SLOT_FRAMES) == 3
    assert cam.vars["MX_A5"][1] == "Developing 0/3", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]

    # While the hook is actually merging, Select and Reset are refused.  (Reset
    # still cancels an armed-but-not-started merge, state 5.)
    slot_write(SLOT_STATE, 2)
    refresh_status()
    shown = len(cam.shown)
    fire(cam, "MX_Key", 44)
    assert len(cam.shown) == shown, cam.shown[-2:]
    page(2)
    fire(cam, "MX_Key", 42)
    assert slot_read(SLOT_STATE) == 2, hex(slot_read(SLOT_STATE))
    page(1)
    assert slot_read(SLOT_STATE) == 2, hex(slot_read(SLOT_STATE))
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]

    slot_write(SLOT_STATE, 2)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Developing 0/3", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]
    slot_write(SLOT_MERGE, 1)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Developing 1/3", cam.vars["MX_A5"]

    # The C footer copies the basename of the saved output path; write_output
    # increments the 4-digit tail in place before the successful open.
    assert hook_advance() == 2004
    slot_write(SLOT_STATE, 3)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002004.JPG", cam.vars["MX_OK"]

    # The result is persistent: paging, a Blend change and the picker all run
    # refresh()/status_from_capture() while the hook still says DONE (3).
    page(2)
    assert cam.vars["MX_OK"][1] == "Saved FP002004.JPG", cam.vars["MX_OK"]
    page(1)
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002004.JPG", cam.vars["MX_OK"]

    blend(0)  # Average -> Add: status_from_capture early-outs
    assert cam.vars["MX_A4"][1] == "Add"
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002004.JPG", cam.vars["MX_OK"]
    blend(1)  # back to Average
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]

    fire(cam, "MX_Key", 44)  # picker opens; its refresh keeps the message
    assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]
    assert cam.vars["MX_OK"][1] == "Saved FP002004.JPG", cam.vars["MX_OK"]
    refresh_status()  # the close path: another full refresh cycle
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002004.JPG", cam.vars["MX_OK"]

    # Reset keeps the old behaviour: Idle plus the generic page hint.
    reset()
    assert cam.vars["MX_A5"][1] == "Idle", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]

    # A new Merge replaces the message with Developing k/N; the next hook DONE
    # shows the newly saved name, not the previous one.
    start(["FP002004.JPG", "FP002005.JPG"])
    open_picker()
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert cam.vars["MX_A5"][1] == "Developing 0/2", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]
    assert hook_advance() == 2006
    slot_write(SLOT_MERGE, 2)
    slot_write(SLOT_STATE, 3)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002006.JPG", cam.vars["MX_OK"]

    # The footer copies the output basename verbatim, whatever its prefix and
    # digits, and does not consult S_FILENO.
    set_out_path(r"\DCIM\100SIGMA\_FP00001.JPG")
    slot_write(SLOT_FILENO, 123456)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved _FP00001.JPG", cam.vars["MX_OK"]

    set_out_path(r"\DCIM\111SIGMA\SDIM9263.JPG")
    slot_write(SLOT_FILENO, 0)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved SDIM9263.JPG", cam.vars["MX_OK"]

    # Auto-selection needs no picker visit: the Merge path runs the same
    # default selection, so a plain page refresh already reports Ready.
    reset()
    start(["FP002001.JPG", "FP002002.JPG"])
    refresh_status()
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 2
    assert cam.vars["MX_A5"][1] == "Developing 0/2", cam.vars["MX_A5"]

    # --- 3b. Task flow: state 6, the UI-trigger path drives the page --------
    reset()
    start(["FP002001.JPG", "FP002002.JPG"])
    open_picker()
    refresh_status()
    # The arm clears the previous run's diagnostic words: the page tick reads
    # S_T_PROG at state 6/7, so a stale 100 must not survive a new request.
    slot_write(SLOT_T_STAGE, 7)
    slot_write(SLOT_T_FRAME, 3)
    slot_write(SLOT_T_PROG, 100)
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_T_STAGE) == 0, hex(slot_read(SLOT_T_STAGE))
    assert slot_read(SLOT_T_FRAME) == 0, hex(slot_read(SLOT_T_FRAME))
    assert slot_read(SLOT_T_PROG) == 0, hex(slot_read(SLOT_T_PROG))
    assert [p for p in cam.posts if p[0] == "MX_ProgW"][-1] == ("MX_ProgW", 0), (
        cam.posts[-4:],
    )
    assert cam.vars["MX_A5"][1] == "Developing 0/2", cam.vars["MX_A5"]

    # While the task runs a UI refresh must not post the bar MX_ProgW: the C
    # relays progress on the tick only, and must not reset the fill.
    fire(cam, "MX_Prog", 30)
    sealed = [p for p in cam.posts if p[0] == "MX_ProgW"]
    refresh_status()
    assert [p for p in cam.posts if p[0] == "MX_ProgW"] == sealed, cam.posts[-4:]
    assert cam.vars["MX_ProgW"][1] == 0, cam.vars["MX_ProgW"]

    # The MX_Prog watcher is still a UI-thread trigger: Developing k/N with no
    # key event.  The task itself no longer posts MX_Prog (it only writes
    # S_T_PROG); this exercises the C watcher path.
    slot_write(SLOT_STATE, 7)
    slot_write(SLOT_MERGE, 1)
    fire(cam, "MX_Prog", 60)
    assert cam.vars["MX_A5"][1] == "Developing 1/2", cam.vars["MX_A5"]
    assert len([p for p in cam.posts if p[0] == "MX_ProgW"]) == len(sealed), (
        "the C must not post the bar MX_ProgW while the task runs"
    )

    # Terminal 3: Merged and the saved name, again with no key event.
    assert hook_advance() == 2003
    slot_write(SLOT_STATE, 3)
    fire(cam, "MX_Prog", 100)
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002003.JPG", cam.vars["MX_OK"]

    # Terminal 4: the task's slot 0xB4 text becomes the footer.
    text_ptr = slot_read(SLOT_TEXT_PTR)
    assert text_ptr
    cam.mu.mem_write(text_ptr, b"Decode failed\0")
    slot_write(SLOT_STATE, 4)
    fire(cam, "MX_Prog", 100)
    assert cam.vars["MX_A5"][1] == "Error", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Decode failed", cam.vars["MX_OK"]

    # A plain page refresh reaches a terminal state when the post is missed.
    reset()
    start(["FP002001.JPG", "FP002002.JPG"])
    open_picker()
    refresh_status()
    fire(cam, "MX_Key", 43)
    slot_write(SLOT_MERGE, 2)
    slot_write(SLOT_STATE, 3)
    assert hook_advance() == 2003
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002003.JPG", cam.vars["MX_OK"]

    # Reset at 6 cancels the request (the task's 6->7 re-read aborts).
    reset()
    start(["FP002001.JPG", "FP002002.JPG"])
    open_picker()
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6
    page(2)
    fire(cam, "MX_Key", 42)
    assert slot_read(SLOT_STATE) == 0, hex(slot_read(SLOT_STATE))
    page(1)

    # Reset while the task actually runs (7) is refused.
    start(["FP002001.JPG", "FP002002.JPG"])
    open_picker()
    refresh_status()
    fire(cam, "MX_Key", 43)
    slot_write(SLOT_STATE, 7)
    refresh_status()
    page(2)
    fire(cam, "MX_Key", 42)
    assert slot_read(SLOT_STATE) == 7, hex(slot_read(SLOT_STATE))
    page(1)
    slot_write(SLOT_STATE, 6)  # back to a cancellable request for the next cases
    reset()

    # --- 3c. The page tick drives the task's states (no key event) ----------
    reset()
    start(["FP002001.JPG", "FP002002.JPG"])
    open_picker()
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6

    # state 7, frame 1 done: Developing 1/2 and the bar from S_T_PROG (x3)
    slot_write(SLOT_STATE, 7)
    slot_write(SLOT_MERGE, 1)
    slot_write(SLOT_T_PROG, 40)
    fire(cam, "MX_Tick", 1)
    assert cam.vars["MX_A5"][1] == "Developing 1/2", cam.vars["MX_A5"]
    assert cam.vars["MX_ProgW"][1] == 120, cam.vars["MX_ProgW"]
    assert cam.vars["MX_Prog"][1] == 0, cam.vars["MX_Prog"]  # the C never posts it

    # second (last) frame: 2/2, 90 -> 270
    slot_write(SLOT_MERGE, 2)
    slot_write(SLOT_T_PROG, 90)
    fire(cam, "MX_Tick", 1)
    assert cam.vars["MX_A5"][1] == "Developing 2/2", cam.vars["MX_A5"]
    assert cam.vars["MX_ProgW"][1] == 270, cam.vars["MX_ProgW"]
    assert cam.vars["MX_Prog"][1] == 0, cam.vars["MX_Prog"]

    # terminal 3: Merged, the saved name, bar 300 (100% x 3)
    assert hook_advance() == 2003
    slot_write(SLOT_STATE, 3)
    fire(cam, "MX_Tick", 1)
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP002003.JPG", cam.vars["MX_OK"]
    assert cam.vars["MX_ProgW"][1] == 300, cam.vars["MX_ProgW"]
    assert cam.vars["MX_Prog"][1] == 0, cam.vars["MX_Prog"]

    # Lazy post-merge re-arm: the hook turns the first save after a merge into
    # a fresh capture sequence (DONE -> ARMED, count/ring restarted).  The
    # Merged/Saved message above held until this shot; the new sequence resets
    # the finished bar to zero when it is first shown.
    slot_write(SLOT_STATE, 1)
    set_ring(["FP002001.JPG"])
    capture(1)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 1", cam.vars["MX_A5"]
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    assert cam.vars["MX_ProgW"][1] == 0, cam.vars["MX_ProgW"]

    # terminal 4: the task's 0xB4 text becomes the footer; the bar keeps the
    # reset value (the error path posts no progress)
    text_ptr = slot_read(SLOT_TEXT_PTR)
    assert text_ptr
    cam.mu.mem_write(text_ptr, b"Write failed\0")
    slot_write(SLOT_STATE, 4)
    fire(cam, "MX_Tick", 1)
    assert cam.vars["MX_A5"][1] == "Error", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Write failed", cam.vars["MX_OK"]
    assert cam.vars["MX_ProgW"][1] == 0, cam.vars["MX_ProgW"]
    assert cam.vars["MX_Prog"][1] == 0, cam.vars["MX_Prog"]

    # a later tick at the same terminal state is idempotent (no post storm)
    posts = len(cam.posts)
    fire(cam, "MX_Tick", 1)
    assert len(cam.posts) == posts, cam.posts[posts:]
    reset()

    # --- 4. Blend keeps the captured frames and the selection ---------------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    open_picker()
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]

    page(1)
    blend(0)  # Average -> Add: selection preserved
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    blend(1)  # Add -> Average
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]

    # Drop to one selection: the status proves the capture count survived the
    # Blend change (a cleared count would read Armed, not Captured 3).
    open_picker()
    fire(cam, "MS_Key", 1)  # FP002001 out
    fire(cam, "MS_Key", 3)  # FP002003 out
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A2"][1] == "*", cam.vars["MS_A2"]  # FP002002
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 3", cam.vars["MX_A5"]
    open_picker()  # same window: the single selection persists
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 1)
    fire(cam, "MS_Key", 3)
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]

    # Grow to four: a fifth capture shifts the window (rows 2002..2005) and
    # the default selection rebuilds to the newest four.
    page(1)
    blend(0)  # Average -> Add
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    set_ring([f"FP00200{i}.JPG" for i in range(1, 6)])
    capture(5)
    open_picker()
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 5)] == [
        "FP002002",
        "FP002003",
        "FP002004",
        "FP002005",
    ]
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]
    blend(1)  # Add -> Average
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6
    assert slot_read(SLOT_FRAMES) == 4
    fps = [slot_read(SLOT_SEL_FP + 4 * i) for i in range(4)]
    assert fps == [2002, 2003, 2004, 2005], fps
    assert cam.vars["MX_A5"][1] == "Developing 0/4", cam.vars["MX_A5"]

    # --- 5. Count-hook ring still empty ------------------------------------
    reset()
    start([])  # enable clears the ring; nothing recorded yet
    capture(2)
    open_picker()
    assert cam.vars["MS_N1"][1] == "Capture 1", cam.vars["MS_N1"]
    assert cam.vars["MS_N2"][1] == "Capture 2", cam.vars["MS_N2"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    assert cam.vars["MS_A2"][1] == " ", cam.vars["MS_A2"]
    for k in range(3, 6):
        assert cam.vars[f"MS_Visible{k}"][1] == 0, (k, cam.vars[f"MS_Visible{k}"])
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    assert cam.vars["MS_OK"][1] == "OK toggle, MENU back", cam.vars["MS_OK"]
    fire(cam, "MS_Key", 1)  # no FP number: ignored
    fire(cam, "MS_Key", 2)  # no FP number: ignored
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 2", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 1
    assert cam.vars["MX_A5"][1] == "Error", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "No numbers", cam.vars["MX_OK"]

    # --- 6. Reset keeps S_HANDLE / S_ACC for the hook to free ---------------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    open_picker()
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 6
    slot_write(SLOT_HANDLE, 0x11111111)
    slot_write(SLOT_ACC, 0x22222222)
    reset()
    assert slot_read(SLOT_STATE) == 0
    assert slot_read(SLOT_SEL_COUNT) == 0
    assert [slot_read(SLOT_SEL_FP + 4 * i) for i in range(5)] == [0] * 5
    assert slot_read(SLOT_PB_PTR) == 0
    assert slot_read(SLOT_HANDLE) == 0x11111111, hex(slot_read(SLOT_HANDLE))
    assert slot_read(SLOT_ACC) == 0x22222222, hex(slot_read(SLOT_ACC))
    assert not any(slot_bytes(SLOT_MSG, MSG_BYTES))
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    open_picker()
    assert cam.vars["MS_Visible1"][1] == 1, cam.vars["MS_Visible1"]
    assert cam.vars["MS_N1"][1] == "No frames", cam.vars["MS_N1"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    for k in range(2, 6):
        assert cam.vars[f"MS_Visible{k}"][1] == 0
        assert cam.vars[f"MS_N{k}"][1] == " "
        assert cam.vars[f"MS_A{k}"][1] == " "
    assert cam.vars["MS_OK"][1] == "Pick frame"

    # Zero ring at Merge: the picker says "Capture N" (case 5) and Merge
    # refuses with "No numbers" before any slot arm.

    # --- 7. Blend page: auto-return, status, invalid and busy keys ----------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    open_picker()  # three frames: Merge refuses with "Pick 2-4"
    fire(cam, "MS_Key", 1)
    fire(cam, "MS_Key", 3)
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 3", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)
    assert cam.vars["MX_A5"][1] == "Error", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Pick 2-4", cam.vars["MX_OK"]

    # Darkest while enabled clears the guard, writes S_BLEND, recomputes the
    # status and auto-returns to FT_MEXP (the helper checks the round trip).
    blend(3)
    assert cam.vars["MX_A4"][1] == "Darkest", cam.vars["MX_A4"]
    assert slot_read(SLOT_BLEND) == 3, hex(slot_read(SLOT_BLEND))
    assert cam.vars["MX_A5"][1] == "Captured 3", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]
    assert cam.shown[-1][1] == "FT_MEXP", cam.shown[-1]

    # No popup watcher is registered anymore (MX_Choice<k> is retired);
    # the jump row values are driven only by MX_Key/slot state.
    before = (cam.vars["MX_A4"][1], slot_read(SLOT_BLEND), len(cam.shown))
    assert "MX_Choice4" not in {n for _o, n, _f in cam.subs}

    # FT_MEBL's row keys are 1..4: 0 and 5 are ignored (no pick, no screen).
    for bad in (0, 5):
        fire(cam, "MB_Key", bad)
    assert (cam.vars["MX_A4"][1], slot_read(SLOT_BLEND), len(cam.shown)) == before

    # key 45 while a merge is busy (WAIT 5 or MERGING 2) must not open FT_MEBL.
    for busy in (5, 2, 6, 7):
        slot_write(SLOT_STATE, busy)
        refresh_status()
        shown = len(cam.shown)
        fire(cam, "MX_Key", 45)
        assert len(cam.shown) == shown, (busy, cam.shown[-2:])
    slot_write(SLOT_STATE, 1)
    refresh_status()

    # --- 8. Persisted \fpSup\MEXP.CFG ---------------------------------------
    # Leave the first camera enabled with Brightest, capture the exact bytes,
    # and boot a second camera on the same card image: the UI must come up On
    # with Brightest and the slot must be armed (state 1).
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    page(1)
    blend(2)  # Brightest
    enable(True)
    cfg = cam.written[CFG_PATH]
    assert cfg_of(cfg) == (1, 2), cfg

    cam2, seen2 = boot_cam({CFG_PATH: cfg})
    assert cam2.vars["MX_A1"][1] == "On", cam2.vars["MX_A1"]
    assert cam2.vars["MX_A4"][1] == "Brightest", cam2.vars["MX_A4"]
    assert cam2.vars["MX_Version"][1] == "v0.9.1", cam2.vars["MX_Version"]
    body2 = cam2.callsvc("find", HOOK_ID)
    assert body2, "second boot did not provide MHF2"
    slot2 = body2 + SLOT_OFF
    assert struct.unpack("<I", cam2.mu.mem_read(slot2 + SLOT_STATE, 4))[0] == 1, (
        "persisted On did not arm the slot"
    )
    # v0.9.1 stability: the boot thread must NOT run the camera setters; they
    # are applied on the UI thread when the page opens (mexp_open).
    assert 0xC0059260 not in seen2, "boot thread ran the camera setters"
    # A valid file is read, not rewritten: the card bytes stay identical.
    assert cam2.written.get(CFG_PATH, cfg) == cfg

    # A corrupt file falls back to the RAM defaults and is repaired.
    cam3, _ = boot_cam({CFG_PATH: b"junk"})
    assert cam3.vars["MX_A1"][1] == "Off", cam3.vars["MX_A1"]
    assert cam3.vars["MX_A4"][1] == "Average", cam3.vars["MX_A4"]
    assert cfg_of(cam3.written[CFG_PATH]) == (0, 1), cam3.written[CFG_PATH]

    # --- 8b. task_ok=0: Merge falls back to the legacy state-5 flow ---------
    cam4, _ = boot_cam(task_fail=True)
    body4 = cam4.callsvc("find", HOOK_ID)
    assert body4, "fallback boot did not provide MHF2"
    slot4 = body4 + SLOT_OFF
    assert struct.unpack("<I", cam4.mu.mem_read(slot4 + SLOT_TASK, 4))[0] == 0, (
        "a refused task create must leave slot 0xB8 empty"
    )
    keep_cam, keep_slot = cam, SLOT
    cam, SLOT = cam4, slot4
    start(["FP005001.JPG", "FP005002.JPG"])
    open_picker()
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 5, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 2
    # The numeric S_SEL_FP array is still published for the Play fallback.
    assert [slot_read(SLOT_SEL_FP + 4 * i) for i in range(2)] == [5001, 5002]
    assert ptr_cstr(SLOT_SEL_PATH) == r"\DCIM\110SIGMA\FP005001.JPG"
    assert ptr_cstr(SLOT_OUT_PATH) == r"\DCIM\110SIGMA\FP005002.JPG"
    assert cam.vars["MX_OK"][1] == "Play to merge", cam.vars["MX_OK"]

    # The Play fallback cannot address a 0000 tail, nor duplicate tails in
    # different folders: Merge refuses cleanly instead of arming state 5.
    reset()
    start(["FP000000.JPG", "SDIM9263.JPG"], folders=[110, 111])
    open_picker()
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 1, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 0
    assert cam.vars["MX_OK"][1] == "Playback unsupported", cam.vars["MX_OK"]

    reset()
    start(["FP009262.JPG", "SDIM9262.JPG"], folders=[110, 111])
    open_picker()
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 1, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 0
    assert cam.vars["MX_OK"][1] == "Playback unsupported", cam.vars["MX_OK"]
    cam, SLOT = keep_cam, keep_slot

    # --- 9. Phase-0 slot anchors: 0xB0 / 0xB4 / 0xB8 -----------------------
    # The install's whole-slot zero on boot is the only time these are empty:
    # sup_entry publishes after the pack install, and slot_config/slot_clear/
    # mexp_open re-publish on enable, reset and page open.  The sentinel proves
    # slot_zero_request() no longer clears the three words.

    def anchors():
        name = slot_read(SLOT_PROG_NAME)
        text = slot_read(SLOT_TEXT_PTR)
        task = slot_read(SLOT_TASK)
        assert name, "no MX_Prog name pointer in the slot"
        assert bytes(cam.mu.mem_read(name, 8)) == b"MX_Prog\0", hex(name)
        assert text and text & 3 == 0, hex(text)
        assert len(bytes(cam.mu.mem_read(text, 32))) == 32
        assert task == TK_ID, task

    def dirty():
        for off in (SLOT_PROG_NAME, SLOT_TEXT_PTR, SLOT_TASK):
            slot_write(off, 0xDEADBEEF)

    anchors()  # sup_entry published after installing the pack
    dirty()
    reset()  # slot_clear
    anchors()
    dirty()
    enable(True)  # slot_config (Off -> On)
    anchors()
    dirty()
    reset()  # slot_clear again
    anchors()
    dirty()
    row = cam.callsvc("page_row", 0)
    assert row, "no loader row registered"
    assert cam.cstr(cam.w(row + 4)) == "Multi Exposure", cam.cstr(cam.w(row + 4))
    open_fn, open_arg = cam.w(row + 24), cam.w(row + 28)
    assert open_fn, "the jump row has no open()"
    ret, _ = cam.call(open_fn & ~1, r0=open_arg, thumb=bool(open_fn & 1))
    assert ret == 0, ret  # mexp_open -> fpui_open returns SL_OK
    anchors()  # mexp_open re-published

    print(
        "mexp v0.9.1 pages: embedded pack (no Select All text), single-press "
        "On/Off (key 42, no popup), FT_MEPS newest four capture rows "
        "(row 5 retired, exact FP/SDIM 8-char stems, default selection on "
        "capture-window change, toggle persistence, duplicate tails across "
        'folders, "Capture N"/No frames anchors), guards, slot table, exact '
        "sel/out paths, Developing k/N, task flow (state 6, the task only "
        "writes S_T_PROG, footer bar MX_ProgW 0..300 relayed by the tick on "
        "done/error text, Reset 6 cancel / 7 refused, task_ok=0 -> "
        "state 5), lazy post-merge re-arm (first save after DONE -> Captured 1, "
        "bar back to 0), FT_MEBL blend picker (Add/Average/Brightest/Darkest, "
        "auto-return), Blend preserve, Reset only on page 2, hidden page-2 "
        "slots, persisted MEXP.CFG (create/read/write/fallback)"
    )


if __name__ == "__main__":
    main()
