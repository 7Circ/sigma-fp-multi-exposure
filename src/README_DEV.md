# Multi Exposure for SIGMA fp

## v0.8.1 one-BIN (current, 2026-12-07)

v0.8.1 fixes the resident hook install. v0.8.0 called the loader's shared
`cave_alloc(0xF20)`; with the full fpSup sup set loaded, the cave arena was
already nearly exhausted, so the allocation returned 0 and the hook never
installed (the UI worked but capture/merge did not). v0.8.1 copies the hook
body into the sup's **own loader block BSS** at
`block + align8(file_len) + 0x1000`, with the slot at `body + 0xDA0`: no
`cave_alloc`, no second BIN. Camera-verified **2026-12-07** with the full sup
set plus USB-Shell: the three sites patched, `hook_present=1`, Multi Exposure
On, two full-res JPEGs counted, Select listed the FP frames, and a merge
produced a merged image visible after reboot.

One FSB4 file is the whole end-user product:
`out/MultiExposure_v0.8.1.BIN`.  It carries the C UI/config body, the resident
ARM hook, and the FT4S page pack in one loaded block.  There is no separate
UI pack to copy.

- pack at file offset `0x4F00`
- `file_len` `0x3B1F8` (242,168 bytes)
- loader `block` `0x3D200` (250,368 bytes, about 250 KB)

The C `sup_entry()` installs the pack from `block + 0x4F00` through
`fpui_install()`.  The loader's cached block is the pack's backing store, so
there is no copy.  If the embedded install fails, the C falls back to
`fpui_read()` on `\fpSup\UI\<sup basename>.BIN`.  The split build
(`out/MultiExposure_v0.8.1_split.BIN`, 20,164 bytes) has no pack and always
takes that file path.

`out/MultiExposure_v0.8.1_UI.BIN` (221,940 bytes) is internal/test only; it is
embedded by `build.py` and is not distributed.  The release provides only the
sup BIN and optional source; the fpSup loader/menu/card environment is a
prerequisite and is not bundled.

Page 2 is **Reset only** (slot 1, key 42).  Page 1 is Multi Exposure / Merge /
Select / Blend / Status: Select stays in slot 3 (key 44), Merge in slot 2
(key 43), Blend in slot 4 (key 45), and `MS_Focus` stays 3451.  At most **4**
frames can be selected, for every blend.

**Darkest** is blend 3: per-byte **Y minimum** with **U/V average**.  Page-1
slot 4 (key 45) opens **FT_MEBL**, a popup-free blend page with four rows:
Add / Average / Brightest / Darkest.  Right/OK picks a row and the page
auto-returns to FT_MEXP; the page is blocked while a merge is running.  Select
and `MS_Focus` geometry are unchanged.

Flow:

1. **fpSup -> Multi Exposure -> Multi Exposure On**.
2. Take X separate stills.
3. **Select** -> toggle 2-4 frames with **OK** (the fifth toggle is ignored).
   Selected rows show `*`. **MENU** returns.
4. **Blend** on page 1 (slot 4, key 45) -> choose Add / Average / Brightest /
   Darkest on FT_MEBL.  Right/OK picks and returns; the choice is blocked
   while merging.
5. **Merge** on page 1. The footer shows **"Play to merge"**.
6. Press **Play once**. The hook jumps to the selected FP frames, blends them,
   and writes `\DCIM\110SIGMA\FPnnnnnn.JPG` with a low number: the first merge
   opens `FP000001`.  If that file already exists, the next merge
   collision-increments to `FP000002` (and so on).

The merge success state is **Merged**, and the footer shows
**`Saved FPnnnnnn.JPG`** (for example `Saved FP000001.JPG`).  The full status
set is `Idle / Armed / Captured n / Ready / Developing k/N / Merged / Error`.
Sources `FP*.JPG` are read-only and kept. No PC merge, no flash writes.

