/*
 * mexp_hook_sup.S - Multi Exposure v0.9.0 resident hook, three sites (MHF2).
 *
 * Site 1  0xC037D8F0  count body
 *   counts one 6064x4042 still-JPEG save with a file object while the slot is
 *   armed (state == 1); capture_count++, last-save marker, the numeric ring
 *   entry S_RING[((count-1)&7)] / S_RING_COUNT / S_RING_HEAD for page 3, and
 *   the capture's name/folder records are cleared for the file-open hook.
 *   A save while the slot is DONE (state 3, a finished merge) first re-arms it:
 *   the first shot after a merge starts a fresh capture sequence (state 1 and
 *   count/ring/names cleared), so shooting continues without Reset or reboot.
 *
 * Site 2  0xC0427854  full-res merge body
 *   state == 2 (merge running) feeds the 6000x4000 -> 2048x1364 playback call:
 *   allocate the 48 MB accumulator from the playback task on first use; frame 0
 *   copies source 0x52E01000 -> acc; the remaining selected frames blend into
 *   acc (add/average/brightest/darkest) in selection order, whatever the playback
 *   order; at N encode 6000x4000 into 0x52E01000; write the C-owned output path
 *   (S_OUT_PATH, four digits at 19..22 incremented per attempt, mode 0x402) and
 *   publish the numeric number to S_FILENO; state = 3 done / 4 error.
 *
 *   state == 5 (wait entry) handles the playback-entry render.  The playback
 *   opens on the last shot, so cur = the ring's last capture.  If cur is also
 *   selection[0], the entry is blended as frame 0.  Otherwise the entry is
 *   skipped and a relative jump to selection[0] is posted.  The steady handler
 *   trusts the play manager: each decode after a jump is the pending target
 *   (no PB_FileNumbering read), so it blends the target and posts the next
 *   relative jump.  After frame 0 and every non-final blend, one 0x27/0x01
 *   message per jump is posted to 0xC03A0798(0xC358E2C0, slot+S_MSG).  The
 *   message is mutable slot storage (0xBC bytes), so a queued post cannot read
 *   a dead stack.
 *
 * Site 3  0xC0365FB0  file-open body
 *   runs the stock prologue (push r4/r5/r6/lr; mov r4,r0; mov r5,r1;
 *   mov r6,r2), then, for a write open while the slot is armed and a capture
 *   is pending, requires a 12-char basename (8-char stem + .JPG/.jpg), records
 *   the 8-char stem in S_NAME and the <nnn> folder in S_FOLDER for the current
 *   capture, and stores the stem's 4-digit tail in the numeric S_RING entry
 *   (the playback fallback).  Mode 1 (read) opens are ignored.  It resumes the
 *   stock function at 0xC0365FC0.
 *
 * Slot body+0x2000 (MHF2, 0x200 bytes):
 *   +0x00 magic  0x3246484D  +0x04 capture count  +0x08 merge count
 *   +0x0C state (1 armed, 2 merging, 3 done, 4 error, 5 wait entry,
 *                6 task request, 7 task running)
 *   +0x10 frames             +0x14 blend (0 add, 1 average, 2 brightest, 3 darkest)
 *   +0x18 acc buffer         +0x1C source
 *   +0x20 out pointer        +0x24 out size
 *   +0x28 encoder status     +0x2C acc handle
 *   +0x30 last-save marker    +0x34 output file number (numeric)
 *   +0x38 last decode dest
 *   +0x3C ring count (0..8)   +0x40 ring head (count & 7)
 *   +0x44 ring[8] capture numbers (count hook 0, file-open hook FP number)
 *   +0x64 selected sequence  +0x68 selected number  +0x6C selected valid (sup)
 *   +0x70 sel count  +0x74 sel fp[5]  +0x88 PB pointer  +0x8C current fp
 *   +0x90 current idx  +0x94 next idx  +0x98 jumping  +0x9C target fp
 *   +0xA0 retries  +0xA4 last fp  +0xA8 entry done  +0xAC consumed mask
 *   +0xB0 progress name ptr (published, unused by the task)
 *   +0xB4 completion text ptr   +0xB8 task id
 *   +0xBC playback message (0xBC mutable bytes)
 *   +0x178 merge-task fields:
 *   +0x178 stage  +0x17C frame  +0x180 error  +0x184 work
 *   +0x188 work high  +0x18C acc  +0x190 acc high  +0x194 jpeg
 *   +0x198 jpeg high  +0x19C heartbeat  +0x1A0 progress
 *   +0x1A4 name[4][8] 8-char capture stems (newest four, seq ((n-1)&3))
 *   +0x1C4 folder[4] u16 camera folder <nnn> for each name
 *   +0x1CC sel path[4] C-owned exact source paths, indexed like S_SEL_FP
 *   +0x1DC out path C-owned output path (four digits at 19..22)
 *   +0x1E0..0x1FF free
 *
 * body_start is the parked merge task's entry (task_entry).  The task polls the
 * slot for state 6, claims it as 7 and runs task_run, the menu merge engine:
 * it allocates the work/acc/jpeg buffers, reads and hardware-decodes each
 * selected JPEG, blends them in selection order, encodes and writes the result,
 * and publishes progress in S_T_PROG (0x1A0) plus the result text through 0xB4.
 * The task thread calls no GUI setter: the C's 200 ms page tick reads S_T_PROG
 * and posts the visible footer bar (MX_ProgW).  ME_TASK_FLOW=1 in the C makes
 * that the primary Merge path; a task that could not be created falls back to
 * the camera-verified Play flow (state 5).
 *
 * The merge engine is one set of routines after merge_end -- buf_alloc,
 * buf_free, read_jpeg, decode_jpeg, copy_frame, blend_frame, encode_to and
 * write_output -- and the state 2/5 body calls them.
 * They preserve r4-r11 (the caller's slot and frame base) and never touch the
 * state machine; the Phase B2 task path calls the same routines.
 *
 * The entry claims all three sites from the loader (SL_EXCL, stock words for
 * power-off write-back), then checks the stock sites, copies the body into this
 * same loaded block's BSS at block + align8(file_len) + HOOK_BSS_OFF, patches all
 * three sites to body + body offset, and provides "MHF2".  There is no cave_alloc
 * and no second .BIN: the loader's cached block is the body's backing store, and
 * the C struct me_state occupies the first HOOK_BSS_OFF bytes of that BSS.
 */
.syntax unified
.arm
.text

.equ SITE_COUNT, 0xC037D8F0
.equ SITE_MERGE, 0xC0427854
.equ SITE_FOPEN, 0xC0365FB0
.equ SLOT_OFF,   0x2000
.equ HOOK_BSS_OFF, 0x1000
.equ SLOT_WORDS, 0x80
.equ SLOT_BYTES, 0x200
.equ MAGIC,      0x3246484D
.equ PROVIDE_ID, 0x3246484D
.equ SL_EXCL,    2               @ svc->claim kind: exclusive site claim

.equ S_COUNT,   0x04
.equ S_MERGE,   0x08
.equ S_STATE,   0x0C
.equ S_FRAMES,  0x10
.equ S_BLEND,   0x14
.equ S_ACC,     0x18
.equ S_SRC,     0x1C
.equ S_OUT,     0x20
.equ S_OUTSIZE, 0x24
.equ S_ENCS,    0x28
.equ S_HANDLE,  0x2C
.equ S_MARK,    0x30
.equ S_FILENO,  0x34
.equ S_LASTDEST, 0x38
.equ S_RING_COUNT, 0x3C
.equ S_RING_HEAD,  0x40
.equ S_RING,    0x44
.equ S_SEL_SEQ, 0x64
.equ S_SEL_NUM, 0x68
.equ S_SEL_VALID, 0x6C
.equ S_SEL_COUNT, 0x70
.equ S_SEL_FP,  0x74
.equ S_PB_PTR,  0x88
.equ S_CUR_FP,  0x8C
.equ S_CUR_IDX, 0x90
.equ S_NEXT_IDX, 0x94
.equ S_JUMPING, 0x98
.equ S_TARGET_FP, 0x9C
.equ S_RETRIES, 0xA0
.equ S_LAST_FP, 0xA4
.equ S_ENTRY_DONE, 0xA8
.equ S_CONSUMED, 0xAC
/* Phase 0 UI anchors: the progress variable's resident name (published by the
 * C but no longer read by the task), the completion-text buffer, and the parked
 * task id.  slot_zero_request() in the C preserves them. */
.equ S_PROG_NAME, 0xB0
.equ S_TEXT_PTR, 0xB4
.equ S_TASK,     0xB8
.equ S_MSG,     0xBC

/* Merge-task fields: buffer pairs, stage/frame/error/progress/heartbeat. */
.equ S_T_STAGE,  0x178
.equ S_T_FRAME,  0x17C
.equ S_T_ERR,    0x180
.equ S_T_WORK,   0x184
.equ S_T_WORKH,  0x188
.equ S_T_ACC,    0x18C
.equ S_T_ACCH,   0x190
.equ S_T_JPEG,   0x194
.equ S_T_JPEGH,  0x198
.equ S_T_HB,     0x19C
.equ S_T_PROG,   0x1A0

/* Capture identity and merge I/O paths published by the C into this slot:
 *   +0x1A4 name[4][8]   newest-four 8-char stems (exact capture names)
 *   +0x1C4 folder[4]    u16 <nnn> of each capture's camera folder
 *   +0x1CC sel path[4]  C-owned full source paths, same order as S_SEL_FP
 *   +0x1DC out path     C-owned full output path; four digits at 19..22
 * 0x1E0..0x1FF stays free.  The names and folders are contiguous (0x1A4..
 * 0x1CB, ten words) so the lazy DONE->ARMED re-arm clears them with one loop. */
.equ S_NAME,     0x1A4
.equ S_FOLDER,   0x1C4
.equ S_SEL_PATH, 0x1CC
.equ S_OUT_PATH, 0x1DC

