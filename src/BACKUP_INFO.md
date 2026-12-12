# Multi Exposure v0.9.1 — Single-BIN Release

**Build date:** 2026-12-12 (naming path camera-validated on a physical SIGMA fp
Ver.5.02)
**Base:** camera-validated v0.9.0 one-BIN release (2026-12-10) and the v0.5
merge core (2026-12-04 backup).
**Purpose:** merge the camera's own stills by their **exact** name and folder,
write the result under the first selected source's prefix, and claim the three
patched sites from the loader so a normal power-off restores stock code. One
`MultiExposure_v0.9.1.BIN` remains the whole product.

## What changed in v0.9.1

- **Actual camera file-name support.** The file-open hook (site 3,
  `0xC0365FB0`) now requires a basename of exactly 13 bytes including the NUL:
  an 8-char stem (4 prefix bytes + four ASCII digits) plus `.JPG`/`.jpg`
  (case-folded). That covers the camera's real schemes — sRGB `FP00****`,
  AdobeRGB `_FP0****`, `SDIM****` — in both **File Numbering** modes
  (Continuous and Auto Reset) and at any folder roll (`100SIGMA` ...
  `999SIGMA`). A `.DNG`, a 7/9-char stem or a non-numeric tail keeps no record.
- **Exact capture identity in the slot.** The hook stores the 8-char stem in
  `S_NAME` (`+0x1A4`, 4 x 8 bytes) and the `<nnn>` folder in `S_FOLDER`
  (`+0x1C4`, 4 x u16), indexed `((seq-1) & 3)`; the numeric tail still goes into
  the 8-entry `S_RING` for the Play fallback. The count hook clears the identity
  row for each new capture so a rejected open cannot inherit an old record.
- **Picker shows the real name.** FT_MEPS rows print the recorded stem
  (`FP009262`, `_FP00053`, `SDIM9263`, `FP000000`) instead of a synthesised
  `FPnnnnnn`; a zero record still reads `Capture N`.
- **Exact paths, not a numeric template.** At Merge the C builds one source path
  per selected frame (`\DCIM\<nnn>SIGMA\<stem>.JPG`, 27 chars + NUL in
  `sel_path[4][32]`) and the output path (`out_path[32]`), and publishes their
  addresses at `S_SEL_PATH` (`+0x1CC`) and `S_OUT_PATH` (`+0x1DC`). The hook
  accepts a pointer only inside the C state window
  `[slot-0x3000, slot-0x2000)`; a zero/out-of-window pointer is a clean
  **Bad request**. The `path_num` six-digit formatter and the
  `\DCIM\110SIGMA\FP000000.JPG` seed are removed.
- **Duplicate numbers across folders are distinct.** Selection is keyed by
  capture **sequence**, not by number (`sel_seq`, `selection_find`), so
  `111SIGMA\FP001234.JPG` and `112SIGMA\FP001234.JPG` are two independent rows
  and both merge. A `0000` tail is a valid name.
- **Output follows the first selected source.** Folder and 4-char prefix come
  from the first selected frame; the number is one past the highest tail among
  the selected frames **that share that prefix**. The C seeds that tail at digits
  19..22 and `write_output` increments the digits before its first open
  (`_FP09278/79/80` -> `_FP09281`), so the result lands in the source's own name
  system. A collision increments again (1000 tries); a 9999 seed wraps to 0001.
- **Footer shows the written name.** `Saved <basename>` copies the last 12
  characters of the output path (`Saved _FP09281.JPG`); it no longer formats
  `S_FILENO` into `FPnnnnnn`.
- **"No numbers" fix.** Merge now refuses with **No numbers** when there is no
  capture identity (`cap_n == 0` or `sel_auto_nums == 0`). Previously a
  count-hook save whose file open was rejected left `cap_n > 0`, so Merge armed a
  merge that the hook then aborted with an error.
- **Playback fallback guard.** With `task_ok == 0` the Play flow can only jump by
  file number, so duplicate tails across folders or a `0000` tail are refused
  with **Playback unsupported** instead of arming a merge the hook aborts.
