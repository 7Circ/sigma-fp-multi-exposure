#!/usr/bin/env python3
"""Blend the 14-bit raw frames inside SIGMA fp DNGs.

    python3 rawblend.py --blend average --out MEXP_RAW.bin A.DNG B.DNG
    python3 rawblend.py --blend brightest --preview MEXP.jpg A.DNG B.DNG
    python3 rawblend.py --blend add --dng MEXP.DNG A.DNG B.DNG

The fp still DNG stores a 6064x4042 14-bit CFA frame as packed MSB-first
pixels, four pixels in seven bytes.  This tool decodes that frame, blends the
pixels, and writes the packed result.  It is the host-side proof of the same
operation the camera-side sup will perform.

With ``--dng`` it also writes a complete uncompressed DNG composite.  The
source DNG supplies the CFA pattern, black/white levels, crop, colour
matrices, and the GainMap/WarpRectilinear opcodes; the blended plane is
written as 16-bit CFA data.  The preview is blended from the source JPEG
previews and embedded in the usual thumbnail/large-preview SubIFDs.

The Add blend subtracts the black level from each input and adds it back
once, so the composite keeps a single black offset instead of N copies.
Average is an equal-weight mean across all inputs.
"""

import argparse
import pathlib
import sys

import numpy as np

try:
    import tifffile
    from PIL import Image, ImageChops
except ImportError:
    sys.exit("needs tifffile, numpy and Pillow")


# Tags copied from the source DNG.  Values are read while the file is open
# and stored as plain tuples/bytes so tifffile does not touch a closed file.
DNG_IFD0_TAGS = (
    271,  # Make
    272,  # Model
    306,  # DateTime
    315,  # Artist
    33432,  # Copyright
    50706,  # DNGVersion
    50707,  # DNGBackwardVersion
    50708,  # UniqueCameraModel
    50721,  # ColorMatrix1
    50722,  # ColorMatrix2
    50728,  # AsShotNeutral
    50730,  # BaselineExposure
    50731,  # BaselineNoise
    50732,  # BaselineSharpness
    50735,  # CameraSerialNumber
    50736,  # LensInfo
    50740,  # DNGPrivateData
    50741,  # MakerNoteSafety
    50778,  # CalibrationIlluminant1
    50779,  # CalibrationIlluminant2
    50781,  # RawDataUniqueID
    50937,  # ProfileHueSatMapDims
    50938,  # ProfileHueSatMapData1
    50939,  # ProfileHueSatMapData2
    50940,  # ProfileToneCurve
    50941,  # ProfileEmbedPolicy
    50970,  # PreviewColorSpace
)

DNG_RAW_TAGS = (
    33421,  # CFARepeatPatternDim
    33422,  # CFAPattern
    50711,  # CFALayout
    50713,  # BlackLevelRepeatDim
    50714,  # BlackLevel
    50717,  # WhiteLevel
    50719,  # DefaultCropOrigin
    50720,  # DefaultCropSize
    50829,  # ActiveArea
    51009,  # OpcodeList2 (GainMap)
    51022,  # OpcodeList3 (WarpRectilinear)
    51041,  # NoiseProfile
)


def find_raw_page(tf):
    for series in tf.series:
        page = series.pages[0]
        if (
            page.dtype == np.uint16
            and len(page.shape) == 2
            and page.shape[0] > 1000
            and page.shape[1] > 1000
        ):
            return page
    return None


def dng_raw(path):
    with tifffile.TiffFile(path) as tf:
        page = find_raw_page(tf)
        if page is None:
            raise SystemExit(f"{path}: no full-resolution 16-bit raw page")
        return page.asarray()


def dng_preview(path):
    with tifffile.TiffFile(path) as tf:
        for series in tf.series:
            page = series.pages[0]
            if (
                page.dtype == np.uint8
                and len(page.shape) == 3
                and page.shape[2] == 3
                and page.shape[0] > 1000
            ):
                return Image.fromarray(page.asarray())
    return None


def _tag_value(tag):
    value = tag.value
    if isinstance(value, np.ndarray):
        return value.copy()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, list):
        return tuple(value)
    return value


def dng_meta(path):
    """Return the DNG tags and level metadata needed to rebuild the file."""
    with tifffile.TiffFile(path) as tf:
        ifd0 = tf.pages[0]
        raw = find_raw_page(tf)
        if raw is None:
            raise SystemExit(f"{path}: no full-resolution 16-bit raw page")

        def extratags(page, codes):
            out = []
            for code in codes:
                tag = page.tags.get(code)
                if tag is not None:
                    out.append(
                        (code, int(tag.dtype), tag.count, _tag_value(tag), False)
                    )
            return out

        black = 0
        tag = raw.tags.get(50714)
        if tag is not None:
            value = tag.value
            if len(value) >= 2 and value[1]:
                black = int(round(value[0] / value[1]))

        white = 16383
        tag = raw.tags.get(50717)
        if tag is not None:
            white = int(tag.value)

        return {
            "ifd0": extratags(ifd0, DNG_IFD0_TAGS),
            "raw": extratags(raw, DNG_RAW_TAGS),
            "black": black,
            "white": white,
        }


def unpack14(data, count=None):
    """Unpack four 14-bit MSB-first pixels per seven bytes."""
    b = np.frombuffer(data, dtype=np.uint8)
    if len(b) % 7:
        raise ValueError(f"packed length {len(b)} is not a multiple of 7")
    g = b.reshape(-1, 7).astype(np.uint16)
    out = np.empty((g.shape[0], 4), dtype=np.uint16)
    out[:, 0] = (g[:, 0] << 6) | (g[:, 1] >> 2)
    out[:, 1] = ((g[:, 1] & 3) << 12) | (g[:, 2] << 4) | (g[:, 3] >> 4)
    out[:, 2] = ((g[:, 3] & 0x0F) << 10) | (g[:, 4] << 2) | (g[:, 5] >> 6)
    out[:, 3] = ((g[:, 5] & 0x3F) << 8) | g[:, 6]
    out = out.reshape(-1)
    return out if count is None else out[:count]


