# Multi Exposure v0.8.1 — Single-BIN Release

**Build date:** 2026-12-07
**Base:** camera-verified v0.5 merge core (2026-12-04 backup); v0.8.1 packages
the v0.7.0 feature set as one BIN.
**Purpose:** ship the FT4S page pack inside the combined FSB4 sup so the end
user installs one `MultiExposure_v0.8.1.BIN`.

## What changed in v0.8.1

- **Hook-install fix.** v0.8.0 called the loader's shared
  `cave_alloc(0xF20)`. With the full fpSup sup set loaded, the loader cave
  arena is already partly used, so the allocation returned 0 and the resident
  hook never installed; the UI worked but capture/merge did not. v0.8.1 copies
  the hook body into the sup's **own loader block BSS** at
  `block + align8(file_len) + 0x1000` with the slot at `body + 0xDA0`. There is
  no `cave_alloc`, no second BIN, and no competition for shared cave space.
- **Warm re-entry sync.** `sup_entry()` now calls `slot_config()` after install,
  so a warm re-entry re-arms the slot to the persisted On/Off choice and drops
  the capture window/selection the re-zeroed slot no longer holds.
- **C state window.** `struct me_state` is capped at 0x1000 (it is 0x2A4), so it
  never overlaps the hook body at BSS+0x1000.

## Status

- **Offline tests:** the hook install/slot, count ring, merge machine, and
  `.text` alignment tests pass in this tree. The page test needs the Ver.5.02
  firmware image and the full fpSup loader-v4/uishare tooling checkout; those
  were not present in this build environment, so the page test was not run.
- **Camera (2026-12-07):** the v0.8.1 one-BIN is camera-verified with the **full
  sup set plus USB-Shell** (the configuration that exhausted v0.8.0's shared
  cave). The three stock sites patched and `me_state` reported
  `hook_present=1`; the page build carries **v0.8.1**, Multi Exposure was On, two
  full-resolution JPEGs were counted (last frame `6000x4000`), **Select**
  listed the FP frames, and a merge produced a merged image that was visible
  after reboot. The hook body/slot now live in the sup's own block BSS.
- **History:** v0.8.0 (2026-12-05) was the first single-BIN release and used a
  loader cave; it was camera-verified on a minimal card but its install failed
  with the full sup set. v0.8.1 supersedes it.
- **Packaging:** the release provides only the one BIN and optional source. The
  fpSup loader/menu/card environment is a prerequisite and is not bundled.
- **One BIN:** the FSB4 sup carries the C UI/config body, the resident hook,
  and the FT4S page pack. No UI-copy step for end users.
- **Merge output:** `\DCIM\110SIGMA\FPnnnnnn.JPG` with a low number (first
  `FP000001`). If `FP000001` already exists, the next merge
  collision-increments to `FP000002` (and so on). The numeric file number is
  published through the slot and shown in the footer as `Saved FPnnnnnn.JPG`.
- **Capture counter:** merged files do **not** advance the camera's capture
  counter; the direct FP write and the camera's own numbering are independent.
- **Merge status:** the success state is **Merged** (not Done).
- **Playback caveat:** the camera builds its playback list at boot. If a newly
  merged FP file is not visible, power-cycle (reboot) or reinsert the card and
  open playback again so the card is rescanned. The merged file is the newest
  file and is therefore typically at the **END** of the list.
- **Menu layout:**
  - **Page 1:** Multi Exposure / Merge / Select / Blend / Status
  - **Page 2:** Reset only (slot 1, key 42; slots 2-5 hidden)
  - **FT_MEBL (Blend page):** Add / Average / Brightest / Darkest, four
    popup-free rows; page-1 slot 4 / key 45 opens it, Right/OK picks and
    auto-returns, and it is blocked while merging.
- **Select** stays page-1 slot 3 (key 44), **Merge** page-1 slot 2 (key 43),
  **Blend** page-1 slot 4 (key 45), **MS_Focus** 3451. Select and MS_Focus
  geometry are unchanged.
- **Selection cap:** 4 frames for Average/Add/Brightest/Darkest; the fifth
  toggle is ignored. The hook guard also rejects `S_SEL_COUNT > 4`.

## Single-BIN layout

- FSB4 48-byte header.
- C UI/config `.text` at file offset 0x30, padded so the ARM hook install
  entry starts at **0x4000**.
- Install entry (ARM) validates the stock Ver.5.02 sites, computes this block's
  body at `block + align8(file_len) + 0x1000`, copies the resident hook body
  from the combined file into that block BSS, zeroes the 0x180-byte slot at
  `body+0xDA0`, patches count `0xC037D8F0` / merge `0xC0427854` / fopen
  `0xC0365FB0`, flushes the I-cache and publishes MHF2. It never calls
  `cave_alloc`.