**Playback caveat:** the camera builds its playback file list at boot.  A newly
written low-number `FPnnnnnn.JPG` may therefore not appear in an already-open
playback view; power-cycle the camera (reboot) or reinsert the card and open
playback again to scan the card and view the merged file.  The merged file is
the newest file on the card and is normally at the **END** of the playback
list.  Merged files do **not** advance the camera's capture counter.

**Critical upgrade note:** v0.8.1 must be the only Multi Exposure sup. Before
installing it, remove **all** older Multi Exposure sups and their UI packs:

- v0.8.0: `\fpSup\MultiExposure_v0.8.0.BIN` (no separate UI file)
- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order.  If an older sup loads first, it
patches the three sites and v0.8.1's warm install reuses the older body; the
old behavior persists (for v0.6 this made Darkest behave as Add).  v0.8.1
must be the only Multi Exposure sup.  Remove stale `\fpSup\UI\MultiExposure_*`
packs as well.  v0.8.0/v0.7.0 are historical releases; the v0.5 restore point
is untouched.

Current artifacts:

- `out/MultiExposure_v0.8.1.BIN` — 242168 bytes, SHA-256
  `ca18fed9fa08519213dc43d4f3c8ba0362fdc9a3bba074a4aa536ae7d9a4ad74`
  (one-BIN product: C + hook + embedded FT4S pack)
- `out/MultiExposure_v0.8.1_UI.BIN` — 221940 bytes, SHA-256
  `ee7074a11f6b91502d1c2102fc3e4eaa11c390f11e3db5ef40b632da1a995b21`
  (internal/test FT4S pack; embedded, not shipped)
- `out/MultiExposure_v0.8.1_split.BIN` — 20164 bytes, SHA-256
  `7fe46cbcb8c842a9a49ae301e12eaa86eb7b0124e6dacfa85603e0a2e8b5db06`
  (emergency split fallback; no pack, reads `\fpSup\UI\...`)

**v0.8.1 was camera-verified on 2026-12-07.**  The one-BIN loaded with the
**full sup set plus USB-Shell** (the configuration that exhausted the v0.8.0
shared cave).  The three stock sites were patched and `me_state` reported
`hook_present=1`; the page build carries **v0.8.1**, Multi Exposure was On, two
full-resolution JPEGs (`6000x4000` last frame) were counted, **Select** listed
the FP frames, and a merge produced a merged image that was visible after
reboot.  The hook body/slot now live in the sup's own block BSS, so the install
no longer competes for loader cave space.

Offline coverage in this tree: hook install/copy/slot, count ring, merge
machine, and `.text` alignment tests pass. The page test needs the Ver.5.02
firmware image and the fpSup loader-v4/uishare tooling checkout, so it was not
run in this build environment.

## v0.8.0 one-BIN (history, 2026-12-05)

v0.8.0 was the first single-BIN release. It was camera-verified on 2026-12-05
with a minimal card (`block 0xC504F780`, `file_len 0x3B1F8`, `block 0x3D200`,
FT4S at `+0x4F00`, no UI file on the card). Its install copied the hook into a
loader cave (`cave_alloc(0xF20)`); with the full sup set the shared cave was
already occupied, so the install failed on the camera. v0.8.1 supersedes it.
SHA-256 of the v0.8.0 BIN: `11eaa32422942d9f99258fd46096534d1ea8ccdc5f0b487f80e213fb0107018f`.

## v0.2.3 test build (2026-12-02)

Two Loader v4 sups for the **SIGMA fp on firmware Ver.5.02 only**:

- `out/MultiExposure_v0.2.3.BIN` (6844 bytes, SHA-256
  `18f42b31b3bfa25a2acd9392b1ab9f58128e1af531d085b35006faebdca3fa22`) plus
  the same `FT_MEXP` page pack (`out/MultiExposure_v0.2.3_UI.BIN`, SHA-256
  `b8f1aa6e9e131781fdba02b7c10fb5697304dae2bd6ceac0771bcb6ff397e72d`);
- `out/MultiExposureHook_v0.2.3.BIN` (996 bytes, SHA-256
  `619e3dbf340465f2a7e3d0db744ba023d05ee1d7def8f7fc7807f1a5f739d27b`), the
  resident merge hook.