def pack14(values):
    """Pack 14-bit values as four MSB-first pixels per seven bytes."""
    v = np.asarray(values, dtype=np.uint16).reshape(-1, 4)
    b = np.empty((v.shape[0], 7), dtype=np.uint8)
    b[:, 0] = v[:, 0] >> 6
    b[:, 1] = ((v[:, 0] & 0x3F) << 2) | (v[:, 1] >> 12)
    b[:, 2] = (v[:, 1] >> 4) & 0xFF
    b[:, 3] = ((v[:, 1] & 0x0F) << 4) | (v[:, 2] >> 10)
    b[:, 4] = (v[:, 2] >> 2) & 0xFF
    b[:, 5] = ((v[:, 2] & 3) << 6) | (v[:, 3] >> 8)
    b[:, 6] = v[:, 3] & 0xFF
    return b.tobytes()


def blend(frames, mode, black=0, white=16383):
    """Blend equal-sized uint16 frames.

    Add keeps one black offset for the whole stack.  Average is an
    equal-weight mean across all frames, not a pairwise average.
    """
    if not frames:
        raise ValueError("no frames")

    if mode == "add":
        out = frames[0].astype(np.int32)
        for frame in frames[1:]:
            out += frame.astype(np.int32) - int(black)
        return np.clip(out, 0, white).astype(np.uint16)

    if mode == "average":
        total = frames[0].astype(np.uint32)
        for frame in frames[1:]:
            total += frame
        return (total // len(frames)).astype(np.uint16)

    if mode == "brightest":
        out = frames[0]
        for frame in frames[1:]:
            out = np.maximum(out, frame)
        return out

    raise ValueError(mode)


def preview(frames, mode):
    imgs = [im for im in (dng_preview(p) for p in frames) if im is not None]
    if not imgs:
        return None
    size = imgs[0].size
    imgs = [im if im.size == size else im.resize(size, Image.LANCZOS) for im in imgs]
    out = imgs[0]
    for im in imgs[1:]:
        if mode == "add":
            out = ImageChops.add(out, im)
        elif mode == "average":
            out = Image.blend(out, im, 0.5)
        else:
            out = ImageChops.lighter(out, im)
    return out


def write_dng(path, composite, meta, preview_img):
    """Write an uncompressed CFA DNG with the source's DNG metadata."""
    path.parent.mkdir(parents=True, exist_ok=True)

    if preview_img is None:
        # A neutral thumbnail keeps IFD0 a valid reduced image.
        thumb = Image.new("RGB", (160, 120), (0, 0, 0))
        large = None
    else:
        thumb = preview_img.resize((160, 120), Image.LANCZOS)
        large = preview_img

    subifds = 1 if large is None else 2
    with tifffile.TiffWriter(path, bigtiff=False) as tw:
        tw.write(
            np.asarray(thumb),
            photometric="rgb",
            compression="jpeg",
            subfiletype=1,
            software="rawblend.py",
            datetime=False,
            metadata=None,
            subifds=subifds,
            extratags=meta["ifd0"],
        )
        tw.write(
            composite,
            photometric="cfa",
            compression=None,
            bitspersample=16,
            rowsperstrip=256,
            subfiletype=0,
            software="rawblend.py",
            datetime=False,
            metadata=None,
            extratags=meta["raw"],
        )
        if large is not None:
            tw.write(
                np.asarray(large),
                photometric="rgb",
                compression="jpeg",
                subfiletype=1,
                software="rawblend.py",
                datetime=False,
                metadata=None,
            )


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("inputs", nargs="+", type=pathlib.Path)
    ap.add_argument(
        "--blend", choices=("add", "average", "brightest"), default="average"
    )
    ap.add_argument(
        "--out", type=pathlib.Path, help="write the packed blended raw here"
    )
    ap.add_argument(
        "--preview",
        type=pathlib.Path,
        help="write a JPEG preview from the DNG previews",
    )
    ap.add_argument(
        "--dng",
        type=pathlib.Path,
        help="write an uncompressed DNG composite with the source metadata",
    )
    a = ap.parse_args()

    frames = [dng_raw(p) for p in a.inputs]
    shape = frames[0].shape
    for p, frame in zip(a.inputs, frames):
        if frame.shape != shape:
            raise SystemExit(f"{p}: raw shape {frame.shape}, expected {shape}")
        print(f"{p.name}: {frame.shape}  {frame.min()}..{frame.max()}")

    meta = dng_meta(a.inputs[0])
    out = blend(frames, a.blend, meta["black"], meta["white"])
    print(
        f"{a.blend}: {len(frames)} frames  {out.min()}..{out.max()}  "
        f"mean {out.mean():.1f}  black {meta['black']} white {meta['white']}"
    )

    if a.out:
        data = pack14(out.reshape(-1))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_bytes(data)
        print(f"saved raw {a.out}  {len(data)} bytes")
    if a.preview:
        im = preview(a.inputs, a.blend)
        if im is None:
            print("no preview found", file=sys.stderr)
        else:
            a.preview.parent.mkdir(parents=True, exist_ok=True)
            im.save(a.preview, quality=95, subsampling=0)
            print(f"saved preview {a.preview}  {im.size[0]}x{im.size[1]}")
    if a.dng:
        im = preview(a.inputs, a.blend)
        write_dng(a.dng, out, meta, im)
        print(f"saved DNG {a.dng}  {a.dng.stat().st_size} bytes")


if __name__ == "__main__":
    main()
