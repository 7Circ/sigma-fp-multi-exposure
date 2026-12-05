<p align="center">
  <a href="https://buymeacoffee.com/nocrustflavor">
    <img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" height="55">
  </a>
</p>
<p align="center"><a href="https://buymeacoffee.com/nocrustflavor">buymeacoffee.com/nocrustflavor</a></p>

# Multi Exposure for SIGMA fp — v0.8.0 (one BIN)

All-in-camera multi-exposure merging for the **SIGMA fp**: take 2–4 stills,
pick frames on the camera, choose **Add / Average / Brightest / Darkest**, press
**Play** once, and the camera blends them in RAM and writes a new JPEG. No PC
merge, no flash writes, no settings/PROM changes.

> **Firmware warning:** SIGMA fp **Ver.5.02 only**. This is for the **fp**, not
> the **fp L**. It is an unofficial community tool, not affiliated with or
> endorsed by Sigma. Use at your own risk and keep a backup of your card.

## Quick start — one BIN

1. Download [`MultiExposure_v0.8.0.BIN`](bin/MultiExposure_v0.8.0.BIN).
2. Add it with the fpSup card composer (**Add a .BIN**), or copy it to
   `\fpSup\` on an existing fpSup Loader v4 card.
3. Insert the card and boot with **USB unplugged**.
4. Open **fpSup → Multi Exposure → Multi Exposure On**.
5. Take **2–4 stills** at the same exposure.
6. **Select** → toggle 2–4 frames with **OK**, then **MENU** to return.
7. **Merge** → footer **Play to merge** → press **Play once**.

This project provides only the sup BIN. It does **not** include or redistribute
the fpSup loader, menu data, or card files. The fpSup environment is a
prerequisite: add the BIN with the fpSup card composer, or copy it to `\fpSup\`
on an existing fpSup Loader v4 card.

There is **no UI-copy step**. The FT4S page pack is embedded in the FSB4 sup.

## Using the fpSup card composer

`MultiExposure_v0.8.0.BIN` is one combined **FSB4** sup:

- C UI/config body;
- resident capture/merge hook;
- embedded **FT4S** page pack.

Use **Add a .BIN** in the composer with `MultiExposure_v0.8.0.BIN`. The
composer accepts it directly. There is no separate UI file to add or rename.

1. Open <https://ijigen.github.io/fpSup/tools/card-composer/>.
2. Use **Add a .BIN** and select `MultiExposure_v0.8.0.BIN`.
3. Download the generated card from the composer and copy its contents to your
   fpSup card.
4. Boot with the card inserted and USB unplugged.

The composer is the fpSup project's tool. Obtain the loader environment from
that project. This repository distributes only the sup BIN.

## Install target

The only file this project installs is:

- `\fpSup\MultiExposure_v0.8.0.BIN`

There is **no** `\fpSup\UI\MultiExposure_v0.8.0.BIN` to copy.

The page pack is at file offset `0x4F00` inside the sup. The C installs it from
the loader's cached block. If the embedded install ever fails, the C falls back
to reading `\fpSup\UI\<sup basename>.BIN`; the emergency split build uses that
path by design.

## Upgrading from v0.7 / v0.6 / v0.5

Remove **all** older Multi Exposure sups and their UI packs, not just the main
sup:

- v0.7: `\fpSup\MultiExposure_v0.7.BIN`, `\fpSup\UI\MultiExposure_v0.7.BIN`
- v0.6: `\fpSup\MultiExposure_v0.6.BIN`, `\fpSup\UI\MultiExposure_v0.6.BIN`
- v0.5: `\fpSup\MultiExposure_v0.5.BIN`, `\fpSup\UI\MultiExposure_v0.5.BIN`

The loader loads `\fpSup\*.BIN` in name order. If an older sup loads first, it
patches the three hook sites and v0.8's warm install reuses the older cave/body.
The old behavior then persists (for v0.6 this made Darkest behave as Add).
v0.8.0 must be the only Multi Exposure sup. Remove stale
`\fpSup\UI\MultiExposure_*` packs as well.

v0.7.0 is a historical release. The v0.5 restore point is untouched.

## Use

1. Open **fpSup → Multi Exposure**.
2. Page 1 order: **Multi Exposure / Merge / Select / Blend / Status**.
3. Set **Multi Exposure = On**. Status becomes **Armed**.
4. Take **2–4** separate stills at the same exposure. Status becomes
   **Captured n**.
5. **Select**: OK toggles frames; MENU returns. At most **4** frames can be
   selected; the fifth toggle is ignored.
6. **Blend** opens the four-row **Blend mode** page:
   **Add / Average / Brightest / Darkest**. Right/OK picks and the page
   auto-returns. The page is blocked while a merge is running.
7. **Merge** → footer **Play to merge** → press **Play once**.
8. Status shows **Developing k/N**, then **Merged**. The footer shows
   **Saved FPnnnnnn.JPG**.
9. **Reset** is page 2 (Reset only).

### Output, playback, and numbering

- Output is `\DCIM\110SIGMA\FPnnnnnn.JPG` with low numbers: the first merge
  starts at **FP000001**.
- If `FP000001` already exists, the next merge collision-increments to
  **FP000002** (and so on).
- Sources `FP*.JPG` are read-only and kept.
- Merged files do **not** advance the camera's capture counter.
- The camera builds its playback file list at boot. A new merge may not appear
  in an already-open playback view. **Reboot the camera or reinsert the card**
  and open playback again. The merged file is the newest file, so it appears at
  the **END** of the list.
- The camera's own next capture number is separate from the low numbers used by
  merged output.

## Downloads, files, and hashes

| Download / file | Size / type | Notes |
|---|---:|---|
| [`bin/MultiExposure_v0.8.0.BIN`](bin/MultiExposure_v0.8.0.BIN) | 242,168 B | one-BIN product |
| [`SHA256SUMS`](SHA256SUMS) | 95 B | the one BIN hash |
| [`src/`](src/) | optional | project source in this repository |

Exact BIN SHA-256:

```text
11eaa32422942d9f99258fd46096534d1ea8ccdc5f0b487f80e213fb0107018f  MultiExposure_v0.8.0.BIN
```

The internal build/test pack is `MultiExposure_v0.8.0_UI.BIN` (221,940 B,
SHA-256 `6eaebf333450b1e86b61f0f38b547a07bf24191eb2ae1744edb18a5401a1fcf9`).
It is embedded by the build and is **not** distributed: it is not in `bin/`
and not listed in `SHA256SUMS`.

`SHA256SUMS` covers only `bin/MultiExposure_v0.8.0.BIN`. No v0.7 files are
shipped.

## How it works / research

### fpSup Loader v4, FSB4 sups, and FT4S page packs

The fpSup Loader v4 environment is a **prerequisite**. It provides the card
entry point, `AutoRun.txt`, `LOADER.BIN`, `SUPMGR.BIN`, and the stock
`FPSUP.BIN` / `SUPMGR.BIN` UI data. This repository does **not** redistribute
those files. The loader loads `\fpSup\*.BIN` in name order and skips folders
inside `\fpSup`.

Two formats are involved:

- **FSB4 sup** — executable/config data. `MultiExposure_v0.8.0.BIN` is one
  combined FSB4 sup carrying the C UI/config body, the resident ARM hook, and
  the FT4S page pack.
- **FT4S page pack** — UI page data. In v0.8.0 it is embedded in the sup and
  installed from the loader block. The split fallback still reads it from
  `\fpSup\UI\<sup basename>.BIN`.

The FT4S pack is **not** a sup.

### Single-BIN layout

The v0.8.0 file is 242,168 bytes:

| Field | Value |
|---|---|
| FSB4 header | 48 bytes |
| C UI/config body | `.text` from `0x30`, padded to `0x4000` |
| Hook install entry | `0x4000` |
| Resident hook body | follows the install entry |
| FT4S pack | `0x4F00`, 221,940 bytes |
| `file_len` | `0x3B1F8` |
| Loader `block` | `0x3D200` (~250 KB) |

`block` is `file_len + 0x2000` BSS, rounded to 64 bytes. The loader allocates
that block from its boot heap, rounds it to cache lines, and adds two guard
lines before publishing it. The `0x3D200` allocation is the ~250 KB note: the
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
ui_path(\fpSup\MultiExposure_v0.8.0.BIN)
  -> \fpSup\UI\MultiExposure_v0.8.0.BIN
  -> fpui_read()
  -> fpui_install()
```

