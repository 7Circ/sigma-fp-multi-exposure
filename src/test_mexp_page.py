#!/usr/bin/env python3
"""Offline test for the Multi Exposure v0.8.0 submenu under the fake v4 UI.

Boots the real loader with UI, the real FPSUP.BIN/SUPMGR.BIN, the combined
one-bin sup and the three-page FT_MEXP/FT_MEPS/FT_MEBL pack embedded in it.
Covers the multi-select picker (FP names from the count hook's ring, "*"
checkmarks, "N selected", OK toggles without leaving), the empty-picker MENU
anchor, the Blend jump row and its FT_MEBL picker (Add/Average/Brightest/
Darkest, MB_Key 1..4, auto-return), the Merge guard/slot writes (v0.8.0 slot
table), Developing k/N from merge_total, Reset, the hidden page-2 slots, and
the page-geometry/bindings regression.

Page 1 is Multi Exposure, Merge, Select, Blend, Status; page 2 is Reset only
(slot 1, key 42).  Select stays in physical slot 3 (the camera-verified
popup-free row) and Status lives in page-1 slot 5, so Merge is key 43, Select
is key 44 and Blend is key 45 (it opens FT_MEBL).  The blend picker's row keys
1..4 write S_BLEND and reopen FT_MEXP.  The test boots the real combined
one-bin sup: the C entry calls the in-place ARM install, which publishes MHF2
with the resident hook-body pointer.  The fake firmware maps the stock site
prologues so the install can patch them, and the slot is read at body + 0xDA0.

v0.8.0 packs the FT4S page data inside the same FSB4 file and installs it from
the loader block before falling back to fpui_read.  The fake loader map below
deliberately has NO UI file, so the page tests only pass when the embedded
install runs; the combined-layout assertions pin the pack offset/size and the
BSS block the loader publishes.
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
PAGE = HERE / "out" / "MultiExposure_v0.8.0_UI.BIN"
SUP_NAME = "MultiExposure_v0.8.0.BIN"
SUP_PATH = "\\fpSup\\" + SUP_NAME
PAGE_PATH = "\\fpSup\\UI\\" + SUP_NAME  # kept for the C's fallback; NOT in files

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
assert SLOT_OFF == 0xDA0, hex(SLOT_OFF)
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
SLOT_MSG = 0xBC
MSG_BYTES = 0xBC

# Pin the whole C slot table to spec section 1 (the hook duplicates it).
SPEC_SLOT = {
    "ME_SLOT_OFF": SLOT_OFF,
    "ME_SLOT_BYTES": 0x180,
    "ME_SLOT_WORDS": 0x60,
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
    "ME_SLOT_MSG": SLOT_MSG,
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

    # The loader's cached block is the whole file plus the C's 0x2000 BSS;
    # struct me_state starts right after the file.
    assert block_size == align_up(file_len + 0x2000, 64), (
        hex(block_size),
        hex(align_up(file_len + 0x2000, 64)),
    )
    state_off = align_up(file_len, 8)
    assert state_off >= pack_off + pack_size, (
        hex(state_off),
        hex(pack_off + pack_size),
    )
    assert name_off < pack_off, (hex(name_off), hex(pack_off))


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
    """Slots 3 and 4 are popup-free jump rows: no slot-4 popup item bindings,
    and both Jump properties are bound so the sup can drive the arrows."""
    refs = set(pack_page("FT_MEXP")["refs"].values())
    for part in "abc":
        assert f"MX_I4{part}" not in refs, (
            part,
            sorted(n for n in refs if n.startswith("MX_I4")),
        )
    # src/multiexp.c's refresh() posts V_JUMP = 1 for R_SELECT (slot 3) and
    # R_BLEND (slot 4); select_row() must bind both arrows.
    for k in (3, 4):
        assert f"MX_Jump{k}" in refs, (
            f"FT_MEXP does not bind MX_Jump{k}; Jump refs: "
            + repr(sorted(n for n in refs if "Jump" in n))
        )


def assert_variable_order():
    """The pack's variable table must match src/multiexp.c's V_ order."""
    data = PAGE.read_bytes()
    nvars, vars_off = struct.unpack_from("<II", data, 4 * 7)
    assert nvars == 157, nvars

    def name(i):
        no = struct.unpack_from("<I", data, vars_off + 12 * i + 4)[0]
        return data[no : data.index(b"\0", no)].decode("latin1")

    assert name(125) == "MX_TabWidth7", name(125)
    assert name(126) == "MS_Key", name(126)
    assert name(145) == "MB_Key", name(145)
    assert name(156) == "MB_A4", name(156)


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
    shows no "*" checkmark.
    """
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


