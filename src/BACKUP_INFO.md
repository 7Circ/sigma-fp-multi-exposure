# Multi Exposure v0.9.0 — Single-BIN Release

**Build date:** 2026-12-10 (full camera matrix validated on a physical SIGMA fp
Ver.5.02)
**Base:** camera-validated v0.5 merge core (2026-12-04 backup) and the
camera-validated v0.8.2 one-BIN menu merge (2026-12-09).
**Purpose:** ship the FT4S page pack inside the combined FSB4 sup so the end
user installs one `MultiExposure_v0.9.0.BIN`, and run the whole merge from the
menu with no Playback step, using automatic capture-window selection instead of
a Select All row.

## What changed in v0.9.0

- **Automatic capture-window selection (no Select All row).** FT_MEPS has **no
  Select All row**. Rows 1-4 are the newest four captures; row 5 is retired
  (kept in the pack, never shown). Every visible frame with a known FP number is
  selected by default when the capture window changes (a new save or a late ring
  number); a user toggle persists while the window is unchanged. Keys 1-4 toggle
  one frame, and an empty picker keeps a visible **No frames** row as the
  MENU/focus anchor. The hook's 2..4 merge guard is unchanged. **Merge also runs
  the auto-selection**, so merging right after 2-4 captures needs no picker
  visit.
- **Menu-only merge.** Page-1 **Merge** (slot 2, key 43) starts a parked merge
  task created at boot / UI-open (priority 28, stack `0x2000`). The task reads,
  blends, encodes and writes while the menu stays live. No Playback and no Play
  press are required.
- **Live progress.** A 200 ms `MX_Tick` timer (started on page entry; invisible
  off-page) drives `mexp_tick` about five times a second. It polls `S_MERGE` /
  `S_T_PROG` and the slot state and updates the Status row and footer. The
  parked merge task does **not** call the GUI progress setter (no
  `post_prog`/`F_POST`); it only writes `S_T_PROG`, and the 200 ms tick relays
  that to the visible footer bar `MX_ProgW` (0..300). This removed the last
  non-UI-task GUI call. The footer carries a **300x16 accent track at footer
  `(570,42)`** whose fill binds to the new **`MX_ProgW`** variable (index 159,
  0..300 design units), driven by the 200 ms tick. Status shows **Developing
  k/N**, then **Merged**; the footer shows **Saved FPnnnnnn.JPG**. **`MX_Prog`**
  (index 157) remains the parked task's silent 0..100 echo: merge start posts
  `MX_ProgW=0`, and `S_T_PROG` 40/90/100 maps to `MX_ProgW` 120/270/300. (The bar
  previously lived in the row container and was invisible behind the Status row;
  it now lives in the footer.)
- **Single-press On/Off.** FT_MEXP page-1 slot 1 (key 42) is a popup-free
  jump/key row. Pressing it toggles `enabled` immediately through
  `enabled_set()`: reset captured/selection, `slot_config()`,
  `apply_camera()`, status refresh, and a config save. The old
  `MX_Choice1`/`mexp_choice1` popup watcher is retired; the `MX_Choice<k>`
  variables stay in the pack only to keep the variable order.
- **Persisted `\fpSup\MEXP.CFG`.**  A 20-byte binary file (magic `MCF1`,
  version 1, enabled, blend, XOR checksum) created by the BIN on first boot.
  `cfg_load()` runs in `sup_entry()` before `slot_config()`; a missing,
  invalid or unreadable file is replaced with the defaults (Off, Average) and
  the RAM defaults stay if the write fails.  The file is written on toggle,
  blend pick and Reset through the loader's own card-writer pattern
  (`f_ctor(obj, DRIVE_SD 1)`, `f_open` mode `7`, `f_write`, `f_close`,
  `f_dtor`).  Deleting the file resets the defaults; it is not a download.
- **Lazy post-merge re-arm.** The count hook (site 1) treats the first save
  while the slot is DONE (state 3) as a fresh sequence: it atomically claims
  3->1 (`ldrex`/`strex`, base-only form), zeroes `S_COUNT` and the 10-word ring
  region (`0x3C..0x63`), then records that save as sequence 1. The fopen hook
  is unchanged. No Reset or reboot is needed to keep shooting: the **Merged /
  Saved** message stays until that next shot, and the C's refresh clears the
  finished progress bar to 0 when the capture window changes. Error state 4
  still requires **Reset** (it is not auto-recovered).
