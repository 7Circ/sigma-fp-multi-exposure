# DNG developer / decoder notes

Status: static analysis only. No camera writes, no probe armed, no still-path
source swap. This file records what is known so the next session can continue
without re-deriving it.

## Verified host path

`rawblend.py --dng` now writes a complete uncompressed CFA DNG:

- 6064x4042, 16-bit, Compression=1, PhotometricInterpretation=32807 (CFA).
- first input supplies CFARepeatPatternDim/CFAPattern, BlackLevel=1024 (four
  RATIONAL values), WhiteLevel=16383, DefaultCropOrigin 32 21, DefaultCropSize
  6000 4000, ActiveArea 0 0 4042 6064, ColorMatrix1/2, AsShotNeutral,
  CalibrationIlluminant1/2, DNGPrivateData, and the OpcodeList2 GainMap /
  OpcodeList3 WarpRectilinear payloads.
- the blended plane is embedded as the raw SubIFD; the source JPEG previews are
  blended and embedded as the thumbnail and large-preview SubIFDs.
- verified with tifffile, exiftool, and darktable 5.6.1. A one-frame composite
  exports identically to the source DNG (same 1600x1066 mean/max), and 2/3-frame
  Add/Average/Brightest composites export without errors.

Add is black-aware: each input contributes `value - black`, and the result has
one black offset, not one per exposure.

## Code layout / instruction sets

- The decompressed image is mapped at `0xC0000000`, file offset = VA - 0xC0000000.
- The first bank's still/signature code at `0xC03B...` / `0xC042...` is **ARM**
  (32-bit) code.
- The HAL/image code at `0xC01A...` / `0xC01B...` is **Thumb-2**. Disassemble
  with `-M force-thumb`; ARM mode produces nonsense there.
- The high end of the image (`0xC2D...`) contains another code/data bank with
  `src/hal/RawCD/src/XC_HalLjpeg.cpp` and `XC_TargetConfig` strings. Treat it as
  a separate bank until callability is proven; do not call it from a sup yet.

## XC_StillRawToYuv

- Typeinfo name: `0xC0BCD35C` (`XC_StillRawToYuv`).
- Vtable: `0xC0BCD410`.
  - `0xC04273F8` destructor (size 0x80)
  - `0xC0427888` destructor (size 8)
  - `0xC0427E90` destructor (size 0xC)
  - `0xC0427EB8` descriptor builder / conversion request
  - `0xC0427F70` -> `0xC0427F90` size query (calls `0xC01B4070`, returns
    `pixels * 4`; output is 4 bytes per pixel)
  - `0xC0427E40` destructor (size 4)
- The real execute function is **`0xC0427540`** (ARM), called from the still
  signature pipeline at `0xC0383A5C` and `0xC0383C74`, and from several output
  styles.
- `0xC0427540` has three branches:
  1. `[this+0xC] != 0 && [[this+0xC]] != 0`: compressed-DNG path. Builds a
     56-byte descriptor at `sp+0x164`, calls **`0xC01A8CD8`**.
  2. `[this+4]+0x24 != 0`: calls `0xC01B4328`, then `0xC001A0D8`.
  3. default: calls `0xC01B5C88`.
- `0xC0427EB8` builds a 108-byte descriptor and calls `0xC01B0FB8`; fields used
  are `[this+0]` (source descriptor), `[this+0x10]`/`[this+0x14]` (width/height),
  `[this+0x1C]` (source pointer), and `[this+8]` (format/flags).

## Compressed-DNG decode entry

`0xC01A8CD8` is Thumb-2 and is called only from the compressed-DNG branch of
`XC_StillRawToYuv` (confirmed by a first-bank `bl` scan). It:

- copies a 56-byte descriptor (`r0`) into a local 48-byte struct at `sp+0x240`;
- reads fields at descriptor `+0, +4, +8, +0x10, +0x14, +0x18, +0x1C`,
  bytes at `+0x20`, `+0x21`, `+0x2C`;
- switches on `[desc+0]` (values 1, 2, 12, 13 seen) and `[desc+0x2C]`;
- calls `0xC01A90A8` / `0xC01A90E8` or `0xC01E26D8` after setting up dimensions;
- uses a global object at `0xC2F14B70` around the call.

This is the concrete next target: recover the 56-byte descriptor, the output
buffer pointer/format, and the return convention. The size query returning
`pixels * 4` suggests a 32-bit-per-pixel intermediate (RGBA or packed YUV), but
this is not yet proven.

## DNG develop output style

- `XC_ImageRequestOutputStyleDngDevelop` typeinfo name: `0xC0BCC304`; typeinfo
  object `0xC0BCC2F4`; vtable `0xC0BCC2D8`:
  - `0xC0422C68`
  - `0xC0422C90`
  - `0xC04218E8`
  - `0xC0421BB8`
  - `0xC0421940`
