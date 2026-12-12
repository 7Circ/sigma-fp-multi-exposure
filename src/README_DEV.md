# Multi Exposure for SIGMA fp

## v0.9.1 one-BIN (current, camera-validated 2026-12-12)

v0.9.1 is the **naming-identity** release. It merges the camera's own stills
whatever their name scheme, reads each frame by its exact folder and 8-char
stem, and writes the result next to its sources under the first selected
source's 4-char prefix with the next free number. All three stock sites are now
claimed from the loader, so a normal power-off restores the stock code. Every
v0.9.0 feature is retained: menu-only merge, automatic newest-four picker, live
footer progress, `MEXP.CFG` persistence and the lazy post-merge re-arm.

Camera status (2026-12-12): the build loaded with a
`\fpSup\LOAD.LOG` line `0A <block> 00000003 MultiExposure_v0.9.1.BIN` (`nc=3`:
the three exclusive site claims) and merged `\DCIM\110SIGMA\_FP09281.JPG` from
`_FP09278.JPG`, `_FP09279.JPG` and `_FP09280.JPG`. The footer read
**Saved _FP09281.JPG**, Status read **Merged**, and the output was a 6000x4000
baseline JPEG. All six offline suites pass.

The v0.9.0 camera matrix (10 merges in one boot, 2/3/4 frames, all four blends,
`MEXP.CFG` across battery pulls, warm re-entry, footer bar, no freeze) remains
the functional baseline: v0.9.1 changes capture identity, output naming and site
ownership only, not the merge engine, the picker model or the persistence path.

### Camera file names (new in v0.9.1)

The camera writes a still as `<4-char prefix><4 ASCII digits>.JPG`:

- sRGB JPEG: `FP00` prefix, e.g. `FP009262.JPG`;
- AdobeRGB JPEG: `_FP0` prefix, e.g. `_FP09278.JPG`;
- `SDIM` prefix, e.g. `SDIM9263.JPG`.

Both **File Numbering** modes work (Continuous and Auto Reset), and the folder
rolls at 9999 (`100SIGMA`, `101SIGMA`, ... `999SIGMA`). Nothing is derived from
the camera's counter: the file-open hook records the exact stem and the exact
`<nnn>` folder of the write, so the numbering mode cannot change what is read or
written.

The file-open hook (site 3, `0xC0365FB0`) runs only on a **write** open while
the slot is armed and a capture is pending. The basename must be exactly 13
bytes including the NUL: an 8-char stem (4 prefix bytes plus four ASCII digits)
and `.JPG`/`.jpg` (case-folded). A `.DNG`, a 7- or 9-char stem, or a non-numeric
tail is ignored, and that capture keeps no name record. The hook stores:

- the 8-char stem in `S_NAME` (`+0x1A4`, four 8-byte rows, index
  `((seq-1) & 3)`);
- the `<nnn>` folder in `S_FOLDER` (`+0x1C4`, four u16 rows, same index);
- the numeric tail in the 8-entry `S_RING` for the Play fallback.

The count hook clears the identity row for each new capture, so a rejected or
missing open cannot inherit the record of the capture that held that index four
shots ago. The picker rows (**FT_MEPS**) show the exact stem the hook recorded:
`FP009262`, `_FP00053`, `SDIM9263`, `FP000000`.

### Exact source paths and duplicate tails (new in v0.9.1)

At Merge the C builds, inside `struct me_state`, one full source path per
selected frame — `\DCIM\<nnn>SIGMA\<stem>.JPG`, 27 characters plus NUL in
`sel_path[4][32]` — and one output path in `out_path[32]`. It publishes their
addresses at `S_SEL_PATH` (`+0x1CC`, four pointers, same order as `S_SEL_FP`)
and `S_OUT_PATH` (`+0x1DC`). The hook accepts a path pointer only inside the C
state window `[slot-0x3000, slot-0x2000)` (`path_valid`), so a zero or stale
pointer fails as a clean **Bad request** and never reads arbitrary RAM.

