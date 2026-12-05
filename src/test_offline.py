#!/usr/bin/env python3
"""Offline check: the Multi Exposure sup loads under the real v4 loader.

    python3 test_offline.py

Needs the fpSup checkout at /tmp/opencode/fpSup and its out/ image.
It exercises the loader, the FSB4 header, the entry, and page_add; it does not
run the firmware menu setters.
"""

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
CARD = pathlib.Path("/tmp/opencode/card-ui")
sys.path.insert(0, str(FPSUP / "fpSup" / "loader-v4"))
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell" / "v3"))
sys.path.insert(0, str(FPSUP / "fpSup" / "fp_usb_shell"))

import struct
import test_v4


def main():
    loader = (CARD / "fpSup" / "LOADER.BIN").read_bytes()
    sup = (HERE / "out" / "MultiExposure_v0.2.2.BIN").read_bytes()
    files = {
        "\\fpSup\\LOADER.BIN": loader,
        "\\fpSup\\MULTI.BIN": sup,
        "\\fpSup\\UI\\FPSUP.BIN": (CARD / "fpSup" / "UI" / "FPSUP.BIN").read_bytes(),
        "\\fpSup\\UI\\SUPMGR.BIN": (CARD / "fpSup" / "UI" / "SUPMGR.BIN").read_bytes(),
        "\\fpSup\\UI\\MultiExposure_v0.2.2.BIN": (HERE / "out" / "MultiExposure_v0.2.2_UI.BIN").read_bytes(),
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

    # The UI-enabled core and the UI page register too; pick the cached svc.
    svc_bytes = 4 * len(test_v4.SVC_FIELDS)

    def cached_svc():
        for obj, _ in cam.registered:
            st = obj - svc_bytes
            if cam.w(st) == 7:
                return st
        raise AssertionError("no v7 svc")

    cam.svc = cached_svc

    print("LOAD.LOG:")
    for line in cam.loadlog():
        print(" ", line)
    print("svc version:", cam.w(cam.svc()))
    print("page_count:", cam.callsvc("page_count"))
    n = cam.callsvc("page_count")
    assert n >= 1, f"no page rows, got {n}"
    for i in range(n):
        rowp = cam.callsvc("page_row", r1=i)
        if not rowp:
            print(" row", i, "null")
            continue
        kind, nch = struct.unpack("<HH", cam.mu.mem_read(rowp, 4))
        titlep = cam.w(rowp + 4)
        title = bytes(cam.mu.mem_read(titlep, 32)).split(b"\0")[0].decode("latin1")
        valp = cam.w(rowp + 8)
        val = ""
        if valp:
            val = bytes(cam.mu.mem_read(valp, 32)).split(b"\0")[0].decode("latin1")
        getp = cam.w(rowp + 12)
        arg = cam.w(rowp + 28)
        got = None
        if getp:
            got, _ = cam.call(getp & ~1, r0=arg, thumb=bool(getp & 1))
        print(
            f" row {i}: kind={kind} choices={nch} title={title!r} value={val!r} get={got}"
        )


if __name__ == "__main__":
    main()