- **Version v0.9.0** in the page text, BIN/UI pack names, tests, README,
  BACKUP_INFO and the release tree.
- **Build order:** `build_mexp_ui.py` first, then `build.py` (split first with
  `--no-embed`, embedded build last so `out/mexp_build.h` matches the shipped
  BIN).

## Merge engine (menu task)

Per selected frame (2-4, selection order):

- read the source JPEG into a 24 MiB file-class buffer (class `0xB`); the
  camera's 6064x4042 stills run 9-15 MB, so the cap has headroom;
- construct/decode via the in-place Sigpro chain;
- frame 0 copies into the 48 MB type-9 accumulator; later frames blend in;
- encode into the 80 MB type-9 work buffer;
- write `\DCIM\110SIGMA\FPnnnnnn.JPG` (mode `0x402`, 1000 tries, `F_WRITE`
  then `F_DTOR(2)`, no `F_CLOSE`);
- free acc/work/jpeg and set state 3.

**Errors** are published as a short footer text: **Bad request**,
**Open/Read failed**, **Bad size**, **Decode failed**, **Blend failed**,
**Encode failed**, **Write failed**, **Alloc failed**.

**State-5 fallback.** If the task cannot be created (`task_ok=0`), Merge arms
the legacy state-5 path and the footer shows **"Play to merge"**: press Play
once to run the camera-confirmed Play flow. The task create is retried on the
next page open.

## Stability fixes (2026-12-09; final 2026-12-10)

- **No GUI progress setter in the parked task (2026-12-10):** the parked merge
  task no longer calls the GUI progress setter (`post_prog`/`F_POST`). It writes
  only `S_T_PROG`; the 200 ms UI tick relays that value to the visible footer
  bar `MX_ProgW` (0..300). This removed the last non-UI-task GUI call.
- **Arm clears stale task words (2026-12-10):** `slot_arm_merge` clears the
  stale task stage/frame/err/hb/prog words (not the buffer handles) on every new
  request, so a fresh merge cannot read a leftover result.
- **Sigpro decode-object free, root fix (2026-12-10):** the `0x50`-byte
  `XC_SigproJpegDecomp` object allocated per frame by `F_POOL` is now released
  after every decode via the stock scalar deleting destructor
  `0xC0426B00(obj, r1=3)`, returning the block to the 8-cell `OpNew` pool.
  Previously 8 decodes (2 merges x 4 frames) exhausted the pool and the 9th
  `F_POOL` hit the firmware fatal infinite loop, so the third merge hung at
  **Developing 0/4**. The offline task test models the 8-cell pool (peak <= 1
  live, alloc == release, r1 == 3) and proves the old path exhausts at decode 9.
- **Automatic selection window:** `selection_default()` runs whenever the
  capture window changes and on Merge, so no picker visit is required; a user
  toggle is preserved while the window is unchanged. `selection_revalidate()`
  drops numbers that leave the window.
- **Config overwrite:** mode `0x402` fails when the file already exists;
  `MEXP.CFG` now uses mode 7 (create/overwrite), matching the loader's card
  writer.
- **UI-thread file writer:** removed the `F_FMGR`/`F_VOL` manager/volume
  lookup from the config write and mirrored the loader's proven sequence:
  `f_ctor(obj, DRIVE_SD) -> f_open(mode 7) -> f_write -> f_close -> f_dtor`.
- **Boot-thread camera setters removed:** the persisted-On `apply_camera()`
  in `sup_entry()` was the intermittent boot instability.  The HDR/fill/
  bracket setters now run on the UI thread when the page opens
  (`mexp_open`) and on toggle.
- **Task buffer lifetime:** the parked task frees its 48 MB accumulator, 80 MB
  work buffer and 24 MiB JPEG buffer on the success and every error path, so
  memory returns to the system after each merge; a second merge works without a
  reboot.
