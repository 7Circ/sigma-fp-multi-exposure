#!/usr/bin/env python3
"""Offline test for the Multi Exposure submenu page under the fake v4 UI.

Boots the real loader with UI, the real FPSUP.BIN/SUPMGR.BIN, the built sup and
its FT_MEXP page pack.  Checks that the page installs, the first refresh fills
the rows, paging works, and the LIST choices update the page variables.
"""

import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "loader-v4"))
sys.path.insert(0, str(FPSUP / "fpSup" / "uishare" / "tab"))

import build_v4 as B  # noqa: E402
import test_ft6 as F6  # noqa: E402
import test_ui_v4 as U  # noqa: E402
import test_v4 as T  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0  # noqa: E402

SUP = HERE / "out" / "MultiExposure_v0.2.3.BIN"
PAGE = HERE / "out" / "MultiExposure_v0.2.3_UI.BIN"
HOOK = HERE / "out" / "MultiExposureHook_v0.2.3.BIN"
SUP_NAME = "MultiExposure_v0.2.3.BIN"
HOOK_NAME = "MultiExposureHook_v0.2.3.BIN"
SUP_PATH = "\\fpSup\\" + SUP_NAME
HOOK_PATH = "\\fpSup\\" + HOOK_NAME
PAGE_PATH = "\\fpSup\\UI\\" + SUP_NAME