/* The C's struct me_state is slot-0x3000 (0x1000 bytes): slot = body+0x2000
 * and the state = body-0x1000.  The C owns every path pointer the hook reads,
 * and these bounds prove a published pointer belongs to that window. */
.equ C_STATE_BACK, 0x3000
.equ C_STATE_SIZE, 0x1000

.equ F_ALLOC,   0xC001CF78
.equ F_GET,     0xC001D038
.equ F_FREE,    0xC001D2B8
.equ F_MGR,     0xC0423C48
.equ F_OBJ,     0xC0423E08
.equ F_NEWCOMP, 0xC0424128
.equ F_DESC50,  0xC0380FB0
.equ F_SIZE,    0xC0424180
.equ F_CORE1,   0xC042E920
.equ F_CORE2,   0xC042EC90
.equ F_FLUSH,   0xC000EABC
.equ F_CTOR,    0xC0365E90
.equ F_OPEN,    0xC0365FB0
.equ F_WRITE,   0xC03660E8
.equ F_CLOSE,   0xC0366020
.equ F_DTOR,    0xC0365ED0
/* JPEG read path (sdp2_probe.S): file manager -> volume, the file object,
 * its size/read, and the Sigpro construct/decode pair.  F_FSIZE is the file
 * size (0xC0366680), distinct from the encoder's F_SIZE (0xC0424180). */
.equ F_FILE_MGR, 0xC0444658
.equ F_VOLUME,   0xC0444698
.equ F_FSIZE,    0xC0366680
.equ F_READ,     0xC0366060
.equ F_POOL,     0xC0426828
.equ F_DCOMP,    0xC0425F60
.equ F_DECODE,   0xC042EC18
.equ POOL_GLOB,  0xC2F21240
/* Sigpro release: the scalar deleting destructor stock decode_jpeg calls on the
 * previous frame's object.  F_SIGDTOR(obj, 3) runs the class destructor and
 * returns the 0x50 block to OpNew pool 0xC2F21240[+0x10].  (Calling the
 * destructor 0xC042EBD8(obj, 1) instead routes to the generic heap free, not
 * the pool; 0xC042EF30 is a different class.) */
.equ F_SIGDTOR,  0xC0426B00

/* Parked merge task: the pair the C publishes at 0xB8 (the resident task id). */
.equ F_DLY_TSK, 0xC03705D8       @ tk_dly_tsk(ms)

.equ TT_BADREQ,  0
.equ TT_OPEN,    12
.equ TT_DECODE,  29
.equ TT_BLEND,   43
.equ TT_ENCODE,  56
.equ TT_WRITE,   70
.equ TT_ALLOC,   83
.equ TT_MERGED,  96
.equ TT_BADSIZE, 103

.equ ASIZE,     49021376
/* Largest still JPEG read for the task path.  The camera's 6064x4042 frames
 * run up to ~14.8 MB; 24 MiB leaves headroom for the read buffer. */
.equ JPEGMAX,   0x1800000
#ifndef SIZE
#define SIZE       48000000
#endif
#ifndef COPYBLK
#define COPYBLK    0x16E360
#endif
#ifndef WORDCNT
#define WORDCNT    0xB71B00
#endif
.equ OUTBUF,    0x52E01000
.equ ENCW,      6000
.equ ENCH,      4000
.equ FILE_TRIES, 1000           @ output-number attempts before merge_error

.macro LDA reg, value
    movw    \reg, #:lower16:\value
    movt    \reg, #:upper16:\value
.endm

/* Slot base for a body function: \reg = body_start + SLOT_OFF.  \anchor is a
 * label right after the adr, so ADR only has to reach the next instruction.  At
 * SLOT_OFF 0x2000 a bare `add reg, reg, #(SLOT_OFF - func_off)` would need a
 * rotated immediate the ADD encoding does not have. */
.macro SLOT_BASE reg, anchor, tmp
    adr     \reg, \anchor
\anchor:
    LDA     \tmp, SLOT_OFF - (\anchor - body_start)
    add     \reg, \reg, \tmp
.endm

/* --------------------------------------------------------------- entry */
/* Combined-file install entry (ARM, at combined offset 0x4000).  The C
 * sup_entry calls this before any MHF2 lookup.  The hook body source is
 * resident in this FSB4 file; it is copied into this same loaded block's BSS,
 * at block + align8(file_len) + HOOK_BSS_OFF, and the 0x200-byte slot follows
 * at body + SLOT_OFF.  No cave_alloc and no second .BIN: the loader's cached
 * block is the backing store, so the body and slot live exactly as long as the
 * sup does.  Expecting the body inside this block's own BSS (rather than the
 * loader cave) also makes the warm path self-consistent: a block loaded at a
 * new address simply gets its own body.  The entry:
 *   - computes the expected body for THIS block from its file_len;
 *   - claims all three sites (svc->claim, SL_EXCL, the stock word pair) BEFORE
 *     any veneer is written.  The loader journals the stock for power-off and
 *     repairs a stale veneer to stock; a refused claim aborts the install;
 *   - cold: validates the stock sites, copies body_start..body_end to the body;
 *   - warm: if count already points at this block's body and the slot magic is
 *     ours, reuse it; otherwise copy and repatch (never dereference a foreign
 *     site target);
 *   - zeroes the body's slot, writes MHF2;
 *   - patches count/merge/fopen to body+offset with 0xE51FF004;
 *   - flushes the I-cache;
 *   - provides MHF2 -> body and returns the body pointer.
 * Returns 0 without patching if a stock site is neither stock nor ours. */