- The warm path accepts only a count target equal to this block's body with an
  MHF2 slot; a different body (or a fresh block address) is recopied and
  repatched. The slot magic is checked before the body is trusted.
- FT4S page pack appended at **0x4F00** (221,940 bytes).
- `file_len` **0x3B1F8** (242,168 bytes).
- Loader `block` **0x3D200** (250,368 bytes, about 250 KB), which is the
  `file_len` plus the 0x2000 BSS rounded to cache lines. `struct me_state`
  occupies the first 0x1000 of that BSS (size 0x2A4); the hook body starts at
  BSS+0x1000 and its slot ends at BSS+0x1F20.
- The C installs the embedded pack from `block + 0x4F00` through
  `fpui_install()`; the loader's cached block is the pack's backing store, so
  there is no copy. If that install fails, the C falls back to `fpui_read()`
  on `\fpSup\UI\<sup basename>.BIN`.
- `build.py` compiles twice: pass 1 without `out/mexp_build.h` to learn the
  hook file length, pass 2 with the generated pack offset/size. The pack is
  aligned to 64 bytes and appended; the file is padded to 8 bytes.
- `--no-embed` writes `out/MultiExposure_v0.8.1_split.BIN`, the old split
  layout with no pack. It always uses the `\fpSup\UI\...` fallback.
- `ME_MAGIC` is still `MEP5`, the resident-hook slot magic is still `MHF2`,
  and the slot layout is unchanged.

## Blends

- `0` Add — Y saturating add, U/V average.
- `1` Average — equal N-frame mean.
- `2` Brightest — per-byte Y maximum, U/V average.
- `3` **Darkest** — per-byte **Y minimum**, **U/V average**.

Darkest is dispatched by the hook from `S_BLEND == 3`; `R_BLEND` on page 1
opens FT_MEBL and writes `S_BLEND` on pick.

## Critical upgrade note

Remove **all** older Multi Exposure sups and their UI packs before installing
v0.8.1. In particular, remove `\fpSup\MultiExposure_v0.8.0.BIN`; only one
Multi Exposure sup may load.

- v0.8.0: `\fpSup\MultiExposure_v0.8.0.BIN` (no separate UI file)
- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order. If an older sup loads first, it
patches the three sites and v0.8.1's warm install reuses the older body; the
old behavior persists. v0.8.1 must be the only Multi Exposure sup. Remove stale
`\fpSup\UI\MultiExposure_*` packs as well.

## Artifacts

- `out/MultiExposure_v0.8.1.BIN` — 242168 bytes, SHA-256
  `ca18fed9fa08519213dc43d4f3c8ba0362fdc9a3bba074a4aa536ae7d9a4ad74`
  (one-BIN product: C + hook + embedded FT4S pack)
- `out/MultiExposure_v0.8.1_UI.BIN` — 221940 bytes, SHA-256
  `ee7074a11f6b91502d1c2102fc3e4eaa11c390f11e3db5ef40b632da1a995b21`
  (internal/test FT4S pack; embedded, not distributed)
- `out/MultiExposure_v0.8.1_split.BIN` — 20164 bytes, SHA-256
  `7fe46cbcb8c842a9a49ae301e12eaa86eb7b0124e6dacfa85603e0a2e8b5db06`
  (emergency split fallback; no pack, reads `\fpSup\UI\...`)
- `SHA256SUMS` — regenerated with the release tree during packaging; the
  internal UI pack is not listed because it is not distributed.

## Build / test

```sh
python3 build_mexp_ui.py    # internal FT4S pack (v0.8.1 default output)
python3 build.py            # one-BIN combined sup (v0.8.1 default output)
python3 test_mexp_page.py   # real combined sup under the fake v4 loader
python3 test_hook_sup.py    # install/block-BSS/slot + count/merge body
python3 test_mexp_hook_multi.py
python3 test_mexp_hook_ring.py
python3 test_alignment.py
```

The hook install/ring/merge/alignment tests pass in this tree. The page test's
loader map has no UI file, so a pass proves the embedded pack installed; it
needs the Ver.5.02 firmware image and the full fpSup loader-v4/uishare tooling
checkout, so it was not run in this build environment. The legacy
v0.2.2/v0.2.3 bins used by historical tests are test fixtures only, not part
of the release.

## Restore point

The untouched camera-verified restore point is still
`multiexp/backup/v0.5_menu_layout_verified_2026-12-04/` (v0.5 baseline). This
`onebin/` tree is the v0.8.1 working release and must not overwrite that backup.
The v0.8.0 and v0.7.0 releases are historical releases.