- **Merge output close:** the hook writes with `F_WRITE` then `F_DTOR(2)`,
  with no `F_CLOSE`, matching the v0.8.1 resource handling.
- **Output search:** `FILE_TRIES` is 1000 (was 12).  `mpath` increments in place
  across merges within a boot and restarts at `FP000000` (first output
  `FP000001`) after a boot.
- **Error-text map audited complete:** all 8 error exits publish a non-empty
  text. Error 8 is shared by the decode/blend paths; errors 9 and 10 both
  publish **Encode failed**.
- **200 ms page timer has no page-leave Stop:** no proven leave-event donor
  exists in the fpSup tree. Known limitation: the tick keeps running invisibly
  off-page. Do not invent a leave event.
- **Stock Playback S1 hazard (camera-confirmed 2026-12-09):** opening stock
  Playback and exiting with the half shutter (**S1**) can freeze the custom page
  beneath and require a battery pull.  Exit Playback with **Play** or stay in the
  menu.  The menu-only flow never enters Playback, so it does not hit this; the
  fallback Play flow must also exit with Play, not S1.
- **Merge-duration caveat (2026-12-10):** during a 4-frame merge the camera is
  unresponsive for roughly **15-17 s** while it decodes and encodes. The screen
  can look stuck at **Developing k/N**, and USB/shell reads starve. Do **not**
  pull the battery; wait up to about 60 s. The merge completes.

## Status

- **Offline tests:** all **six** runnable suites pass in this tree:
  `test_mexp_page.py` (embedded pack, single-press toggle, automatic
  capture-window selection, empty-picker anchor, merge guards, blend page,
  persisted MEXP.CFG create/read/write/fallback), `test_hook_sup.py`,
  `test_mexp_hook_ring.py`, `test_mexp_hook_multi.py`, `test_mexp_task.py`,
  `test_alignment.py`. `test_mexp_task.py` includes a
  **10-repeated-merges-in-one-boot** test. The page test needs the Ver.5.02
  image and the fpSup loader-v4/uishare tooling; the restored harness has both.
- **Camera (2026-12-10):** the final v0.9.0 build passed the full camera matrix
  on a physical SIGMA fp **Ver.5.02** on 2026-12-10: 10 merges in one boot with
  2/3/4 frames and all four blends (Add/Average/Brightest/Darkest), the lazy
  post-merge auto re-arm flow (merge, shoot new photos, merge again with no
  Reset or reboot), MEXP.CFG persistence across battery pulls (On+Darkest
  survives; Reset->Off+Average survives), the off-page timer and warm re-entry,
  and the footer bar, with no freeze. The 4-frame merge keeps the camera
  unresponsive for about 15-17 s while it decodes and encodes; wait up to 60 s
  and do not pull the battery. v0.8.2 remains the previous camera-validated
  release.
- **v0.8.2 (2026-12-09, previous release):** camera-validated menu-only merge —
  two 2-frame sets merged live from the menu with no Playback; a 4-frame
  **Brightest** merge and a second 2-frame merge without a reboot produced valid
  6000x4000 outputs. Sources were 9-15 MB JPEGs.
- **v0.8.1 (2026-12-07):** camera-verified with the full sup set + USB-Shell;
  the three stock sites were patched, `hook_present=1`, two full-res JPEGs
  were counted, Select listed the FP frames, and a merge produced an image
  visible after reboot.  v0.8.1 fixed the v0.8.0 shared-cave install failure.
- **v0.8.0 (2026-12-05):** first single-BIN release; used `cave_alloc(0xF20)`
  and failed to install with the full sup set.  Superseded by v0.8.1.
- **Packaging:** the release provides only the one BIN and optional source.
  The fpSup loader/menu/card environment is a prerequisite and is not
  bundled.
- **One BIN:** the FSB4 sup carries the C UI/config body, the resident hook,
  the parked merge task, and the FT4S page pack.  No UI-copy step for end
  users.
- **Merge output:** `\DCIM\110SIGMA\FPnnnnnn.JPG` with a low number (first
  `FP000001`).  If `FP000001` already exists, the next merge
  collision-increments to `FP000002` (and so on).  The numeric file number is
  published through the slot and shown in the footer as `Saved FPnnnnnn.JPG`.