The parked task reads those exact paths. The numeric template, its six-digit
formatter (`path_num`) and the `\DCIM\110SIGMA\FP000000.JPG` seed are gone.
Selection is keyed by capture **sequence**, not by number, so
`111SIGMA\FP001234.JPG` and `112SIGMA\FP001234.JPG` are two independent rows
with the same tail: both are selectable, both are read, and a tail of `0000` is
a valid name. The numeric tails stay published in `S_SEL_FP` only for the
camera Play fallback, which still jumps by file number.

### Output naming (new in v0.9.1)

The output follows the **first selected source**:

- folder — that source's `<nnn>SIGMA`;
- prefix — that source's four prefix bytes (`FP00`, `_FP0`, `SDIM`, ...);
- number — one past the highest tail among the **selected frames that share
  that prefix**. Selected frames with a different prefix are ignored for the
  seed.

So `_FP09278/79/80` in `110SIGMA` produce `\DCIM\110SIGMA\_FP09281.JPG`, and
`_FP00053/_FP00058` plus `SDIM9263` produce `_FP00059.JPG` (the `SDIM` name is
ignored). The C seeds the last used tail at digits 19..22 of `out_path`;
`write_output` increments those digits before its first open, so the file is
`max+1`. A collision increments again, up to `FILE_TRIES` (1000); a seed of
9999 wraps to 0001, never 0000. Merged files still do **not** advance the
camera's capture counter.

### Footer name (new in v0.9.1)

On success the footer prints **Saved <basename>**: the last 12 characters of the
path actually written (`Saved _FP09281.JPG`, `Saved FP000001.JPG`). It no
longer formats `S_FILENO` into six digits, so the footer always names the file
on the card, whatever prefix the sources used.

### Merge guards (new and fixed in v0.9.1)

- **No numbers** — no capture identity at all (`cap_n == 0`, or
  `sel_auto_nums == 0`). Fix: a count-hook save whose file open was rejected
  used to leave `cap_n > 0`, so Merge armed a merge that the hook then aborted
  with an error. It now refuses up front with the correct message.
- **Pick 2-4** — fewer than two frames selected.
- **No numbers** — a selection whose records left the newest-four window.
- **Playback unsupported** — only on the Play fallback (`task_ok == 0`) when two
  selected tails collide across folders or a tail is 0000; that flow can only
  jump by numeric file number, so it refuses instead of arming a merge the hook
  would abort at state 4.

### Power-off restore: `svc->claim` (new in v0.9.1)

The install entry claims all three sites from the Loader v4
`svc->claim(addr, len = 8, stock_words, SL_EXCL)` **before** it writes any
veneer:

- count `0xC037D8F0`, merge `0xC0427854`, file open `0xC0365FB0`;
- the loader journals the two stock words per site and writes them back at
  power-off, so stock code returns on a normal power-off;
- a site that differs from stock (a stale veneer from an earlier boot) is
  repaired to stock before the claim is journaled, and the install then
  repatches it;
- a refused claim (conflict with another sup) aborts the install: no body copy,
  no `MHF2`, and Merge reports **Enable first** because no hook is present.
  There is still no `cave_alloc` and no second BIN.

The claim count appears in the `LOADED` line of `LOAD.LOG`; `00000003` means the
three exclusive site claims.

### Retained v0.9.0 features

- **Menu-only merge.** Page-1 **Merge** (slot 2, key 43) starts a parked merge
  task created at boot / UI-open (priority 28, stack `0x2000`). The task reads
  each selected frame, blends, encodes and writes the output while the menu
  stays live. No Playback and no Play press are needed.
- **Live progress.** A 200 ms `MX_Tick` timer (started on page entry; invisible
  off-page) drives `mexp_tick`, which polls `S_MERGE` / `S_T_PROG` and the slot
  state to update the Status row and footer. The parked merge task does **not**
  touch the GUI: it only writes `S_T_PROG`, and the 200 ms UI tick relays it to
  the visible footer bar `MX_ProgW`. The footer carries a 300x16 accent
  progress track at footer `(570,42)`; its fill binds to `MX_ProgW` (variable
  index 159, 0..300 design units). Status shows **Developing k/N**, then
  **Merged**; the footer shows **Saved <basename>**. `MX_Prog` (index 157)
  remains the parked task's silent 0..100 echo; merge start posts `MX_ProgW=0`,
  and `S_T_PROG` 40/90/100 maps to `MX_ProgW` 120/270/300.