- **`svc->claim` power-off restore.** The install entry claims count
  `0xC037D8F0`, merge `0xC0427854` and file open `0xC0365FB0`
  (`svc->claim`, `len = 8`, the stock word pair, `SL_EXCL`) before writing any
  veneer. The loader journals the stock words and writes them back at power-off,
  repairs a site that differs from stock (a stale veneer) before journaling, and
  a refused claim aborts the install. `LOAD.LOG`'s `LOADED` line carries the
  claim count (`nc`); the validated boot showed `nc = 3`.
- **Retained v0.9.0 behavior:** menu-only merge from the parked task, the
  automatic newest-four picker with no Select All row, single-press On/Off, the
  footer progress bar driven by the 200 ms tick, `\fpSup\MEXP.CFG` persistence,
  the lazy post-merge re-arm, and the 8-cell Sigpro decode-pool fix.
- **Version v0.9.1** in the page text, BIN/UI pack names, tests, README,
  BACKUP_INFO and the release tree.
- **Build order:** `build_mexp_ui.py` first, then `build.py` (split first with
  `--no-embed`, embedded build last so `out/mexp_build.h` matches the shipped
  BIN).

## Merge engine (menu task)

Per selected frame (2-4, selection order), read by exact path:

- read the exact source JPEG (`\DCIM\<nnn>SIGMA\<stem>.JPG`, pointer validated
  to the C state window) into a 24 MiB file-class buffer (class `0xB`); the
  camera's 6064x4042 stills run 9-15 MB, so the cap has headroom;
- construct/decode via the in-place Sigpro chain;
- frame 0 copies into the 48 MB type-9 accumulator; later frames blend in;
- encode into the 80 MB type-9 work buffer;
- write the C-owned output path (mode `0x402`, 1000 tries, `F_WRITE` then
  `F_DTOR(2)`, no `F_CLOSE`);
- free acc/work/jpeg and set state 3.

**Errors** are published as a short footer text: **Bad request**,
**Open/Read failed**, **Bad size**, **Decode failed**, **Blend failed**,
**Encode failed**, **Write failed**, **Alloc failed**.

**State-5 fallback.** If the task cannot be created (`task_ok=0`), Merge arms
the legacy state-5 path and the footer shows **"Play to merge"**: press Play
once to run the camera-confirmed Play flow. That flow jumps by numeric file
number, so it refuses duplicate tails across folders and a `0000` tail
(**Playback unsupported**). The task create is retried on the next page open.

## Selection model

- Rows 1-4 are the newest four captures; row 5 is retired (kept in the pack,
  never shown); an empty picker keeps a visible **No frames** row as the
  MENU/focus anchor.
- The selection is a list of 1-based capture sequences (`sel_seq`) with the
  numeric tails (`sel_fp`) kept only for the Play fallback.
- Default selection runs when the capture window changes and on Merge: every
  visible frame with a recorded name is selected. A user toggle persists while
  the window is unchanged. `selection_revalidate` drops sequences that leave the
  window.
- Cap 4 frames for every blend; the hook's guard also rejects `S_SEL_COUNT > 4`.

## Stability fixes (carried from v0.9.0; claim added in v0.9.1)

- **Claim journal and stale-veneer repair (2026-12-12):** three exclusive
  claims, stock word pairs, before any veneer; same-boot warm install reuses the
  claim; a stale veneer is repaired to stock and re-journaled.
- **No GUI progress setter in the parked task:** the task writes only
  `S_T_PROG`; the 200 ms UI tick relays it to `MX_ProgW` (0..300).
- **Arm clears stale task words:** `slot_arm_merge` clears the stale task
  stage/frame/err/hb/prog words (not the buffer handles) on every new request.
- **Sigpro decode-object free, root fix:** the `0x50`-byte
  `XC_SigproJpegDecomp` object allocated per frame by `F_POOL` is released after
  every decode via the stock scalar deleting destructor `0xC0426B00(obj, r1=3)`,
  returning the block to the 8-cell `OpNew` pool. Without it the 9th `F_POOL`
  hit the firmware fatal loop and the third merge hung at **Developing 0/4**.
- **Config overwrite:** `MEXP.CFG` uses mode 7 (create/overwrite), matching the
  loader's card writer.
- **UI-thread file writer:** `f_ctor(obj, DRIVE_SD) -> f_open(mode 7) ->
  f_write -> f_close -> f_dtor`; no file-manager/volume lookup on the UI thread.
- **Boot-thread camera setters removed:** HDR/fill/bracket setters run on the UI
  thread when the page opens (`mexp_open`) and on toggle.
