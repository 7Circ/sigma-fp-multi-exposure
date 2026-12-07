/*
 * mexp_hook_sup.S - Multi Exposure v0.8.1 resident hook, three sites (MHF2).
 *
 * Site 1  0xC037D8F0  count body
 *   counts one 6064x4042 still-JPEG save with a file object while the slot is
 *   armed (state == 1); capture_count++, last-save marker, and the ring entry
 *   S_RING[((count-1)&7)] / S_RING_COUNT / S_RING_HEAD for page 3.
 *
 * Site 2  0xC0427854  full-res merge body
 *   state == 2 (merge running) feeds the 6000x4000 -> 2048x1364 playback call:
 *   allocate the 48 MB accumulator from the playback task on first use; frame 0
 *   copies source 0x52E01000 -> acc; the remaining selected frames blend into
 *   acc (add/average/brightest/darkest) in selection order, whatever the playback
 *   order; at N encode 6000x4000 into 0x52E01000; write
 *   \DCIM\110SIGMA\FPnnnnnn.JPG with a low starting number (FP000001; mode
 *   0x402, six-digit increment on collision) and publish the numeric number
 *   to S_FILENO; state = 3 done / 4 error.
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
 *   is pending, parses \...\FPnnnnnn.JPG and writes the number into the ring
 *   entry for the current capture.  Mode 1 (read) opens are ignored.  It
 *   resumes the stock function at 0xC0365FC0.
 *
 * Slot body+0xDA0 (MHF2, 0x180 bytes):
 *   +0x00 magic  0x3246484D  +0x04 capture count  +0x08 merge count
 *   +0x0C state (1 armed, 2 merging, 3 done, 4 error, 5 wait entry)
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
 *   +0xBC playback message (0xBC mutable bytes)
 *
 * The entry checks all three stock sites, copies the body into this same loaded
 * block's BSS at block + align8(file_len) + HOOK_BSS_OFF, patches all three
 * sites to body + body offset, and provides "MHF2".  There is no cave_alloc and
 * no second .BIN: the loader's cached block is the body's backing store, and the
 * C struct me_state occupies the first HOOK_BSS_OFF bytes of that BSS.
 */
.syntax unified
.arm
.text

.equ SITE_COUNT, 0xC037D8F0
.equ SITE_MERGE, 0xC0427854
.equ SITE_FOPEN, 0xC0365FB0
.equ SLOT_OFF,   0xDA0
.equ HOOK_BSS_OFF, 0x1000
.equ SLOT_WORDS, 0x60
.equ MAGIC,      0x3246484D
.equ PROVIDE_ID, 0x3246484D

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
.equ S_MSG,     0xBC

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
.equ F_FMGR,    0xC0444658
.equ F_VOL,     0xC0444698
.equ F_CTOR,    0xC0365E90
.equ F_OPEN,    0xC0365FB0
.equ F_WRITE,   0xC03660E8
.equ F_DTOR,    0xC0365ED0

.equ ASIZE,     49021376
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

.macro LDA reg, value
    movw    \reg, #:lower16:\value
    movt    \reg, #:upper16:\value
.endm