The hook sup patches the `XC_StillCreateJpeg` worker entry `0xC037D8F0` at
boot, copies the full-resolution blend hook into a cave, and publishes
`MHK1`.  The UI sup writes the blend slot at `0x56FFF000` and reads the
frame count for Status.  The hook reads the encoder source pointer from
`[[job+0x138]]+0x1C` (or `[job+0xFDC]` in the `TARGET_JOBFDC` build),
accumulates at `0x57000000`, and writes the composite back before the JPEG
encoder runs.  The last development's JPEG is the composite.

**This is a test build.**  The encoder-source pointer must be confirmed on
the camera with the read-only `fullcap_hook.S` probe before the composite is
trusted.  The trigger is still the manual DNG Development screen; the
0x27/0x1F message does not work from normal playback.  See
`DNG_DEVELOPER_NOTES.md` and `ARCHITECTURE_v0.2.md`.

Live note 2026-12-02: the first fullcap probe run hung the camera while the
DNG Development screen was open.  The probe has been fixed to stop following
descriptor fields and to sample only the `0x50000000..0x58000000` image
range.  Power-cycle the camera before the next live run; the hook is RAM-only
and the power cycle clears it.

The v0.2.2 description below remains the stable UI baseline.

## v0.2.2 baseline

`out/MultiExposure_v0.2.2.BIN`, a Loader v4 `FSB4` sup for the **SIGMA fp on
firmware Ver.5.02 only**, plus its `FT_MEXP` page pack
`out/MultiExposure_v0.2.2_UI.BIN`.

SHA-256 (sup): `ab6f195d546ffc5868847d15be2b41a9a42e0e5ff055916d2ff1970a26524a0f`
SHA-256 (page): `b8f1aa6e9e131781fdba02b7c10fb5697304dae2bd6ceac0771bcb6ff397e72d`

v0.2.1 fixed the v0.2.0 load freeze: 2-byte choice buffers made `init_strings`
emit `str.w` to 2-byte-aligned addresses, which faults on the fp's strict
alignment. All string buffers are 4-byte aligned, the static asserts in
`src/multiexp.c` enforce it, and `test_alignment.py` checks the compiled
`.text`.

v0.2.2 moves all Multi Exposure rows off the main fpSup page. The fpSup page
now has one **Multi Exposure** jump row; it opens a dedicated `FT_MEXP`
submenu built with the same `fpsup_ui`/page-pack mechanism as SupManager. The
submenu shows five rows at a time and pages between
Multi Exposure/Frames/Format/Blend/Preview and Reset/Status.

This build is the configuration and state-machine foundation for the
all-in-camera multi-exposure workflow. It arms the camera for separate-press
capture. The full-resolution merge is not wired yet; the firmware path it will
use is mapped in `DNG_DEVELOPER_NOTES.md` and `ARCHITECTURE_v0.2.md`.

## What this build does

Camera side:

- adds one **Multi Exposure** jump row to the **fpSup page**;
- installs the custom **FT_MEXP** page pack at `\fpSup\UI\MultiExposure_v0.2.2.BIN`;
- the submenu contains:
  - **Multi Exposure** — Off / On
  - **Frames** — 2 / 3 / 4
  - **Format** — JPEG / DNG
  - **Blend** — Add / Average / Brightest
  - **Preview** — Off / On
  - **Reset** — clears the capture state
  - **Status** — Idle / Armed / Captured n/N / Ready / Developing / Done

The submenu uses the stock five-row page: page 1 is Multi Exposure, Frames,
Format, Blend, Preview; page 2 is Reset, Status. The title row's tabs page with
Left/Right.

When **Multi Exposure** is switched **On**, the sup:

- turns **HDR** and **Fill Light** off,
- makes sure the **AE bracket** is off,
- leaves **Drive Mode** alone.