- **Task buffer lifetime:** acc/work/jpeg are freed on the success and every
  error path, so a second merge works without a reboot.
- **Merge output close:** `F_WRITE` then `F_DTOR(2)`, no `F_CLOSE`.
- **Output search:** `FILE_TRIES` is 1000; the four digits increment in the
  C-owned path across retries and the seed is rebuilt at each Merge.
- **Error-text map audited complete:** all 8 error exits publish a non-empty
  text. Error 8 is shared by the decode/blend paths; errors 9 and 10 both
  publish **Encode failed**.
- **200 ms page timer has no page-leave Stop:** no proven leave-event donor
  exists in the fpSup tree; the tick runs invisibly off-page. Do not invent one.
- **Stock Playback S1 hazard (camera-confirmed 2026-12-09):** exiting stock
  Playback with the half shutter can freeze the custom page beneath and require
  a battery pull. Exit with **Play** or stay in the menu. The menu-only flow
  never enters Playback.
- **Merge-duration caveat (2026-12-10):** a 4-frame merge keeps the camera
  unresponsive for roughly **15-17 s** (decode + encode); wait up to about
  **60 s** and never pull the battery.

## Status

- **Offline tests:** all **six** runnable suites pass in this tree:
  `test_mexp_page.py` (embedded pack, single-press toggle, exact stems,
  duplicate tails, a 0000 tail, automatic selection, empty-picker anchor, merge
  guards, `No numbers`, `Playback unsupported`, blend page, `MEXP.CFG`),
  `test_hook_sup.py` (claim journal: three `SL_EXCL` claims before any veneer,
  stock words, warm reuse, stale-veneer repair), `test_mexp_hook_ring.py`,
  `test_mexp_hook_multi.py`, `test_mexp_task.py` (exact paths, SDIM/`0000`/
  duplicate tails, `_FP0****`, source-prefixed output, 10 repeated merges in one
  boot) and `test_alignment.py`.
- **Camera (2026-12-12):** v0.9.1 loaded on a physical SIGMA fp Ver.5.02;
  `\fpSup\LOAD.LOG` recorded `0A <block> 00000003 MultiExposure_v0.9.1.BIN`
  (`nc = 3` site claims). A 3-frame AdobeRGB merge of `_FP09278/79/80` in
  `\DCIM\110SIGMA` wrote `\DCIM\110SIGMA\_FP09281.JPG`; the UI showed
  **Saved _FP09281.JPG** and **Merged**; the output is a 6000x4000 **baseline
  JPEG with no EXIF/ICC**.
- **v0.9.0 (2026-12-10, previous release):** full camera matrix — 10 merges in
  one boot with 2/3/4 frames and all four blends, lazy post-merge re-arm,
  `MEXP.CFG` across battery pulls, off-page timer and warm re-entry, footer bar,
  no freeze. That matrix remains the functional baseline; v0.9.1 does not change
  the engine.
- **v0.8.2 (2026-12-09):** camera-validated menu-only merge; two 2-frame sets and
  a 4-frame **Brightest** merge without a reboot.
- **v0.8.1 (2026-12-07):** camera-verified with the full sup set + USB-Shell;
  fixed the v0.8.0 shared-cave install failure.
- **v0.8.0 (2026-12-05):** first single-BIN release; `cave_alloc(0xF20)` install
  failed with the full sup set. Superseded by v0.8.1.
- **Packaging:** the release provides only the one BIN and optional source. The
  fpSup loader/menu/card environment is a prerequisite and is not bundled.
- **Merge output:** `\DCIM\<nnn>SIGMA\<prefix><nnnn>.JPG` in the first selected
  source's folder under its 4-char prefix, next number past the highest selected
  tail sharing that prefix. Merged files do **not** advance the camera's capture
  counter.
- **Merge status:** the success state is **Merged**.
- **Playback caveat:** the camera builds its playback list at boot. If a newly
  merged file is not visible, reinsert the card (or reboot) and open playback
  again. The merged file is the newest file and is typically at the **END**.
- **Menu layout:**
  - **Page 1:** Multi Exposure (key 42) / Merge (43) / Select (44) / Blend
    (45) / Status
  - **Page 2:** Reset only (slot 1, key 42; slots 2-5 hidden)
  - **FT_MEPS:** newest four captures by exact stem (rows 1-4); row 5 retired;
    no Select All row; automatic default selection; "No frames" anchor
  - **FT_MEBL:** Add / Average / Brightest / Darkest, four popup-free rows;
    page-1 slot 4 / key 45 opens it, Right/OK picks and auto-returns, blocked
    while merging