def main():
    assert_combined_layout()
    assert_value_field("MX_A3")
    assert_value_field("MX_A4")
    assert_menu_return("FT_MEPS")
    assert_select_binding()
    assert_mexp_bindings()
    assert_variable_order()
    assert_blend_page()

    b = U.built()
    sup = (HERE / "out" / SUP_NAME).read_bytes()
    # No PAGE_PATH here: the embedded pack must install from the combined
    # block, and the fpui_read fallback finds nothing in this fake loader.
    files = {
        "\\fpSup\\LOADER.BIN": b["vbin"],
        U.UI_PATH: b["data"],
        U.SM_PATH: b["smdata"],
        SUP_PATH: sup,
    }
    ents = [
        ("LOADER.BIN", 0x20, len(b["vbin"])),
        ("UI", 0x10, 0),
        (SUP_NAME, 0x20, len(sup)),
    ]
    cam = U.Cam(files, {"\\fpSup": ents})

    # The combined sup's C entry calls the ARM install at block+0x4000.  Map
    # the stock site prologues and return from the firmware helpers before
    # booting so the install patches successfully in the fake firmware.
    cam.mu.mem_write(SITE_COUNT, struct.pack("<II", 0xE92D4170, 0xE24DD010))
    cam.mu.mem_write(SITE_MERGE, struct.pack("<II", 0xE59D1044, 0xE3510000))
    cam.mu.mem_write(
        SITE_FOPEN,
        struct.pack("<IIII", 0xE92D4070, 0xE1A04000, 0xE1A05001, 0xE1A06002),
    )

    seen = []

    def hook(mu, addr, size, data):
        if addr in SETTERS:
            seen.append(addr)
            mu.reg_write(UC_ARM_REG_R0, 0x12345678 if addr == 0xC0057AE8 else 0)
            mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))

    cam.mu.hook_add(T.UC_HOOK_CODE, hook)
    cam.boot()

    body = cam.callsvc("find", HOOK_ID)
    assert body, "combined sup did not provide MHF2"
    global SLOT
    SLOT = body + SLOT_OFF
    assert SLOT != 0

    for name in (
        "MX_Key",
        "MX_Choice1",
        "MX_Choice2",
        "MX_Choice3",
        "MX_Choice4",
        "MX_Choice5",
        "MS_Key",
    ):
        watcher(cam, name)

    def slot_write(off, value):
        cam.mu.mem_write(SLOT + off, struct.pack("<I", value))

    def slot_read(off):
        return struct.unpack("<I", cam.mu.mem_read(SLOT + off, 4))[0]

    def slot_bytes(off, n):
        return bytes(cam.mu.mem_read(SLOT + off, n))

    def set_ring(names):
        """Fill the count hook's ring: capture sequence i -> FP number."""
        for i, name in enumerate(names, 1):
            fp = int(re.search(r"(\d+)", name).group(1))
            slot_write(SLOT_RING + 4 * ((i - 1) & 7), fp)
        slot_write(SLOT_RING_COUNT, len(names))
        slot_write(SLOT_RING_HEAD, len(names) & 7)

    def page(p):
        want = "1 / 2" if p == 1 else "2 / 2"
        if cam.vars["MX_PageText"][1] != want:
            fire(cam, "MX_Key", 10 if p == 1 else 11)
        assert cam.vars["MX_PageText"][1] == want

    def enable(on=True):
        page(1)
        fire(cam, "MX_Choice1", 1 if on else 0)

    def reset():
        page(2)
        fire(cam, "MX_Key", 42)
        page(1)

    def capture(n):
        slot_write(SLOT_CAPTURE, n)

    def start(names):
        """Enable (slot_config clears the ring), then present the hook's ring
        entries and capture count exactly as saves would."""
        enable(True)
        set_ring(names)
        capture(len(names))

    def picker(rows):
        fire(cam, "MX_Key", 44)
        assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
        for r in rows:
            fire(cam, "MS_Key", r)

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
    assert cam.vars["MX_N1"][1] == "Multi Exposure", cam.vars["MX_N1"]
    assert cam.vars["MX_A1"][1] == "Off", cam.vars["MX_A1"]
    assert cam.vars["MX_Max1"][1] == 1
    assert cam.vars["MX_Default1"][1] == 0
    assert cam.vars["MX_PopH1"][1] == 162
    assert cam.vars["MX_Visible0"][1] == 0
    assert cam.vars["MX_Visible1"][1] == 1
    assert cam.vars["MX_Title"][1] == 1
    assert cam.vars["MX_Version"][1] == "v0.8.0", cam.vars["MX_Version"]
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
    assert cam.vars["MX_Choice4"][1] == 255
    blend(1)  # back to Average
    assert cam.vars["MX_A4"][1] == "Average"

    # Select is not a LIST row: a stray popup choice changes nothing.
    fire(cam, "MX_Choice3", 1)
    assert cam.vars["MX_A3"][1] == "None", cam.vars["MX_A3"]
    assert cam.vars["MX_Choice3"][1] == 255

    # Merge has no popup and Status is a status row: stray choices do nothing.
    fire(cam, "MX_Choice2", 1)
    assert cam.vars["MX_A2"][1] == " "
    assert cam.vars["MX_Choice2"][1] == 255
    fire(cam, "MX_Choice5", 1)
    assert cam.vars["MX_A5"][1] == "Idle", cam.vars["MX_A5"]
    assert cam.vars["MX_Choice5"][1] == 255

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

    # Key 44 opens the picker.  With nothing captured it keeps row 1 as a
    # blank focus/MENU anchor (otherwise the focused MENU action disappears),
    # hides rows 2..5, and shows "Pick frame".  MENU-return is the pack's
    # static controlAppState "Return" asserted by assert_menu_return().
    # Every open also writes MS_Focus = row 1: the variable persists from the
    # last picker session, and a hidden row there made MENU dead (camera).
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]
    assert cam.vars["MS_Visible1"][1] == 1, cam.vars["MS_Visible1"]
    assert cam.vars["MS_N1"][1] == " ", cam.vars["MS_N1"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    for k in range(2, 6):
        assert cam.vars[f"MS_Visible{k}"][1] == 0, (k, cam.vars[f"MS_Visible{k}"])
    assert cam.vars["MS_OK"][1] == "Pick frame", cam.vars["MS_OK"]

    # --- 1. Multi-select / checkmarks / no auto-return ----------------------
    start([f"FP00200{i}.JPG" for i in range(1, 5)])
    assert 0xC0059260 in seen and 0xC00595F0 in seen and 0xC005CF70 in seen
    assert slot_read(SLOT_MAGIC) == HOOK_ID, hex(slot_read(SLOT_MAGIC))
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 5)] == [
        "FP002001",
        "FP002002",
        "FP002003",
        "FP002004",
    ]
    assert cam.vars["MS_Visible5"][1] == 0
    assert cam.vars["MS_OK"][1] == "OK toggle, MENU back", cam.vars["MS_OK"]

    fire(cam, "MS_Key", 1)
    fire(cam, "MS_Key", 3)
    assert cam.vars["MS_A1"][1] == "*", cam.vars["MS_A1"]
    assert cam.vars["MS_A3"][1] == "*", cam.vars["MS_A3"]
    assert cam.vars["MS_A2"][1] == " ", cam.vars["MS_A2"]
    assert cam.vars["MS_A4"][1] == " ", cam.vars["MS_A4"]
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]
    assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]

    fire(cam, "MS_Key", 1)  # toggle row 1 off
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    fire(cam, "MS_Key", 1)  # and on again
    assert cam.vars["MX_A3"][1] == "2 selected", cam.vars["MX_A3"]

    # --- 1b. Max 4: six captures, toggle all, at most four selected --------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 7)])
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    assert [cam.vars[f"MS_N{k}"][1] for k in range(1, 6)] == [
        "FP002002",
        "FP002003",
        "FP002004",
        "FP002005",
        "FP002006",
    ]
    for r in range(1, 6):
        fire(cam, "MS_Key", r)
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    for r in range(1, 5):
        assert cam.vars[f"MS_A{r}"][1] == "*", (r, cam.vars[f"MS_A{r}"])
    assert cam.vars["MS_A5"][1] == " ", cam.vars["MS_A5"]
    fire(cam, "MS_Key", 3)  # toggle row 3 off: 3 selected
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    fire(cam, "MS_Key", 3)  # and on again: 4 selected
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]

    # --- 2. Merge guards and slot writes ------------------------------------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 6)])

    assert slot_read(SLOT_FRAMES) == 0, hex(slot_read(SLOT_FRAMES))

    # 1 selected Average -> Error, "Pick 2-4", slot stays armed.
    picker([1])
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 5", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)  # Merge, page-1 slot 2
    assert slot_read(SLOT_STATE) == 1, hex(slot_read(SLOT_STATE))
    assert cam.vars["MX_A5"][1] == "Error", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Pick 2-4", cam.vars["MX_OK"]

    # 5 toggles -> only 4 selected; Average arms 4 frames (no 5-frame error).
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 6)])
    picker([1, 2, 3, 4, 5])
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 5, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 4
    assert slot_read(SLOT_SEL_COUNT) == 4
    assert cam.vars["MX_A5"][1] == "Developing 0/4", cam.vars["MX_A5"]

    # 4 selected Add -> armed: the whole v0.8.0 request table.
    reset()
    page(1)
    blend(0)  # Add
    assert cam.vars["MX_A4"][1] == "Add"
    start([f"FP00200{i}.JPG" for i in range(1, 6)])
    picker([1, 2, 3, 4, 5])
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 5, hex(slot_read(SLOT_STATE))
    assert slot_read(SLOT_FRAMES) == 4
    assert slot_read(SLOT_BLEND) == 0
    assert slot_read(SLOT_SEL_COUNT) == 4
    fps = [slot_read(SLOT_SEL_FP + 4 * i) for i in range(4)]
    assert fps == [2001, 2002, 2003, 2004], fps
    assert slot_read(SLOT_SEL_FP + 16) == 0, hex(slot_read(SLOT_SEL_FP + 16))
    assert slot_read(SLOT_PB_PTR) == 0, hex(slot_read(SLOT_PB_PTR))
    assert slot_read(SLOT_MERGE) == 0
    assert slot_read(SLOT_ENTRY_DONE) == 0
    assert slot_read(SLOT_JUMPING) == 0
    assert slot_read(SLOT_CONSUMED) == 0
    assert slot_read(SLOT_CUR_IDX) == 0xFFFFFFFF
    assert not any(slot_bytes(SLOT_MSG, MSG_BYTES)), slot_bytes(SLOT_MSG, MSG_BYTES)
    assert cam.vars["MX_A5"][1] == "Developing 0/4", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Play to merge", cam.vars["MX_OK"]

    # --- 3. Hook progression: Developing k/N uses merge_total --------------
    reset()
    blend(1)  # back to Average
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    picker([1, 2, 3])
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 5
    assert slot_read(SLOT_FRAMES) == 3
    assert cam.vars["MX_A5"][1] == "Developing 0/3", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Play to merge", cam.vars["MX_OK"]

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

    # The hook stores the numeric output number in S_FILENO (slot offset 0x34):
    # 7 names \DCIM\110SIGMA\FP000007.JPG.  The C UI formats the six zero-padded
    # digits itself from the value, not from ASCII bytes in the word.
    slot_write(SLOT_FILENO, 7)
    slot_write(SLOT_STATE, 3)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP000007.JPG", cam.vars["MX_OK"]

    # The result is persistent: paging, a Blend change and the picker all run
    # refresh()/status_from_capture() while the hook still says DONE (3).
    page(2)
    assert cam.vars["MX_OK"][1] == "Saved FP000007.JPG", cam.vars["MX_OK"]
    page(1)
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP000007.JPG", cam.vars["MX_OK"]

    blend(0)  # Average -> Add: status_from_capture early-outs
    assert cam.vars["MX_A4"][1] == "Add"
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP000007.JPG", cam.vars["MX_OK"]
    blend(1)  # back to Average
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]

    fire(cam, "MX_Key", 44)  # picker opens; its refresh keeps the message
    assert cam.shown[-1] == (cam.shown[-1][0], "FT_MEPS"), cam.shown[-1]
    assert cam.vars["MX_OK"][1] == "Saved FP000007.JPG", cam.vars["MX_OK"]
    refresh_status()  # the close path: another full refresh cycle
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP000007.JPG", cam.vars["MX_OK"]

    # Reset keeps the old behaviour: Idle plus the generic page hint.
    reset()
    assert cam.vars["MX_A5"][1] == "Idle", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == hint, cam.vars["MX_OK"]

    # A new Merge replaces the message with Developing k/N; the next hook DONE
    # shows the newly saved name, not the previous one.
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    picker([1, 2, 3])
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert cam.vars["MX_A5"][1] == "Developing 0/3", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Play to merge", cam.vars["MX_OK"]
    slot_write(SLOT_MERGE, 3)
    slot_write(SLOT_FILENO, 12)
    slot_write(SLOT_STATE, 3)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP000012.JPG", cam.vars["MX_OK"]

    # A six-digit number fills every digit; the format is still exact.
    slot_write(SLOT_FILENO, 123456)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved FP123456.JPG", cam.vars["MX_OK"]

    # Past six digits the value clamps rather than spilling into ".JPG".
    slot_write(SLOT_FILENO, 1234567)
    refresh_status()
    assert cam.vars["MX_OK"][1] == "Saved FP999999.JPG", cam.vars["MX_OK"]

    # No published number: "Merged" stays, the footer says just "Saved".
    slot_write(SLOT_FILENO, 0)
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Merged", cam.vars["MX_A5"]
    assert cam.vars["MX_OK"][1] == "Saved", cam.vars["MX_OK"]

    # --- 4. Blend keeps the captured frames and the selection ---------------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    picker([1, 2, 3])
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]

    page(1)
    blend(0)  # Average -> Add: selection preserved
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    blend(1)  # Add -> Average
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]

    # Drop to one selection: the status proves the capture count survived the
    # Blend change (a cleared count would read Armed, not Captured 3).
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    fire(cam, "MS_Key", 2)
    fire(cam, "MS_Key", 3)
    assert cam.vars["MX_A3"][1] == "1 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Captured 3", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    fire(cam, "MS_Key", 2)
    fire(cam, "MS_Key", 3)
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]

    # Grow the selection to four with Add; the fifth toggle is ignored, and
    # Average accepts the four-frame selection.
    page(1)
    blend(0)  # Average -> Add
    assert cam.vars["MX_A3"][1] == "3 selected", cam.vars["MX_A3"]
    set_ring([f"FP00200{i}.JPG" for i in range(1, 6)])
    capture(5)
    picker([4, 5])
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]
    blend(1)  # Add -> Average
    assert cam.vars["MX_A3"][1] == "4 selected", cam.vars["MX_A3"]
    refresh_status()
    assert cam.vars["MX_A5"][1] == "Ready", cam.vars["MX_A5"]
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 5
    assert slot_read(SLOT_FRAMES) == 4
    assert cam.vars["MX_A5"][1] == "Developing 0/4", cam.vars["MX_A5"]

    # --- 5. Count-hook ring still empty ------------------------------------
    reset()
    start([])  # enable clears the ring; nothing recorded yet
    capture(2)
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    assert cam.vars["MS_N1"][1] == "Capture 1", cam.vars["MS_N1"]
    assert cam.vars["MS_N2"][1] == "Capture 2", cam.vars["MS_N2"]
    fire(cam, "MS_Key", 1)  # no FP number: ignored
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
    picker([1, 2, 3])
    refresh_status()
    fire(cam, "MX_Key", 43)
    assert slot_read(SLOT_STATE) == 5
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
    fire(cam, "MX_Key", 44)
    assert cam.vars["MS_Focus"][1] == 3451, cam.vars["MS_Focus"]
    assert cam.vars["MS_Visible1"][1] == 1, cam.vars["MS_Visible1"]
    assert cam.vars["MS_N1"][1] == " ", cam.vars["MS_N1"]
    assert cam.vars["MS_A1"][1] == " ", cam.vars["MS_A1"]
    for k in range(2, 6):
        assert cam.vars[f"MS_Visible{k}"][1] == 0
    assert cam.vars["MS_OK"][1] == "Pick frame"

    # Zero ring at Merge: the picker says "Capture N" (case 5) and Merge
    # refuses with "No numbers" before any slot arm.

    # --- 7. Blend page: auto-return, status, invalid and busy keys ----------
    reset()
    start([f"FP00200{i}.JPG" for i in range(1, 4)])
    picker([1])  # one frame: Merge refuses with "Pick 2-4"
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

    # The old slot-4 popup watcher is inert for the jump row.
    before = (cam.vars["MX_A4"][1], slot_read(SLOT_BLEND), len(cam.shown))
    fire(cam, "MX_Choice4", 2)
    assert (cam.vars["MX_A4"][1], slot_read(SLOT_BLEND), len(cam.shown)) == before

    # FT_MEBL's row keys are 1..4: 0 and 5 are ignored (no pick, no screen).
    for bad in (0, 5):
        fire(cam, "MB_Key", bad)
    assert (cam.vars["MX_A4"][1], slot_read(SLOT_BLEND), len(cam.shown)) == before

    # key 45 while a merge is busy (WAIT 5 or MERGING 2) must not open FT_MEBL.
    for busy in (5, 2):
        slot_write(SLOT_STATE, busy)
        refresh_status()
        shown = len(cam.shown)
        fire(cam, "MX_Key", 45)
        assert len(cam.shown) == shown, (busy, cam.shown[-2:])
    slot_write(SLOT_STATE, 1)
    refresh_status()

    print(
        "mexp v0.8.0 pages: embedded pack, FT_MEPS multiselect from ring "
        "(FP names/*/N selected/"
        "no return, MS_A bindings), empty-picker MENU anchor, guards, slot "
        "table, Developing k/N, FT_MEBL blend picker (Add/Average/Brightest/"
        "Darkest, auto-return), Blend preserve, Reset only on page 2, hidden "
        "page-2 slots"
    )


if __name__ == "__main__":
    main()