- The `_w71c1` implementation typeinfo is at `0xC0BCEB1C`; its vtable is
  `0xC0BCEAC8`:
  - `0xC0430770`, `0xC0430798`, `0xC04218E8`, `0xC042FE08`, `0xC0421940`,
    `0xC04311D0`, `0xC04307D0`, `0xC04218E8`, `0xC042FED0`, `0xC0421940`.
- These are small interface/accessor methods. The actual develop work is in the
  `XC_PlayFuncSeqDngDeveloping` sequence and the image pipeline.

## Playback DNG-develop state machine

- Typeinfo name: `0xC0BA3CB8` (`XC_PlayFuncSeqDngDeveloping`); typeinfo object
  `0xC0BA3CA8`; vtable `0xC0BA3CE4`.
- Vtable steps: `0xC03B0D18`, `0xC03B0D48`, `0xC03B0D68`, `0xC03B0DE8`,
  `0xC03B0E68`, `0xC03B0EE8`, `0xC03B0FD8`, `0xC03B1048`, `0xC03B10C8`,
  `0xC03B1148`, `0xC03B11C8`, `0xC03B12C8`, `0xC03B1348`, `0xC03B13C8`,
  `0xC03B1448`, `0xC03B14C8`, `0xC03B1548`, `0xC03B15C8`, `0xC03B1648`,
  `0xC03B16C8`, `0xC03B1748`, `0xC03B17C8`, `0xC03B1848`, `0xC03B18C8`,
  `0xC03B1948`, `0xC03B19C8`, `0xC03B1A48`.
- Many steps allocate 16 MB buffers via `0xC001A048` with `r1=0x1000000`,
  using flags `0x40000030` / `0x50000000`. They are state-machine steps, not a
  simple API.
- Step-name strings at `0xC0BA3BF0`: `dngInitialize`, `DNG file Read 1st Half`,
  `DNG file Read 2nd Half`, `DNG Tag Read`, `DNG Decomp`, `DNG copy`,
  `Make RAW`, `tag notify`, `dngFinalize`, `dngPreview`, `dngSave`.
- State strings at `0xC0BA2904`: `eDNG_DEVELOPING_START`,
  `eDNG_DEVELOPING_PREVIEW`, `eDNG_DEVELOPING_SAVE`, `eDNG_DEVELOPING_FINISH`.
- Source path string: `0xC0BAAF2C`
  (`src/framework/recMgr/src/play/XC_PlayDngDeveloping.cpp`).
- `DngDevelopmentStateProc` typeinfo name `0xC0CD8B18`, typeinfo object
  `0xC0CD8B0C`; no direct vtable xref found (possibly non-RTTI or referenced
  through a relative table).
- `DngDevelopmentStore` typeinfo name `0xC0CDADF4`, typeinfo object
  `0xC0CDADE8`.

## Signal-process classes that may be reusable

- `XC_SigproJpegDecomp` typeinfo name `0xC0BCE194`; typeinfo object `0xC0BCE184`;
  vtable `0xC0BCE1A8` (`0xC042EBD8`, `0xC042EF30` destructors). The JPEG codec
  implementation is around `0xC042E800`; `0xC042EB68` is an init helper.
- `XC_SigproJpegComp` typeinfo name `0xC0BCE170`; likely shares the same vtable
  region.
- `XC_SigproMBlender` typeinfo name `0xC0BCE203`; typeinfo object `0xC0BCE1F0`.
  Constructors seen at `0xC0425F20` / `0xC0426E70`; a blend/process function at
  `0xC0426ED0` builds a 120-byte descriptor and calls `0xC01A9B20` (Thumb-2).
  This is the most promising existing multi-frame blend path, but its object
  layout and blend modes are not yet mapped.
- `XC_StillMakeHdrCommon` typeinfo name `0xC0BCE024`; the HDR path is a separate
  multi-exposure blend, not classic multiple exposure.

## Live descriptor probe

`dng_hook.S` / `dng_hook.py` install a read-only veneer at `0xC01A8CD8`.  The
veneer jumps to an ARM logger that records `r0`, `lr` and the first 56 bytes of
the descriptor, then executes the two replaced Thumb-2 instructions and resumes
at `0xC01A8CE0`.  The slot records up to 8 calls:

```
+0x00 magic 0x444E4731
+0x04 call count
+0x08 first lr       +0x0C last lr
+0x10 first r0       +0x14 last r0
+0x18 8 * 56-byte descriptor copies
```

Commands:

```sh
python3 dng_hook.py install
# open a DNG in playback and run DNG Development
python3 dng_hook.py read
python3 dng_hook.py restore
```

`install` refuses unless the site still holds `0x4110E92D 0x7D1CF5AD`.  The
install/restore functions mask IRQ/FIQ, patch the two words, and invalidate the
I-cache.  `test_dng_hook.py` proves the veneer, logger, prologue/epilogue and
restore under Unicorn.  No image data is modified; a reboot reloads the site.

