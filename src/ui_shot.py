#!/usr/bin/env python3
"""Take a camera screenshot, auto-detecting the DCIM folder.

    python3 ui_shot.py menu

The stock tool hard-codes \\DCIM\\100SIGMA; this card uses 110SIGMA.  The
screenshot key does not move the UI.
"""

import pathlib
import re
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
SHELL = FPSUP / "fpSup" / "fp_usb_shell"
sys.path.insert(0, str(SHELL))

import putfile  # noqa: E402

FPSH = str(SHELL / "host" / "fpsh")
OUT = pathlib.Path("/tmp/fp_ui")
SHOT_WAIT = 2.5


def sh(*args, timeout=30):
    try:
        return subprocess.run(
            [FPSH, *args], capture_output=True, text=True, timeout=timeout, cwd=SHELL
        ).stdout.strip()
    except Exception as e:
        return f"<{type(e).__name__}>"


def dcim_dir():
    out = sh("dir", "\\DCIM")
    m = re.search(r"<DIR>\s+(\d+SIGMA)", out)
    return "\\DCIM\\" + m.group(1) if m else "\\DCIM\\100SIGMA"


def shots():
    d = dcim_dir()
    listing = sh("dir", d)
    return {
        int(m.group(2)): int(m.group(1))
        for m in re.finditer(r"(\d+)\s+SS__(\d{4})\.JPG", listing)
    }


def shot(tag="shot"):
    before = shots()
    sh("key", "CAPTUREON")
    sh("key", "CAPTUREOFF")
    for _ in range(10):
        time.sleep(SHOT_WAIT)
        new = {n: s for n, s in shots().items() if n not in before}
        if new:
            break
    else:
        raise SystemExit("no new screenshot appeared")
    n = max(new)
    time.sleep(0.5)
    size = shots()[n]
    OUT.mkdir(exist_ok=True)
    local = OUT / f"{time.strftime('%H%M%S')}-{tag}-SS{n:04d}.jpg"
    remote = f"{dcim_dir()}\\SS__{n:04d}.JPG"
    r = subprocess.run(
        [sys.executable, "-B", "getfile.py", remote, str(local), "--size", str(size)],
        cwd=SHELL,
        capture_output=True,
        text=True,
    )
    if not local.exists() or local.stat().st_size != size:
        raise SystemExit(f"getfile failed: {r.stdout[-300:]}{r.stderr[-300:]}")
    print(local)
    return local


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "shot"
    shot(tag)


if __name__ == "__main__":
    main()