- **Single-press On/Off.** The Multi Exposure row on page 1 (slot 1, key 42)
  toggles immediately (no Off/On popup). A toggle resets the capture window and
  selection, re-arms the slot, applies the HDR/fill/bracket-off setters and
  persists the choice.
- **Automatic picker.** FT_MEPS has **no Select All row**: rows 1-4 are the
  newest four captures and row 5 is retired (kept in the pack, never shown).
  Every visible frame with a known name is selected by default when the capture
  window changes (a new save or a late name record); a user toggle then persists
  while the window is unchanged. Keys 1-4 toggle one frame, and an empty picker
  keeps a visible **No frames** row as the MENU/focus anchor. The hook's 2..4
  merge guard is unchanged. **Merge also runs the auto-selection**, so merging
  right after 2-4 captures needs no picker visit.
- **Persisted settings.** `\fpSup\MEXP.CFG` is a 20-byte binary file (magic
  `MCF1`) the BIN creates on first boot. It stores **On/Off** and **Blend**
  (Add/Average/Brightest/Darkest). The sup reads it at boot, writes it on
  toggle, blend pick and Reset, and falls back to the RAM defaults (Off,
  Average) if the card read/write fails or the file is invalid. It is generated
  by the BIN, **not a download**; deleting it resets the defaults.
- **Lazy post-merge re-arm.** The count hook (site 1) treats the first save
  while the slot is DONE (state 3) as a fresh sequence: it atomically claims
  3->1 (`ldrex`/`strex`, base-only form), zeroes `S_COUNT`, the 10-word ring
  region (`0x3C..0x63`) and the 10-word identity table (names plus folders),
  then records that save as sequence 1. No Reset or reboot is needed to keep
  shooting: the **Merged / Saved** message stays until that next shot, and the
  C's refresh clears the finished progress bar to 0 when the capture window
  changes. Error state 4 still requires **Reset** (it is not auto-recovered).

One FSB4 file is the whole end-user product:
`out/MultiExposure_v0.9.1.BIN` (239,840 bytes, SHA-256
`4189ff1756281945f4e4849655dc74527926651b88bcebe40b9c7c019b669175`). It
carries the C UI/config body, the resident ARM hook, and the FT4S page pack in
one loaded block. There is no separate UI pack to copy.

- pack at file offset `0x5980` (216,927 bytes / `0x34F5F`, 160 variables)
- hook blob ends at `0x596C`; hook body `0x168C` bytes (5772)
- `file_len` `0x3A8E0` (239,840 bytes)
- loader `block` `0x3E900` (256,256 bytes, about 250 KB) = `file_len` + `0x4000`
  BSS, rounded to 64 bytes

The C `sup_entry()` installs the pack from `block + 0x5980` through
`fpui_install()`. The loader's cached block is the pack's backing store, so
there is no copy. If the embedded install fails, the C falls back to
`fpui_read()` on `\fpSup\UI\<sup basename>.BIN`. The split build
(`out/MultiExposure_v0.9.1_split.BIN`, 22,908 bytes) has no pack and always
takes that file path.

`out/MultiExposure_v0.9.1_UI.BIN` (216,927 bytes, SHA-256
`0c21cc2a683a6ec71fdfd190687f630e9a8135c567642540f92c687e5ef026d4`) is
internal/test only; it is embedded by `build.py` and is not distributed. The
release provides only the sup BIN and optional source; the fpSup loader/menu/
card environment is a prerequisite and is not bundled.

Page 2 is **Reset only** (slot 1, key 42). Page 1 is Multi Exposure / Merge /
Select / Blend / Status: Multi Exposure is slot 1 (key 42), Merge slot 2
(key 43), Select slot 3 (key 44), Blend slot 4 (key 45), Status slot 5.
`MS_Focus` stays 3451. At most **4** frames can be selected, for every blend.