## Playback developer live results (2026-12-02)

The playback DNG developer does **not** call the still decoder at `0xC01A8CD8`.
The `dngPreview` step at `0xC03C9558` calls the Thumb-2 image codec
`0xC01B5C88` twice.  A probe on that function filtered to the `dngPreview`
range captured two 288-byte descriptors:

```
[0] lr=0xC03C9B20  r0=0xC3B193A4
    +00 0x04ED8F00  +04 0x04FB1B10  +08 1632  +0C 1088
    +10 0           +14 0           +20 2048  +24 1364
[1] lr=0xC03C9C0C  r0=0xC3B19284
    +00 0x04FB1B10  +04 0x02B95800  +08 2048  +0C 1364
    +10 2048        +14 1364        +20 2048  +24 1364
```

This is the playback preview path (1632x1088 -> 2048x1364), not the
full-resolution raw decode.

The `dngSave` step at `0xC03C9CF0` was then hooked at both ARM save routines.
The live call used `0xC0382710` (LR `0xC03C9E24`):

```
r0 = 0xC3588D74   still manager (vtable 0xC0B9B148)
r1 = 0xC35CDE30   save request (object starts at 0xC35CDE00)
r2 = 0
r3 = 0xC3634AD4
stack args = 0xC3B197F4, 0xC3B197F8, 0, 0
```

Request fields:

```
+0x00 6064   +0x04 4042   +0x08 0   +0x0C 0
+0x10 6064   +0x14 4042   +0x18 32  +0x1C 21
+0x1A0 0xC2E3AEB0  path object: "\GC_TEMP\BIN\SDIMTEMP"
+0x1A4 6000  +0x1A8 4000
```

The 0xC4EEFDC0 pointer in the request was 0xFF-filled after the save, so it is
not a retained full image.  The manager is mostly empty after the save.  The
full developed image is therefore either in the still manager's internal buffer
before the save, or in the `\GC_TEMP\...` temp file; the request only carries
the dimensions, crop, path and save parameters.

## UI key injection (the automation path)

The top-level shell command `key` (handler `0xC03F5DC0`) sends **physical key
events by name**.  The list includes `MENUON/OFF`, `RIGHTON/OFF`,
`LEFTON/OFF`, `UPON/OFF`, `DOWNON/OFF`, `OKON/OFF`, `PLAYON/OFF`,
`S1ON/OFF`, `S2ON/OFF`, `AELON/OFF`, `QSON/OFF`, and the dial events.

With a DNG selected and the DNG Development screen open
(`PB_DNGDevelopment = 1`), this triggered a real full-resolution development:

```sh
fpsh key OKON
fpsh key OKOFF
```

A new 7,933,962-byte JPEG (`FP006438.JPG`) appeared in `\DCIM\110SIGMA`.
This is the physical-button path, not the `gui key` injection path.  It can
drive the stock DNG developer from the shell, and the same handler can be
called from a sup.

The remaining work is to automate the file selection with the same named keys
and to blend the developed JPEGs in-camera.  The `gui send` and `gui key`
commands are not the right layer; the `key` command is.

## Verified-safe next experiment (proposed)

1. Disassemble `0xC01A8CD8` fully and recover the 56-byte descriptor:
   source pointer/length, width/height, bit depth, CFA/format, output pointer,
   output stride, and return code.
2. Trace one caller in the still pipeline (`0xC0383A40`..`0xC0383A60`) to see
   how `XC_StillRawToYuv` is populated from a DNG file object.
3. Test a one-DNG decode in Unicorn or in a cave-only sup that writes nothing
   and returns the output pointer/format. Do not blend or save yet.
4. Only after the one-DNG decode is proven, add the second frame and in-place
   accumulator. The JPEG encoder call comes after that.

## Safety

- No flash, settings block, prom write, or mem save.
- Do not reuse the v3 `load.py`; use `cave.claim` / `putfile.py` for v4.
- Do not swap the still source buffer or copy 43 MB in-path; that killed the
  camera twice.
- If a call is not understood, stop before invoking it on the camera.

## Session 2026-12-02 (2): vtable corrections and the full-image path

This section supersedes the offset wording in the earlier live-results section.
The earlier +0x84/+0x88/+0x8C/+0x90 numbers are relative to the method address
point `0xC0BA3CE4`; the object's vptr is the table base `0xC0BA3CE0`.

### Vtable base vs. method offsets

Object vptr = `0xC0BA3CE0`. Table:

```
+0x00 00000000  offset-to-top
+0x04 C0BA3CA8  typeinfo
+0x08 C03C8230  ctor-ish / reset
+0x0C C03B0D18  state step
+0x10 C03C82D8  cleanup
+0x14 ...       more state steps
+0x88 C03C8350  dngInitialize
+0x8C C03C94B0  dngFinalize
+0x90 C03C9558  dngPreview
+0x94 C03C9CF0  dngSave
+0x98 C03B1D58  state step
+0x9C C03B1DD8  state step
+0xA0 C03B1E58  state step
```