.global hook_install
hook_install:
    push    {r4-r11, lr}
    mov     r6, r1                  @ svc
    mov     r11, r0                 @ block (kept across the body copy)

    @ expected body for this block: block + align8(file_len) + HOOK_BSS_OFF
    ldr     r7, [r11, #8]           @ file_len
    add     r7, r7, #7
    bic     r7, r7, #7              @ align8(file_len)
    LDA     r3, HOOK_BSS_OFF
    add     r7, r7, r3
    add     r7, r11, r7             @ r7 = expected body (never a cave)

    @ Claim all three sites BEFORE any veneer is written.  The loader journals
    @ the stock words and restores them at power-off; claiming after the patch
    @ would make that write-back put stock over the veneer.  Claiming first also
    @ repairs a stale veneer from an earlier boot to stock before we repatch.
    @ r6/r7/r11 stay live; claim clobbers r0-r3/r12 only (r4-r11 are callee-saved).
    mov     r0, r6                  @ svc
    LDA     r1, SITE_COUNT
    mov     r2, #8                  @ two stock words per site
    adr     r3, stock_count
    mov     r12, #SL_EXCL
    sub     sp, sp, #12             @ 5th arg at [sp], keeps sp 8-byte aligned
    str     r12, [sp]
    ldr     r12, [r6, #8]           @ svc->claim
    blx     r12
    add     sp, sp, #12
    cmp     r0, #0
    bne     install_fail

    mov     r0, r6
    LDA     r1, SITE_MERGE
    mov     r2, #8
    adr     r3, stock_merge
    mov     r12, #SL_EXCL
    sub     sp, sp, #12
    str     r12, [sp]
    ldr     r12, [r6, #8]
    blx     r12
    add     sp, sp, #12
    cmp     r0, #0
    bne     install_fail

    mov     r0, r6
    LDA     r1, SITE_FOPEN
    mov     r2, #8
    adr     r3, stock_fopen
    mov     r12, #SL_EXCL
    sub     sp, sp, #12
    str     r12, [sp]
    ldr     r12, [r6, #8]
    blx     r12
    add     sp, sp, #12
    cmp     r0, #0
    bne     install_fail

    @ cold or warm?
    LDA     r4, SITE_COUNT
    ldr     r5, [r4]
    LDA     r8, 0xE51FF004
    cmp     r5, r8
    bne     try_cold

    @ already patched: accept only if count points at THIS block's body and its
    @ slot magic is ours.  Compare, never dereference the site target.
    ldr     r5, [r4, #4]
    LDA     r8, COUNT_OFF
    add     r8, r7, r8
    cmp     r5, r8
    bne     install_new             @ patched to another body: recopy to ours
    LDA     r8, SLOT_OFF
    add     r8, r7, r8
    ldr     r5, [r8]                @ slot magic at OUR body
    LDA     r8, MAGIC
    cmp     r5, r8
    beq     warm_install
    b       install_new             @ body present but slot wrong: recopy

try_cold:
    @ stock count prologue
    ldr     r5, [r4]
    LDA     r8, 0xE92D4170
    cmp     r5, r8
    bne     install_fail
    ldr     r5, [r4, #4]
    LDA     r8, 0xE24DD010
    cmp     r5, r8
    bne     install_fail
    @ stock merge prologue
    LDA     r4, SITE_MERGE
    ldr     r5, [r4]
    LDA     r8, 0xE59D1044
    cmp     r5, r8
    bne     install_fail
    ldr     r5, [r4, #4]
    LDA     r8, 0xE3510000
    cmp     r5, r8
    bne     install_fail
    @ stock file-open prologue
    LDA     r4, SITE_FOPEN
    ldr     r5, [r4]
    LDA     r8, 0xE92D4070
    cmp     r5, r8
    bne     install_fail
    ldr     r5, [r4, #4]
    LDA     r8, 0xE1A04000
    cmp     r5, r8
    bne     install_fail
    ldr     r5, [r4, #8]
    LDA     r8, 0xE1A05001
    cmp     r5, r8
    bne     install_fail
    ldr     r5, [r4, #12]
    LDA     r8, 0xE1A06002
    cmp     r5, r8
    bne     install_fail
    b       install_new

install_new:
    @ copy the body source from this file into this block's BSS
    adr     r8, body_start
    mov     r9, r7
    LDA     r10, BODY_SIZE
copy:
    ldr     r5, [r8], #4
    str     r5, [r9], #4
    subs    r10, r10, #4
    bne     copy
    b       warm_install            @ shared slot/patch/provide path

warm_install:
    @ zero the body's slot and write the warm signature
    LDA     r4, SLOT_OFF
    add     r4, r7, r4
    mov     r5, #0
    mov     r3, r4
    mov     r9, #SLOT_WORDS
zero_slot:
    str     r5, [r3], #4
    subs    r9, r9, #1
    bne     zero_slot
    LDA     r5, MAGIC
    str     r5, [r4]

    @ patch all three sites to body+offset with IRQ/FIQ masked
    mrs     r8, cpsr
    orr     r9, r8, #0xC0
    msr     cpsr_c, r9

    LDA     r4, SITE_COUNT
    LDA     r5, 0xE51FF004
    LDA     r3, COUNT_OFF
    add     r3, r7, r3
    str     r3, [r4, #4]
    str     r5, [r4]

    LDA     r4, SITE_MERGE
    LDA     r3, MERGE_OFF
    add     r3, r7, r3
    str     r3, [r4, #4]
    str     r5, [r4]

    LDA     r4, SITE_FOPEN
    LDA     r3, FOPEN_OFF
    add     r3, r7, r3
    str     r3, [r4, #4]
    str     r5, [r4]

    msr     cpsr_c, r8
    LDA     r12, F_FLUSH
    blx     r12

    @ publish MHF2 -> body and return the body pointer
    mov     r0, r6
    LDA     r1, PROVIDE_ID
    mov     r2, r7
    ldr     r12, [r6, #56]
    blx     r12
    mov     r0, r7
    pop     {r4-r11, pc}

install_fail:
    mov     r0, #0
    pop     {r4-r11, pc}

/* Stock words for svc->claim, two per site (len 8).  The loader journals these
 * for power-off write-back, so they must be the exact stock prologues the entry
 * validates above.  They live in the install entry (not the copied body). */
.balign 8
stock_count:
    .word   0xE92D4170, 0xE24DD010
stock_merge:
    .word   0xE59D1044, 0xE3510000
stock_fopen:
    .word   0xE92D4070, 0xE1A04000

/* ------------------------------------------------------------- task body */
/* The C creates this task at body_start (T_CTSK task = body pointer) and parks
 * it here.  It polls the slot; a state-6 request is claimed as 7 and handed to
 * task_run (the merge engine below), then it sleeps 1000 ms. */
.align 4
body_start:
task_entry:
    bl      task_poll
    LDA     r12, F_DLY_TSK
    mov     r0, #1000
    blx     r12
    b       task_entry

task_poll:
    mov     r6, lr                  @ task_run's bl clobbers lr
    SLOT_BASE r4, task_anchor, r3
    ldr     r5, [r4, #S_STATE]
    cmp     r5, #6
    bne     tp_return
    mov     r5, #7
    str     r5, [r4, #S_STATE]
    dmb     sy
    ldr     r5, [r4, #S_STATE]
    cmp     r5, #7
    bne     tp_return               @ another writer moved the state: abort
    bl      task_run
tp_return:
    bx      r6

task_run:
    push    {r4-r11, lr}
    sub     sp, sp, #4
    SLOT_BASE r4, task_run_anchor, r3

    @ fresh request: stage 1, no error, no progress
    mov     r0, #1
    str     r0, [r4, #S_T_STAGE]
    mov     r0, #0
    str     r0, [r4, #S_T_ERR]
    str     r0, [r4, #S_T_PROG]

    @ 2..4 selected frames, every exact source path inside the C state window.
    @ A zero numeric S_SEL_FP tail is valid (name tail 0000), so the numeric
    @ selection array is not part of this gate any more.
    ldr     r5, [r4, #S_SEL_COUNT]
    cmp     r5, #2
    blo     task_bad
    cmp     r5, #4
    bhi     task_bad
    mov     r6, #0
tr_validate:
    cmp     r6, r5
    bge     tr_valid
    add     r1, r4, #S_SEL_PATH
    ldr     r1, [r1, r6, lsl #2]
    mov     r0, r4
    bl      path_valid
    cmp     r0, #0
    beq     task_bad
    add     r6, r6, #1
    b       tr_validate
tr_valid:

    @ buffers, large to small: work and acc from the type-9 pool, the JPEG
    @ source from the file-buffer class (0xB) with 24 MiB of headroom
    mov     r0, #9
    LDA     r1, 0x5000000
    bl      buf_alloc
    str     r0, [r4, #S_T_WORKH]
    str     r1, [r4, #S_T_WORK]
    cmp     r0, #0
    beq     task_alloc_fail
    cmp     r1, #0
    beq     task_alloc_fail
    mov     r7, r1                  @ work

    mov     r0, #9
    LDA     r1, ASIZE
    bl      buf_alloc
    str     r0, [r4, #S_T_ACCH]
    str     r1, [r4, #S_T_ACC]
    cmp     r0, #0
    beq     task_alloc_fail
    cmp     r1, #0
    beq     task_alloc_fail
    mov     r8, r1                  @ acc

    mov     r0, #0xB
    LDA     r1, JPEGMAX
    bl      buf_alloc
    str     r0, [r4, #S_T_JPEGH]
    str     r1, [r4, #S_T_JPEG]
    cmp     r0, #0
    beq     task_alloc_fail
    cmp     r1, #0
    beq     task_alloc_fail
    mov     r9, r1                  @ jpeg source

    @ one decode per selected frame, in selection order
    mov     r6, #0
tr_frame_loop:
    cmp     r6, r5
    bge     tr_encode
    str     r6, [r4, #S_T_FRAME]
    str     r6, [r4, #S_T_HB]

    @ stage 2: exact source path -> read
    mov     r0, #2
    str     r0, [r4, #S_T_STAGE]
    add     r1, r4, #S_SEL_PATH
    ldr     r1, [r1, r6, lsl #2]
    mov     r0, r4
    bl      path_valid
    cmp     r0, #0
    beq     task_bad
    mov     r1, r9
    LDA     r2, JPEGMAX
    bl      read_jpeg
    cmp     r0, #0
    beq     task_read_fail
    cmn     r0, #1
    beq     task_big_fail

    @ stage 3: hardware decode into the work frame
    mov     r0, #3
    str     r0, [r4, #S_T_STAGE]
    mov     r0, r9
    mov     r1, r7
    bl      decode_jpeg
    cmp     r0, #0
    beq     task_decode_fail

    @ stage 4: frame 0 copies, the rest blend in selection order
    mov     r0, #4
    str     r0, [r4, #S_T_STAGE]
    cmp     r6, #0
    bne     tr_blend
    mov     r0, r7
    mov     r1, r8
    bl      copy_frame
    b       tr_count
tr_blend:
    ldr     r0, [r4, #S_BLEND]
    mov     r1, r6                  @ k: the average divisor is k+1
    mov     r2, r7
    mov     r3, r8
    bl      blend_frame
    cmp     r0, #0
    beq     task_blend_fail
tr_count:
    ldr     r0, [r4, #S_MERGE]
    add     r0, r0, #1
    str     r0, [r4, #S_MERGE]

    @ progress = prog_tab[prog_base[N-2] + k]
    adr     r2, tr_pb_a
tr_pb_a:
    LDA     r3, prog_base - tr_pb_a
    add     r2, r2, r3
    sub     r0, r5, #2
    ldr     r0, [r2, r0, lsl #2]
    add     r0, r0, r6
    adr     r2, tr_pt_a
tr_pt_a:
    LDA     r3, prog_tab - tr_pt_a
    add     r2, r2, r3
    ldrb    r0, [r2, r0]
    str     r0, [r4, #S_T_PROG]

    add     r6, r6, #1
    b       tr_frame_loop

tr_encode:
    @ stage 5: encode the accumulator into the work buffer
    mov     r0, #5
    str     r0, [r4, #S_T_STAGE]
    mov     r0, #0
    str     r0, [r4, #S_OUTSIZE]    @ so a chain failure is not read as a size
    mov     r0, r8
    mov     r1, r7
    bl      encode_to
    cmp     r0, #0
    beq     task_encode_fail
    mov     r0, #95
    str     r0, [r4, #S_T_PROG]

    @ stage 6: write the work buffer
    mov     r0, #6
    str     r0, [r4, #S_T_STAGE]
    mov     r0, r7
    ldr     r1, [r4, #S_OUTSIZE]
    bl      write_output
    cmp     r0, #0
    beq     task_write_fail
    mov     r0, #100
    str     r0, [r4, #S_T_PROG]

    @ success: free acc, work, jpeg; stage 7; "Merged"; state 3
    mov     r0, r4
    bl      task_free_all
    mov     r0, #7
    str     r0, [r4, #S_T_STAGE]
    mov     r0, #TT_MERGED
    bl      task_text
    dmb     sy
    mov     r0, #3
    str     r0, [r4, #S_STATE]
    dmb     sy
    b       task_return

task_bad:
    mov     r0, r4
    mov     r1, #1
    mov     r2, #TT_BADREQ
    bl      task_fail
    b       task_return
task_alloc_fail:
    mov     r0, r4
    mov     r1, #3
    mov     r2, #TT_ALLOC
    bl      task_fail
    b       task_return
task_read_fail:
    mov     r0, r4
    mov     r1, #4
    mov     r2, #TT_OPEN
    bl      task_fail
    b       task_return
task_big_fail:
    mov     r0, r4
    mov     r1, #5
    mov     r2, #TT_BADSIZE
    bl      task_fail
    b       task_return
task_decode_fail:
    mov     r0, r4
    mov     r1, #8
    mov     r2, #TT_DECODE
    bl      task_fail
    b       task_return
task_blend_fail:
    mov     r0, r4
    mov     r1, #8
    mov     r2, #TT_BLEND
    bl      task_fail
    b       task_return
task_encode_fail:
    mov     r1, #9
    ldr     r0, [r4, #S_OUTSIZE]
    cmp     r0, #0
    beq     te_err
    LDA     r2, SIZE
    cmp     r0, r2
    bls     te_err                  @ 0 < size <= SIZE is the chain's 9
    mov     r1, #10                 @ the encoder's own size rejection
te_err:
    mov     r0, r4
    mov     r2, #TT_ENCODE
    bl      task_fail
    b       task_return
task_write_fail:
    mov     r0, r4
    mov     r1, #11
    mov     r2, #TT_WRITE
    bl      task_fail
    b       task_return

task_return:
    add     sp, sp, #4
    pop     {r4-r11, lr}
    bx      lr


/* ------------------------------------------------------------- count body */
.align 4
count_start:
    stmdb   sp!, {r0-r12, lr}
    mov     r11, r1                 @ job
    cmp     r11, #0
    beq     count_resume
    ldr     r12, [r11, #0x10]       @ sensor width: 6064
    LDA     r3, 6064
    cmp     r12, r3
    bne     count_resume
    ldr     r12, [r11, #0x14]       @ sensor height: 4042
    LDA     r3, 4042
    cmp     r12, r3
    bne     count_resume
    ldr     r12, [r11, #0x138]      @ file object present
    cmp     r12, #0
    beq     count_resume

    adr     r4, count_anchor
count_anchor:
    LDA     r3, SLOT_OFF - (count_anchor - body_start)
    add     r4, r4, r3
    ldr     r12, [r4]
    LDA     r3, MAGIC
    cmp     r12, r3
    bne     count_resume
    ldr     r12, [r4, #S_STATE]
    cmp     r12, #1                 @ armed: record this save
    beq     count_go
    cmp     r12, #3
    bne     count_resume            @ idle/merging/error/wait/task: not a save

    @ DONE + first save: lazily start a fresh capture sequence.  Claim 3 -> 1
    @ atomically; a concurrent Merge/Reset wins and this save is simply
    @ uncounted (the next save retries).  The A32 assembler takes LDREX/STREX
    @ base-only, so r3 carries slot+S_STATE.
    add     r3, r4, #S_STATE
count_claim:
    ldrex   r12, [r3]
    cmp     r12, #3
    bne     count_resume
    mov     r12, #1
    strex   r0, r12, [r3]
    cmp     r0, #0
    bne     count_resume
    dmb     sy
    mov     r0, #0
    str     r0, [r4, #S_COUNT]
    add     r3, r4, #S_RING_COUNT
    mov     r5, #10                 @ count, head, ring[8]
count_rearm_zero:
    str     r0, [r3], #4
    subs    r5, r5, #1
    bne     count_rearm_zero
    add     r3, r4, #S_NAME         @ names[4] + folders[4]: 10 contiguous words
    mov     r5, #10
count_rearm_names:
    str     r0, [r3], #4
    subs    r5, r5, #1
    bne     count_rearm_names
count_go:
    ldr     r12, [r4, #S_COUNT]
    add     r12, r12, #1
    str     r12, [r4, #S_COUNT]
    str     r11, [r4, #S_MARK]      @ last-save marker (job)

    @ ring of capture numbers for the page-3 selection list.  The count hook
    @ only knows that a capture happened; the file-open hook below fills the
    @ actual number and the exact 8-char name/folder for this capture.
    sub     r5, r12, #1
    and     r5, r5, #7
    add     r3, r4, #S_RING
    mov     r0, #0
    str     r0, [r3, r5, lsl #2]
    @ clear this capture's name/folder so a rejected or missing open cannot
    @ inherit the record of the capture that held this index four shots ago
    sub     r5, r12, #1
    and     r5, r5, #3
    add     r3, r4, #S_NAME
    add     r3, r3, r5, lsl #3
    str     r0, [r3]
    str     r0, [r3, #4]
    add     r3, r4, #S_FOLDER
    add     r3, r3, r5, lsl #1
    strh    r0, [r3]
    cmp     r12, #8
    movhi   r12, #8
    str     r12, [r4, #S_RING_COUNT]
    ldr     r12, [r4, #S_COUNT]
    and     r12, r12, #7
    str     r12, [r4, #S_RING_HEAD]

count_resume:
    ldmia   sp!, {r0-r12, lr}
    push    {r4, r5, r6, r8, lr}
    sub     sp, sp, #16
    LDA     r12, SITE_COUNT + 8
    bx      r12
count_end:

/* ------------------------------------------------------------- merge body */
.align 4
merge_start:
    stmdb   sp!, {r0-r12, lr}
    mov     r11, sp
    sub     sp, sp, #0xE0

    adr     r4, merge_anchor
merge_anchor:
    LDA     r3, SLOT_OFF - (merge_anchor - body_start)
    add     r4, r4, r3
    mov     r10, #0                 @ r10 = 1: playback-entry transform
    ldr     r5, [r4, #S_STATE]
    cmp     r5, #2
    beq     merge_proceed
    cmp     r5, #5
    bne     not_merging
    mov     r10, #1
    b       merge_proceed

not_merging:
    @ not merging: free an accumulator left by an aborted merge / Reset.  States
    @ 6/7 belong to the parked task, which owns the handle/acc pair.
    cmp     r5, #6
    beq     merge_resume
    cmp     r5, #7
    beq     merge_resume
    mov     r0, r4
    mov     r1, #S_HANDLE
    mov     r2, #S_ACC
    bl      buf_free
    b       merge_resume

merge_proceed:
    @ filter: 6000x4000 -> 2048x1364
    add     r6, r11, #0x48
    ldr     r7, [r6, #0x08]; LDA r0, 6000; cmp r7, r0; bne merge_resume
    ldr     r7, [r6, #0x0C]; LDA r0, 4000; cmp r7, r0; bne merge_resume
    ldr     r7, [r6, #0x10]; LDA r0, 6000; cmp r7, r0; bne merge_resume
    ldr     r7, [r6, #0x14]; LDA r0, 4000; cmp r7, r0; bne merge_resume
    ldr     r7, [r6, #0x20]; LDA r0, 2048; cmp r7, r0; bne merge_resume
    ldr     r7, [r6, #0x24]; LDA r0, 1364; cmp r7, r0; bne merge_resume

    @ source: desc[0x00] is an encoded address, src = 0x40000000 + (field << 2)
    ldr     r7, [r6, #0x00]
    LDA     r8, 0x40000000
    add     r8, r8, r7, lsl #2
    str     r8, [r4, #S_SRC]
    LDA     r0, 0x50000000
    cmp     r8, r0
    blo     merge_error
    LDA     r0, SIZE
    adds    r9, r8, r0
    bcs     merge_error             @ src + SIZE must not wrap
    LDA     r0, 0x57000000
    cmp     r9, r0
    bhi     merge_error

    @ dedupe: decode dest = desc[0x04] (0x40000000 + field<<2).  A repeated
    @ transform for the same image must not blend twice.
    ldr     r7, [r6, #0x04]
    LDA     r8, 0x40000000
    add     r8, r8, r7, lsl #2
    ldr     r9, [r4, #S_LASTDEST]
    cmp     r8, r9
    beq     merge_resume
    str     r8, [r4, #S_LASTDEST]

    @ selection guard: 2..4 frames (all blends), every fp known
    ldr     r7, [r4, #S_SEL_COUNT]
    cmp     r7, #2
    blo     merge_error
    cmp     r7, #4
    bhi     merge_error
guard_pb:
    @ S_PB_PTR is unused by the hook now (the sup writes 0); only the fp set
    @ matters here.
    add     r8, r4, #S_SEL_FP
    mov     r9, #0
guard_loop:
    cmp     r9, r7
    bge     guard_ok
    ldr     r12, [r8, r9, lsl #2]
    cmp     r12, #0
    beq     merge_error
    @ duplicates cannot be jumped between (delta would be zero)
    mov     r6, #0
dup_loop:
    cmp     r6, r9
    bge     guard_next
    ldr     r5, [r8, r6, lsl #2]
    cmp     r5, r12
    beq     merge_error
    add     r6, r6, #1
    b       dup_loop
guard_next:
    add     r9, r9, #1
    b       guard_loop

guard_ok:
    cmp     r10, #1
    beq     entry_handler
    b       steady_handler

/* ------------------------------------------------ entry transform (state 5) */
entry_handler:
    mov     r5, #2
    str     r5, [r4, #S_STATE]
    mov     r5, #1
    str     r5, [r4, #S_ENTRY_DONE]
    mov     r5, #0
    str     r5, [r4, #S_MERGE]
    str     r5, [r4, #S_CONSUMED]
    str     r5, [r4, #S_RETRIES]
    str     r5, [r4, #S_JUMPING]
    str     r5, [r4, #S_LASTDEST]   @ entry decode dest may be re-seen

    @ The playback entry image is the last shot; take it from the ring.
    ldr     r6, [r4, #S_COUNT]
    sub     r6, r6, #1
    and     r6, r6, #7
    add     r7, r4, #S_RING
    ldr     r5, [r7, r6, lsl #2]
    cmp     r5, #0
    beq     merge_error
    str     r5, [r4, #S_CUR_FP]
    str     r5, [r4, #S_LAST_FP]

    ldr     r6, [r4, #S_SEL_FP]
    cmp     r6, r5
    bne     entry_jump

    @ entry is selection[0]: blend it as frame 0
    mov     r7, #1
    str     r7, [r4, #S_CONSUMED]
    mov     r7, #0
    str     r7, [r4, #S_CUR_IDX]
    b       alloc_frame0

entry_jump:
    @ entry is not the first selected: skip it and jump to selection[0]
    mov     r7, #0
    str     r7, [r4, #S_NEXT_IDX]
    b       post_jump

/* ------------------------------------------------- steady transform (state 2) */
steady_handler:
    @ The play manager's relative jump is exact: this decode is the pending
    @ target.  Trust it; there is no PB read.
    ldr     r5, [r4, #S_TARGET_FP]
    str     r5, [r4, #S_CUR_FP]
    str     r5, [r4, #S_LAST_FP]
    mov     r7, #0
    str     r7, [r4, #S_JUMPING]

    ldr     r7, [r4, #S_SEL_COUNT]
    add     r8, r4, #S_SEL_FP
    mov     r6, #0
ss_loop:
    cmp     r6, r7
    bge     next_target
    ldr     r9, [r8, r6, lsl #2]
    cmp     r9, r5
    beq     ss_found
    add     r6, r6, #1
    b       ss_loop
ss_found:
    mov     r8, #1
    lsl     r8, r8, r6
    ldr     r9, [r4, #S_CONSUMED]
    tst     r9, r8
    bne     next_target           @ already blended (duplicate decode)
    str     r6, [r4, #S_CUR_IDX]
    orr     r9, r9, r8
    str     r9, [r4, #S_CONSUMED]
    ldr     r7, [r4, #S_MERGE]
    cmp     r7, #0
    beq     alloc_frame0
    b       have_acc_blend

/* --------------------------------------------------------- blend / encode */
alloc_frame0:
    bl      alloc_acc
    cmp     r0, #0
    beq     merge_error
    ldr     r0, [r4, #S_SRC]
    ldr     r1, [r4, #S_ACC]
    bl      copy_frame
    mov     r5, #1
    str     r5, [r4, #S_MERGE]
    b       after_blend

have_acc_blend:
    bl      alloc_acc
    cmp     r0, #0
    beq     merge_error
    ldr     r0, [r4, #S_BLEND]
    ldr     r1, [r4, #S_MERGE]      @ k: the average divisor is k+1
    ldr     r2, [r4, #S_SRC]
    ldr     r3, [r4, #S_ACC]
    bl      blend_frame
    cmp     r0, #0
    beq     merge_error
    ldr     r5, [r4, #S_MERGE]
    add     r5, r5, #1
    str     r5, [r4, #S_MERGE]
    b       after_blend

/* The 48 MB accumulator is allocated on first use.  r4 is the slot; returns 1
 * with S_HANDLE/S_ACC live, or 0 after storing whatever the calls returned (the
 * error path frees a live handle).  The 0x57000000..0x5F900000 window and the
 * two sentinel words prove the pointer before the blend loops trust it. */
alloc_acc:
    push    {r4-r10, lr}
    ldr     r7, [r4, #S_ACC]
    cmp     r7, #0
    bne     aa_ok

    mov     r0, #9
    LDA     r1, ASIZE
    bl      buf_alloc
    str     r0, [r4, #S_HANDLE]
    str     r1, [r4, #S_ACC]
    cmp     r0, #0
    beq     aa_fail
    cmp     r1, #0
    beq     aa_fail
    mov     r7, r1
    LDA     r9, 0x57000000
    cmp     r7, r9
    blo     aa_fail
    LDA     r9, ASIZE
    adds    r9, r7, r9
    bcs     aa_fail                 @ acc + ASIZE must not wrap
    LDA     r12, 0x5F900000
    cmp     r9, r12
    bhi     aa_fail
    LDA     r9, 0x5A5A0001
    str     r9, [r7]
    ldr     r10, [r7]
    cmp     r10, r9
    bne     aa_fail
    LDA     r9, SIZE - 4
    add     r9, r7, r9
    LDA     r0, 0x5A5A0002
    str     r0, [r9]
    ldr     r10, [r9]
    cmp     r10, r0
    bne     aa_fail
aa_ok:
    mov     r0, #1
    b       aa_out
aa_fail:
    mov     r0, #0
aa_out:
    pop     {r4-r10, lr}
    bx      lr

after_blend:
    ldr     r9, [r4, #S_SEL_COUNT]
    cmp     r5, r9
    blt     next_target

encode:
    @ The encoder and the writer are the shared routines the task path will use
    @ too: encode_to(acc, OUTBUF) publishes S_OUT/S_OUTSIZE/S_ENCS, write_output
    @ publishes S_FILENO and owns the FP-name retry.
    ldr     r0, [r4, #S_ACC]
    LDA     r1, OUTBUF
    bl      encode_to
    cmp     r0, #0
    beq     merge_error
    ldr     r0, [r4, #S_OUT]
    ldr     r1, [r4, #S_OUTSIZE]
    bl      write_output
    cmp     r0, #0
    beq     merge_error

    @ free the 49 MB accumulator so the playback task keeps its memory
    mov     r0, r4
    mov     r1, #S_HANDLE
    mov     r2, #S_ACC
    bl      buf_free
    mov     r5, #3                  @ done
    str     r5, [r4, #S_STATE]
    b       merge_resume

next_target:
    @ first selection index not blended yet; jump playback to it
    ldr     r7, [r4, #S_SEL_COUNT]
    ldr     r9, [r4, #S_CONSUMED]
    add     r8, r4, #S_SEL_FP
    mov     r6, #0
nt_loop:
    cmp     r6, r7
    bge     merge_error           @ every selected frame is consumed
    mov     r5, #1
    lsl     r5, r5, r6
    tst     r9, r5
    beq     nt_found
    add     r6, r6, #1
    b       nt_loop
nt_found:
    str     r6, [r4, #S_NEXT_IDX]
    ldr     r6, [r8, r6, lsl #2]
    b       post_jump

post_jump:
    @ word6 is the signed target-cur delta; op 3 for next, 4 for prev
    mov     r8, r6
    ldr     r5, [r4, #S_CUR_FP]
    subs    r6, r8, r5
    beq     merge_error           @ duplicate/zero selection cannot move
    LDA     r7, 0x27
    str     r7, [r4, #S_MSG]
    mov     r7, #1
    str     r7, [r4, #(S_MSG + 4)]
    mov     r7, #3
    cmp     r6, #0
    bgt     pj_dir
    mov     r7, #4
pj_dir:
    str     r7, [r4, #(S_MSG + 16)]
    str     r6, [r4, #(S_MSG + 24)]
    str     r8, [r4, #S_TARGET_FP]
    mov     r7, #1
    str     r7, [r4, #S_JUMPING]
    LDA     r0, 0xC358E2C0
    add     r1, r4, #S_MSG
    LDA     r12, 0xC03A0798
    blx     r12
    b       merge_resume

merge_error:
    @ free any accumulator before reporting the error
    mov     r0, r4
    mov     r1, #S_HANDLE
    mov     r2, #S_ACC
    bl      buf_free
    mov     r5, #4                  @ error
    str     r5, [r4, #S_STATE]

merge_resume:
    add     sp, sp, #0xE0
    ldmia   sp!, {r0-r12, lr}
    ldr     r1, [sp, #0x44]
    cmp     r1, #0
    LDA     r12, SITE_MERGE + 8
    bx      r12
merge_end:

/* ------------------------------------------------------- shared routines */
/* One implementation of the merge engine, callable from the playback body now
 * and from the parked task in Phase B2.  All of them are leaf-level firmware
 * callers except alloc_acc; they preserve r4-r11 (and so the caller's slot and
 * frame base), and they never touch the state machine. */

/* buf_alloc(type, size) -> r0 = handle, r1 = ptr.  F_ALLOC(type) then
 * F_GET(handle, size, 0x1000, 0, 0, 0): 0/0 when the allocator refuses, the
 * live handle with ptr 0 when the mapping fails (the error path frees it).
 * The task uses type 9 for work+acc and type 0xB for the JPEG source buffer,
 * the file-buffer class stillPlay uses, so the type-9 pool never carries it. */
buf_alloc:
    push    {r4-r6, lr}
    mov     r4, r0                  @ type
    mov     r5, r1                  @ size
    LDA     r12, F_ALLOC
    blx     r12
    cmp     r0, #0
    beq     ba_fail
    mov     r6, r0                  @ handle
    sub     sp, sp, #8
    mov     r3, #0
    str     r3, [sp]
    str     r3, [sp, #4]
    mov     r0, r6
    mov     r1, r5
    LDA     r2, 0x1000
    LDA     r12, F_GET
    blx     r12
    add     sp, sp, #8
    cmp     r0, #0
    beq     ba_noptr
    mov     r1, r0                  @ ptr
    mov     r0, r6                  @ handle
    b       ba_out
ba_noptr:
    mov     r1, #0
    mov     r0, r6
    b       ba_out
ba_fail:
    mov     r0, #0
    mov     r1, #0
ba_out:
    pop     {r4-r6, lr}
    bx      lr

/* buf_free(slot, hoff, poff): F_FREE of the pair at slot+hoff (handle) and
 * slot+poff (ptr) with the v0.8.1 convention, then zero both fields.  A zero
 * handle means nothing was allocated and the fields are left alone (the hook's
 * old skip).  Taking the offsets lets the legacy S_HANDLE/S_ACC pair and the
 * task's S_T_ACCH/S_T_ACC pair share this one implementation. */
buf_free:
    ldr     r3, [r0, r1]
    cmp     r3, #0
    beq     bfree_out
    push    {r4-r6, lr}
    mov     r4, r0                  @ slot
    mov     r5, r1                  @ handle offset
    mov     r6, r2                  @ ptr offset
    ldr     r2, [r4, r6]
    cmp     r2, #0
    beq     bfree_clear
    mov     r0, r3
    mov     r1, r2
    LDA     r12, F_FREE
    blx     r12
bfree_clear:
    mov     r0, #0
    str     r0, [r4, r5]
    str     r0, [r4, r6]
    pop     {r4-r6, lr}
bfree_out:
    bx      lr

/* read_jpeg(path, buf, cap) -> length or 0.  The loader's read_file_obj
 * discipline: file manager/volume, ctor, mode-1 open, size, read, then
 * F_CLOSE -> F_DTOR(2) on every path after the open succeeded, and F_DTOR only
 * when the open failed.  Closing is what releases the card handle for the next
 * sequential frame read.  F_SIZE returns lo in r0 and hi in r1; both checked. */
read_jpeg:
    push    {r4-r8, lr}
    sub     sp, sp, #0x48
    mov     r4, r0                  @ path
    mov     r5, r1                  @ buf
    mov     r6, r2                  @ cap
    mov     r7, sp                  @ 0x40 file object

    mov     r0, #0
    mov     r1, r7
    mov     r2, #16
rj_zero:
    str     r0, [r1], #4
    subs    r2, r2, #1
    bne     rj_zero

    LDA     r12, F_FILE_MGR
    blx     r12
    cmp     r0, #0
    beq     rj_fail
    mov     r1, #0
    LDA     r12, F_VOLUME
    blx     r12
    cmp     r0, #0
    beq     rj_fail
    mov     r8, r0                  @ volume

    mov     r0, r7
    mov     r1, r8
    LDA     r12, F_CTOR
    blx     r12

    mov     r0, r7
    mov     r1, r4
    mov     r2, #1
    LDA     r12, F_OPEN
    blx     r12
    cmp     r0, #0
    beq     rj_dtor                 @ open failed: dtor only (read_file_obj)

    mov     r0, r7
    LDA     r12, F_FSIZE
    blx     r12
    cmp     r1, #0                  @ size hi must be 0
    bne     rj_close
    cmp     r0, #0
    beq     rj_close
    cmp     r0, r6                  @ 0 < len <= cap; over-cap is its own code
    bhi     rj_big
    mov     r8, r0                  @ length

    mov     r0, r7
    mov     r1, r5
    mov     r2, r8
    mov     r3, #0
    LDA     r12, F_READ
    blx     r12
    cmp     r0, #0
    beq     rj_close

    ldrh    r0, [r5]
    LDA     r1, 0xD8FF              @ SOI FF D8, little-endian halfword
    cmp     r0, r1
    bne     rj_close

    mov     r0, r7
    LDA     r12, F_CLOSE
    blx     r12                     @ release the handle before the next frame
    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
    mov     r0, r8
    b       rj_out

rj_big:
    @ the file exists but is larger than the caller's buffer: -1, so the task
    @ can report a size rejection instead of an open/read failure
    mov     r0, r7
    LDA     r12, F_CLOSE
    blx     r12
    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
    mvn     r0, #0                  @ -1
    b       rj_out

rj_close:
    mov     r0, r7
    LDA     r12, F_CLOSE
    blx     r12
rj_dtor:
    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
rj_fail:
    mov     r0, #0
rj_out:
    add     sp, sp, #0x48
    pop     {r4-r8, lr}
    bx      lr

/* decode_jpeg(src, dest) -> 1 on a 6000x4000 hardware decode, else 0.  The
 * sdp2_probe.S pool guard, in-place Sigpro object, W/H check at both field
 * pairs, and 0xC042EC18.  The 0x50 Sigpro object is claimed from the OpNew pool
 * with F_POOL per decode and released once through F_SIGDTOR on every return
 * path after the allocation: the pool holds only 8 cells, so a leaked claim
 * exhausts it on the 9th frame and the next F_POOL returns NULL, which
 * fatal-halts inside the firmware.  The stock decode frees the previous object
 * the same way, and F_DCOMP does not allocate the handler, so a fresh
 * allocate/free per decode is the correct lifecycle (no caching). */
decode_jpeg:
    push    {r4-r8, lr}
    sub     sp, sp, #0x28
    mov     r4, r0                  @ src
    mov     r5, r1                  @ dest
    mov     r7, #0                  @ 1 once the Sigpro object is live

    LDA     r0, POOL_GLOB
    ldr     r0, [r0]
    cmp     r0, #0
    beq     dj_fail
    ldr     r1, [r0]
    cmp     r1, #0
    beq     dj_fail
    ldr     r2, [r1, #0x0C]
    cmp     r2, #0
    beq     dj_fail

    @ template {0, 0, src, 0, 0x50, 0, 0}
    mov     r0, #0
    str     r0, [sp, #0x00]
    str     r0, [sp, #0x04]
    str     r4, [sp, #0x08]
    str     r0, [sp, #0x0C]
    mov     r0, #0x50
    str     r0, [sp, #0x10]
    mov     r0, #0
    str     r0, [sp, #0x14]
    str     r0, [sp, #0x18]

    mov     r0, #0x50
    LDA     r12, F_POOL
    blx     r12
    cmp     r0, #0
    beq     dj_fail
    mov     r6, r0                  @ Sigpro object
    mov     r7, #1                  @ from here every exit releases it

    mov     r0, r6
    mov     r1, sp
    LDA     r12, F_DCOMP
    blx     r12

    ldr     r0, [r6, #0x00]
    LDA     r1, 6000
    cmp     r0, r1
    bne     dj_fail
    ldr     r0, [r6, #0x04]
    LDA     r1, 4000
    cmp     r0, r1
    bne     dj_fail
    ldr     r0, [r6, #0x1C]
    LDA     r1, 6000
    cmp     r0, r1
    bne     dj_fail
    ldr     r0, [r6, #0x20]
    LDA     r1, 4000
    cmp     r0, r1
    bne     dj_fail

    mov     r0, r6
    mov     r1, r5
    LDA     r12, F_DECODE
    blx     r12
    cmp     r0, #1
    bne     dj_fail
    mov     r8, #1
    b       dj_release
dj_fail:
    mov     r8, #0
dj_release:
    @ F_SIGDTOR(obj, 3): return the 0x50 block to the OpNew pool exactly once.
    @ Skipped when F_POOL itself returned 0 (the firmware fatal-halts inside the
    @ call; there is no object to release).  r8 holds the result across the call.
    cmp     r7, #0
    beq     dj_out
    mov     r0, r6
    mov     r1, #3
    LDA     r12, F_SIGDTOR
    blx     r12
dj_out:
    mov     r0, r8
    add     sp, sp, #0x28
    pop     {r4-r8, lr}
    bx      lr

/* copy_frame(src, dst): the 48 MB frame copy, 32 bytes per iteration. */
copy_frame:
    push    {r4-r10, lr}
    LDA     r12, COPYBLK
cf_loop:
    ldmia   r0!, {r3, r4, r5, r6, r7, r8, r9, r10}
    stmia   r1!, {r3, r4, r5, r6, r7, r8, r9, r10}
    subs    r12, r12, #1
    bne     cf_loop
    pop     {r4-r10, lr}
    bx      lr

/* blend_frame(blend, k, src, acc) -> 0/1.  The four pixel loops are unchanged;
 * average divides by k+1 (2..4), matching the incremental accumulator. */
blend_frame:
    push    {r4-r11, lr}
    mov     r4, r0                  @ blend
    mov     r5, r1                  @ k
    mov     r6, r2                  @ src cursor
    mov     r7, r3                  @ acc cursor
    LDA     r11, SIZE
    cmp     r4, #1
    beq     bf_average
    cmp     r4, #2
    beq     bf_bright
    cmp     r4, #3
    beq     bf_darkest
    b       bf_add

    @ add: Y saturating add, U/V average
bf_add:
    LDA     r2, 0x00FF00FF
bf_add_loop:
    ldr     r0, [r6], #4
    ldr     r1, [r7]
    and     r3, r0, r2
    and     r12, r1, r2
    add     r3, r3, r12
    usat16  r3, #8, r3
    and     r3, r3, r2
    lsr     r0, r0, #8
    lsr     r1, r1, #8
    and     r0, r0, r2
    and     r1, r1, r2
    add     r0, r0, r1
    LDA     r12, 0x00010001
    add     r0, r0, r12
    lsr     r0, r0, #1
    and     r0, r0, r2
    lsl     r0, r0, #8
    orr     r0, r0, r3
    str     r0, [r7], #4
    subs    r11, r11, #4
    bne     bf_add_loop
    b       bf_ok

    @ equal N-frame mean, divisor k+1: 2, 3 or 4, per 8-bit component.
bf_average:
    add     r5, r5, #1              @ divisor = k+1
    cmp     r5, #2
    beq     bf_avg2
    cmp     r5, #3
    beq     bf_avg3
    cmp     r5, #4
    beq     bf_avg4
    b       bf_fail

    @ divisor 2: unchanged 2-frame mean (shift)
bf_avg2:
    LDA     r2, 0xFEFEFEFE
    LDA     r3, 0x01010101
bf_avg2_loop:
    ldr     r0, [r6], #4
    ldr     r1, [r7]
    mov     r8, r0
    mov     r12, r1
    and     r0, r0, r2
    and     r1, r1, r2
    lsr     r0, r0, #1
    lsr     r1, r1, #1
    add     r0, r0, r1
    and     r8, r8, r12
    and     r8, r8, r3
    add     r0, r0, r8
    str     r0, [r7], #4
    subs    r11, r11, #4
    bne     bf_avg2_loop
    b       bf_ok

    @ divisor 3: (2*acc + new + 1) / 3 via reciprocal 0x5556, per byte
bf_avg3:
    LDA     r2, 0x00FF00FF
    LDA     r8, 0x00010001
    LDA     r9, 0x5556
bf_avg3_loop:
    ldr     r0, [r6], #4
    ldr     r1, [r7]
    @ low bytes of each 16-bit lane (byte 0 and byte 2)
    and     r3, r0, r2
    and     r12, r1, r2
    add     r12, r12, r12
    add     r12, r12, r3
    add     r12, r12, r8
    uxth    r3, r12
    lsr     r12, r12, #16
    mul     r3, r3, r9
    mul     r12, r12, r9
    lsr     r3, r3, #16
    lsr     r12, r12, #16
    and     r3, r3, #0xFF
    and     r12, r12, #0xFF
    orr     r3, r3, r12, lsl #16
    @ high bytes of each 16-bit lane (byte 1 and byte 3)
    lsr     r0, r0, #8
    lsr     r1, r1, #8
    and     r0, r0, r2
    and     r1, r1, r2
    add     r1, r1, r1
    add     r1, r1, r0
    add     r1, r1, r8
    uxth    r0, r1
    lsr     r1, r1, #16
    mul     r0, r0, r9
    mul     r1, r1, r9
    lsr     r0, r0, #16
    lsr     r1, r1, #16
    and     r0, r0, #0xFF
    and     r1, r1, #0xFF
    orr     r0, r0, r1, lsl #16
    orr     r0, r3, r0, lsl #8
    str     r0, [r7], #4
    subs    r11, r11, #4
    bne     bf_avg3_loop
    b       bf_ok

    @ divisor 4: (3*acc + new + 2) / 4, per byte
bf_avg4:
    LDA     r2, 0x00FF00FF
    LDA     r8, 0x00020002
    LDA     r9, 0xFFFCFFFC
bf_avg4_loop:
    ldr     r0, [r6], #4
    ldr     r1, [r7]
    @ low bytes of each 16-bit lane (byte 0 and byte 2)
    and     r3, r0, r2
    and     r12, r1, r2
    add     r5, r12, r12
    add     r12, r12, r5
    add     r12, r12, r3
    add     r12, r12, r8
    and     r12, r12, r9
    lsr     r12, r12, #2
    and     r3, r12, #0xFF
    lsr     r12, r12, #16
    and     r12, r12, #0xFF
    orr     r3, r3, r12, lsl #16
    @ high bytes of each 16-bit lane (byte 1 and byte 3)
    lsr     r0, r0, #8
    lsr     r1, r1, #8
    and     r0, r0, r2
    and     r1, r1, r2
    add     r5, r1, r1
    add     r1, r1, r5
    add     r1, r1, r0
    add     r1, r1, r8
    and     r1, r1, r9
    lsr     r1, r1, #2
    and     r0, r1, #0xFF
    lsr     r1, r1, #16
    and     r1, r1, #0xFF
    orr     r0, r0, r1, lsl #16
    orr     r0, r3, r0, lsl #8
    str     r0, [r7], #4
    subs    r11, r11, #4
    bne     bf_avg4_loop
    b       bf_ok

bf_bright:
    LDA     r2, 0x00FF00FF
bf_bright_loop:
    ldr     r0, [r6], #4
    ldr     r1, [r7]
    and     r3, r0, r2
    and     r12, r1, r2
    usub8   r0, r3, r12
    sel     r3, r3, r12
    ldr     r0, [r6, #-4]
    ldr     r1, [r7]
    lsr     r0, r0, #8
    lsr     r1, r1, #8
    and     r0, r0, r2
    and     r1, r1, r2
    add     r0, r0, r1
    LDA     r12, 0x00010001
    add     r0, r0, r12
    lsr     r0, r0, #1
    and     r0, r0, r2
    lsl     r0, r0, #8
    orr     r0, r0, r3
    str     r0, [r7], #4
    subs    r11, r11, #4
    bne     bf_bright_loop
    b       bf_ok

bf_darkest:
    LDA     r2, 0x00FF00FF
bf_dark_loop:
    ldr     r0, [r6], #4
    ldr     r1, [r7]
    and     r3, r0, r2
    and     r12, r1, r2
    usub8   r0, r3, r12
    sel     r3, r12, r3
    ldr     r0, [r6, #-4]
    ldr     r1, [r7]
    lsr     r0, r0, #8
    lsr     r1, r1, #8
    and     r0, r0, r2
    and     r1, r1, r2
    add     r0, r0, r1
    LDA     r12, 0x00010001
    add     r0, r0, r12
    lsr     r0, r0, #1
    and     r0, r0, r2
    lsl     r0, r0, #8
    orr     r0, r0, r3
    str     r0, [r7], #4
    subs    r11, r11, #4
    bne     bf_dark_loop

bf_ok:
    mov     r0, #1
    b       bf_out
bf_fail:
    mov     r0, #0
bf_out:
    pop     {r4-r11, lr}
    bx      lr

/* encode_to(acc, dst) -> 1 on success.  The existing 0x34 descriptor + status
 * chain, with OUTBUF replaced by dst; publishes S_ENCS, S_OUTSIZE and S_OUT. */
encode_to:
    push    {r4-r10, lr}
    sub     sp, sp, #0xE0
    mov     r5, r0                  @ acc
    mov     r6, r1                  @ dst

    @ 0x34 encoder descriptor at sp+0x50
    add     r7, sp, #0x50
    mov     r3, #0
    str     r3, [r7, #0x00]
    str     r3, [r7, #0x04]
    str     r5, [r7, #0x08]
    LDA     r5, ENCW
    str     r5, [r7, #0x0C]
    str     r5, [r7, #0x1C]
    LDA     r5, ENCH
    str     r5, [r7, #0x10]
    str     r5, [r7, #0x20]
    str     r3, [r7, #0x14]
    str     r3, [r7, #0x18]
    LDA     r5, SIZE
    str     r5, [r7, #0x24]
    str     r3, [r7, #0x28]
    str     r3, [r7, #0x2C]
    str     r6, [r7, #0x30]

    @ status at sp+0x88
    add     r8, sp, #0x88
    str     r3, [r8]
    str     r3, [r8, #4]

    LDA     r12, F_MGR
    blx     r12
    str     r0, [sp, #0xD0]
    cmp     r0, #0
    beq     et_fail
    LDA     r12, F_OBJ
    blx     r12
    str     r0, [sp, #0xD4]
    cmp     r0, #0
    beq     et_fail
    ldr     r0, [sp, #0xD0]
    ldr     r1, [sp, #0xD4]
    mov     r2, #0x50
    LDA     r12, F_NEWCOMP
    blx     r12
    ldr     r0, [sp, #0xD0]
    ldr     r0, [r0, #0x10]
    str     r0, [sp, #0xD8]
    cmp     r0, #0
    beq     et_fail
    add     r0, sp, #0x00
    ldr     r1, [sp, #0xD4]
    LDA     r12, F_DESC50
    blx     r12
    ldr     r0, [sp, #0xD0]
    LDA     r12, F_SIZE
    blx     r12
    ldr     r0, [sp, #0xD8]
    add     r1, sp, #0x50
    LDA     r12, F_CORE1
    blx     r12
    ldr     r0, [sp, #0xD8]
    add     r1, sp, #0x50
    add     r2, sp, #0x88
    LDA     r12, F_CORE2
    blx     r12

    SLOT_BASE r4, et_anchor, r3
    str     r0, [r4, #S_ENCS]
    ldr     r3, [sp, #0x8C]         @ encoder output size
    str     r3, [r4, #S_OUTSIZE]
    str     r6, [r4, #S_OUT]
    cmp     r0, #0
    bne     et_fail
    cmp     r3, #0
    beq     et_fail
    LDA     r0, SIZE
    cmp     r3, r0
    bhi     et_fail                 @ never read past dst
    mov     r0, #1
    b       et_out
et_fail:
    mov     r0, #0
et_out:
    add     sp, sp, #0xE0
    pop     {r4-r10, lr}
    bx      lr

/* path_valid(slot, ptr) -> ptr when it lies inside the C state window
 * [slot-0x3000, slot-0x2000), else 0.  The C owns every path string the hook
 * reads; a zero pointer (path not published for this request) or one pointing
 * anywhere else is rejected.  Only r0-r2 are touched. */
path_valid:
    cmp     r1, #0
    beq     pv_bad
    sub     r2, r0, #C_STATE_BACK
    cmp     r1, r2
    blo     pv_bad
    add     r2, r2, #C_STATE_SIZE
    cmp     r1, r2
    bhs     pv_bad
    mov     r0, r1
    bx      lr
pv_bad:
    mov     r0, #0
    bx      lr

/* write_output(src, size) -> 1 on a written file.  The C-owned output path at
 * S_OUT_PATH is incremented (four digits at 19..22) before the first open,
 * retried up to FILE_TRIES on a collision, and the numeric tail is published
 * to S_FILENO.  A zero or out-of-window path fails without touching the card. */
write_output:
    push    {r4-r11, lr}
    sub     sp, sp, #0x44
    mov     r5, r0                  @ src
    mov     r6, r1                  @ size
    mov     r7, sp                  @ 0x40 file object
    SLOT_BASE r4, wo_anchor, r3
    ldr     r1, [r4, #S_OUT_PATH]
    mov     r0, r4
    bl      path_valid
    cmp     r0, #0
    beq     wo_fail
    mov     r8, r0                  @ path
    LDA     r9, FILE_TRIES

wo_retry:
    @ increment the four digits, last digit first, before the first open
    add     r2, r8, #22
    mov     r3, #4
wo_inc:
    ldrb    r0, [r2]
    cmp     r0, #0x39
    bne     wo_inc1
    mov     r0, #0x30
    strb    r0, [r2], #-1
    subs    r3, r3, #1
    bne     wo_inc
    b       wo_go
wo_inc1:
    add     r0, r0, #1
    strb    r0, [r2]
wo_go:
    @ publish the numeric tail (not ASCII): digits 19..22, no division
    mov     r0, #0
    mov     r3, #19
wo_num:
    ldrb    r1, [r8, r3]
    sub     r1, r1, #0x30
    add     r0, r0, r0, lsl #2      @ n*5
    add     r0, r0, r0              @ n*10
    add     r0, r0, r1
    add     r3, r3, #1
    cmp     r3, #23
    bne     wo_num
    str     r0, [r4, #S_FILENO]

    @ zero the file object, ctor, then create-open; retry on collision
    mov     r0, #0
    mov     r2, r7
    mov     r3, #16
wo_zero:
    str     r0, [r2], #4
    subs    r3, r3, #1
    bne     wo_zero

    mov     r0, r7
    mov     r1, #1                  @ f_ctor(obj, DRIVE_SD)
    LDA     r12, F_CTOR
    blx     r12

    mov     r0, r7
    mov     r1, r8
    LDA     r2, 0x402               @ create; fails when the file exists
    LDA     r12, F_OPEN
    blx     r12
    cmp     r0, #0
    bne     wo_opened

    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
    subs    r9, r9, #1
    bne     wo_retry
    b       wo_fail

wo_opened:
    mov     r0, r7
    mov     r1, r5
    mov     r2, r6
    LDA     r12, F_WRITE
    blx     r12
    mov     r10, r0
    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
    cmp     r10, #0
    beq     wo_fail
    mov     r0, #1
    b       wo_out
wo_fail:
    mov     r0, #0
wo_out:
    add     sp, sp, #0x44
    pop     {r4-r11, lr}
    bx      lr

/* The task has no GUI progress post: it only publishes S_T_PROG and the C's
 * page tick posts the visible bar, so no GUI setter runs on the task thread. */

/* task_free_all(slot): free the task's acc, work and jpeg pairs, each live one
 * once.  buf_free takes the field offsets so the legacy S_HANDLE/S_ACC pair is
 * never touched. */
task_free_all:
    push    {r4, lr}
    mov     r4, r0
    mov     r0, r4
    mov     r1, #S_T_ACCH
    mov     r2, #S_T_ACC
    bl      buf_free
    mov     r0, r4
    mov     r1, #S_T_WORKH
    mov     r2, #S_T_WORK
    bl      buf_free
    mov     r0, r4
    mov     r1, #S_T_JPEGH
    mov     r2, #S_T_JPEG
    bl      buf_free
    pop     {r4, lr}
    bx      lr

/* task_text(offset): copy task_texts[offset] into the C's completion buffer at
 * slot[0xB4] (the pointer the C publishes; absent is a no-op). */
task_text:
    push    {r4, r5, lr}
    mov     r4, r0
    SLOT_BASE r5, ttext_anchor, r3
    ldr     r2, [r5, #S_TEXT_PTR]
    cmp     r2, #0
    beq     tt_out
    adr     r1, tt_data_a
tt_data_a:
    LDA     r3, task_texts - tt_data_a
    add     r1, r1, r3
    add     r1, r1, r4
tt_copy:
    ldrb    r0, [r1], #1
    strb    r0, [r2], #1
    cmp     r0, #0
    bne     tt_copy
tt_out:
    pop     {r4, r5, lr}
    bx      lr

/* task_fail(slot, err, text): free every live task buffer, publish the error
 * text and code, and set state 4.  The C's tick sees state 4 and shows the
 * text; the task itself posts nothing to the GUI. */
task_fail:
    push    {r4-r6, lr}
    mov     r4, r0
    mov     r5, r1
    mov     r6, r2
    mov     r0, r4
    bl      task_free_all
    mov     r0, r6
    bl      task_text
    str     r5, [r4, #S_T_ERR]
    dmb     sy
    mov     r0, #4
    str     r0, [r4, #S_STATE]
    dmb     sy
    pop     {r4-r6, lr}
    bx      lr

/* ------------------------------------------------------------- fopen body */
.balign 4
fopen_start:
    @ stock prologue: the resumed function expects r4/r5/r6 set and the
    @ push {r4,r5,r6,lr} frame in place.
    push    {r4, r5, r6, lr}
    mov     r4, r0
    mov     r5, r1
    mov     r6, r2
    cmp     r6, #1                  @ mode 1 = read open, never a capture
    beq     fopen_resume
    push    {r6-r11}                @ 24 bytes keeps the stack 8-byte aligned

    adr     r7, fopen_anchor
fopen_anchor:
    LDA     r3, SLOT_OFF - (fopen_anchor - body_start)
    add     r7, r7, r3
    ldmia   r7, {r11, r12}          @ r11 = magic, r12 = capture count
    LDA     r3, MAGIC
    cmp     r11, r3
    bne     fopen_done
    cmp     r12, #0
    beq     fopen_done              @ no count hook capture pending
    ldr     r11, [r7, #S_STATE]
    cmp     r11, #1
    bne     fopen_done              @ armed only

    @ The camera names a still <4-char prefix><4 digits>.JPG, so the basename
    @ is exactly 12 chars.  r9 = basename (after the last '\' or string start),
    @ r8 = one past the NUL after the scan.
    mov     r9, r5
    mov     r8, r5
fopen_scan:
    ldrb    r11, [r8], #1
    cmp     r11, #0x5C              @ '\'
    moveq   r9, r8
    cmp     r11, #0
    bne     fopen_scan

    @ 8-char stem + 4-char extension, nothing else (.DNG, 7/9-char stems out)
    sub     r11, r8, r9
    cmp     r11, #13
    bne     fopen_done

    ldr     r11, [r9, #8]           @ ".JPG" / ".jpg" (case-folded)
    LDA     r3, 0x20202020
    orr     r11, r11, r3
    LDA     r3, 0x67706A2E
    cmp     r11, r3
    bne     fopen_done

    @ stem[4..7] are four ASCII digits: the numeric tail for the playback ring
    add     r8, r9, #4
    mov     r10, #0
    mov     r2, #4
fopen_digits:
    ldrb    r11, [r8], #1
    sub     r11, r11, #0x30
    cmp     r11, #9
    bhi     fopen_done
    add     r10, r10, r10, lsl #2   @ n = n*10 + digit
    add     r10, r10, r10
    add     r10, r10, r11
    subs    r2, r2, #1
    bne     fopen_digits

    @ exact name: both stem words into the capture's newest-four record
    sub     r3, r12, #1
    and     r3, r3, #3
    add     r2, r7, #S_NAME
    add     r2, r2, r3, lsl #3
    ldr     r0, [r9]
    ldr     r1, [r9, #4]
    str     r0, [r2]
    str     r1, [r2, #4]

    @ folder: the path component before the basename is <nnn>SIGMA; keep its
    @ three leading digits, or 0 when the component is absent/non-numeric.
    mov     r0, #0
    cmp     r9, r5
    beq     fopen_folder_store      @ basename at the string start: no folder
    sub     r8, r9, #2              @ char before the separator
fopen_folder_scan:
    cmp     r8, r5
    blo     fopen_folder_start
    ldrb    r11, [r8]
    cmp     r11, #0x5C
    beq     fopen_folder_start
    sub     r8, r8, #1
    b       fopen_folder_scan
fopen_folder_start:
    add     r8, r8, #1              @ first char of the folder component
    ldrb    r11, [r8]
    sub     r11, r11, #0x30
    cmp     r11, #9
    bhi     fopen_folder_store
    ldrb    r2, [r8, #1]
    sub     r2, r2, #0x30
    cmp     r2, #9
    bhi     fopen_folder_store
    ldrb    r3, [r8, #2]
    sub     r3, r3, #0x30
    cmp     r3, #9
    bhi     fopen_folder_store
    add     r11, r11, r11, lsl #2   @ d0*5
    add     r11, r11, r11, lsl #2   @ d0*25
    lsl     r11, r11, #2            @ d0*100
    add     r2, r2, r2, lsl #2      @ d1*5
    lsl     r2, r2, #1              @ d1*10
    add     r0, r11, r2
    add     r0, r0, r3
fopen_folder_store:
    sub     r3, r12, #1
    and     r3, r3, #3
    add     r2, r7, #S_FOLDER
    add     r2, r2, r3, lsl #1
    strh    r0, [r2]

    @ numeric fallback ring for the playback merge (0000 -> 0 is a live name)
    sub     r3, r12, #1
    and     r3, r3, #7
    add     r2, r7, #S_RING
    str     r10, [r2, r3, lsl #2]
fopen_done:
    pop     {r6-r11}
fopen_resume:
    LDA     r12, 0xC0365FC0
    bx      r12

.balign 4
task_texts:
txt_badreq:    .asciz "Bad request"
txt_openfail:  .asciz "Open/Read failed"
txt_decfail:   .asciz "Decode failed"
txt_blendfail: .asciz "Blend failed"
txt_encfail:   .asciz "Encode failed"
txt_wrfail:    .asciz "Write failed"
txt_allocfail: .asciz "Alloc failed"
txt_merged:    .asciz "Merged"
txt_badsize:   .asciz "Bad size"
.if (txt_badreq - task_texts) != TT_BADREQ
.error "TT_BADREQ offset"
.endif
.if (txt_openfail - task_texts) != TT_OPEN
.error "TT_OPEN offset"
.endif
.if (txt_decfail - task_texts) != TT_DECODE
.error "TT_DECODE offset"
.endif
.if (txt_blendfail - task_texts) != TT_BLEND
.error "TT_BLEND offset"
.endif
.if (txt_encfail - task_texts) != TT_ENCODE
.error "TT_ENCODE offset"
.endif
.if (txt_wrfail - task_texts) != TT_WRITE
.error "TT_WRITE offset"
.endif
.if (txt_allocfail - task_texts) != TT_ALLOC
.error "TT_ALLOC offset"
.endif
.if (txt_merged - task_texts) != TT_MERGED
.error "TT_MERGED offset"
.endif
.if (txt_badsize - task_texts) != TT_BADSIZE
.error "TT_BADSIZE offset"
.endif
/* progress_percent[N][k+1]: N=2 40/90, N=3 30/60/90, N=4 25/50/75/90. */
.balign 4
prog_base:
    .word   0, 2, 5
prog_tab:
    .byte   40, 90, 30, 60, 90, 25, 50, 75, 90
.balign 4
body_end:

.equ BODY_SIZE, body_end - body_start
.equ COUNT_OFF, count_start - body_start
.equ MERGE_OFF, merge_start - body_start
.equ FOPEN_OFF, fopen_start - body_start
