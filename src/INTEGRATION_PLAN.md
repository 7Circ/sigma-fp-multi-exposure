# Multi Exposure v0.3 — Full-Resolution Integration Plan

> **Packaging note (v0.8.0):** this file is the historical v0.3 integration
> plan. The shipped v0.8.0 output path is `\DCIM\110SIGMA\FPnnnnnn.JPG`
> (first `FP000001`); the `MULTI_xxxx.JPG` references below are the original
> plan text and are kept for history.

Status: **plan only**. No product code has been changed. All camera work for this
plan was read-only (state, sites, slot, memory reads); no hooks were installed.

Target: SIGMA fp, firmware Ver.5.02. Full-resolution 6000×4000 JPEG output.
Manual **Merge** row after N captures; the N source JPEGs are kept; the final
file is a dedicated `MULTI_xxxx.JPG` in DCIM.

Proven building blocks this plan reuses:

- 3× 6000×4000 YUV422 sources → 48 MB accumulator at a playback-task-allocated
  buffer → U/V swap → 6000×4000 JPEG in `0x52E01000`, all inside the playback
  task (`combined_capture.S`, live-proven).
- Playback-task type-9 allocation: handle `0xC3073C0C`, buffer `0x57E02000`,
  49,021,376 bytes; start/mid/end writes verified.
- The v0.2.3 worker hook at `0xC037D8F0` counts full-res JPEG saves (capture
  count logic reusable; its save-task blend/write-back path is dead).

---

## 1. Current UI/state and the Merge row

### Current code map

| File | Symbol / line | Role |
|---|---|---|
| `src/multiexp.c` | `ME_ROWS` 7, `ME_SLOTS` 6, `ME_PAGES` 2 | 7 rows, 6 slots incl. title |
| | `init_rows()` (line 255) | rows 0–4 page 1, 5 Reset, 6 Status |
| | `refresh()` (line 340) | polls `slot_count`, writes 5 slots, page tabs |
| | `mexp_key()` (line 439) | page keys 10/11; row actions 41–46 |
| | `mexp_choice()` (line 472) | TOGGLE/LIST choices |
| | `slot_config()` (line 182) | writes v0.2.3 hook slot |
| | `slot_count()` (line 199) | reads v0.2.3 hook count |
| | `status_set()`/`status_ptr()` (226/248) | Idle/Armed/Captured n/N/… |
| `build_mexp_ui.py` | `TEXTS` (line 34), `build_page()` (line 72) | FT4S page pack |
| `src/mexp_hook_sup.S` | `sup_entry`, `hook_start` | v0.2.3 resident hook |

### Proposed row model

Keep the existing page mechanics (5 rows per page, title-row tabs). Make
`ME_ROWS = 8` and add:

```
page 1 (rows 0..4): Multi Exposure / Frames / Format / Blend / Preview
page 2 (rows 5..7): Merge / Reset / Status
```

- `rows[5]`: new `R_MERGE` action row, title `T_MERGE`.
- `rows[6]`: `R_RESET` (was row 5).
- `rows[7]`: `R_STATUS` (was row 6).
- `refresh()` already computes `i = page*5 + slot - 1`; page 2 slots 1–3 show
  rows 5–7, slots 4–5 blank. No page-layout change.
- `mexp_key()` page 2, slot 1 (key 41) → `R_MERGE` → `merge_start(st)`; slot 2
  (key 42) → Reset; slot 3 (key 43) → Status is read-only.

### Text table (important ordering)

`build_mexp_ui.py:TEXTS` and the C `T_*` enum are index-coupled. Add `"Merge"`
**after** the page name at the very end of `TEXTS` (`PAGE`), and add
`T_MERGE` after `T_PAGE` in `multiexp.c`. That leaves every existing text index
unchanged (Reset/Status/Developing/Done/Error/pages), which avoids touching the
page pack layout. The page name lookup `fpui_text(T_PAGE)` stays valid.

### Merge/state machine

Extend the existing enum:

```
ST_IDLE, ST_ARMED, ST_CAPTURED, ST_READY, ST_MERGING, ST_DONE, ST_ERROR
```

`ST_DEVELOPING` can be renamed/aliased to `ST_MERGING`; the existing
`T_DEVELOPING` text is reused.

Transitions:

```
On:                 IDLE -> ARMED; clear capture/merge counts; slot enable
N JPEG saves:       ARMED/CAPTURED -> READY   (capture_count >= frames)
Merge (READY):      READY -> MERGING; clear merge count/done/encs;
                    write slot {magic, frames, blend, state=MERGING}
guided frame k:     MERGING; status "Developing k/N"
hook done, encs=0:  write MULTI_xxxx.JPG; MERGING -> DONE
hook error/encs!=0: MERGING -> ERROR
Reset:              any -> IDLE; clear slot enable/counts; Off
```

Status strings:

- `Captured n/N` — existing `status_text` path, n = slot capture count.
- `Ready` — `T_READY`.
- `Developing k/N` — new `status_text` path using `T_DEVELOPING` plus k/N;
  k = merge count read from the slot (can display `Developing` if k=0).
- `Done` / `Error` — `T_DONE` / `T_ERROR`.

`refresh()` should, on each page refresh:

1. Poll the capture count (slot+0x04) and update `Captured n/N`/`Ready`.
2. If `ST_MERGING`, poll merge count/done/encs/outsize; update status; if done,
   invoke the file writer (Section 5) and set `DONE`/`ERROR`.

The page refresh is event-driven (key/open), not a timer. That is acceptable:
the user opens the page or presses a key to see `Captured n/N`; `MERGING` is
observed by the key/status refresh during the guided merge.

`mexp_open()` should also refresh the count/status so opening page 2 shows the
current state.

### BSS size

`struct me_state` is statically limited to `0x800`. Add only small fields
(`merge`, `merge_count`, `merge_done`, `merge_error`, `file_no`, path buffer)
and keep the static assert. The file path buffer (`\DCIM\110SIGMA\MULTI_0001.JPG`,
40 bytes) fits.

---

## 2. Capture counting

### Reusable v0.2.3 logic

`src/mexp_hook_sup.S` hooks `0xC037D8F0` (`XC_StillCreateJpeg` worker entry):

- stock words: `0xE92D4170` / `0xE24DD010`, resume `0xC037D8F8`;
- guard: `[job+4] == 8`, `[job+0x10] == 6064`, `[job+0x14] == 4042` (full-res
  still JPEG only; previews/thumbnails do not match);
- slot `0x56FFF000`, magic `0x444C4246` ("FBLD"), count at `+0x04`;
- increments the count on each full-res save.

The count/slot logic is directly reusable. The blend and write-back in that
hook are for the dead save-task path and must **not** be carried into v0.3.
v0.3 uses a count-only hook at this site.

### Source JPEG identification

The capture count tells the sup **how many** images were saved, not **which**
files. Two options, in order of safety:

1. **Hook-side capture record (preferred).** At `0xC037D8F0` the job has the
   file object at `[job+0x138]`; the DNG notes map the file-info/path getters:
   - `0xC069B320` high-level playback file-info constructor;
   - `0xC069B9B8` returns the file-info path (`+0x62` for type 5);
   - `0xC069B930` returns the volume/type (`+0x94`).
   A read-only probe should confirm which pointer at the worker entry yields the
   saved JPEG path (or the directory/number), then the count hook can store the
   last N file numbers/paths in the slot ring (e.g., `+0x40 + 32*k`).
2. **DCIM scan in the sup.** If the path getter is not usable, the sup scans
   `\DCIM\110SIGMA` for `FP*.JPG` and takes the N highest names (the newest
   captures). This requires a directory-listing callable (the shell `dir`
   handler is in the command table; not yet a documented sup API). The v1
   fallback is the guided merge: the user navigates to the N source JPEGs; the
   sup does not need the file list.

`PB_FileNumber` is the playback index/Lua app variable, not a reliable
"last captured file" counter. Do not use it as the capture counter.

### Probe (read-only, before implementing)

Install a read-only count/record hook at `0xC037D8F0` (same stock guard) that
logs, for 2–3 normal JPEG saves:

- `[job+4]`, `[job+0x10]`, `[job+0x14]`;
- `[job+0x138]` file object, `[[job+0x138]]` descriptor array;
- candidate path pointers from `0xC069B9B8`/`0xC069B930` (only if safe to call
  from the worker context; otherwise log the raw fields);
- the count increment per save.