**Darkest** is blend 3: per-byte **Y minimum** with **U/V average**. Page-1
slot 4 (key 45) opens **FT_MEBL**, a popup-free blend page with four rows:
Add / Average / Brightest / Darkest. Right/OK picks a row and the page
auto-returns to FT_MEXP; the page is blocked while a merge is running.

Flow (menu-only):

1. **fpSup -> Multi Exposure -> press the Multi Exposure row once** (On).
2. Take X separate stills (2-4 to merge).
3. Optional **Select**: FT_MEPS rows 1-4 are the newest four captures, shown by
   their exact 8-char stem and already selected by default. **OK** toggles a
   row; **MENU** returns. Merging without visiting the picker uses the same
   auto-selection.
4. **Blend** on page 1 (slot 4, key 45) -> choose Add / Average / Brightest /
   Darkest on FT_MEBL. Right/OK picks and returns; the choice is blocked
   while merging.
5. **Merge** on page 1 (slot 2, key 43). The merge starts immediately; there
   is **no "Play to merge" step and no Playback**. The task blends the selected
   frames in selection order and writes the output while the menu stays live.
   Status shows **Developing k/N**, then **Merged**; the footer shows
   **Saved <basename>**.
6. Nothing else is required to produce the file. To view it in stock Playback,
   see the rescan caveat below.

The merge task, per selected frame (2-4, selection order):

- read the exact source path (`\DCIM\<nnn>SIGMA\<stem>.JPG`) into a 24 MiB
  file-class buffer (class `0xB`) -- covers the 9-15 MB source JPEGs with
  headroom;
- construct/decode via the in-place Sigpro chain;
- frame 0 copies into the 48 MB type-9 accumulator; later frames blend in;
- encode into the 80 MB type-9 work buffer;
- write the C-owned output path (mode `0x402`, 1000 tries, `F_WRITE` then
  `F_DTOR(2)`, no `F_CLOSE`);
- free acc/work/jpeg and set state 3.

The success state is **Merged**. The full status set is
`Idle / Armed / Captured n / Ready / Developing k/N / Merged / Error`.
Sources are read-only and kept. No PC merge, no flash writes.

**Errors.** The task publishes a short footer message: **Bad request**,
**Open/Read failed**, **Bad size**, **Decode failed**, **Blend failed**,
**Encode failed**, **Write failed**, **Alloc failed**.

**Fallback.** If the task cannot be created at boot (`task_ok=0`, for example a
transient boot-thread failure), Merge arms the legacy state-5 path and the
footer shows **"Play to merge"**: press **Play once** to run the
camera-confirmed Play flow. That flow jumps by numeric file number, so it
refuses duplicate tails across folders and a 0000 tail with **Playback
unsupported**. The task create is also retried on the next page open.

**Playback / S1 hazard.** The menu-only flow never enters Playback. If you do
open stock Playback to review a file, exit with **Play** or stay in the menu.
Pressing the half shutter (**S1**) to leave Playback can freeze the custom page
beneath it and require a battery pull (stock firmware hazard, camera-confirmed
2026-12-09). In the fallback Play flow, also exit with Play, not S1.

**Rescan caveat:** the camera builds its playback file list at boot. A newly
written `\DCIM\<nnn>SIGMA\<stem>.JPG` may therefore not appear in an
already-open playback view; reinsert the card (or reboot) and open playback
again to rescan the card. The merged file is the newest file on the card and is
normally at the **END** of the playback list. Merged files do **not** advance
the camera's capture counter.

**Settings persistence:** `\fpSup\MEXP.CFG` is created on first boot and
updated on every toggle, blend pick and Reset. It is not part of the download.
Delete it to return to the defaults (Off, Average); a missing or unreadable
file is recreated by the BIN. The settings are loaded during `sup_entry()`; if
the card write fails the UI keeps working with the RAM values.

