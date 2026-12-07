#!/usr/bin/env python3
"""Catch load-time alignment faults before they reach the camera.

The v0.2.0 freeze was a `str.w` to a 2-byte-aligned field in `sup_entry`.
The loader only maps `.text`; a nonempty `.rodata`/`.data` section would also
be a silent crash.  This test compiles the sup with the real build flags and
checks both.

v0.8.1 compiles against the generated out/mexp_build.h so the embedded-pack
helper is part of the checked .text (not the 0/0 default).  When the header is
missing the test writes the equivalent fallback header to a temp dir, so the
same code path is still compiled.  A second pass adds -DMEXP_UI_ONLY to check
the UI-only build too.
"""

import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
sys.path.insert(0, str(FPSUP / "fpSup" / "loader-v4"))

import build_v4  # noqa: E402

BUILD_H = HERE / "out" / "mexp_build.h"
FALLBACK_HEADER = (
    "/* test_alignment fallback: build.py has not run yet. */\n"
    "#ifndef MEXP_BUILD_H\n"
    "#define MEXP_BUILD_H\n"
    "#define ME_UI_PACK_OFF 0x4F00u\n"
    "#define ME_UI_PACK_SIZE 0x362F4u\n"
    "#endif\n"
)

WORD_ACCESS = re.compile(
    r"\b(str|ldr)(\.w)?\s+[^,]+, \[(?:r\d+|sp|pc), #(0x[0-9a-f]+|\d+)\]"
)


def check(obj, name):
    """One object: .text-only and no unaligned word str/ldr."""
    sections = subprocess.run(
        ["llvm-readelf", "-S", str(obj)], capture_output=True, text=True
    ).stdout
    bad_sections = []
    for line in sections.splitlines():
        m = re.match(r"\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s+([0-9a-f]+)", line)
        if not m:
            continue
        sec, kind, size = m.group(1), m.group(2), int(m.group(3), 16)
        if sec in (".rodata", ".data", ".bss") and kind != "NOBITS" and size:
            bad_sections.append((sec, size))
    if bad_sections:
        raise SystemExit(f"{name}: non-.text data would not be loaded: {bad_sections}")

    dis = subprocess.run(
        ["llvm-objdump", "-d", "--no-show-raw-insn", str(obj)],
        capture_output=True,
        text=True,
    ).stdout
    bad = []
    for line in dis.splitlines():
        m = WORD_ACCESS.search(line)
        if not m:
            continue
        imm = int(m.group(3), 0)
        if imm & 3:
            bad.append(line.strip())
    if bad:
        print(f"{name}: misaligned word accesses:")
        for line in bad:
            print(" ", line)
        raise SystemExit(f"{name}: {len(bad)} unaligned word access(es)")


def compile_sup(tmp, tag, extra, include_dir):
    obj = pathlib.Path(tmp) / f"multiexp-{tag}.o"
    cmd = [
        "clang",
        *build_v4.CFLAGS,
        *build_v4.V3.cdefs(),
        *extra,
        "-c",
        "-I",
        str(build_v4.HERE),
        "-I",
        str(build_v4.FPSUP_UI),
        "-I",
        str(include_dir),
        str(HERE / "src" / "multiexp.c"),
        "-o",
        str(obj),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.stderr.write(r.stderr)
        raise SystemExit(f"{tag}: compile failed")
    return obj


def main():
    with tempfile.TemporaryDirectory(prefix="me-align-") as tmp:
        if BUILD_H.exists():
            include_dir = BUILD_H.parent
        else:
            include_dir = pathlib.Path(tmp) / "inc"
            include_dir.mkdir()
            (include_dir / "mexp_build.h").write_text(FALLBACK_HEADER)

        obj = compile_sup(tmp, "embed", [], include_dir)
        check(obj, "multiexp")

        ui_obj = compile_sup(tmp, "ui-only", ["-DMEXP_UI_ONLY"], include_dir)
        check(ui_obj, "multiexp -DMEXP_UI_ONLY")

        print(
            "multiexp: .text-only, no unaligned word str/ldr "
            "(embedded header, UI-only build)"
        )


if __name__ == "__main__":
    main()