- **Capture counter:** merged files do **not** advance the camera's capture
  counter; the direct FP write and the camera's own numbering are independent.
- **Merge status:** the success state is **Merged** (not Done).
- **Merge flow:** after **Merge** the task starts immediately; there is no
  **"Play to merge"** step and no Playback.  The page reads **Developing
  k/N**, then **Merged / Saved FPnnnnnn.JPG**.  If the task could not be
  created, the footer falls back to **"Play to merge"** (state 5) and Play
  starts the camera-confirmed Play flow.
- **Playback caveat:** the camera builds its playback list at boot.  If a newly
  merged FP file is not visible, reinsert the card (or reboot) and open playback
  again so the card is rescanned.  The merged file is the newest file and is
  therefore typically at the **END** of the list.
- **Menu layout:**
  - **Page 1:** Multi Exposure (key 42) / Merge (43) / Select (44) / Blend
    (45) / Status
  - **Page 2:** Reset only (slot 1, key 42; slots 2-5 hidden)
  - **FT_MEPS:** newest four captures (rows 1-4); row 5 retired/hidden; no
    Select All row; automatic default selection; "No frames" anchor when empty
  - **FT_MEBL:** Add / Average / Brightest / Darkest, four popup-free rows;
    page-1 slot 4 / key 45 opens it, Right/OK picks and auto-returns, and it
    is blocked while merging.
- **Select** stays page-1 slot 3 (key 44), **Merge** page-1 slot 2 (key 43),
  **Blend** page-1 slot 4 (key 45), **MS_Focus** 3451.
- **Selection cap:** 4 frames for Average/Add/Brightest/Darkest.  The picker
  shows at most the newest four; the hook guard also rejects `S_SEL_COUNT > 4`.

## Single-BIN layout

- FSB4 48-byte header.
- C UI/config `.text` at file offset 0x30, padded so the ARM hook install
  entry starts at **0x4000**.
- Install entry (ARM) validates the stock Ver.5.02 sites, computes this block's
  body at `block + align8(file_len) + 0x1000`, copies the resident hook body
  from the combined file into that block BSS, zeroes the `0x200`-byte slot at
  `body + 0x2000`, patches count `0xC037D8F0` / merge `0xC0427854` / fopen
  `0xC0365FB0`, flushes the I-cache and publishes MHF2. It never calls
  `cave_alloc`.
- The warm path accepts only a count target equal to this block's body with an
  MHF2 slot; a different body (or a fresh block address) is recopied and
  repatched. The slot magic is checked before the body is trusted.
- FT4S page pack appended at **0x58C0** (216,927 bytes / `0x34F5F`, **160
  variables**).
- `file_len` **0x3A820** (239,648 bytes).
- Loader `block` **0x3E840** (256,064 bytes, about 250 KB), which is the
  `file_len` plus the 0x4000 BSS rounded to cache lines. `struct me_state`
  occupies the first 0x1000 of that BSS (size includes the config struct,
  file object and 16-byte path, still well under 0x1000); the hook body starts
  at BSS+0x1000 and its slot is at `body + 0x2000` (0x200 bytes / 0x80 words).
- The C installs the embedded pack from `block + 0x58C0` through
  `fpui_install()`; the loader's cached block is the pack's backing store, so
  there is no copy. If that install fails, the C falls back to `fpui_read()`
  on `\fpSup\UI\<sup basename>.BIN`.
- `build.py` compiles twice: pass 1 without `out/mexp_build.h` to learn the
  hook file length, pass 2 with the generated pack offset/size. The pack is
  aligned to 64 bytes and appended; the file is padded to 8 bytes.
- `--no-embed` writes `out/MultiExposure_v0.9.0_split.BIN`, the old split
  layout with no pack. It always uses the `\fpSup\UI\...` fallback.
- `ME_MAGIC` is still `MEP5`; the resident-hook slot magic is still `MHF2`.

## Blends

- `0` Add — Y saturating add, U/V average.
- `1` Average — equal N-frame mean.
- `2` Brightest — per-byte Y maximum, U/V average.
- `3` **Darkest** — per-byte **Y minimum**, **U/V average**.