Acceptance: one increment per JPEG save, no increment for a preview/thumbnail or
menu redraw, and a stable way to associate the count with the saved file name.
No writes to the image or card.

---

## 3. Playback control

### What is mapped

- Shell command table: base `0xC0BAC160`, 24-byte entries, handler at `+0`.
  Confirmed entries: `key` index 28 → `0xC03EA2F8`; `play` index 41 →
  `0xC0404E98`.
- `play` is a shell command dispatcher (`r0` command context/logger, `r1` argc,
  `r2` argv). Its help strings are at `0xC0BC0798` (`play log …`),
  `0xC0BC08E0` (`move next set file number`), `0xC0BC0904` (`move prev set file
  number`). The exact subcommand table/setter behind `next`/`prev` is **not yet
  proven**.
- Play manager map (from `DNG_DEVELOPER_NOTES.md`):
  - `XC_PlayFuncSeqIndex` vtable `+0x24` = `0xC03B3960`;
  - `XC_PlayFuncSeqMovie` = `0xC35CCF18`, `::execute` = `0xC03B90C8`,
    `0xC03B9460` (DNG init/save/finalize);
  - `PB_FileNumber` is a Lua app variable in the UI app registry
    (`APP_PTR 0xC37B7048`, `app+0x888` table); reading it does not set playback.
- The `key` handler (`0xC03EA2F8`) parses key names and uses key-object functions
  `0xC00576B8` / `0xC00CD8A0`; it is a shell/command-bank path, not a stable sup
  API for blind injection.

### Decision for v1: guided navigation

The safe v1 product flow is **guided**:

1. The user captures N JPEGs normally; the count hook tracks `Captured n/N`.
2. On **Merge**, the sup displays `Developing k/N` and the next source index.
3. The user uses normal playback next/prev to reach the next source JPEG; each
   full-res playback call feeds the resident merge hook.
4. When the merge hook reaches N and `done`, the sup writes the final JPEG.

This avoids calling UI-bank/play-manager code from the sup task and avoids blind
key injection. It still satisfies "manual Merge row after N captures".

### Probe for direct playback control (v2 candidate)

Do this read-only before any direct call:

1. Hook the `play` handler `0xC0404E98` (or the play subcommand table's
   `next`/`prev` handler once identified) and log `r0/r1/r2`, argv strings, and
   the callee addresses while the user runs `play next 1`.
2. From the shell, confirm the candidate setter changes `PB_FileNumber` and the
   displayed image, and that it is safe outside the menu screen.
3. Then try the same call from a sup action with a known index; verify
   `PB_FileNumber`, the screen, and that no menu is required.

If the setter is proven, v2 can drive playback: set the index to each of the N
source JPEGs, wait for the full-res call, let the hook blend, then write the
file. Task context is the playback/UI task; the sup may need to post the play
message rather than call directly. Until then, guided navigation is required.

---

## 4. Hook loading: resident BIN, not a runtime patch

### Recommendation

Use a **resident FSB4 hook BIN**, the v0.2.3 pattern, not a sup plugin that
patches code at runtime. The loader already:

- parses the 48-byte header and loads the sup (`src/sloader4.h`);
- gives a cave with `svc->cave_alloc` (`svc+20`);
- lets a sup publish/find named entries with `svc->provide` (`svc+56`) /
  `svc->find` (`svc+60`);
- runs the entry in the loader context; code is copied to the cave and runs
  cached (`SL_F_CACHED_OK`).

The UI sup only configures the slot and reads status. It does not patch code.
This is the safest and matches the proven v0.2.3 `MultiExposureHook_v0.2.3.BIN`
(996 bytes, ID `MHK1`, slot `0x56FFF000`).

### v0.3 hook BIN

Build `out/MultiExposureFullResHook_v0.3.BIN`:

- ID: `MHF2` (`0x3246484D`).
- Patch **two** sites at boot:
  1. `0xC037D8F0` count-only capture hook (stock `0xE92D4170`/`0xE24DD010`,
     resume `0xC037D8F8`); guard job type 8, 6064×4042; increment slot capture
     count; store the last file number/path if the probe found it.
  2. `0xC0427854` full-res merge hook (stock `0xE59D1044`/`0xE3510000`, resume
     `0xC042785C`); filter 6000×4000→2048×1364, source from `desc+0x00`
     (`0x52E01000`), accumulator from the playback-task allocation, output
     `0x52E01000`, 48,000,000 bytes.
