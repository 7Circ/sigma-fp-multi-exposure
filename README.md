<p align="center">
  <a href="https://buymeacoffee.com/nocrustflavor">
    <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" height="55">
  </a>
</p>
<p align="center"><a href="https://buymeacoffee.com/nocrustflavor">buymeacoffee.com/nocrustflavor</a></p>

# Multi Exposure for SIGMA fp — v0.9.1 (one BIN)

All-in-camera multi-exposure merging for the **SIGMA fp**: take 2–4 stills,
pick frames on the camera, choose **Add / Average / Brightest / Darkest**, and
press **Merge**. A parked resident task blends them in RAM and writes a new
JPEG while the menu stays live — **no Playback step**. No PC merge, no flash
writes, no settings/PROM changes.

> **v0.9.1 release note (2026-12-12; naming path camera-validated):** merges
> now use the camera's real file names. Each capture is recorded by its exact
> 8-char stem and `<nnn>` folder — sRGB `FP00****`, AdobeRGB `_FP0****`,
> `SDIM****`, in both File Numbering modes — the picker shows those stems, and
> two frames with the same number in different folders stay distinct. The
> output follows the first selected source: its folder, its 4-char prefix, and
> the next number past the highest selected tail that shares that prefix
> (`_FP09278/79/80` -> `_FP09281.JPG`), and the footer names that file. Merge
> now says **No numbers** when no capture name was recorded instead of arming a
> merge that fails. The three patched sites are claimed from the loader
> (`nc=3`), so a normal power-off restores stock code. Everything from v0.9.0 is
> retained: menu-only merge, the automatic newest-four picker, the live footer
> bar, `MEXP.CFG` persistence and the lazy post-merge re-arm. The 4-frame merge
> keeps the camera unresponsive for about 15-17 s; wait up to 60 s and do not
> pull the battery. Remove `\fpSup\MultiExposure_v0.9.0.BIN` and all older
> Multi Exposure sups before installing v0.9.1 — only one Multi Exposure sup
> may load.

> **Firmware warning:** SIGMA fp **Ver.5.02 only**. This is for the **fp**, not
> the **fp L**. It is an unofficial community tool, not affiliated with or
> endorsed by Sigma. Use at your own risk and keep a backup of your card.

## Quick start — one BIN

**This is the v0.9.1 release.**

Latest release: <https://github.com/7Circ/sigma-fp-multi-exposure/releases/latest>