The singleton is `0xC35CDE28`, returned lazily by `0xC03C8298`. The in-place
constructor is `0xC03C8148`; the object size is 0x194 for the subobject, while
the save-request view extends past +0x1A8.

The movie play sequence is `0xC35CCF18` (`XC_PlayFuncSeqMovie`, vtable base
`0xC0BA14A8`), constructor `0xC03B82B0`, getter `0xC03B8330`.

### High-level driver

- `XC_PlayFuncSeqMovie::execute` `0xC03B90C8` switches on `[playseq+0x30]`.
  Type 5 is DNG. For type 5 and `[request+4] <= 1` it calls `0xC03B9460`.
- `0xC03B9460` calls `dngInitialize`, `dngSave`, `dngFinalize` with
  `(singleton, request, playseq)` and sets `singleton+0x190` to 1 or 2 first.
- The preview trigger is `XC_PlayFuncSeqIndex` vtable +0x24 = `0xC03B3960`.
  If `playseq+0x3F != 0` it calls singleton vtable +0x28 = `0xC03C9E90`,
  which calls `dngPreview`.
- `dngPreview` is the full DNG development for type 5, not a JPEG-only preview.
  The 1632x1088 -> 2048x1364 codec descriptors captured earlier belong to the
  non-5 playback branch at `0xC03C9710`. They are not the DNG developer.

### Full-image buffers (type 5)

`dngInitialize` with `singleton+0x190 == 0`:

- reads path and volume/type from the file-info at `singleton+0xCC`:
  `+0x1C` type = 5, `+0x62` path string, `+0x94` volume/type.
- `0xC0365E90(local, volume)`, `0xC0365FB0(local, path, 1)` opens the file.
- allocates the whole file with `0xC001D740(desc, 0xA, size, 0)`. A live
  36,120,781-byte allocation succeeded at `0x5F900980` and was freed.
- later copies the request image struct at `+8` to `+0x54` and allocates the
  destination at `+0x90` with `0xC001D038(0xA, 0xC02DA770(+0x54), 0x200)`.

Image descriptors:

- destination: `singleton+0x54`; data pointer at `+0x54+0x3C` = `+0x90`.
- source: `singleton+0x9C`; data pointer at `+0x9C+0x1C` = `+0xB8`.

`dngPreview` type 5:

- size query `0xC0425130(request, +0x9C, +0x54)` -> `0xC0432628`
- allocate temp with `0xC001D740(desc, 9, size, 0)`
- develop `0xC04250E8(request, +0x9C, +0x54, temp, +0x418)` -> `0xC04324F0`
- `0xC04324F0` builds a 0x13C descriptor and calls `0xC01AAEF0` (Thumb-2):
  - `+0x00/+0x04` source buffer, encode(`[+0x54+0x3C]`)
  - `+0x0C` destination buffer, encode(`[+0x9C+0x1C]`)
  - `+0x10` temp buffer, encode(r6)
  - `+0x2C/+0x2E` dest geometry, `+0x30/+0x32` source geometry
- the temp block is freed after the call; the persistent image is the buffer
  referenced by the descriptor, i.e. `+0x90` / `+0xB8`.

`dngSave` passes `singleton+8` as the still-save request to `0xC0382710`
(or `0xC03829F8` when state == 2). The request embeds the image descriptor at
`+0x4C` (= `singleton+0x54`) and the temp path object at `+0x1A0`
(= `singleton+0x1A8`). The still manager is `0xC3588D74`, getter `0xC0381728`.

`singleton+0x50` is the still manager/tag context. The constructor leaves it
zero and the playback manager fills it. A cold `dngInitialize` must set it to
`0xC0381728()` or it fails at the still-manager check `0xC0387458(+0x50, 0)`.

### File API

- `0xC0444658` file manager getter
- `0xC0444698` volume/type getter (returned 1 live)
- `0xC0365E90` file object constructor `(obj, volume/type)`
- `0xC0365FB0` open `(obj, path, mode)`, mode 1 = read
- `0xC0366060` read `(obj, buf, len, *actual)`
- `0xC0366680` size query, 64-bit in r0/r1
- `0xC0366020` close
- `0xC0365ED0` destructor
- `0xC069B320` high-level playback file-info constructor
- `0xC069B9B8` returns the file-info path (`+0x62` when type 5)
- `0xC069B930` returns the file-info volume (`+0x94`)

### Live probe results

`devexec_probe.S` and `test_devexec_probe.py` implement the one-DNG probe.
The offline ABI test passes: fake file-info, playseq +0x30=5/+0x3F=1,
`(this, this+8, playseq)` for all three calls, descriptor copies, sample, and
restore of the borrowed file-info, `+0x50`, and `+0x190`.

First live run, 2026-12-02:

- the fake file-info opened `\DCIM\110SIGMA\FP006432.DNG` and read the TIFF
  header (`II*`), so the path/volume and file API are correct.