/* --------------------------------------------------------------- entry */
/* Combined-file install entry (ARM, at combined offset 0x4000).  The C
 * sup_entry calls this before any MHF2 lookup.  The hook body source is
 * resident in this FSB4 file; it is copied into this same loaded block's BSS,
 * at block + align8(file_len) + HOOK_BSS_OFF, and the 0x180-byte slot follows
 * at body + SLOT_OFF.  No cave_alloc and no second .BIN: the loader's cached
 * block is the backing store, so the body and slot live exactly as long as the
 * sup does.  Expecting the body inside this block's own BSS (rather than the
 * loader cave) also makes the warm path self-consistent: a block loaded at a
 * new address simply gets its own body.  The entry:
 *   - computes the expected body for THIS block from its file_len;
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
    mov     r3, r7                  @ COUNT_OFF is 0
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

/* ------------------------------------------------------------- count body */
.align 4
body_start:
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

    adr     r4, count_start
    add     r4, r4, #SLOT_OFF
    ldr     r12, [r4]
    LDA     r3, MAGIC
    cmp     r12, r3
    bne     count_resume
    ldr     r12, [r4, #S_STATE]
    cmp     r12, #1                 @ armed only
    bne     count_resume

    ldr     r12, [r4, #S_COUNT]
    add     r12, r12, #1
    str     r12, [r4, #S_COUNT]
    str     r11, [r4, #S_MARK]      @ last-save marker (job)

    @ ring of capture numbers for the page-3 selection list.  The count hook
    @ only knows that a capture happened; the file-open hook below fills the
    @ actual FP number for this ring slot once the name is known.
    sub     r5, r12, #1
    and     r5, r5, #7
    add     r3, r4, #S_RING
    mov     r0, #0
    str     r0, [r3, r5, lsl #2]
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

    adr     r4, merge_start
    add     r4, r4, #(SLOT_OFF - MERGE_OFF)
    mov     r10, #0                 @ r10 = 1: playback-entry transform
    ldr     r5, [r4, #S_STATE]
    cmp     r5, #2
    beq     merge_proceed
    cmp     r5, #5
    bne     not_merging
    mov     r10, #1
    b       merge_proceed

not_merging:
    @ not merging: free an accumulator left by an aborted merge / Reset
    ldr     r0, [r4, #S_HANDLE]
    cmp     r0, #0
    beq     merge_resume
    ldr     r1, [r4, #S_ACC]
    cmp     r1, #0
    beq     nb_clear
    LDA     r12, F_FREE
    blx     r12
nb_clear:
    mov     r5, #0
    str     r5, [r4, #S_HANDLE]
    str     r5, [r4, #S_ACC]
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
    ldr     r6, [r4, #S_SRC]
    ldr     r7, [r4, #S_ACC]
    LDA     r12, COPYBLK
mcopy:
    ldmia   r6!, {r0, r1, r2, r3, r5, r8, r9, r10}
    stmia   r7!, {r0, r1, r2, r3, r5, r8, r9, r10}
    subs    r12, r12, #1
    bne     mcopy
    mov     r5, #1
    str     r5, [r4, #S_MERGE]
    b       after_blend

have_acc_blend:
    bl      alloc_acc
    ldr     r0, [r4, #S_BLEND]
    cmp     r0, #1
    beq     m_average
    cmp     r0, #2
    beq     m_bright
    cmp     r0, #3
    beq     m_darkest
    b       madd_setup

    @ allocate the 48 MB accumulator on first use.  r11 is the return
    @ address: the firmware calls below clobber lr.
alloc_acc:
    mov     r11, lr
    ldr     r7, [r4, #S_ACC]
    cmp     r7, #0
    bne     alloc_ret

    mov     r0, #9
    LDA     r12, F_ALLOC
    blx     r12
    str     r0, [r4, #S_HANDLE]
    cmp     r0, #0
    beq     merge_error
    LDA     r1, ASIZE
    LDA     r2, 0x1000
    mov     r3, #0
    mov     r5, #0
    str     r5, [sp]
    str     r5, [sp, #4]
    LDA     r12, F_GET
    blx     r12
    str     r0, [r4, #S_ACC]
    cmp     r0, #0
    beq     merge_error
    LDA     r9, 0x57000000
    cmp     r0, r9
    blo     merge_error
    LDA     r9, ASIZE
    adds    r9, r0, r9
    bcs     merge_error             @ acc + ASIZE must not wrap
    LDA     r12, 0x5F900000
    cmp     r9, r12
    bhi     merge_error
    mov     r7, r0
    LDA     r9, 0x5A5A0001
    str     r9, [r7]
    ldr     r10, [r7]
    cmp     r10, r9
    bne     merge_error
    LDA     r9, SIZE - 4
    add     r9, r7, r9
    LDA     r0, 0x5A5A0002
    str     r0, [r9]
    ldr     r10, [r9]
    cmp     r10, r0
    bne     merge_error

alloc_ret:
    bx      r11

    @ add: Y saturating add, U/V average
madd_setup:
    ldr     r6, [r4, #S_SRC]
    ldr     r7, [r4, #S_ACC]
    LDA     r11, SIZE
    LDA     r2, 0x00FF00FF
madd:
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
    bne     madd
    b       blend_done

m_average:
    @ equal N-frame mean, maintained incrementally:
    @   frame 0 copied; for frame k (k = merge_count before increment) the
    @   accumulator holds k frames, so acc = (acc*k + new + round) / (k+1).
    @ Frames is 2..4, so the divisor is 2, 3 or 4; each 8-bit component is
    @ processed independently (YUYV word) and packed back.
    ldr     r5, [r4, #S_MERGE]
    add     r5, r5, #1              @ divisor = k+1
    ldr     r6, [r4, #S_SRC]
    ldr     r7, [r4, #S_ACC]
    LDA     r11, SIZE
    cmp     r5, #2
    beq     mavg2
    cmp     r5, #3
    beq     mavg3
    cmp     r5, #4
    beq     mavg4
    b       merge_error

    @ divisor 2: unchanged 2-frame mean (shift)
mavg2:
    LDA     r2, 0xFEFEFEFE
    LDA     r3, 0x01010101
mavg2_loop:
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
    bne     mavg2_loop
    b       blend_done

    @ divisor 3: (2*acc + new + 1) / 3 via reciprocal 0x5556, per byte
mavg3:
    LDA     r2, 0x00FF00FF
    LDA     r8, 0x00010001
    LDA     r9, 0x5556
mavg3_loop:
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
    bne     mavg3_loop
    b       blend_done

    @ divisor 4: (3*acc + new + 2) / 4, per byte
mavg4:
    LDA     r2, 0x00FF00FF
    LDA     r8, 0x00020002
    LDA     r9, 0xFFFCFFFC
mavg4_loop:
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
    bne     mavg4_loop
    b       blend_done

m_bright:
    ldr     r6, [r4, #S_SRC]
    ldr     r7, [r4, #S_ACC]
    LDA     r11, SIZE
    LDA     r2, 0x00FF00FF
mbright:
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
    bne     mbright
    b       blend_done

m_darkest:
    ldr     r6, [r4, #S_SRC]
    ldr     r7, [r4, #S_ACC]
    LDA     r11, SIZE
    LDA     r2, 0x00FF00FF
mdark:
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
    bne     mdark
    @ falls through to blend_done

blend_done:
    ldr     r5, [r4, #S_MERGE]
    add     r5, r5, #1
    str     r5, [r4, #S_MERGE]

after_blend:
    ldr     r9, [r4, #S_SEL_COUNT]
    cmp     r5, r9
    blt     next_target

encode:
    @ no U/V swap: the playback source already matches the encoder's chroma order
    @ (the swap was a net chroma inversion for this full-res source)

    @ 0x34 encoder descriptor at sp+0x50
    add     r6, sp, #0x50
    mov     r3, #0
    str     r3, [r6, #0x00]
    str     r3, [r6, #0x04]
    ldr     r5, [r4, #S_ACC]
    str     r5, [r6, #0x08]
    LDA     r5, ENCW
    str     r5, [r6, #0x0C]
    str     r5, [r6, #0x1C]
    LDA     r5, ENCH
    str     r5, [r6, #0x10]
    str     r5, [r6, #0x20]
    str     r3, [r6, #0x14]
    str     r3, [r6, #0x18]
    LDA     r5, SIZE
    str     r5, [r6, #0x24]
    str     r3, [r6, #0x28]
    str     r3, [r6, #0x2C]
    LDA     r5, OUTBUF
    str     r5, [r6, #0x30]

    @ status at sp+0x88
    add     r7, sp, #0x88
    str     r3, [r7]
    str     r3, [r7, #4]

    @ encoder setup
    LDA     r12, F_MGR
    blx     r12
    str     r0, [sp, #0xD0]
    cmp     r0, #0
    beq     merge_error
    LDA     r12, F_OBJ
    blx     r12
    str     r0, [sp, #0xD4]
    cmp     r0, #0
    beq     merge_error
    ldr     r0, [sp, #0xD0]
    ldr     r1, [sp, #0xD4]
    mov     r2, #0x50
    LDA     r12, F_NEWCOMP
    blx     r12
    ldr     r0, [sp, #0xD0]
    ldr     r0, [r0, #0x10]
    str     r0, [sp, #0xD8]
    cmp     r0, #0
    beq     merge_error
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
    str     r0, [r4, #S_ENCS]
    ldr     r3, [sp, #0x8C]         @ encoder output size
    str     r3, [r4, #S_OUTSIZE]
    LDA     r3, OUTBUF
    str     r3, [r4, #S_OUT]
    cmp     r0, #0
    bne     merge_error
    ldr     r3, [r4, #S_OUTSIZE]
    cmp     r3, #0
    beq     merge_error
    LDA     r0, SIZE
    cmp     r3, r0
    bhi     merge_error             @ never read past OUTBUF

    @ write \DCIM\110SIGMA\FPnnnnnn.JPG.  The retry loop increments the
    @ six-digit number before the first open, so a fresh merge opens FP000001
    @ and a collision retries FP000002.. inside the 12-try budget.
    adr     r1, mpath
    str     r1, [sp, #0xDC]
    mov     r9, #12
mw_retry:
    ldr     r1, [sp, #0xDC]
    add     r2, r1, #22             @ last digit
    mov     r3, #6
mw_inc:
    ldrb    r0, [r2]
    cmp     r0, #0x39
    bne     mw_inc1
    mov     r0, #0x30
    strb    r0, [r2], #-1
    subs    r3, r3, #1
    bne     mw_inc
    b       mw_go
mw_inc1:
    add     r0, r0, #1
    strb    r0, [r2]
mw_go:
    @ publish the numeric file number (not ASCII) for the C UI's place[]
    @ formatter: parse digits 17..22 with multiply-by-ten, no division.
    mov     r0, #0
    mov     r3, #17
mw_num:
    ldrb    r5, [r1, r3]
    sub     r5, r5, #0x30
    add     r0, r0, r0, lsl #2      @ n*5
    add     r0, r0, r0              @ n*10
    add     r0, r0, r5
    add     r3, r3, #1
    cmp     r3, #23
    bne     mw_num
    str     r0, [r4, #S_FILENO]

    @ zero the file object at sp+0x90
    mov     r0, #0
    add     r2, sp, #0x90
    mov     r3, #16
mw_zero:
    str     r0, [r2], #4
    subs    r3, r3, #1
    bne     mw_zero

    LDA     r12, F_FMGR
    blx     r12
    mov     r1, #0
    LDA     r12, F_VOL
    blx     r12
    mov     r5, r0

    add     r7, sp, #0x90
    mov     r0, r7
    mov     r1, r5
    LDA     r12, F_CTOR
    blx     r12

    mov     r0, r7
    ldr     r1, [sp, #0xDC]
    LDA     r2, 0x402
    LDA     r12, F_OPEN
    blx     r12
    cmp     r0, #0
    bne     mw_opened

    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
    subs    r9, r9, #1
    bne     mw_retry
    b       merge_error

mw_opened:
    mov     r0, r7
    LDA     r1, OUTBUF
    ldr     r2, [r4, #S_OUTSIZE]
    LDA     r12, F_WRITE
    blx     r12
    mov     r10, r0
    mov     r0, r7
    mov     r1, #2
    LDA     r12, F_DTOR
    blx     r12
    cmp     r10, #0
    beq     merge_error

    @ free the 49 MB accumulator so the playback task keeps its memory
    ldr     r0, [r4, #S_HANDLE]
    cmp     r0, #0
    beq     free_done
    ldr     r1, [r4, #S_ACC]
    cmp     r1, #0
    beq     free_clear
    LDA     r12, F_FREE
    blx     r12
free_clear:
    mov     r0, #0
    str     r0, [r4, #S_HANDLE]
    str     r0, [r4, #S_ACC]
free_done:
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
    ldr     r0, [r4, #S_HANDLE]
    cmp     r0, #0
    beq     err_free_done
    ldr     r1, [r4, #S_ACC]
    cmp     r1, #0
    beq     err_free_clear
    LDA     r12, F_FREE
    blx     r12
err_free_clear:
    mov     r0, #0
    str     r0, [r4, #S_HANDLE]
    str     r0, [r4, #S_ACC]
err_free_done:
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

    adr     r7, fopen_start
    add     r7, r7, #(SLOT_OFF - FOPEN_OFF)
    ldmia   r7, {r11, r12}          @ r11 = magic, r12 = capture count
    LDA     r3, MAGIC
    cmp     r11, r3
    bne     fopen_done
    cmp     r12, #0
    beq     fopen_done              @ no count hook capture pending
    ldr     r11, [r7, #S_STATE]
    cmp     r11, #1
    bne     fopen_done              @ armed only
    add     r7, r7, #S_RING

    @ basename = after the last '\' (or the string start if none)
    mov     r9, r5
    mov     r8, r5
fopen_scan:
    ldrb    r11, [r8], #1
    cmp     r11, #0x5C              @ '\'
    moveq   r9, r8
    cmp     r11, #0
    bne     fopen_scan

    ldrh    r11, [r9]               @ "FP"
    LDA     r3, 0x5046
    cmp     r11, r3
    bne     fopen_done

    add     r8, r9, #2
    mov     r10, #0
fopen_digits:
    ldrb    r11, [r8]
    sub     r11, r11, #0x30
    cmp     r11, #9
    bhi     fopen_digits_done
    add     r10, r10, r10, lsl #2   @ n = n*10 + digit
    add     r10, r10, r10
    add     r10, r10, r11
    add     r8, r8, #1
    b       fopen_digits
fopen_digits_done:
    sub     r11, r8, r9             @ 2 + digit count
    sub     r11, r11, #3            @ digit count - 1, unsigned
    cmp     r11, #5
    bhi     fopen_done              @ 0 digits or more than 6

    ldr     r11, [r8]               @ ".JPG" / ".jpg" (case-folded)
    LDA     r3, 0x20202000
    orr     r11, r11, r3
    LDA     r3, 0x67706A2E
    cmp     r11, r3
    bne     fopen_done

    sub     r3, r12, #1
    and     r3, r3, #7
    str     r10, [r7, r3, lsl #2]
fopen_done:
    pop     {r6-r11}
fopen_resume:
    LDA     r12, 0xC0365FC0
    bx      r12

.balign 4
mpath:
    .asciz "\\DCIM\\110SIGMA\\FP000000.JPG"
    .balign 4
body_end:

.equ BODY_SIZE, body_end - body_start
.equ COUNT_OFF, count_start - body_start
.equ MERGE_OFF, merge_start - body_start
.equ FOPEN_OFF, fopen_start - body_start