- **Select** stays page-1 slot 3 (key 44), **Merge** page-1 slot 2 (key 43),
  **Blend** page-1 slot 4 (key 45), **MS_Focus** 3451.

## Slot additions (v0.9.1)

| Offset | Field |
|---|---|
| `+0x1A4` | `name[4][8]` exact 8-char stems, index `((seq-1) & 3)` |
| `+0x1C4` | `folder[4]` u16 `<nnn>` of each stem |
| `+0x1CC` | `sel path[4]` C-owned exact source paths |
| `+0x1DC` | `out path` C-owned output path, four digits at 19..22 |
| `+0x1E0..0x1FF` | free |

`S_NAME`..`S_FOLDER` are ten contiguous words, so the lazy DONE->ARMED re-arm
clears names and folders with one loop. The C state window is
`[slot-0x3000, slot-0x2000)` = `struct me_state`, which is where every path
pointer must point.

## Single-BIN layout

- FSB4 48-byte header.
- C UI/config `.text` at file offset 0x30, padded so the ARM hook install
  entry starts at **0x4000**.
- Install entry (ARM) claims the three stock Ver.5.02 sites, then computes this
  block's body at `block + align8(file_len) + 0x1000`, copies the resident hook
  body from the combined file into that block BSS, zeroes the `0x200`-byte slot
  at `body + 0x2000`, patches count `0xC037D8F0` / merge `0xC0427854` / fopen
  `0xC0365FB0`, flushes the I-cache and publishes MHF2. It never calls
  `cave_alloc`.
- Hook blob ends at **0x596C** (install entry 0x4000 + body 0x168C).
- FT4S page pack appended at **0x5980** (216,927 bytes / `0x34F5F`, **160
  variables**), aligned to a 64-byte cache line.
- `file_len` **0x3A8E0** (239,840 bytes).
- Loader `block` **0x3E900** (256,256 bytes, about 250 KB) = `file_len` plus the
  0x4000 BSS rounded to cache lines. `struct me_state` occupies the first 0x1000
  of that BSS (size includes the config struct, file object, path and the
  identity/path tables; `_Static_assert` enforces `<= 0x1000`); the hook body
  starts at BSS+0x1000 and its slot is at `body + 0x2000` (0x200 bytes / 0x80
  words).
- The C installs the embedded pack from `block + 0x5980` through
  `fpui_install()`; the loader's cached block is the pack's backing store, so
  there is no copy. If that install fails, the C falls back to `fpui_read()` on
  `\fpSup\UI\<sup basename>.BIN`.
- `build.py` compiles twice: pass 1 without `out/mexp_build.h` to learn the hook
  file length, pass 2 with the generated pack offset/size. The pack is aligned
  to 64 bytes and appended; the file is padded to 8 bytes.
- `--no-embed` writes `out/MultiExposure_v0.9.1_split.BIN`, the old split
  layout with no pack. It always uses the `\fpSup\UI\...` fallback.
- `ME_MAGIC` is still `MEP5`; the resident-hook slot magic is still `MHF2`.

## Blends

- `0` Add — Y saturating add, U/V average.
- `1` Average — equal N-frame mean.
- `2` Brightest — per-byte Y maximum, U/V average.
- `3` **Darkest** — per-byte **Y minimum**, U/V average.

Darkest is dispatched by the hook from `S_BLEND == 3`; `R_BLEND` on page 1 opens
FT_MEBL and writes `S_BLEND` on pick.

## Config file

- Path: `\fpSup\MEXP.CFG` (non-`.BIN`, so the loader ignores it).
- Format: 5 little-endian words: magic `MCF1`, enabled (0/1), blend (0..3),
  version 1, checksum `magic ^ enabled ^ blend ^ version`.
- Created by the BIN on first boot (missing/invalid -> defaults + rewrite).
- Read in `sup_entry()` before `slot_config()`. The HDR/fill/bracket-off camera
  setters are not applied on the boot thread; `mexp_open()` runs them on the UI
  thread after the camera is up.
- Written on toggle, blend pick and Reset. A failed card write leaves the RAM
  values in force.