The `--no-embed` build writes `MultiExposure_v0.8.0_split.BIN` with a zero pack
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
- FT4S pack follows the hook file at `0x4F00`.
- `file_len` covers the C body, hook, and pack.
- `block_size` is `file_len + 0x2000` BSS, rounded up.
- `struct me_state` lives in the BSS after the loaded file.

The install entry:

1. Validates the three stock Ver.5.02 hook sites.
2. Calls `cave_alloc(0xF20)`.
3. Copies the resident hook body into the loader cave.
4. Zeroes the `0x180`-byte slot at `cave + 0xDA0`.
5. Patches the three stock sites to the cave body.
6. Flushes the I-cache and publishes the **MHF2** magic.

On a warm boot it reuses a cave whose slot magic is already MHF2 (or replaces
it if not). This is the warm-boot-safe path used by v0.6, v0.7, and v0.8.0.

</details>

The three patched sites are:

| Site | Address | Role |
|---|---|---|
| Count | `0xC037D8F0` | full-resolution still-JPEG save counter |
| Merge | `0xC0427854` | playback full-resolution transform / blend |
| File open | `0xC0365FB0` | capture-name parser for `FPnnnnnn.JPG` |

The slot lives at `cave + 0xDA0` and is `0x180` bytes. Its magic is **MHF2**
(`0x3246484D`). Key fields include capture count, merge count, state, frame
count, blend value, 48 MB accumulator pointer/handle, encoder result, output
file number, ring count/head/ring[8], selected FP set, and playback jump state.