SETTERS = {
    0xC0057AE8,  # get object
    0xC0059260,  # HDR
    0xC00595F0,  # AE bracket support
    0xC005CF70,  # fill light
}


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
    b = U.built()
    files = {
        "\\fpSup\\LOADER.BIN": b["vbin"],
        U.UI_PATH: b["data"],
        U.SM_PATH: b["smdata"],
        SUP_PATH: SUP.read_bytes(),
        HOOK_PATH: HOOK.read_bytes(),
        PAGE_PATH: PAGE.read_bytes(),
    }
    ents = [
        ("LOADER.BIN", 0x20, len(b["vbin"])),
        ("UI", 0x10, 0),
        (SUP_NAME, 0x20, SUP.stat().st_size),
        (HOOK_NAME, 0x20, HOOK.stat().st_size),
    ]
    cam = U.Cam(files, {"\\fpSup": ents})
    cam.mu.mem_map(0x56FFF000, 0x1000)
    cam.boot()

    for name in (
        "MX_Key",
        "MX_Choice1",
        "MX_Choice2",
        "MX_Choice3",
        "MX_Choice4",
        "MX_Choice5",
    ):
        watcher(cam, name)

    pid = cam.page_id("FT_MEXP")
    assert pid, pid
    assert cam.vars["MX_N1"][1] == "Multi Exposure", cam.vars["MX_N1"]
    assert cam.vars["MX_A1"][1] == "Off", cam.vars["MX_A1"]
    assert cam.vars["MX_Max1"][1] == 1
    assert cam.vars["MX_Default1"][1] == 0
    assert cam.vars["MX_PopH1"][1] == 162
    assert cam.vars["MX_Visible0"][1] == 0
    assert cam.vars["MX_Visible1"][1] == 1
    assert cam.vars["MX_Title"][1] == 1
    assert cam.vars["MX_PageText"][1] == "1 / 2"
    assert cam.vars["MX_TabVisible1"][1] == 1
    assert cam.vars["MX_TabVisible2"][1] == 1
    assert cam.vars["MX_TabVisible3"][1] == 0

    assert cam.vars["MX_N2"][1] == "Frames"
    assert cam.vars["MX_A2"][1] == "3"
    assert cam.vars["MX_Max2"][1] == 2
    assert cam.vars["MX_Default2"][1] == 1
    assert cam.vars["MX_PopH2"][1] == 243
    assert cam.vars["MX_I2a"][1] == "2"
    assert cam.vars["MX_I2b"][1] == "3"
    assert cam.vars["MX_I2c"][1] == "4"

    assert cam.vars["MX_N3"][1] == "Format"
    assert cam.vars["MX_A3"][1] == "JPEG"
    assert cam.vars["MX_N4"][1] == "Blend"
    assert cam.vars["MX_A4"][1] == "Average"
    assert cam.vars["MX_N5"][1] == "Preview"
    assert cam.vars["MX_A5"][1] == "On"

    # A LIST choice on page 0: slot 2 is Frames; 4 frames is choice 2.
    fire(cam, "MX_Choice2", 2)
    assert cam.vars["MX_A2"][1] == "4"
    assert cam.vars["MX_Default2"][1] == 2
    assert cam.vars["MX_Choice2"][1] == 255

    fire(cam, "MX_Choice3", 1)  # Format -> DNG
    assert cam.vars["MX_A3"][1] == "DNG"
    fire(cam, "MX_Choice4", 2)  # Blend -> Brightest
    assert cam.vars["MX_A4"][1] == "Brightest"
    fire(cam, "MX_Choice5", 0)  # Preview -> Off
    assert cam.vars["MX_A5"][1] == "Off"

    # Page 2: Reset and Status.
    fire(cam, "MX_Key", 11)
    assert cam.vars["MX_PageText"][1] == "2 / 2"
    assert cam.vars["MX_N1"][1] == "Reset"
    assert cam.vars["MX_Visible1"][1] == 1
    assert cam.vars["MX_N2"][1] == "Status"
    assert cam.vars["MX_A2"][1] == "Idle"
    assert cam.vars["MX_Visible3"][1] == 0

    # Back to page 1.
    fire(cam, "MX_Key", 10)
    assert cam.vars["MX_PageText"][1] == "1 / 2"
    assert cam.vars["MX_N1"][1] == "Multi Exposure"

    # The fpSup page has one JUMP row; its open() should reach the page.
    n = cam.callsvc("page_count")
    rows = []
    for i in range(n):
        rowp = cam.callsvc("page_row", r1=i)
        titlep = cam.w(rowp + 4)
        title = bytes(cam.mu.mem_read(titlep, 64)).split(b"\0")[0].decode("latin1")
        if title == "Multi Exposure":
            rows.append(rowp)
    assert len(rows) == 1, rows
    rowp = rows[0]
    kind = cam.mu.mem_read(rowp, 2)[0] | (cam.mu.mem_read(rowp + 1, 1)[0] << 8)
    assert kind == 1, kind
    openp = cam.w(rowp + 24)
    arg = cam.w(rowp + 28)
    ret, _ = cam.call(openp & ~1, r0=arg, thumb=bool(openp & 1))
    assert ret == 0, ret

    # The toggle's apply_camera path with the firmware setters stubbed.
    seen = []

    def hook(mu, addr, size, data):
        if addr in SETTERS:
            seen.append(addr)
            mu.reg_write(UC_ARM_REG_R0, 0x12345678 if addr == 0xC0057AE8 else 0)
            mu.reg_write(UC_ARM_REG_PC, mu.reg_read(UC_ARM_REG_LR))

    cam.mu.hook_add(T.UC_HOOK_CODE, hook)

    # The real hook sup should have patched the worker and published MHK1.
    site = struct.unpack("<II", cam.mu.mem_read(0xC037D8F0, 8))
    assert site[0] == 0xE51FF004, [hex(x) for x in site]
    assert site[1] != 0, site
    assert cam.callsvc("find", 0x314B484D) == site[1], (
        site,
        cam.callsvc("find", 0x314B484D),
    )

    fire(cam, "MX_Choice1", 1)  # Multi Exposure On
    assert cam.vars["MX_A1"][1] == "On"
    assert 0xC0059260 in seen and 0xC00595F0 in seen and 0xC005CF70 in seen

    slot = struct.unpack("<6I", cam.mu.mem_read(0x56FFF000, 24))
    assert slot[0] == 0x444C4246, [hex(x) for x in slot]
    assert slot[1] == 0, slot
    assert slot[2] == 0x57000000, [hex(x) for x in slot]
    assert slot[3] == 2, slot  # Blend was set to Brightest
    assert slot[4] == 6064 * 4042 * 2, slot
    assert slot[5] == 4, slot  # Frames was set to 4

    # The hook count drives Status.
    cam.mu.mem_write(0x56FFF004, struct.pack("<I", 2))
    fire(cam, "MX_Key", 11)
    assert cam.vars["MX_A2"][1] == "Captured 2/4", cam.vars["MX_A2"]
    cam.mu.mem_write(0x56FFF004, struct.pack("<I", 4))
    fire(cam, "MX_Key", 10)
    fire(cam, "MX_Key", 11)
    assert cam.vars["MX_A2"][1] == "Ready", cam.vars["MX_A2"]

    print(
        "mexp page: install, first refresh, paging, list choices, jump row, toggle, slot/status"
    )


if __name__ == "__main__":
    main()