- `dngInitialize` returned 0 and left the image descriptors zero. That run had
  `singleton+0x50 == 0`.
- a direct 36,120,781-byte allocation with `0xC001D740(desc,0xA,size,0)`
  succeeded (`0x5F900980`) and was freed, so the whole-file allocation is not
  the blocker.
- a failed developer leaves the file manager with a leaked handle; the next
  open fails until a power cycle.
- after a power cycle the USB shell stopped answering; the camera likely booted
  with USB attached. Boot with the card in and USB unplugged, then attach USB.

Next camera run: clean boot, set `+0x50 = 0xC0381728()` before
`dngInitialize`, keep the direct file-open test disabled, and record where the
descriptors first become nonzero.

### Cold-call result: do not repeat

With `singleton+0x50 = 0xC0381728()` and a clean boot, the shell-task call to
`dngInitialize` did not return. The camera's USB shell stopped answering and
needed a power cycle. The zero-`+0x50` run returned 0 quickly; the real
still-manager context let it go further and then deadlocked, most likely on a
still/playback lock owned by another task.

Conclusion: `dngInitialize`/`dngPreview` must be driven from the playback task
(or through the playback request that the UI sends), not called cold from the
shell task. The one-DNG probe is retained as evidence, not as a deployment
route.

The safe next experiment is the opposite direction: install a read-only hook on
the live playback developer (dngSave entry or dngPreview return), let the normal
UI start a DNG development, and capture `singleton+0x54`, `+0x90`, `+0x9C`,
`+0xB8` plus a sample of the destination buffer. That confirms the buffer and
format without calling anything cold.

### Live save capture (2026-12-02, normal playback development)

With `devcap_hook.S` installed at `0xC0382710`, a normal playback DNG
Development of `FP006432.DNG` produced one save call:

```
request      0xC35CDE30   (singleton+8)
still        0xC3634AD4   (singleton+0x50, not 0xC3588D74)
state        0
dest         0x65FBB200
src          0x4B3AB000
dest desc +0x54:  3032 x 2021, stride/format fields 0x10/0x0A
source desc +0x9C: 2048 x 1364
request:         6064 x 4042, crop 6000 x 4000, request+0x0C = 0
```

The `+0x90` buffer is the **3032x2021 preview/JPEG path image**, not the full
6000x4000 image. The source `+0xB8` is a 2048x1364 image. The save request is
full resolution and carries no image pointer (`+0x0C == 0`), so the full image
is produced inside the still save path (`0xC0382710`) or streamed tile by tile;
it is not retained in the developer singleton at save entry.

This corrects the earlier assumption that `+0x90` holds the full developed
image. The playback developer's preview is half-size; the full JPEG is made by
the save path from the DNG and the still manager.

Implications for v0.2.2:

- blending the `+0x90` buffer would produce a 3032x2021 preview, not the
  required 6000x4000 output.
- the full-resolution route must either capture the still save path's full
  image/tile source, or blend in the raw CFA domain before the save/encode.
- the save path object is reachable: `0xC0382710` allocates a job, copies the
  request to `job+0x10`, calls `0xC037CCB0(job)` and uses the returned object at
  `job+0x13C`; `0xC037CCB0` is the image-save worker.
- next probe: hook `0xC037CCB0` return or the `job+0x13C` vtable +0x50 call and
  capture the full-res descriptor/buffer. If no single full-res buffer exists,
  pivot to the raw CFA decode and blend.

The hook site was restored to its original words after the capture.

### Live full-resolution buffer capture (2026-12-02)

`saveimg_hook.S` hooks the return of `0xC037CCB0` at `0xC03828D4` inside the
still save routine. A normal playback DNG Development produced one call:

```
buffer      0x53800680
job         0xC352405C
job+0xFDC   0x53800680
job type    8
job dims    +0x10 6064  +0x14 4042  +0x20 6064  +0x24 4042
            +0x28 32    +0x2C 21    +0x58 6000  +0x5C 4000
sample      61 80 63 7e 63 80 62 7e 64 80 65 7e ...
```

The sample is a 2-byte-per-pixel YUV422 pattern: Y, U, Y, V with U/V near
0x80. The buffer is the **full-resolution** image (job dims 6064x4042, crop
6000x4000), not the 3032x2021 preview at `singleton+0x90`.

`0xC037CCB0` allocates this buffer with `0xC001CFD8` and returns the pointer at
`job+0xFDC` (or `job+0x18C` for another path). The save routine then hands it to
the JPEG encoder. The job is freed after the save, so the capture must happen at
this return site.

This is the buffer to blend:

- full-res YUV422, likely stride 6064*2 bytes, 49,021,376 bytes for
  6064x4042.
- blend Add/Average/Brightest per Y/U/V byte, or in YUV space with care for
  U/V signedness.