The camera is left in normal single-frame capture. Take the selected number of
separate shutter presses at the same exposure. The sup does **not** change
Drive Mode, and it does **not** arm a bracket in this build.

The values are stored in the sup's BSS. They configure the capture/blend state
machine; the actual capture counter and merge engine are the next firmware
step.

## What is proven / what is not

Proven on the camera:

- the playback DNG developer produces a **full-resolution YUV422 image** in the
  still save path. The buffer is returned by `0xC037CCB0` at `0xC03828D4`; a
  live capture measured 6064x4042, crop 6000x4000, sample `61 80 63 7e ...`.
- the developer's `singleton+0x90` buffer is a 3032x2021 preview only, not the
  full image.
- a cold call to `dngInitialize` from the shell task deadlocks once the real
  still-manager context is supplied. The developer must run in the playback
  task, through the normal playback request.
- the DNG file API and the 36 MB / 49 MB allocations work.

Not yet proven:

- the playback request that starts DNG Development without the menu;
- the capture event that counts separate shutter presses;
- the blend/encode/write loop.

See `ARCHITECTURE_v0.2.md` for the design and milestones.

## Files

```
out/MultiExposure_v0.2.3.BIN      the UI/config sup (test build)
out/MultiExposure_v0.2.3_UI.BIN   the FT_MEXP page pack
out/MultiExposureHook_v0.2.3.BIN  the resident merge hook sup
out/MultiExposure_v0.2.2.BIN      the previous stable UI sup
out/MultiExposure_v0.2.2_UI.BIN   the previous page pack
src/multiexp.c                    sup source (jump row + submenu controller)
src/mexp_hook_sup.S               resident hook sup source
build.py                          rebuilds the combined UI + resident-hook sup
build_mexp_ui.py                  rebuilds the FT_MEXP page pack
test_offline.py                   loader/FSB4/jump-row check under Unicorn
test_callbacks.py                 jump row + fails-closed check under Unicorn
test_mexp_page.py                 submenu install/refresh/paging/choices test
test_alignment.py                 compiled .text alignment / .text-only check
DNG_DEVELOPER_NOTES.md         firmware map, live developer captures, safety
ARCHITECTURE_v0.2.md           v0.2.2 design, blend math, milestones
devexec_probe.S / test         one-DNG cold-call probe (deadlocked; evidence)
devexec_test.py                camera driver for the cold-call probe
alloc_probe.S                  one 36 MB allocator check
devcap_hook.S / .py            read-only capture at dngSave entry
saveimg_hook.S / .py           read-only capture of the full-res save buffer
fullcap_hook.S / .py           read-only capture of the encoder source pointer
fullblend_hook.S / .py         blend at the JPEG worker entry (full image)
test_fullblend_hook.py         offline Unicorn test for the worker blend
multiexp.py                    host JPEG merge (verification/fallback only)
rawblend.py                    host raw/DNG merge (verification/fallback only)
test_rawblend.py               host DNG round-trip checks
```

## Install

> Historical v0.2.2 notes. The v0.8.1 release provides only the sup BIN and
> optional source. The fpSup loader/menu/card environment is a prerequisite
> from the fpSup project and is not bundled here.

### Option A — fpSup-Merge

1. Open <https://ijigen.github.io/fpSup/tools/card-composer/>.
2. Tick the tools you want. For USB control, tick **USB-Shell**. Use
   **Add a .BIN** and select `MultiExposure_v0.2.2.BIN`.
3. Download the zip, copy the new `AutoRun.txt` and `fpSup` folder to the card
   root.
4. Copy `MultiExposure_v0.2.2_UI.BIN` to `fpSup/UI/MultiExposure_v0.2.2.BIN`
   on the card (same filename as the sup, in the UI folder).
5. Boot with the card in, USB unplugged.

## Use

1. Set the camera to **STILL** mode and the image quality you want.
2. Open the **fpSup page**. On the tested v4 card it was reached from the
   SYSTEM tab (from the tab header, RIGHT); Loader v4 also places it at
   SHOOT 1 left.