### Capture ring

The count hook runs at `0xC037D8F0`. It counts a save only when the job is a
full-resolution still JPEG (`6064×4042` job fields), a file object is present,
and the slot is in the armed state (`state == 1`). It increments the capture
count and writes the ring slot for that capture.

The file-open hook runs at `0xC0365FB0`. It:

- executes the stock prologue and resumes the stock function;
- ignores **mode 1** read opens;
- only reacts while the slot is armed (`state == 1`) with a capture pending;
- parses a basename that is exactly `FPnnnnnn.JPG` (up to six digits,
  `.JPG` case-folded);
- writes the numeric value into the ring entry for the current capture.

The ring holds the **last 8** captures. The Select picker shows the last five
and lets you toggle **2–4** frames. Selection order is preserved. The playback
entry image is the last capture; if it is not the first selected frame, the
hook jumps to the first selected frame.

### Merge pipeline

When the slot state is `2` (merging), the playback transform is recognised by
its `6000×4000 → 2048×1364` descriptor fields. The hook allocates a **48 MB**
accumulator from the playback task on first use and copies frame 0 from
`0x52E01000` into it. The remaining selected frames are blended into the
accumulator in selection order, regardless of playback order.

Blend modes:

| Value | Mode | Math |
|---:|---|---|
| `0` | Add | saturating Y add, rounded U/V average |
| `1` | Average | incremental equal mean; divisors `/2`, `/3`, `/4` |
| `2` | Brightest | per-byte max Y, rounded U/V average |
| `3` | Darkest | per-byte min Y, rounded U/V average |

At N frames the hook encodes a `6000×4000` JPEG into `0x52E01000`, then writes
`\DCIM\110SIGMA\FPnnnnnn.JPG` with mode `0x402` (create-exclusive). A collision
retries the next six-digit number. The numeric output number is published to
the slot, and the state becomes `3` (done) or `4` (error).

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

The Select picker is **FT_MEPS**: last five captures, OK toggles, MENU returns,
and the fifth toggle is ignored. The blend picker is **FT_MEBL**: four
popup-free rows, Right/OK writes the pick, and it auto-returns to FT_MEXP. Row
keys are 1–4 (Add / Average / Brightest / Darkest); keys 0 and 5 are ignored.
The blend page is blocked while merging.

