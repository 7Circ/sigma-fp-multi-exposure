#!/usr/bin/env python3
"""Offline checks for rawblend.py.

    python3 test_rawblend.py          # fast pack/blend checks
    python3 test_rawblend.py --dng    # also round-trip a real fp DNG

The DNG round-trip needs /tmp/fp_ui/FP006431.DNG from the camera card.
"""

import argparse
import pathlib
import sys
import tempfile

import numpy as np
import tifffile

import rawblend

REFERENCE = pathlib.Path("/tmp/fp_ui/FP006431.DNG")


def test_pack():
    rng = np.random.default_rng(1)
    values = rng.integers(0, 16384, size=4000, dtype=np.uint16)
    packed = rawblend.pack14(values)
    assert len(packed) == (len(values) // 4) * 7
    back = rawblend.unpack14(packed, len(values))
    assert np.array_equal(values, back), "pack14/unpack14 round-trip failed"
    print("pack14/unpack14: ok")


def test_blend():
    a = np.array([[1000, 1024, 16383]], dtype=np.uint16)
    b = np.array([[1100, 1024, 16383]], dtype=np.uint16)
    c = np.array([[1200, 1024, 16383]], dtype=np.uint16)

    add = rawblend.blend([a, b], "add", 1024, 16383)
    assert add[0, 0] == 1076, add[0, 0]
    assert add[0, 1] == 1024, add[0, 1]
    assert add[0, 2] == 16383, add[0, 2]

    add3 = rawblend.blend([a, b, c], "add", 1024, 16383)
    assert add3[0, 0] == 1252, add3[0, 0]

    avg = rawblend.blend([a, b], "average")
    assert avg[0, 0] == 1050, avg[0, 0]
    avg3 = rawblend.blend([a, b, c], "average")
    assert avg3[0, 0] == 1100, avg3[0, 0]

    brightest = rawblend.blend([a, b], "brightest")
    assert brightest[0, 0] == 1100, brightest[0, 0]
    brightest3 = rawblend.blend([a, b, c], "brightest")
    assert brightest3[0, 0] == 1200, brightest3[0, 0]

    print("blend add/average/brightest (2 and 3 frames): ok")


def test_dng():
    if not REFERENCE.exists():
        print(f"skip DNG round-trip: {REFERENCE} missing", file=sys.stderr)
        return

    meta = rawblend.dng_meta(REFERENCE)
    assert meta["black"] == 1024, meta["black"]
    assert meta["white"] == 16383, meta["white"]
    assert any(t[0] == 50721 for t in meta["ifd0"]), "ColorMatrix1 missing"
    assert any(t[0] == 51009 for t in meta["raw"]), "OpcodeList2 missing"
    assert any(t[0] == 51022 for t in meta["raw"]), "OpcodeList3 missing"

    frame = rawblend.dng_raw(REFERENCE)
    composite = rawblend.blend([frame], "average", meta["black"], meta["white"])

    with tempfile.TemporaryDirectory(prefix="rawblend-") as td:
        out = pathlib.Path(td) / "roundtrip.DNG"
        rawblend.write_dng(out, composite, meta, None)
        assert out.exists() and out.stat().st_size > 40_000_000

        with tifffile.TiffFile(out) as tf:
            raw = rawblend.find_raw_page(tf)
            assert raw is not None, "no raw page in output"
            assert raw.shape == composite.shape, (raw.shape, composite.shape)
            assert raw.dtype == np.uint16
            assert int(raw.compression) == 1, raw.compression
            assert int(raw.photometric) == 32803, raw.photometric
            assert raw.tags[33422].value == b"\x00\x01\x01\x02"
            assert raw.tags[50717].value == meta["white"]
            assert len(raw.tags[51009].value) == 2700
            assert len(raw.tags[51022].value) == 184
            assert 50721 in tf.pages[0].tags, "ColorMatrix1 not in IFD0"
            assert np.array_equal(raw.asarray(), composite), "raw data changed"

    print(f"DNG round-trip: ok ({composite.shape[1]}x{composite.shape[0]})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--dng",
        action="store_true",
        help=f"also round-trip {REFERENCE} (writes ~50 MB to a temp dir)",
    )
    a = ap.parse_args()

    test_pack()
    test_blend()
    if a.dng:
        test_dng()


if __name__ == "__main__":
    main()