3. Select **Multi Exposure**. It opens the dedicated submenu.
4. On page 1, set **Frames** to 2, 3, or 4, **Format** (JPEG for now; DNG is
   the later raw path), and **Blend**.
5. Set **Multi Exposure: On**. The status row on page 2 should read **Armed**.
6. Take the selected number of separate shutter presses at the same exposure.
   The capture counter is not wired yet, so the status will stay Armed in this
   build.
7. **Reset** on page 2 returns the sup to Idle and turns Multi Exposure off.

## Test checklist

Before trusting it:

1. Boot with the card. `fpSup\LOAD.LOG` should contain a `LOADED` line for
   `MultiExposure_v0.2.2.BIN`.
2. Open the fpSup page. Confirm there is one **Multi Exposure** row.
3. Select it. The submenu should show page 1: Multi Exposure, Frames, Format,
   Blend, Preview. Page 2 (Left/Right on the title row) shows Reset and Status.
4. Change Frames/Format/Blend/Preview. Leave and re-enter the submenu; confirm
   the values are retained for the boot.
5. Set Multi Exposure On. Confirm HDR and Fill Light are off and the camera
   does not show the AE bracket icon. Drive Mode must stay where you set it.
6. Take a normal single-frame photo. The sup does not interfere with it.
7. Press Reset. The toggle should read Off and Status should read Idle.
8. Power off and boot again. The camera should be back to normal; the sup's
   selections reset to the defaults (3 frames, JPEG, Average, Preview On).

## Removing

1. Set **Multi Exposure: Off** (or press Reset).
2. Set the camera's HDR/Fill Light back if you changed them for a test.
3. Delete the card files (or remove the card) and power off.

Nothing is written to the camera's flash. The only persistent things are the
camera's own menu settings for HDR/Fill Light/bracket, which is why step 1
matters.

## Limits / risks

- **No in-camera merge yet.** This build configures the workflow and arms the
  camera. The merge engine is the next milestone.
- **No capture counter yet.** The status stays Armed until the capture event is
  wired.
- **JPEG first.** DNG output is a later raw-CFA milestone.
- **Ver.5.02 only.** Not the fp L.
- The camera-side menu setters are the same ones the firmware shell uses, but
  this is experimental.
- If the camera freezes, unplug USB and pull the battery. Nothing here is
  persistent.

## Technical notes

- Container: `FSB4`, 48-byte header, `sup_id` `MEXP`, header version 2,
  `min_svc` 6, 0x800 bytes of BSS.
- The sup's state lives in the zeroed block after the file (the v4 C sup loader
  loads `.text` only; no `.rodata`/`.data`).
- Menu setters used:
  - `0xC0059260` SetExpCompHdr
  - `0xC00595F0` SetAeBracketSupport
  - `0xC005CF70` SetFillLightEffect
- `SetDriveMode` (`0xC0058E38`) is not called. The bracket number/amount
  setters (`0xC0059688`, `0xC0059720`) are not called either: this build is
  separate presses, not a bracket.
- The full-resolution developer buffer is YUV422 (2 bytes/pixel), 6064x4042,
  crop 6000x4000. The read-only capture hooks are `devcap_hook.S` (save entry)
  and `saveimg_hook.S` (full-res buffer return). They are restored after each
  run.
- The host `multiexp.py` / `rawblend.py` remain verification and fallback
  tools; they are not the product.
- Offline checks:
  - `python3 test_offline.py` — loads under the real v4 loader, confirms the
    FSB4 header, entry return, and the single Multi Exposure jump row.
  - `python3 test_callbacks.py` — confirms the jump row and that open() fails
    closed when the page pack is absent.
  - `python3 test_mexp_page.py` — boots the fake v4 UI, installs the page,
    checks the first refresh, paging, list choices, the jump row, and the
    HDR/Fill/bracket-off toggle path.
  - `python3 test_alignment.py` — compiles the sup and rejects unaligned word
    accesses or non-.text data.

---

Support: <https://buymeacoffee.com/nocrustflavor>