**Stability notes (2026-12-12):**

- All six offline suites pass: `test_mexp_page.py`, `test_hook_sup.py`,
  `test_mexp_hook_ring.py`, `test_mexp_hook_multi.py`, `test_mexp_task.py`,
  `test_alignment.py`.
- `test_hook_sup.py` now models the loader's claim journal: exactly three
  exclusive claims, in site order, before any veneer, with the stock word pairs;
  a same-boot warm install reuses the claim; a stale-veneer boot is repaired to
  stock first and the journal keeps the real stock for power-off.
- `test_mexp_task.py` includes a **10-repeated-merges-in-one-boot** test and the
  exact-path cases: SDIM names, a 0000 tail, duplicate tails across folders,
  `_FP0****` with Auto Reset, and the source-prefixed output name.
- **No GUI progress setter in the parked task.** The parked merge task writes
  only `S_T_PROG`; the 200 ms UI tick relays that to `MX_ProgW` (0..300).
- **Arm clears stale task words.** `slot_arm_merge` clears the stale task
  stage/frame/err/hb/prog words (not the buffer handles) on every new request.
- **Sigpro decode-object free (root fix).** The `0x50`-byte
  `XC_SigproJpegDecomp` object that `F_POOL` allocates per frame is released
  after every decode via the stock scalar deleting destructor
  `0xC0426B00(obj, r1=3)`, which returns the block to the 8-cell `OpNew` pool.
- **Merge duration caveat.** During a 4-frame merge the camera is unresponsive
  for roughly **15-17 s** while it decodes and encodes. The screen can look
  stuck at **Developing k/N**, and USB/shell reads starve. Do **not** pull the
  battery; wait up to about 60 s. The merge completes.
- The hook error-text map is audited complete: all **8** error exits publish a
  non-empty text. Error 8 is shared by the decode/blend paths, and errors 9 and
  10 both publish **Encode failed**.
- The 200 ms page timer has **no page-leave Stop** because no proven leave-event
  donor exists in the fpSup tree. Known limitation: the tick keeps running
  invisibly off-page. Do not invent a leave event.
- The config writer mirrors the loader's own card writer: `f_ctor` with the SD
  drive, mode 7 create/overwrite, `f_write`, `f_close`, `f_dtor`. It does not
  resolve a file manager/volume on the UI thread.
- The camera setters (HDR/fill/bracket off) run on the UI thread when the page
  opens, not on the boot thread.
- The parked task frees its 48 MB accumulator, 80 MB work buffer and 24 MiB
  JPEG buffer on the success and every error path, so memory returns to the
  system after each merge; a second merge works without a reboot.

**Known limitations (v0.9.1):**

- **Camera unresponsive during a merge.** A 4-frame merge blocks the camera for
  about **15-17 s** (decode + encode); wait up to **60 s** and never pull the
  battery.
- **S1 from Playback.** Leaving stock Playback with the half shutter can freeze
  the custom page beneath and require a battery pull. Exit with **Play** or stay
  in the menu.
- **DNG is not mergeable.** The file-open hook accepts only an 8-char stem plus
  `.JPG`/`.jpg`; a `.DNG` capture keeps no identity record and is neither
  listed nor selectable. The merge input and output are JPEG only.
- **Merged JPEG has no EXIF/ICC.** The output is a 6000x4000 baseline JPEG
  written with the stock encoder and the source's Y/U/V data only; there is no
  EXIF block and no ICC profile copied from the sources, so colour-management
  and capture metadata are absent.
- **Claim coverage.** `svc->claim` restores stock at a *normal* power-off. An
  **abnormal warm restart without a power-off** can leave the three veneers
  resident; the next sup load re-claims and repairs each site to stock before
  repatching, so it self-heals at the next boot. If the card is removed after
  such a restart, no sup loads to do that repair -- power-cycle once (normal
  power-off) before pulling the card if you want the stock sites back.
- **Playback rescan** needs a reboot or card reinsert to see a new merge.
- **fpSup Loader v4 / Ver.5.02 only.** Not the fp L, not other firmware.
- **RAM only.** No flash, settings or PROM writes; a power cycle restores the
  stock firmware and the card reload re-installs the sup.