The page pack uses separate variable namespaces so it cannot collide with
`FPSUP.BIN`:

- `MX_*` for the main page;
- `MS_*` for the select page;
- `MB_*` for the blend page.

The v0.8.0 pack has 157 variables (indices 0–156), with the blend block at
145–156. The embedded pack is installed against the sup's own block; it is not
an FSB4 sup.

### Playback and naming discovery

These were the key findings that shaped the current output naming:

- The camera builds its playback file list **at boot**. There is no immediate
  refresh after a direct file write.
- Files named `MULTI_*.JPG` never appeared in the playback list, even after a
  reboot.
- Files named `FPnnnnnn.JPG` do appear after a reboot.
- The boot scan uses the highest `FP` number and raises the camera's stored
  counter. In the `FP009001` experiment, subsequent camera shots continued at
  `9002+`.
- Merged low-number outputs (`FP000001+`) do **not** advance the camera's
  capture counter.
- New merged files appear at the **end** of playback, in creation order.
- A newly merged file is not visible in an already-open playback view.

That is why the product writes low-number `FPnnnnnn.JPG` files instead of a
separate `MULTI_*` namespace, and why the documented workflow includes a
reboot/reinsert before viewing.

### File numbering menu

The camera's own numbering is under:

**[SYSTEM] → [File Name / Number] → [File Numbering]**

Options:

- **Continuous**
- **Auto Reset** — resets on a changed or initialized medium.

The camera exposes no “next number” setter. The manual's limit is folder 999 /
file 9999. The merged-output low numbers are deliberately independent of that
counter.

### Testing and tooling

- **21 offline tests** run against a fake loader under Unicorn, covering the
  page pack, selection picker, blend page, hook install, capture ring, merge
  math, collision naming, and alignment.
- The v0.8.0 page test runs with **no UI file** in the fake loader, so it
  passes only when the embedded pack installs from the combined block.
- `src/test_alignment.py` checks compiled `.text` alignment and rejects
  non-`.text` data.
- `src/build.py` builds the one-BIN combined FSB4 sup.
- `src/build_mexp_ui.py` builds the internal FT4S page pack. The release does
  not ship that file.
- The tests require an fpSup **loader-v4 / uishare** tooling checkout. End
  users obtain the loader environment from the fpSup project; this repository
  does not redistribute it.

**Camera verification (2026-12-05):** the v0.8.0 one-BIN is camera-verified.
The sup loaded from the loader block at `0xC504F780` (`file_len 0x3B1F8`,
`block 0x3D200`, FT4S at `+0x4F00`, `ME_MAGIC` read back). There was **no UI
file on the card**. The page showed **v0.8.0**; Blend opened the four-row
**FT_MEBL** page; **Darkest** was selected and auto-returned. A 2-frame Darkest
merge produced Status **Merged** and footer **Saved FP000003.JPG** (`FP000001`
and `FP000002` already existed), with the expected darker result. After a
reboot it appeared in playback at the end of the list. v0.7.0 is a historical
release. The v0.5 restore point is untouched.

### Safety

- RAM-only hook: no flash, settings, or PROM writes.
- Source `FP*.JPG` files are read-only and kept.
- A reboot restores the stock firmware; the card reload re-installs the sup.
- If the camera freezes: **unplug USB first**, then pull the battery. The card
  and source files are safe.

## Known limitations

- **SIGMA fp Ver.5.02 only**; not the fp L and not other firmware versions.
- RAM-only: the hook disappears on a cold reboot until the card reload.
- No PC merge and no DNG merge in this release.
- The merge allocates a large RAM buffer; keep other features simple while
  testing.
- Playback needs a reboot/reinsert to see a newly merged file, and the new file
  is at the end of the list.
- Merged output uses low `FP000001+` numbers and collision-increments; it does
  not advance the camera's capture counter.
- v0.8.0 single-BIN packaging is camera-verified (2026-12-05) on Ver.5.02;
  other units/firmware are untested.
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
