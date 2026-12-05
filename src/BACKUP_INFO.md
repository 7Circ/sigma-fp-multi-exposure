# Multi Exposure v0.8.0 — Single-BIN Release

**Build date:** 2026-12-05
**Base:** camera-verified v0.5 merge core (2026-12-04 backup); v0.8.0 packages
the v0.7.0 feature set as one BIN.
**Purpose:** ship the FT4S page pack inside the combined FSB4 sup so the end
user installs one `MultiExposure_v0.8.0.BIN`.

## Status

- **Offline tests:** 21/21 passing in this tree. The page test runs with **no
  UI file** in the fake loader, so it proves the embedded install path.
- **Camera (2026-12-05):** the v0.8.0 one-BIN is camera-verified. The sup loaded
  from the loader block at `0xC504F780` (`file_len 0x3B1F8`, `block 0x3D200`,
  FT4S at `+0x4F00`, `ME_MAGIC` read back), with no UI file on the card. The
  page showed **v0.8.0**; Blend opened the four-row FT_MEBL page; Darkest was
  selected and auto-returned. A 2-frame Darkest merge produced Status
  **Merged** and footer **Saved FP000003.JPG** (FP000001/2 already existed),
  with the expected darker result, visible after reboot at the end of the
  playback list. v0.7.0 is a historical release.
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
- Install entry (ARM) validates the stock Ver.5.02 sites, calls
  `cave_alloc(0xF20)`, copies the resident hook body from the combined file
  into the cave, zeroes the 0x180-byte slot at `cave+0xDA0`, patches count
  `0xC037D8F0` / merge `0xC0427854` / fopen `0xC0365FB0`, flushes the I-cache
  and publishes MHF2.
- FT4S page pack appended at **0x4F00** (221,940 bytes).
- `file_len` **0x3B1F8** (242,168 bytes).
- Loader `block` **0x3D200** (250,368 bytes, about 250 KB), which is the
  `file_len` plus the 0x2000 `struct me_state` BSS rounded to cache lines.
- The C installs the embedded pack from `block + 0x4F00` through
  `fpui_install()`; the loader's cached block is the pack's backing store, so
  there is no copy. If that install fails, the C falls back to `fpui_read()`
  on `\fpSup\UI\<sup basename>.BIN`.
- `build.py` compiles twice: pass 1 without `out/mexp_build.h` to learn the
  hook file length, pass 2 with the generated pack offset/size. The pack is
  aligned to 64 bytes and appended; the file is padded to 8 bytes.
- `--no-embed` writes `out/MultiExposure_v0.8.0_split.BIN`, the old split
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
v0.8.0:

- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order. If an older sup loads first, it
patches the three sites and v0.8's warm install reuses the older cave/body; the
old behavior persists. v0.8 must be the only Multi Exposure sup. Remove stale
`\fpSup\UI\MultiExposure_*` packs as well.

## Artifacts

- `out/MultiExposure_v0.8.0.BIN` — 242168 bytes, SHA-256
  `11eaa32422942d9f99258fd46096534d1ea8ccdc5f0b487f80e213fb0107018f`
  (one-BIN product: C + hook + embedded FT4S pack)
- `out/MultiExposure_v0.8.0_UI.BIN` — 221940 bytes, SHA-256
  `6eaebf333450b1e86b61f0f38b547a07bf24191eb2ae1744edb18a5401a1fcf9`
  (internal/test FT4S pack; embedded, not distributed)
- `out/MultiExposure_v0.8.0_split.BIN` — 20164 bytes, SHA-256
  `60f08981eff7695661addabfe318698b9812d935eb3d9f91b886b16530937f1c`
  (emergency split fallback; no pack, reads `\fpSup\UI\...`)
- `SHA256SUMS` — regenerated with the release tree during packaging; the
  internal UI pack is not listed because it is not distributed.

## Build / test

```sh
python3 build_mexp_ui.py    # internal FT4S pack (v0.8.0 default output)
python3 build.py            # one-BIN combined sup (v0.8.0 default output)
python3 test_mexp_page.py   # real combined sup under the fake v4 loader
python3 test_hook_sup.py    # install/cave/slot + count/merge body
python3 test_mexp_hook_multi.py
python3 test_mexp_hook_ring.py
python3 test_alignment.py
```

The full `test_*.py` suite is 21/21 in this tree; the page test's loader map
has no UI file, so a pass proves the embedded pack installed. The legacy
v0.2.2/v0.2.3 bins used by historical tests are test fixtures only, not part
of the release.

## Restore point

The untouched camera-verified restore point is still
`multiexp/backup/v0.5_menu_layout_verified_2026-12-04/` (v0.5 baseline). This
`onebin/` tree is the v0.8.0 working release and must not overwrite that backup.
The v0.7.0 release is a historical release.