1. Download [`MultiExposure_v0.9.1.BIN`](bin/MultiExposure_v0.9.1.BIN).
2. Add it with the fpSup card composer (**Add a .BIN**), or copy it to
   `\fpSup\` on an existing fpSup Loader v4 card.
3. Insert the card and boot with **USB unplugged**.
4. Open **fpSup → Multi Exposure** and **press the Multi Exposure row once**
   (single-press toggle; no popup). Status becomes **Armed**.
5. Take **2–4 stills** at the same exposure.
6. **Merge**. The merge starts immediately from the menu; the newest 2–4 frames
   are selected automatically, status shows **Developing k/N**, then
   **Merged**, and the footer shows the file's real name, e.g.
   **Saved _FP09281.JPG**. No Playback step. Visiting **Select** is optional:
   rows 1–4 toggle with **OK**.

This project provides only the sup BIN. It does **not** include or redistribute
the fpSup loader, menu data, or card files. The fpSup environment is a
prerequisite: add the BIN with the fpSup card composer, or copy it to `\fpSup\`
on an existing fpSup Loader v4 card.

There is **no UI-copy step**. The FT4S page pack is embedded in the FSB4 sup.

## Using the fpSup card composer

`MultiExposure_v0.9.1.BIN` is one combined **FSB4** sup:

- C UI/config body;
- resident capture/merge hook;
- embedded **FT4S** page pack.

Use **Add a .BIN** in the composer with `MultiExposure_v0.9.1.BIN`. The
composer accepts it directly. There is no separate UI file to add or rename.

1. Open <https://ijigen.github.io/fpSup/tools/card-composer/>.
2. Use **Add a .BIN** and select `MultiExposure_v0.9.1.BIN`.
3. Download the generated card from the composer and copy its contents to your
   fpSup card.
4. Boot with the card inserted and USB unplugged.

The composer is the fpSup project's tool. Obtain the loader environment from
that project. This repository distributes only the sup BIN.

## Install target

The only file this project installs is:

- `\fpSup\MultiExposure_v0.9.1.BIN`

There is **no** `\fpSup\UI\MultiExposure_v0.9.1.BIN` to copy.

The page pack is at file offset `0x5980` inside the sup. The C installs it from
the loader's cached block. If the embedded install ever fails, the C falls back
to reading `\fpSup\UI\<sup basename>.BIN`; the emergency split build uses that
path by design.

If you have a private/older Multi Exposure sup, remove it before booting; only
one Multi Exposure sup can load.

## Use

1. Open **fpSup → Multi Exposure**.
2. Page 1 order: **Multi Exposure / Merge / Select / Blend / Status**.
3. **Press the Multi Exposure row once**. It toggles On immediately (no
   Off/On popup). Status becomes **Armed**.
4. Take **2–4** separate stills at the same exposure. Status becomes
   **Captured n**.
5. **Select** (optional): **FT_MEPS** rows 1–4 are the newest four captures,
   shown by their exact stem, and are selected by default; row 5 is retired
   and hidden. **OK / keys 1–4** toggle a row, and pressing **MENU** returns. An
   empty picker keeps a visible **No frames** row so MENU stays reachable.
   **Merge runs the same auto-selection**, so you can skip this step.
6. **Blend** opens the four-row **Blend mode** page:
   **Add / Average / Brightest / Darkest**. Right/OK picks and the page
   auto-returns. The page is blocked while a merge is running.
7. **Merge**: the parked task starts at once — there is no "Play to merge"
   step and no Playback. Status shows **Developing k/N**, then **Merged**. The
   footer shows **Saved <stem>.JPG**. If the task could not start, the footer
   falls back to **Play to merge** and pressing Play once runs the
   camera-confirmed Play flow.
8. **Reset** is page 2 (Reset only).

### Output, playback, and numbering

- Output follows the **first selected source**: its folder, its 4-char prefix,
  and the next number past the highest tail among the selected frames that
  share that prefix. A 3-frame AdobeRGB merge of `_FP09278/79/80` in
  `110SIGMA` writes `\DCIM\110SIGMA\_FP09281.JPG`; an sRGB merge of
  `FP000301/302` writes `FP000303.JPG`.
- A collision increments the same four digits again (up to 1000 tries); a seed
  of 9999 wraps to 0001, never 0000.
- Sources are read-only and kept. Merged files do **not** advance the camera's
  capture counter.
- A `0000` tail is a valid name, and two frames with the same tail in different
  folders are distinct and both merge.
- The menu-only flow never enters Playback. To review a merged file, the camera
  builds its playback file list at boot, so a new merge may not appear in an
  already-open playback view. **Reboot the camera or reinsert the card** and
  open playback again. The merged file is the newest file, so it appears at the
  **END** of the list.
- **Stock Playback S1 hazard:** exiting Playback with the half shutter
  (**S1**) can freeze the custom page beneath and require a battery pull. Leave
  Playback with **Play**, or stay in the menu. The menu-only flow avoids
  Playback entirely; the fallback Play flow must also exit with Play, not S1.
- The Play fallback (only when the parked task could not be created) jumps by
  numeric file number, so it refuses duplicate tails across folders and a
  `0000` tail with **Playback unsupported**.

### Settings persistence

On/Off and Blend are saved in `\fpSup\MEXP.CFG`, a 20-byte binary file the BIN
creates on first boot. It is **not** part of the download and needs no manual
copy. The sup reads it at boot, writes it when you toggle, pick a blend or
press Reset, and falls back to the RAM defaults (Off, Average) if the card
read/write fails. Delete `\fpSup\MEXP.CFG` to reset the defaults; the BIN
recreates it on the next boot.

## Downloads, files, and hashes

The release ships **two assets**: the single sup BIN and its checksum manifest.

| Download / file | Size / type | Notes |
|---|---:|---|
| [`bin/MultiExposure_v0.9.1.BIN`](bin/MultiExposure_v0.9.1.BIN) | 239,840 B | one-BIN product (release asset) |
| [`SHA256SUMS`](SHA256SUMS) | manifest | hashes for the files in this tree (release asset) |
| [`src/`](src/) | optional | project source in this repository |

Exact BIN SHA-256:

```text
4189ff1756281945f4e4849655dc74527926651b88bcebe40b9c7c019b669175  MultiExposure_v0.9.1.BIN
```

The FT4S page pack is embedded inside the single BIN, so there is nothing else
to download or copy. The `MultiExposure_v0.9.1_UI.BIN` (216,927 B, internal FT4S
pack) and `MultiExposure_v0.9.1_split.BIN` (22,908 B, no-pack split fallback)
are **dev-only build artifacts**, kept in the development tree (`out/`) for
testing — they are **not** release assets and are not shipped here. `src/` is
optional source and is not a release asset.

## How it works / research

### fpSup Loader v4, FSB4 sups, and FT4S page packs

The fpSup Loader v4 environment is a **prerequisite**. It provides the card
entry point, `AutoRun.txt`, `LOADER.BIN`, `SUPMGR.BIN`, and the stock
`FPSUP.BIN` / `SUPMGR.BIN` UI data. This repository does **not** redistribute
those files. The loader loads `\fpSup\*.BIN` in name order and skips folders
inside `\fpSup`.

Two formats are involved:

- **FSB4 sup** — executable/config data. `MultiExposure_v0.9.1.BIN` is one
  combined FSB4 sup carrying the C UI/config body, the resident ARM hook, and
  the FT4S page pack.
- **FT4S page pack** — UI page data. In v0.9.1 it is embedded in the sup and
  installed from the loader block. The split fallback still reads it from
  `\fpSup\UI\<sup basename>.BIN`.

The FT4S pack is **not** a sup.

### Single-BIN layout

The v0.9.1 product file is 239,840 bytes:

| Field | Value |
|---|---|
| FSB4 header | 48 bytes |
| C UI/config body | `.text` from `0x30`, padded to `0x4000` |
| Hook install entry | `0x4000` |
| Resident hook body | `0x168C` bytes (5772); the blob ends at `0x596C` |
| FT4S pack | `0x5980`, 216,927 bytes (160 variables) |
| `file_len` | `0x3A8E0` |
| Loader `block` | `0x3E900` (~250 KB) |

`block` is `file_len + 0x4000` BSS, rounded to 64 bytes. The loader allocates
that block from its boot heap, rounds it to cache lines, and adds two guard
lines before publishing it. The `0x3E900` allocation is the ~250 KB note: the
whole sup, embedded pack, and `struct me_state` BSS fit in one loaded block.

<details>
<summary>Embedded install and fallback path</summary>

`build.py` compiles the C twice:

1. pass 1 without `out/mexp_build.h`, to learn the hook's file length;
2. pass 2 with the generated `ME_UI_PACK_OFF` / `ME_UI_PACK_SIZE`, so the
   compiled entry points at the pack.

The pack is aligned to a 64-byte cache line and appended; the final file is
padded to 8 bytes. `out/mexp_build.h` lives in `out/`, never `src/`, and is
removed before pass 1 so a stale copy cannot change the layout.

At boot, `sup_entry()` calls `mexp_embedded_ui()`:

- checks `ME_UI_PACK_SIZE`, `ME_UI_PACK_OFF <= file_len`, and the range;
- computes `block + ME_UI_PACK_OFF`;
- maps an uncached address to the cached alias when needed;
- verifies the FT4S magic with `fpui_file()`.

It then calls `fpui_install(svc, ui)`. The loader's cached block is the pack's
backing store, so this is an install, not a copy. `fpui_install()` patches the
pack's string ids to the cached alias, borrows the range, registers variables,
and registers pages.

If the embedded install fails, the C falls back to:

```text
ui_path(\fpSup\MultiExposure_v0.9.1.BIN)
  -> \fpSup\UI\MultiExposure_v0.9.1.BIN
  -> fpui_read()
  -> fpui_install()
