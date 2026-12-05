#!/usr/bin/env python3
"""Offline check: the v0.2.2 fpSup row is one safe Multi Exposure jump.

The submenu itself is exercised by test_mexp_page.py under the fake v4 UI.
This test only proves the plain loader registers the jump row and that its
open() fails closed when the page pack is not installed (the plain test
harness has no GUI object).
"""

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
CARD = pathlib.Path("/tmp/opencode/card-ui")
sys.path.insert(0, str(FPSUP / "fpSup" / "loader-v4"))
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell" / "v3"))
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell"))

import test_v4
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

SL_ROW_JUMP = 1
SL_BADARG = -3


def main():
    loader = (CARD / "fpSup" / "LOADER.BIN").read_bytes()
    sup = (HERE / "out" / "MultiExposure_v0.2.2.BIN").read_bytes()
    page = (HERE / "out" / "MultiExposure_v0.2.2_UI.BIN").read_bytes()
    files = {
        "\\fpSup\\LOADER.BIN": loader,
        "\\fpSup\\MULTI.BIN": sup,
        "\\fpSup\\UI\\FPSUP.BIN": (CARD / "fpSup" / "UI" / "FPSUP.BIN").read_bytes(),
        "\\fpSup\\UI\\SUPMGR.BIN": (CARD / "fpSup" / "UI" / "SUPMGR.BIN").read_bytes(),
        "\\fpSup\\UI\\MultiExposure_v0.2.2.BIN": page,
    }
    dirs = {
        "\\fpSup": [
            ("LOADER.BIN", 0x20, len(loader)),
            ("MULTI.BIN", 0x20, len(sup)),
            ("UI", 0x10, 4096),
        ]
    }
    cam = test_v4.Camera(files, dirs)
    cam.boot()

    svc_bytes = 4 * len(test_v4.SVC_FIELDS)
    st = None
    for obj, _ in cam.registered:
        cand = obj - svc_bytes
        if cam.w(cand) == 7:
            st = cand
            break
    assert st is not None, cam.registered
    cam.svc = lambda: st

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
    openp = cam.w(rowp + 24)
    arg = cam.w(rowp + 28)
    print(f"row: kind={kind} open=0x{openp:08X} arg=0x{arg:08X}")
    assert kind == SL_ROW_JUMP
    assert openp

    ret, _ = cam.call(openp & ~1, r0=arg, thumb=bool(openp & 1))
    signed = ret - (1 << 32) if ret >= (1 << 31) else ret
    print(f"open without GUI: {signed}")
    assert signed == SL_BADARG, signed

    print("mexp callbacks: one jump row, open fails closed without the page")


if __name__ == "__main__":
    main()