- Entry: check both original sites; `svc->cave_alloc(body_size)`; copy the
  body; mask IRQ/FIQ; write both veneers (`0xE51FF004` + body address); flush
  `0xC000EABC`; `svc->provide("MHF2", cave)`.
- Build with:
  `build_v4.make_sup(body, 48, "MHF2", version=2, min_svc=6,
  flags=SL_F_CACHED_OK, name="Multi Exposure FullRes Hook")`.
- The body is position-independent (LDA constants only); the test blob at
  `0xC072E690` is not a product address.

### Slot

Fixed slot `0x56FFF000`, 4-byte aligned, below the 48 MB buffers:

```
+0x00  magic "MHF2" (0x3246484D)
+0x04  capture count          (count hook)
+0x08  merge count            (merge hook; full-res playback calls)
+0x0C  state (0 idle, 1 armed, 2 merging, 3 done, 4 error)
+0x10  frames (2/3/4)
+0x14  blend (0 add, 1 average, 2 brightest)
+0x18  accumulator (hook-allocated; written by the merge hook)
+0x1C  source buffer (0x52E01000)
+0x20  output pointer (0x52E01000)
+0x24  output size
+0x28  encoder status (0 = 0xC042EC90 success)
+0x2C  allocator handle (0xC001CF78 result)
+0x30  last capture file number / path index
+0x34  capture path (pointer or inline ring, to be frozen by the probe)
+0x40  last-N capture ring (optional, 32 bytes each)
```

The UI sup writes magic/frames/blend/state and clears merge count/done; the hook
writes count/acc/out/encs/outsize. The exact byte layout must be frozen in one
header shared by the C sup and the assembly hook before coding.

### 48 MB buffer ownership

The merge hook must allocate the buffer **from the playback task** on first
merge:

```
handle = 0xC001CF78(9);
buffer = 0xC001D038(handle, 49_021_376, 0x1000, 0, 0, 0);
```

The zero-write probe returned `0x57E02000`; use the returned address, never a
hardcoded shell block. Store `handle`/`buffer` in the slot. Reuse the buffer for
the session; free only from the playback task (`0xC001D2B8(handle, buffer)`) on
an explicit Reset if the free path is proven. A reboot clears it.

### Merge hook body

Reuse `combined_capture.S` with full-res constants:

- frame 0: copy 48,000,000 bytes from `0x52E01000` to the accumulator using
  32-byte LDM/STM, count `0x16E360`;
- frames 1..N-1: Average/Add/Brightest at `0xB71B00` words;
- frame N: swap U/V (`0xB71B00` words), build the 0x34 descriptor
  (`+0x08=acc`, `+0x0C/+0x1C=6000`, `+0x10/+0x20=4000`, `+0x14/+0x18=0`,
  `+0x24=48,000,000`, `+0x30=0x52E01000`), run
  `0xC0423C48 → 0xC0423E08 → 0xC0424128 → 0xC0380FB0/0xC0424180 →
  0xC042E920 → 0xC042EC90`, store done/encs/outsize;
- preserve all registers, resume `ldr r1,[sp,#0x44]; cmp r1,#0; bx 0xC042785C`.

The critical counts are `0x16E360` (copy) and `0xB71B00` (blend/swap); the
earlier `0x155000` copy-count bug overran 8× and hung the camera. Offline test
must assert both constants and the guard word at `0x5ABC8C00` (48 MB above).

---

## 5. Final file write

### File API sequence (from the live 0xC040DB48 test encoder)

```
fm   = 0xC0444658();                       // file manager getter
vol  = 0xC0444698(fm, 0);                  // volume/type
0xC0365E90(file_obj, vol);                 // construct file object
ok   = 0xC0365FB0(file_obj, path, mode);   // open
ok2  = 0xC03660E8(file_obj, buf, size);    // write
0xC0365ED0(file_obj, 2);                   // close/destruct
```

- `file_obj` is a local 0x40+ byte structure in the sup BSS (4-byte aligned).
- Mode: use `0x402` (create-exclusive; fails if the file exists) for
  `MULTI_xxxx.JPG`, so a collision is detected; mode `7` overwrites but does not
  truncate and is unsafe for a reused name.