```

The `--no-embed` build writes `MultiExposure_v0.9.1_split.BIN` with a zero pack
size, so it always uses that file path. The split build is the emergency
fallback; the release ships the embedded one.

</details>

### One combined FSB4 sup

The combined file uses a 48-byte FSB4 header. The C body's `.text` starts at
file offset `0x30` and is padded so the ARM hook install entry starts at
**`0x4000`**. The C `sup_entry` calls that install entry before any MHF2
lookup.

<details>
<summary>Combined-file layout and install sequence</summary>

- FSB4 header: 48 bytes.
- C UI/config body: `.text` at `0x30`, padded to `0x4000`.
- ARM hook install entry: file offset `0x4000`.
- Hook body source follows the install entry.
- FT4S pack follows the hook file at `0x5980`.
- `file_len` covers the C body, hook, and pack.
- `block_size` is `file_len + 0x4000` BSS, rounded up.
- `struct me_state` lives in the first `0x1000` of the BSS after the file.

The install entry:

1. Claims the three stock Ver.5.02 sites from the loader (`svc->claim`, length
   8, the stock word pair, `SL_EXCL`) **before** writing any veneer. The loader
   journals the stock words for power-off write-back and repairs a site that
   differs from stock; a refused claim aborts the install.
2. Computes this block's body at `block + align8(file_len) + 0x1000`.
3. Copies the resident hook body from the combined file into that block BSS.
4. Zeroes the `0x200`-byte slot at `body + 0x2000`.
5. Patches the three stock sites to `body + offset`.
6. Flushes the I-cache and publishes the **MHF2** magic.

There is no `cave_alloc`: the body and slot live in the sup's own loaded block,
so the install does not compete for the loader's shared cave. On a warm boot it
reuses the body only when the count site already points at this block's body
and the slot magic is MHF2; otherwise it recopies and repatches. A stale veneer
from an earlier boot is repaired to stock by the claim before that repatch.
`LOAD.LOG`'s `LOADED` line reports the claim count (`nc=3`).

</details>

The three patched sites are:

| Site | Address | Role |
|---|---|---|
| Count | `0xC037D8F0` | full-resolution still-JPEG save counter, identity-row clear |
| Merge | `0xC0427854` | playback full-resolution transform / blend |
| File open | `0xC0365FB0` | capture name/folder parser for `<prefix><nnnn>.JPG` |

The slot lives at `body + 0x2000` and is `0x200` bytes. Its magic is **MHF2**
(`0x3246484D`). Key fields include capture count, merge count, state, frame
count, blend value, 48 MB accumulator pointer/handle, encoder result, output
file number, ring count/head/ring[8], the newest-four identity table
(`S_NAME` +0x1A4, `S_FOLDER` +0x1C4), the selected exact paths (`S_SEL_PATH`
+0x1CC, `S_OUT_PATH` +0x1DC), selected FP set, parked-task id and progress/text
pointers, and playback jump state.

### Capture ring

The count hook runs at `0xC037D8F0`. It counts a save only when the job is a
full-resolution still JPEG (`6064×4042` job fields), a file object is present,
and the slot is in the armed state (`state == 1`). It increments the capture
count, clears that capture's identity row, and writes the ring slot.

The file-open hook runs at `0xC0365FB0`. It:

- executes the stock prologue and resumes the stock function;
- ignores **mode 1** read opens;
- only reacts while the slot is armed (`state == 1`) with a capture pending;
- requires a basename of exactly 13 bytes including the NUL: an 8-char stem
  (4 prefix bytes plus four ASCII digits) and `.JPG`/`.jpg`, case-folded; a
  `.DNG`, a 7/9-char stem or a non-numeric tail keeps no record;
- stores the exact 8-char stem in `S_NAME` and the `<nnn>` folder in
  `S_FOLDER` for the newest four captures, and the numeric tail in the 8-entry
  ring for the Play fallback.

The ring holds the **last 8** captures; the identity table holds the newest
four. The Select picker shows the newest four (rows 1–4; row 5 is retired and
hidden) with their exact stems and detects **2–4** selected frames. Selection
order is preserved, and selection is keyed by capture sequence, so two frames
with the same number in different folders are distinct.

### Merge pipeline

The primary engine is a parked merge task created at boot / UI-open (priority
28, stack `0x2000`). **Merge** (key 43) sets the slot to state 6; the task
claims it as state 7 and runs the menu merge. Per selected frame (2–4, selection
order) it:

- reads each exact source path into a **24 MiB** file-class buffer (class
  `0xB`; the camera's 9–15 MB stills fit with headroom);
- constructs/decodes via the in-place Sigpro chain;
- copies frame 0 into the **48 MB** type-9 accumulator and blends later frames
  into it;
- encodes a `6000×4000` JPEG into the **80 MB** type-9 work buffer;
- writes the C-owned output path (`\DCIM\<nnn>SIGMA\<prefix><nnnn>.JPG`) with
  mode `0x402` (create-exclusive, 1000 tries, `F_WRITE` then `F_DTOR(2)`, no
  `F_CLOSE`);
- frees acc/work/jpeg and sets state `3` (done) / `4` (error).

A 200 ms `MX_Tick` timer runs `mexp_tick` on the UI thread (~5 Hz) while the
page is active: it publishes **Developing k/N** and the footer progress bar from
the task's `S_MERGE` / `S_T_PROG`, then **Merged / Saved <stem>.JPG**. The
parked merge task does **not** touch the GUI: it only writes `S_T_PROG`, and the
200 ms UI tick relays it to the visible footer bar `MX_ProgW`. This removed the
last non-UI-task GUI call. The footer bar is a 300x16 accent track at footer
`(570,42)` whose fill binds to `MX_ProgW` (index 159, 0..300 design units);
`MX_Prog` (index 157) stays the parked task's silent 0..100 echo.

If the task cannot be created (`task_ok=0`), Merge falls back to the legacy
state-5 **"Play to merge"** path and Play runs the camera-confirmed playback
transform. The task create is retried on the next page open.

Blend modes:

| Value | Mode | Math |
|---:|---|---|
| `0` | Add | saturating Y add, rounded U/V average |
| `1` | Average | incremental equal mean; divisors `/2`, `/3`, `/4` |
| `2` | Brightest | per-byte max Y, rounded U/V average |
| `3` | Darkest | per-byte min Y, rounded U/V average |

At N frames the hook encodes a `6000×4000` JPEG into `0x52E01000`, then
increments the four digits at offset 19 of the C-owned output path and writes it
with mode `0x402` (create-exclusive). A collision increments those digits
again. The numeric output tail is published to the slot, and the state becomes
`3` (done) or `4` (error).

<details>
<summary>Playback jump messages</summary>

After frame 0 and after every non-final blend, the hook posts one playback jump
message to `0xC03A0798(0xC358E2C0, slot + S_MSG)`. The message uses `0x27` /
`0x01` words, an operation word (3 = next, 4 = previous), and a signed
`target - current` FP-number delta. The message lives in mutable slot storage
(`0xBC` bytes), so a queued post cannot read a dead stack.

The steady handler trusts the play manager: each decode after a jump is the
pending target, so it blends that target and posts the next relative jump. No
`PB_FileNumbering` read is needed on that path.

</details>

### UI pages and namespaces

The main page is **FT_MEXP**, with two pages:

- Page 1: Multi Exposure / Merge / Select / Blend / Status.
- Page 2: Reset only (slot 1, key 42; slots 2–5 hidden).

Entry focus lands on the page-tab row **3451**, not the stock tab bar (55), so
Left/Right paging reaches the sup. The Select row stays in physical slot 3
(key 44) and is popup-free. Merge is slot 2 (key 43); Blend is slot 4 (key 45).

The Select picker is **FT_MEPS**: the newest four captures in rows 1–4, row 5
retired/hidden, **OK / keys 1–4** toggle, and MENU returns. Rows show the exact
8-char stem the file-open hook recorded, and the selection is keyed by capture
sequence, so duplicate numbers in different folders stay distinct. There is
**no Select All row**. Every visible frame with a known name is selected by
default when the capture window changes; a user toggle persists while the window
is unchanged, and Merge re-runs the auto-selection. The blend picker is
**FT_MEBL**: four popup-free rows, Right/OK writes the pick, and it auto-returns
to FT_MEXP. Row keys are 1–4 (Add / Average / Brightest / Darkest); keys 0 and
5 are ignored. The blend page is blocked while merging.

The page pack uses separate variable namespaces so it cannot collide with
`FPSUP.BIN`:

- `MX_*` for the main page;
- `MS_*` for the select page;
- `MB_*` for the blend page.

The v0.9.1 pack has 160 variables (indices 0–159), with the blend block at
145–156. The embedded pack is installed against the sup's own block; it is not
an FSB4 sup.

### Playback and naming discovery

These were the key findings that shaped the output naming:

- The camera builds its playback file list **at boot**. There is no immediate
  refresh after a direct file write.
- Files named `MULTI_*.JPG` never appeared in the playback list, even after a
  reboot.
- Files named `FPnnnnnn.JPG` do appear after a reboot.
- The boot scan uses the highest `FP` number and raises the camera's stored
  counter. In the `FP009001` experiment, subsequent camera shots continued at
  `9002+`.
- Merged output written under the source's own prefix does **not** advance the
  camera's capture counter.
- New merged files appear at the **end** of playback, in creation order.
- A newly merged file is not visible in an already-open playback view.

That is why merged names stay inside the camera's own scheme. v0.9.1 continues
the first selected source's folder, prefix and number instead of writing low
`FP000001+` names; the reboot/reinsert rule for viewing is unchanged.

### File numbering menu

The camera's own numbering is under:

**[SYSTEM] → [File Name / Number] → [File Numbering]**

Options:

- **Continuous**
- **Auto Reset** — resets on a changed or initialized medium.

Both modes work in v0.9.1 because the file-open hook records the exact stem and
folder and nothing is derived from the camera's counter. The camera exposes no
"next number" setter. The manual's limit is folder 999 / file 9999. A merged
file takes the next number past the selected sources and does not move the
camera's own counter.

### Testing and tooling

- The offline tests run against a fake loader under Unicorn, covering the page
  pack, selection picker, blend page, hook install and claim journal, capture
  ring, merge math, the parked merge task (including **10 repeated merges in
  one boot**, exact paths, SDIM / `0000` / duplicate tails and `_FP0****`),
  collision naming, and alignment.
- The page test runs with **no UI file** in the fake loader, so it passes only
  when the embedded pack installs from the combined block; it needs the
  Ver.5.02 firmware image and the fpSup loader-v4/uishare tooling.
- `test_hook_sup.py` models the loader's claim journal: three exclusive claims
  in site order, before any veneer, with the stock word pairs; a same-boot warm
  install reuses the claim; a stale-veneer boot is repaired to stock first.
- `src/test_alignment.py` checks compiled `.text` alignment and rejects
  non-`.text` data.
- `src/build.py` builds the one-BIN combined FSB4 sup. Building needs
  `build_v4.py` from the fpSup loader-v4 tree and a decompressed Ver.5.02
  firmware image; neither the loader/menu nor the firmware image is included
  or distributed.
- `src/build_mexp_ui.py` builds the internal FT4S page pack. The release does
  not require end users to ship that file.

**Stability fixes and site ownership (2026-12-10; claim 2026-12-12):**

- **`svc->claim` before any veneer (2026-12-12).** All three sites are claimed
  exclusively with their stock word pairs. The loader journals the stock for
  power-off write-back and repairs a stale veneer; a refused claim aborts the
  install. A normal power-off therefore restores stock code.
- **No GUI progress setter in the parked task.** The parked merge task no
  longer calls the GUI progress setter (`post_prog` / `F_POST`). It writes only
  `S_T_PROG`; the 200 ms UI tick relays that value to the visible footer bar
  `MX_ProgW` (0..300). This removed the last non-UI-task GUI call.
- **Arm clears stale task words.** `slot_arm_merge` clears the stale task
  stage/frame/err/hb/prog words (not the buffer handles) on every new request,
  so a fresh merge cannot read a leftover result from the previous one.
- **Sigpro decode-object free (root fix).** The `0x50`-byte
  `XC_SigproJpegDecomp` object that `F_POOL` allocates per frame is now released
  after every decode via the stock scalar deleting destructor
  `0xC0426B00(obj, r1=3)`, which returns the block to the 8-cell `OpNew` pool.
  Previously 8 decodes (2 merges x 4 frames) exhausted the pool and the 9th
  `F_POOL` hit the firmware fatal infinite loop, so the third merge hung at
  **Developing 0/4**. The offline task test models the 8-cell pool (peak <= 1
  live, alloc == release, r1 == 3) and proves the old path exhausts at decode 9.
- **Merge duration caveat.** During a 4-frame merge the camera is unresponsive
  for roughly **15-17 s** while it decodes and encodes. The screen can look
  stuck at **Developing k/N**, and USB/shell reads starve. Do **not** pull the
  battery; wait up to about 60 s. The merge completes.

The build order matters: run `build_mexp_ui.py`, then `build.py --no-embed`
(split), then `build.py` (embedded) last so `out/mexp_build.h` matches the
shipped BIN.

The tests require an fpSup **loader-v4 / uishare** tooling checkout. End users
obtain the loader environment from the fpSup project; this repository does not
redistribute it.

**Camera status (2026-12-12):** v0.9.1 loaded on a physical SIGMA fp Ver.5.02;
`\fpSup\LOAD.LOG` recorded `0A <block> 00000003 MultiExposure_v0.9.1.BIN`
(`nc = 3` site claims). A 3-frame AdobeRGB merge of `_FP09278/79/80` in
`\DCIM\110SIGMA` wrote `\DCIM\110SIGMA\_FP09281.JPG`; the UI showed
**Saved _FP09281.JPG** and **Merged**; the output is a 6000x4000 baseline JPEG
with no EXIF/ICC. The v0.9.0 functional matrix remains the baseline: 10 merges
in one boot with 2/3/4 frames and all four blends (Add/Average/Brightest/
Darkest), the lazy post-merge auto re-arm flow, MEXP.CFG persistence across
battery pulls, the off-page timer and warm re-entry, and the footer progress
bar, with no freeze. v0.9.0 is the previous camera-validated release; v0.8.2
the one before it.

The v0.8.1 and v0.8.0 one-BINs remain historical releases. v0.8.0 was
camera-verified on 2026-12-05 with a minimal card and no UI file, but its
`cave_alloc` install failed once other fpSup modules had consumed the shared
cave; v0.8.1 fixed that.

### Safety

- RAM-only hook: no flash, settings, or PROM writes.
- Source JPEGs are read-only and kept, whatever their prefix.
- A reboot restores the stock firmware; the card reload re-installs the sup.
- If the camera freezes: **unplug USB first**, then pull the battery. The card
  and source files are safe.

## Known limitations

- **SIGMA fp Ver.5.02 only**; not the fp L and not other firmware versions.
- RAM-only: the hook disappears on a cold reboot until the card reload.
- No PC merge and no DNG merge in this release: the file-open hook records only
  an 8-char stem plus `.JPG`/`.jpg`, so a `.DNG` capture is not selectable.
- The merged result is a 6000x4000 baseline JPEG with **no EXIF and no ICC
  profile**; the stock encoder writes the sources' Y/U/V data without metadata.
- A 4-frame merge leaves the camera unresponsive for about 15-17 s; wait up to
  60 s and do not pull the battery.
- Playback needs a reboot/reinsert to see a newly merged file, and the new file
  is at the end of the list. The menu-only merge itself needs no Playback.
- Exiting stock Playback with the half shutter (S1) can freeze the custom page
  beneath (battery pull); leave Playback with Play or stay in the menu.
- Merged files do not advance the camera's capture counter; they continue the
  selected source's prefix and number.
- `svc->claim` restores stock at a normal power-off. An abnormal warm restart
  without a power-off can leave the three veneers resident; the next sup load
  repairs and re-claims them. If you remove the card after such a restart,
  power-cycle normally once first.
- The 200 ms page timer has no page-leave Stop because no proven leave-event
  donor exists in the fpSup tree; the tick keeps running invisibly off-page.
- Experimental community tool. Keep a card backup.

## Credits / license

The loader, card composer, and fpSup UI are from the **fpSup** project; see
that project for its license and attribution. This Multi Exposure tool is an
independent community project. This repository does **not** redistribute the
fpSup loader, menu, or UI base files.

Sigma and SIGMA fp are trademarks of Sigma Corporation. This project is not
affiliated with or endorsed by Sigma.

The source in [`src/`](src/) is provided under the MIT license; see
[`LICENSE`](LICENSE).