- one accumulator plus one incoming frame is ~98 MB; the image allocator has
  handled 49 MB blocks, so two is plausible but must be measured.
- the final blend can be handed back to the same save/encode path by replacing
  the `job+0xFDC` pointer before the encoder consumes it, or by copying into
  the job buffer.

The hook site was restored after the capture.

## v0.2.2 build (2026-12-02)

`out/MultiExposure_v0.2.2.BIN` (6244 bytes,
SHA-256 `ab6f195d546ffc5868847d15be2b41a9a42e0e5ff055916d2ff1970a26524a0f`)
plus the `FT_MEXP` page pack
`out/MultiExposure_v0.2.2_UI.BIN` (118406 bytes,
SHA-256 `b8f1aa6e9e131781fdba02b7c10fb5697304dae2bd6ceac0771bcb6ff397e72d`).
The fpSup page now has one jump row; the submenu contains:

```
Multi Exposure  Off/On
Frames          2/3/4
Format          JPEG/DNG
Blend           Add/Average/Brightest
Preview         Off/On
Reset
Status          Idle/Armed/Captured n/N/Ready/Developing/Done
```

v0.2.1 fixed the v0.2.0 load freeze: 2-byte choice buffers caused `str.w` to
2-byte-aligned fields in `init_strings`, which faults on the fp's strict
alignment. v0.2.2 moves the rows into a custom `FT_MEXP` page built with
`fpsup_ui.c` and `build_mexp_ui.py`; the fpSup page only carries the jump row.
The submenu uses `MX_` variables, five slots per page, and pages Reset/Status
on page 2.

It turns HDR, Fill Light, and the AE bracket off; it does not touch Drive Mode
and does not arm a bracket. The capture counter and the merge engine are not
wired yet.

The next firmware step is the playback DNG development request. Two routes are
described in `ARCHITECTURE_v0.2.md`: replay the `DNGDevelopmentReq` AppSync
request, or post the same play-manager message that the UI uses. The developer
must run in the playback task; cold-calling it from the shell deadlocks.

The blend target is the full-resolution YUV422 buffer returned by `0xC037CCB0`
at `0xC03828D4`, not `singleton+0x90` (a 3032x2021 preview).

## Merge engine findings (2026-12-02, late session)

### Trigger

The UI sends a play-manager message of **type 0x27, subtype 0x1F** when the
DNG Development screen confirms.  `0xC03A0798(manager=0xC358E2C0, msg)` is
the post.  Posting the same 0xCC-byte message from the shell starts a real
DNG development **only while the DNG Development screen is open**; from normal
playback it returns 1 and does nothing.  `devstart_probe.S` / `devstart_test.py`
replay it.

The screen state is part of the trigger.  The sup/product still needs a way to
open that screen without UI keys, or the user must open it per frame.

### Save path and buffer timing

`dngSave` runs `0xC0382710` (state 0).  The full-resolution image buffer is
`[job+0xFDC]`, but its contents depend on the call site:

- `0xC03828D4` (right after `0xC037CCB0`): buffer pointer valid, contents are
  allocator fill `0xFF` on the first run; too early.
- `0xC0382920` (after first job vtable +0x18 call): buffer `0x53800680`,
  contents are preview-like YUV `81067F06 81077F07 ...`; blend here produced
  a dark/incorrect JPEG (5,549,868 bytes) because the final full render
  overwrote it.
- `0xC03829C0` (after second job vtable +0x18 call): same preview data; blend
  here produced normal, *unblended* JPEGs (5,826,001 bytes).  The full render
  happens **after** this site.
- after `0xC0382710` returns: buffer `0x53800680` reads `865D795D 865D795E ...`,
  a different, full-resolution image.  The JPEG is written from this later
  render.

So the current blend sites are all before the final full render.  The next
target is the render/write after `0xC0382710`, likely in the still manager save
path (`0xC0382C60` / `0xC037...`) or the JPEG encoder task.  Hook that final
buffer before the file write.

### Safe accumulator

The save task's MMU window is the image-buffer range, not general DDR.
Verified:

- `0x5F900980` (general allocator, 4 KB) overlaps the still/DNG source; the
  DNG TIFF header appeared in the accumulator.
- `0x53801000` (image allocator type 9) overlaps the 49 MB save buffer.
- `0x676DD400` (general allocator, 49 MB) is outside the save task's window.
- `0x45000000`, `0x70000000` are outside the save task's window.
- **`0x57000000`** (the gap between the save buffer end ~0x56600000 and the
  still source 0x5F900000) is writable by the save task and survived 4 KB and
  full 49 MB copies.  Use this for the accumulator, end ~0x59EC0000.

### Hook status

- `blend_hook.S` / `blend_test.py`: site `0xC03828D4`, wrong (unfilled).
- `blend2_hook.S` / `blend2_test.py`: site `0xC0382920`, preview blend; dark.
- `blend3_test.py`: same hook at site `0xC03829C0`; unblended normal JPEG.
- Job guard: type 8, `[job+0x10]=6064`, `[job+0x14]=4042`; source
  `[job+0xFDC]`.