- Deleting the file resets the defaults (Off, Average).

## Critical upgrade note

Remove **all** older Multi Exposure sups and their UI packs before installing
v0.9.1; only one Multi Exposure sup may load.

- v0.9.0: `\fpSup\MultiExposure_v0.9.0.BIN` (no separate UI file)
- v0.8.2: `\fpSup\MultiExposure_v0.8.2.BIN` (no separate UI file)
- v0.8.1: `\fpSup\MultiExposure_v0.8.1.BIN` (no separate UI file)
- v0.8.0: `\fpSup\MultiExposure_v0.8.0.BIN` (no separate UI file)
- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order. If an older sup loads first, it
patches the three sites and v0.9.1's warm install reuses the older body; the old
behavior persists. Remove stale `\fpSup\UI\MultiExposure_*` packs as well.

## Artifacts

- `out/MultiExposure_v0.9.1.BIN` — 239840 bytes, SHA-256
  `4189ff1756281945f4e4849655dc74527926651b88bcebe40b9c7c019b669175`
  (one-BIN product: C + hook + embedded FT4S pack)
- `out/MultiExposure_v0.9.1_UI.BIN` — 216927 bytes, SHA-256
  `0c21cc2a683a6ec71fdfd190687f630e9a8135c567642540f92c687e5ef026d4`
  (internal/test FT4S pack; embedded, not distributed)
- `out/MultiExposure_v0.9.1_split.BIN` — 22908 bytes, SHA-256
  `11f0cabff141f13b3d3222d0888a22d00510273189164733f941d61bd9cec908`
  (emergency split fallback; no pack, reads `\fpSup\UI\...`)
- `SHA256SUMS` — covers the current `src/` files plus the three `out/` build
  artifacts; the release tree lists only the shipped BIN.
- **This release is v0.9.1 (tag v0.9.1).** v0.9.0 remains the previous
  camera-validated release; v0.8.2 the one before it.

## Known limitations

- **Camera unresponsive during a merge:** a 4-frame merge blocks the camera for
  about 15-17 s; wait up to 60 s and do not pull the battery.
- **S1 from Playback** can freeze the custom page beneath and require a battery
  pull; exit with **Play** or stay in the menu.
- **DNG is not mergeable:** only an 8-char stem plus `.JPG`/`.jpg` is recorded;
  merge input and output are JPEG.
- **Merged JPEG has no EXIF/ICC:** a 6000x4000 baseline JPEG from the stock
  encoder and the sources' Y/U/V data, with no EXIF block and no ICC profile.
- **Claim coverage:** `svc->claim` restores stock at a normal power-off; an
  abnormal warm restart without a power-off can leave the veneers resident, and
  the next sup load repairs and re-claims them. If the card is removed after
  such a restart, power-cycle normally once before pulling the card.
- **Playback rescan:** a new merge needs a reboot or card reinsert to appear.
- **Ver.5.02 only**, not the fp L.
- **RAM only:** no flash/settings/PROM writes; a power cycle restores stock.

## Build / test

```sh
python3 build_mexp_ui.py    # internal FT4S pack (v0.9.1 default output)
python3 build.py --no-embed # split BIN first (no pack)
python3 build.py            # one-BIN combined sup last (v0.9.1 default output)
python3 test_mexp_page.py   # real combined sup under the fake v4 loader
python3 test_hook_sup.py    # claim journal + install/block-BSS/slot
python3 test_mexp_hook_multi.py
python3 test_mexp_hook_ring.py
python3 test_mexp_task.py   # exact paths, 10 repeated merges in one boot
python3 test_alignment.py
```

The page test's loader map has no UI file, so a pass proves the embedded pack
installed; it needs the Ver.5.02 firmware image and the full fpSup
loader-v4/uishare tooling checkout. The restored harness has both, and the six
tests above pass. The legacy v0.2.2/v0.2.3 bins used by historical tests are test
fixtures only, not part of the release.

## Restore point

The untouched camera-verified restore point is still
`multiexp/backup/v0.5_menu_layout_verified_2026-12-04/` (v0.5 baseline). This
`onebin/` tree is the v0.9.1 working release and must not overwrite that backup.
The v0.9.0 (previous camera-validated), v0.8.2, v0.8.1, v0.8.0 and v0.7.0
releases are historical releases.