- Open returns 0 on failure/nonzero on success; write returns 0 on failure/
  nonzero on success (same convention as the test encoder).
- The final JPEG is at `0x52E01000`, size from slot `+0x24`; observed 6,694,741
  bytes for 6000×4000. The source card JPEGs are not touched.

### Path and numbering

- DCIM folder on this card: `\DCIM\110SIGMA` (ui_shot.py detects 110SIGMA;
  stock fallback 100SIGMA).
- Final file: `\DCIM\110SIGMA\MULTI_0001.JPG` … `MULTI_9999.JPG`.
- Number selection: loop candidates with mode `0x402`; the first successful
  open is the new file. If the DCIM listing API is available, use max existing
  MULTI number + 1; the open-exclusive loop is the fallback and collision-safe.
- Keep the source `FP00xxxx.JPG` files. Do not delete or rename them.

### Probe (before the 6.7 MB write)

Add a one-shot sup action that writes a 4-byte `MXPROBE.TXT` to
`\DCIM\110SIGMA` with the same file API, reads it back with
`svc->file_read`, then deletes it via `fl del` from the host. This proves the
file API is callable from the loader/UI task (the test encoder ran in the shell
task). If it fails, the file write must run in a task where the file API is
known-good, or through the resident hook/playback task.

---

## 6. Build and test sequence

### Step 1 — UI/state

- `src/multiexp.c`: `ME_ROWS 8`; add `R_MERGE`, `T_MERGE`, `ST_MERGING`;
  `init_rows` rows 5/6/7; `mexp_key` Merge/Reset; `refresh` count/merge status;
  merge action + file-write hook; static assert on the 0x800 BSS.
- `build_mexp_ui.py`: append `"Merge"` after `PAGE`; no other text index moves.
- Build: `python3 build_mexp_ui.py --out out/MultiExposure_v0.3_UI.BIN`;
  `python3 build.py --out out/MultiExposure_v0.3.BIN`.
- Offline: update `test_mexp_page.py` / `test_card_v023.py` for page 2
  Merge/Reset/Status, text index, and status transitions; run
  `test_alignment.py`.

### Step 2 — resident full-res hook

- New `src/mexp_fullres_hook_sup.S`: v0.2.3 entry pattern + count hook +
  full-res merge hook; ID `MHF2`; slot 0x56FFF000.
- Build: `python3 build_hook_sup.py --fullres --out
  out/MultiExposureFullResHook_v0.3.BIN` (extend the script; keep the v0.2.3
  target for reference).
- Offline: Unicorn test of the hook body (slot/count, copy/blend/swap with
  stubbed allocator/encoder, register/stack resume); load both BINs in
  `test_card_v023.py`; verify `0xC037D8F0` and `0xC0427854` patched, ID `MHF2`
  found, slot fields.

### Step 3 — card/package

- AutoRun entries: `LOADER.BIN`, `FPSUP.BIN`, `SUPMGR.BIN`,
  `MultiExposure_v0.3.BIN`, `MultiExposure_v0.3_UI.BIN`,
  `MultiExposureFullResHook_v0.3.BIN`.
- Package `MultiExposure_v0.3_card.zip`; deploy; verify `LOAD.LOG` lists both
  sups and no duplicate IDs.

### Step 4 — live staged verification

1. **Hook only:** boot; verify both sites patched, `MHF2` found; take one normal
   JPEG; read the slot capture count = 1; source file exists; no blend.
2. **Capture count:** take N=2/3 JPEGs; verify `Captured n/N` and `Ready`;
   verify the source JPEGs remain on the card.
3. **Merge 2 (guided):** Merge; navigate through the two sources; status
   `Developing 1/2` → `Done`; slot `done=1`, `encs=0`, `outsize>0`; read the
   JPEG from `0x52E01000`; verify 6000×4000, FF D8/D9, Cb/Cr vs the computed
   composite U/V; guard `0x5ABC8C00` untouched.
4. **Final write:** verify `MULTI_0001.JPG` in DCIM; download and verify; source
   JPEGs still present.
5. **3 frames + collision:** repeat with 3; verify the next `MULTI_0002` name.
6. **Reset/reboot:** Reset → Idle; power cycle → sites original, no persistent
   hook, card unchanged except the MULTI files.

### Step 5 — probes for the unproven pieces