- The 200 ms page timer keeps running invisibly off-page (no proven leave
  event).

**Layout (verified from `out/mexp_build.h` and the BIN header):**

- slot at `hook_body + 0x2000` (`0x200` bytes / `0x80` words), magic MHF2;
- hook body `0x168C` bytes (5772); the install zeroes the slot (`0xDA0 -> 0x2000`)
  and copies the body into the loaded block's BSS;
- block BSS `0x4000`; `struct me_state` (including the config struct, file
  object, path and the capture identity/path tables) stays at or below `0x1000`;
- pack at `0x5980` (`0x34F5F`, 216,927 bytes); `file_len` `0x3A8E0`;
  loader `block` `0x3E900` (256,256 bytes).

**Critical upgrade note:** v0.9.1 must be the only Multi Exposure sup. Before
installing it, remove **all** older Multi Exposure sups and their UI packs:

- v0.9.0: `\fpSup\MultiExposure_v0.9.0.BIN` (no separate UI file)
- v0.8.2: `\fpSup\MultiExposure_v0.8.2.BIN` (no separate UI file)
- v0.8.1: `\fpSup\MultiExposure_v0.8.1.BIN` (no separate UI file)
- v0.8.0: `\fpSup\MultiExposure_v0.8.0.BIN` (no separate UI file)
- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order. If an older sup loads first, it
patches the three sites and v0.9.1's warm install reuses the older body; the
old behavior persists. v0.9.1 must be the only Multi Exposure sup. Remove
stale `\fpSup\UI\MultiExposure_*` packs as well. v0.9.0 and v0.8.2 are the
previous, camera-validated releases; v0.8.1/v0.8.0/v0.7.0 are historical; the
v0.5 restore point is untouched.

Current artifacts:

- `out/MultiExposure_v0.9.1.BIN` — 239840 bytes, SHA-256
  `4189ff1756281945f4e4849655dc74527926651b88bcebe40b9c7c019b669175`
  (one-BIN product: C + hook + embedded FT4S pack)
- `out/MultiExposure_v0.9.1_UI.BIN` — 216927 bytes, SHA-256
  `0c21cc2a683a6ec71fdfd190687f630e9a8135c567642540f92c687e5ef026d4`
  (internal/test FT4S pack; embedded, not shipped)
- `out/MultiExposure_v0.9.1_split.BIN` — 22908 bytes, SHA-256
  `11f0cabff141f13b3d3222d0888a22d00510273189164733f941d61bd9cec908`
  (emergency split fallback; no pack, reads `\fpSup\UI\...`)

**Release v0.9.1 (2026-12-12; tag v0.9.1).**

**Camera status (2026-12-12):** the naming path was validated on a physical
SIGMA fp Ver.5.02: `LOAD.LOG` recorded
`0A <block> 00000003 MultiExposure_v0.9.1.BIN`, and a 3-frame AdobeRGB merge
(`_FP09278/79/80`) wrote `\DCIM\110SIGMA\_FP09281.JPG` with the footer reading
**Saved _FP09281.JPG** and Status **Merged**. The output is a 6000x4000
baseline JPEG with no EXIF/ICC. The v0.9.0 functional matrix (10 merges in one
boot, 2/3/4 frames, four blends, persistence, re-arm) stands as the baseline for
the unchanged engine.

Offline coverage in this tree: the page test needs the Ver.5.02 firmware image
and the fpSup loader-v4/uishare tooling checkout (the restored harness has
both). Build the pack first, then the embedded BIN last so `out/mexp_build.h`
matches; `--no-embed` writes the split BIN. Run:

```sh
python3 build_mexp_ui.py
python3 build.py --no-embed
python3 build.py
python3 test_mexp_page.py
python3 test_hook_sup.py
python3 test_mexp_hook_ring.py
python3 test_mexp_hook_multi.py
python3 test_mexp_task.py
python3 test_alignment.py
```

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