- All hooks are RAM-only and were restored.  The camera is alive.

### Next

1. Map the still manager's final full-image render/write after `0xC0382710`;
   hook it, blend full frames into `0x57000000`, write the accumulator back
   before the JPEG encoder.
2. If no single final buffer exists, use the raw CFA path or intercept the
   encoder's source.
3. Then wire the sup: trigger 0x27/0x1F per DNG (screen state), accumulate
   2/3/4 full frames, and let the last save write the composite JPEG.

## Encoder source and the full-image pointer (2026-12-02, later)

The two earlier blend sites used `[job+0xFDC]` directly.  The worker trace now
shows that this is not necessarily the buffer the JPEG encoder reads.

### Where the JPEG is actually encoded

`0xC037D8F0` is the `XC_StillCreateJpeg` worker (vtable `0xC0B996E8`, method
`+0x18`).  `0xC0387AD8` calls it at `0xC0382968`, before the second job
vtable call at `0xC03829C0`.  The worker:

- calls the file object's `+0x18` method (`0xC06A5C10`) with `job+0xFD0`;
- calls `0xC0423C48` then `0xC04247B0(job+0x138)`;
- `0xC04247B0` -> `0xC04247E8` loops over the four file-object descriptors
  and calls `0xC042E6C8` / `0xC042E7E8` (the JPEG compressor) with the
  descriptor's source pointer and size.

So the encode is inside the worker, not in `0xC037B2E8`.  The worker's source
pointer is the descriptor field set at `0xC037C528`:

```
0xC037C510  r0 = [job+0x138]          file object
0xC037C514  0xC0698FF8(r0)            descriptor array base = [file]
0xC037C528  0xC0699250(file, ptr, 0)  stores ptr at [[file]+0x1C]
```

`0xC0699250` stores at `desc + 0x1C`, and `0xC04247E8` checks that field is
nonzero before encoding.  This is the encoder source pointer.  The value is
`sp+0x94` from `0xC037B2E8`, computed as `job+0xFDC + sp+0x54` (or
`job+0x18C` when the alternate branch is taken).  It is not proven live yet
whether `sp+0x54` is zero; the read-only `fullcap_hook.S` probe records
`[job+0xFDC]`, `[desc+0x1C]`, `[desc+0x10]`, and `[job+0xFD0]` at both
`0xC0382920` and `0xC03829C0` to settle it.

### Why the old blends failed

- At `0xC0382920` the visible `[job+0xFDC]` sample was preview-like
  (`81067F06 81077F07...`).  Blending it made a dark JPEG: the full render
  had not completed or the encoder source is a different buffer.
- At `0xC03829C0` the same sample was still preview-like, but the JPEG was
  already encoded, so a blend there had no effect.
- After `0xC0382710` returned, `[job+0xFDC]` read the final image
  (`865D795D 865D795E...`).  That is a post-encode state, not the encoder
  source.

### New hook: `fullblend_hook.S`

Hooks `0xC037D8F0` (worker entry, before `0xC04247B0`), so it runs after the
render and before the compressor.  It reads the full-image pointer from
`[[job+0x138]]+0x1C` and falls back to `[job+0xFDC]` when assembled with
`TARGET_JOBFDC=1`.  It validates:

- `[job+4] == 8`, `[job+0x10] == 6064`, `[job+0x14] == 4042`;
- the source pointer is in `0x50000000..0x58000000`;
- the accumulator is `0x57000000`, the size is 49,021,376.

Frame 0 copies the source to the accumulator.  Frames 1..n blend into the
accumulator and copy it back to the source, so the last JPEG is the composite.
Modes: Add (Y add with saturation, U/V average), Average, Brightest (Y max,
U/V average).  The count stops at the configured frame count.

Driver: `fullblend_test.py install --frames N --mode M --target desc|jobfdc`.
Offline test: `test_fullblend_hook.py` covers the pointer, copy, average, add,
brightest, count limit, and job guard under Unicorn.

### Next live sequence

1. `python3 fullcap_test.py install`; run one normal DNG development; `read`;
   confirm `[desc+0x1C]` points at a normal YUV image and whether it equals
   `[job+0xFDC]`.
2. `python3 fullblend_test.py install --frames 1 --mode 1 --target desc`;
   run one development.  A normal JPEG proves the source pointer and the
   write-back.  If it is dark, retry with `--target jobfdc`.
3. `--frames 2 --mode 1`; take two DNGs at the same exposure, develop both,
   and compare the second JPEG with the host `multiexp.py` average.
4. Then wire the sup: keep the slot in the `0x57000000` gap, install the
   worker hook from the sup, and have the status row read the hook count.
   The 0x27/0x1F trigger still needs the DNG Development screen; the
   per-frame manual step is the current fallback.

### Safety