- Capture path: read-only worker hook log (Section 2).
- Playback index: read-only play-handler/play-manager probe (Section 3), then a
  sup-task call test; do not run blind.
- Sup file write: 4-byte `MXPROBE.TXT` test (Section 5).
- Playback-task 48 MB allocation: already proven; the product hook re-runs the
  zero-write allocation and uses the returned address.

---

## 7. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| No proven direct playback index setter | Cannot auto-advance sources | v1 guided navigation; probe the play handler/manager first |
| Capture hook counts wrong event | Captured n/N wrong | Guard job type 8/6064×4042; probe one save; no blend in count hook |
| 48 MB buffer address varies | Hook writes wrong memory | Use the playback-task allocator return; store handle/buffer in slot; never hardcode 0x57E02000 |
| Copy/loop count wrong | Memory overrun/hang | Offline assert 0x16E360/0xB71B00; guard at 0x5ABC8C00; staged frame-0 test first |
| Encoder/Sigpro in playback task | Deadlock/freeze | The full-res path is live-proven; resident hook preserves the exact prologue; fail closed on encs!=0 |
| File API from the sup task unproven | Final file not written | 4-byte `MXPROBE.TXT` test; fallback to the task where the API is proven |
| DCIM folder differs (100/110) | Wrong path | Detect `\DCIM` folder; try 110SIGMA then 100SIGMA |
| MULTI name collision | Overwrite/old tail | Mode 0x402 create-exclusive; increment; never mode 7 for the final file |
| Source JPEGs overwritten | User loses captures | Only read the source JPEGs; write a separate MULTI file; never delete/rename |
| Output buffer 0x52E01000 overwritten by final JPEG | Playback buffer reused | Encode after the last full-res call; write the file immediately; source card files are intact |
| UI freezes during 48 MB copy/encode | Apparent hang | Status `Developing`; the playback task blocks seconds; document; wait |
| Resident hook patches stale site on a different firmware | Crash | Check both stock words at boot; fail closed; Ver.5.02 only |
| BSS/0x800 overflow | Sup load failure | Static assert; small merge fields; path buffer |
| Page text index drift | Wrong labels | Add `Merge` at the end after `PAGE`; assert C enum vs TEXTS in an offline test |
| Hook ID collision | Wrong cave | Use `MHF2`; `svc->provide`/`find`; check both sites |

---

## Appendix — key addresses

```
Playback merge site:        0xC0427854  (0xE59D1044 / 0xE3510000, resume 0xC042785C)
Playback source:            0x52E01000  (6000x4000 YUV422 YUYV, 48,000,000 bytes)
Accumulator:                playback-task type-9 allocation (observed 0x57E02000)
JPEG output:                0x52E01000  (source buffer after the last blend)
Copy:                       0x16E360 * 32 bytes = 48,000,000
Blend/swap:                 0xB71B00 * 4 bytes = 48,000,000
Guard (frame-0 proof):      0x5ABC8C00

Capture count site:         0xC037D8F0  (0xE92D4170 / 0xE24DD010, resume 0xC037D8F8)
Capture guard:              job+4=8, job+0x10=6064, job+0x14=4042
Slot:                       0x56FFF000  (magic "MHF2")

Type-9 allocator:           0xC001CF78(9)
Buffer:                     0xC001D038(handle, 49,021,376, 0x1000, 0, 0, 0)
Free:                       0xC001D2B8(handle, buffer)

Encoder setup:              0xC0423C48 -> 0xC0423E08 -> 0xC0424128(mgr,obj,0x50)
Descriptor init:            0xC0380FB0(desc50,obj); size 0xC0424180(mgr)
Encode:                     0xC042E920(comp,desc34); 0xC042EC90(comp,desc34,status)
Cache flush:                0xC000EABC

File API:                   0xC0444658 (manager), 0xC0444698 (volume)
                            0xC0365E90 (ctor), 0xC0365FB0 (open),
                            0xC03660E8 (write), 0xC0365ED0 (close)
Final path:                 \DCIM\110SIGMA\MULTI_xxxx.JPG  (fallback 100SIGMA)

Loader svc:                 cave_alloc +20, provide +56, find +60
Hook BIN:                   make_sup(body, 48, "MHF2", version=2, min_svc=6,
                                     flags=SL_F_CACHED_OK)
```