Darkest is dispatched by the hook from `S_BLEND == 3`; `R_BLEND` on page 1
opens FT_MEBL and writes `S_BLEND` on pick.

## Config file

- Path: `\fpSup\MEXP.CFG` (non-`.BIN`, so the loader ignores it).
- Format: 5 little-endian words: magic `MCF1`, enabled (0/1), blend (0..3),
  version 1, checksum `magic ^ enabled ^ blend ^ version`.
- Created by the BIN on first boot (missing/invalid -> defaults + rewrite).
- Read in `sup_entry()` before `slot_config()`.  The HDR/fill/bracket-off
  camera setters are no longer applied on the boot thread; `mexp_open()` runs
  them on the UI thread after the camera is up.
- Written on toggle, blend pick and Reset.  A failed card write leaves the RAM
  values in force.
- Deleting the file resets the defaults (Off, Average).

## Critical upgrade note

Remove **all** older Multi Exposure sups and their UI packs before installing
v0.9.0. In particular, remove `\fpSup\MultiExposure_v0.8.2.BIN`; only one Multi
Exposure sup may load.

- v0.8.2: `\fpSup\MultiExposure_v0.8.2.BIN` (no separate UI file)
- v0.8.1: `\fpSup\MultiExposure_v0.8.1.BIN` (no separate UI file)
- v0.8.0: `\fpSup\MultiExposure_v0.8.0.BIN` (no separate UI file)
- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order. If an older sup loads first, it
patches the three sites and v0.9.0's warm install reuses the older body; the
old behavior persists. v0.9.0 must be the only Multi Exposure sup. Remove stale
`\fpSup\UI\MultiExposure_*` packs as well.

## Artifacts

- `out/MultiExposure_v0.9.0.BIN` — 239648 bytes, SHA-256
  `8a7877a891d014ddebc1ac1b8224a7419204e170076082d4ce2df940579207cd`
  (one-BIN product: C + hook + embedded FT4S pack)
- `out/MultiExposure_v0.9.0_UI.BIN` — 216927 bytes, SHA-256
  `5e028968e801b6c7e69702ec6f46eb8dd4a7815d9132282ff5cf8d403a0e8b4c`
  (internal/test FT4S pack; embedded, not distributed)
- `out/MultiExposure_v0.9.0_split.BIN` — 22680 bytes, SHA-256
  `f09423984875dfa91f0f6d7f484fdcccc729baa99422e7088c2c421b1eb5c6ab`
  (emergency split fallback; no pack, reads `\fpSup\UI\...`)
- `SHA256SUMS` — regenerated with the release tree during packaging; the
  internal UI pack is not listed because it is not distributed.
- **This release is v0.9.0 (tag v0.9.0).**  This tree is the v0.9.0 working release
  (full camera matrix validated); v0.8.2 remains the previous camera-validated
  build.

## Build / test

```sh
python3 build_mexp_ui.py    # internal FT4S pack (v0.9.0 default output)
python3 build.py --no-embed # split BIN first (no pack)
python3 build.py            # one-BIN combined sup last (v0.9.0 default output)
python3 test_mexp_page.py   # real combined sup under the fake v4 loader
python3 test_hook_sup.py    # install/block-BSS/slot + count/merge body
python3 test_mexp_hook_multi.py
python3 test_mexp_hook_ring.py
python3 test_mexp_task.py   # parked merge task, 10 repeated merges in one boot
python3 test_alignment.py
```

The page test's loader map has no UI file, so a pass proves the embedded pack
installed; it needs the Ver.5.02 firmware image and the full fpSup
loader-v4/uishare tooling checkout.  The restored harness has both, and the
six tests above pass.  The legacy v0.2.2/v0.2.3 bins used by historical tests
are test fixtures only, not part of the release.

## Restore point

The untouched camera-verified restore point is still
`multiexp/backup/v0.5_menu_layout_verified_2026-12-04/` (v0.5 baseline). This
`onebin/` tree is the v0.9.0 working release and must not overwrite that backup.
The v0.8.2 (previous, camera-validated), v0.8.1, v0.8.0 and v0.7.0 releases are
historical releases.