- `fullblend_hook.S` is RAM-only; `fullblend_test.py restore` puts back
  `0xE92D4170 0xE24DD010`.
- The worker hook runs in the save task, not the shell task.  Do not mask
  IRQ/FIQ around the 49 MB copy; the existing copy tests survived.
- The accumulator `0x57000000` is the verified gap after the save buffer.
  Do not place the slot inside `0x57000000..0x59EC0000` if the full 49 MB
  accumulator is used; `0x56FFF000` is the current candidate for the slot.

## v0.2.3 resident hook sup (2026-12-02, later)

`out/MultiExposureHook_v0.2.3.BIN` is a 980-byte v4 sup with no UI rows.  Its
ARM entry:

1. checks that `0xC037D8F0` still holds the stock
   `0xE92D4170 0xE24DD010`;
2. `svc->cave_alloc` a 0x400-byte cave and copies the hook body there;
3. patches the worker entry with `ldr pc,[pc,#-4]` + the cave address;
4. calls `svc->provide("MHK1", cave)`.

The hook body uses the fixed slot `0x56FFF000` (magic `FBLD`, count, acc,
mode, size, frames).  The accumulator is `0x57000000`.  The hook reads the
encoder source from `[[job+0x138]]+0x1C` by default; the `--target jobfdc`
build uses `[job+0xFDC]`.

`out/MultiExposure_v0.2.3.BIN` is the UI/config sup.  It finds `MHK1` via
`svc->find`, writes the slot on On/Frames/Blend, clears it on Reset, and the
Status row reads the hook count (`Captured n/N`, then `Ready`).  It does not
install the hook itself.

Offline proof:

- `test_hook_sup.py`: the real hook sup entry installs, copies the hook,
  provides `MHK1`, and the copied hook copies/averages a fake full image.
- `test_card_v023.py`: the real loader loads both sups; the hook patches the
  worker, the UI finds it, writes the slot, and Status reads the count.
- `test_fullblend_hook.py`: the standalone host hook covers the pointer,
  copy, average, add, brightest, count limit, and job guard.

The card folder now carries `MultiExposure_v0.2.3.BIN`,
`MultiExposureHook_v0.2.3.BIN`, and `UI/MultiExposure_v0.2.3.BIN` (the same
page pack as v0.2.2).

### Remaining live validation

1. `python3 fullcap_test.py install`; one normal DNG development; `read`.
   Confirm whether `[desc+0x1C]` equals `[job+0xFDC]` and which one has the
   normal YUV image at `0xC03829C0`.
2. If `[desc+0x1C]` is the image, the resident v0.2.3 build is the right one.
   If `[job+0xFDC]` is the image, rebuild the hook sup with
   `python3 build_hook_sup.py --target jobfdc` and replace the card file.
3. With the card build, develop one DNG and confirm the JPEG is normal (the
   frame-0 copy path).  Then develop two DNGs and compare the second JPEG
   with the host average.  The status should read `Captured 1/2`, then
   `Ready`.
4. Only then try 3 and 4 frames.  The hook count stops at the configured
   frame count; extra developments are individual JPEGs.

The DNG Development screen trigger is still manual.  The 0x27/0x1F message
works only while that screen is open; the product needs a programmatic screen
open or the per-frame manual step described above.

## Live fullcap run 2026-12-02 (failed, camera hung)

The camera was in playback on `FP006469.DNG` (5/68, 6000x4000 DNG).  Pressing
MENU opened the DNG Development screen; `gui geti` confirmed:

```
MENU_Level1=1993  MENU_Level2=4260  MENU_Level3=4233
```

`fullcap_test.py install` put the 820-byte probe at `0xC072E690` (the old
`srcprobe` cave) and patched `0xC0382920` / `0xC03829C0`.  The install call
returned 1.  Pressing OK started a development, but the shell then stopped
answering; `fpsh ping` fails and the camera needs a power cycle.

The probe dereferenced `[desc+0x30]` as a pointer (`[r8+0x10]`) and sampled
`[desc+0x1C]` / `[job+0xFDC]` with a very broad `0x02000000..0x80000000`
range.  A bad descriptor value can fault in the save task and hang the camera.
The probe has been fixed:

- it logs `[desc+0x30]` raw, without following it;
- it only samples `[desc+0x1C]` and `[job+0xFDC]` in
  `0x50000000..0x58000000`;
- it no longer follows any other descriptor field.

After the power cycle:

1. Confirm the camera boots and the shell pings.
2. Check whether a new JPEG appeared in `\DCIM\110SIGMA` from the OK press.
   If one did, the development completed and the hang was the probe; if not,
   the development itself hung.
3. Reinstall the fixed `fullcap_hook.S` (796 bytes) and repeat once.  If the
   camera hangs again, stop and use the host JPEG path; do not keep probing
   the save task.

The camera is RAM-only; the power cycle clears the probe and the site
patches.  No flash or settings were written.
