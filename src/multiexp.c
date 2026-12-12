/*
 * Multi Exposure, v0.9.1: one fpSup jump row + a multi-page submenu, and one
 * combined FSB4 file with the resident capture/merge hook and its UI pack.
 *
 * The fpSup page gets one "Multi Exposure" SL_ROW_JUMP row.  Its open()
 * installs/fills the custom FT_MEXP page (built by build_mexp_ui.py) and asks
 * the loader to open it.  FT_MEXP has two pages:
 *
 *   1  Multi Exposure Off/On, Merge, Select, Blend, Status
 *      (Idle/Armed/Captured/Ready/Developing/Merged)
 *   2  Reset
 *
 * v0.9.1 changes:
 *   - Multi Exposure (page-1 slot 1, key 42) is a single-press On/Off toggle:
 *     the row is a popup-free jump/key row and does not open the Off/On popup.
 *   - FT_MEPS has no select-all row: rows 1-4 are the newest four captures and
 *     row 5 is retired (kept in the pack, never shown).  Rows show the exact
 *     8-char stem the file-open hook recorded; visible frames with a known
 *     name are selected by default when the capture window changes; a user
 *     deselection then persists while the window stays the same.
 *   - The hook's 2..4 merge guard is unchanged.
 *   - On/Off and Blend persist in \fpSup\MEXP.CFG, created by the BIN on first
 *     boot (binary, magic "MCF1").  A missing/invalid file or a failed card
 *     read/write falls back to the RAM defaults (Off, Average).
 *
 * Select must stay in physical slot 3: it is the camera-verified popup-free
 * row (MX_A3 binding, stock right-aligned value field, three-dots offscreen).
 * Page 2 slot 1 is Reset (key 42); slots 2-5 are hidden.
 *
 * The C UI/config body is the FSB4 entry (Thumb).  The resident ARM hook is
 * appended in the same file: its install entry sits at combined offset 0x4000
 * and is called by sup_entry before any MHF2 lookup.  The install patches the
 * three stock sites to the resident hook body in this same loaded block, so
 * there is no second .BIN and no cave_alloc/copy.
 *
 * The FT4S page pack (build_mexp_ui.py) follows the hook in the same file.
 * build.py compiles this file twice: the pack's offset and size come from the
 * generated out/mexp_build.h, and the loader's cached block is the pack's
 * backing store, so the end user needs a single .BIN.  A split build (--no-
 * embed, or a pack that fails to install) still falls back to \fpSup\UI\... .
 *
 * The Select row (value: "None" or "N selected") opens FT_MEPS, a dedicated
 * popup-free page: rows 1-4 are the newest four captures (row 5 is retired:
 * kept in the pack and never shown) and each row shows the capture's exact
 * 8-char stem.  When the capture window changes, every visible frame with a
 * known name is selected by default; a user toggle persists while the window
 * stays the same.  OK toggles one frame in the merge set and stays on the
 * picker; MENU returns.  The selection is the only merge count; there is no
 * separate frame-target row.  The sup publishes each selected frame's exact
 * \DCIM\<folder>SIGMA\<stem>.JPG path and the output path into the MHF2 slot;
 * the parked task reads them, while the numeric tails stay for the camera
 * Play fallback.  The selection is keyed by capture sequence, so two frames
 * with the same four-digit tail in different folders stay distinct.
 *
 * This is the same pattern SupManager uses: fpsup_ui.c, a private page pack,
 * and variables named MX_ so nothing collides with FPSUP.BIN.
 *
 * All state lives in the sup's BSS after the file.  Strings are written as
 * words into that BSS or come from the page pack; the v4 C loader loads .text
 * only and rejects .rodata/.data.  Firmware Ver.5.02 only; no flash writes.
 */
#include "sloader4.h"
#include "fpsup_ui.c"

/* build.py writes this into out/ after it knows the hook's file length.  The
 * split build (--no-embed) writes zeros; compiling without the header is the
 * same as a zero-size pack. */
#if defined(__has_include)
#  if __has_include("mexp_build.h")
#    include "mexp_build.h"
#  endif
#endif
#ifndef ME_UI_PACK_OFF
#  define ME_UI_PACK_OFF 0u
#  define ME_UI_PACK_SIZE 0u
#endif
_Static_assert(ME_UI_PACK_OFF % 4u == 0u, "pack must be word-aligned");

typedef void *(*get_obj_fn)(void);
typedef void (*set_int_fn)(void *obj, int value, int apply);

#define FW_GET_OBJ      ((get_obj_fn)(uintptr_t)0xC0057AE8u)
#define FW_SET_HDR      ((set_int_fn)(uintptr_t)0xC0059260u)
#define FW_SET_BKT_SUP  ((set_int_fn)(uintptr_t)0xC00595F0u)
#define FW_SET_FILL     ((set_int_fn)(uintptr_t)0xC005CF70u)

/* Firmware file API, the loader's own write pattern: object ctor with the SD
 * drive, create-overwrite, write, close, dtor.  The read side is
 * svc->file_read (the UI pack read path).  Open/write return nonzero on
 * success.  Mode 7 creates or overwrites; mode 0x402 fails when the file
 * already exists, which is why the hook uses it only for a fresh low-numbered
 * merge output and retries.  Do NOT resolve F_FMGR/F_VOL here: the loader's
 * proven card writer passes DRIVE_SD (1) straight to f_ctor, and the extra
 * manager/volume lookup on the UI thread was the unstable path (camera
 * 2026-12-09).  F_OPEN is site 3: once the resident hook is installed,
 * calling it runs the hook's fopen prologue and resumes the stock function,
 * so a config name that is not FP*.JPG passes through. */
typedef void (*me_ctor_fn)(void *obj, uint32_t drive);
typedef int (*me_open_fn)(void *obj, const char *path, uint32_t mode);
typedef int (*me_write_fn)(void *obj, const void *buf, uint32_t len);
typedef void (*me_close_fn)(void *obj);
typedef void (*me_dtor_fn)(void *obj, uint32_t mode);

#define FW_FCTOR  ((me_ctor_fn)(uintptr_t)0xC0365E90u)
#define FW_FOPEN  ((me_open_fn)(uintptr_t)0xC0365FB0u)
#define FW_FWRITE ((me_write_fn)(uintptr_t)0xC03660E8u)
#define FW_FCLOSE ((me_close_fn)(uintptr_t)0xC0366020u)
#define FW_FDTOR  ((me_dtor_fn)(uintptr_t)0xC0365ED0u)
#define ME_DRIVE_SD 1u

/* uT-Kernel task API: create returns the task id (negative on error), start
 * returns 0 (E_OK).  The parked merge task is created by sup_entry and retried
 * once per page open when the boot-thread create failed. */
typedef int (*me_tk_cre_tsk_fn)(const void *ctsk);
typedef int (*me_tk_sta_tsk_fn)(int tskid);

#define FW_TK_CRE_TSK ((me_tk_cre_tsk_fn)(uintptr_t)0xC0016A58u)
#define FW_TK_STA_TSK ((me_tk_sta_tsk_fn)(uintptr_t)0xC0016BC0u)
#define ME_TASK_PRI  28u
#define ME_TASK_STK  0x2000u
#define ME_TASK_ID_MAX 0x1000u

/* Persisted settings at \fpSup\MEXP.CFG.  Binary, fixed-size, little-endian
 * in the camera's ARM byte order; deleting the file resets the defaults. */
#define ME_CFG_MAGIC 0x3146434Du           /* "MCF1" */
#define ME_CFG_VERSION 1u

struct me_cfg {
    uint32_t magic;
    uint32_t enabled;
    uint32_t blend;
    uint32_t version;
    uint32_t check;      /* magic ^ enabled ^ blend ^ version */
};

#define ME_MAGIC  0x4D455035u   /* "MEP5": v0.7 two-page struct layout */
#define ME_ROWS   6u
#define ME_SLOTS  6u
#define ME_PAGES  2u
#define ME_MAX_SEL 4
#define ME_MSG_WORDS 47u        /* 0xBC bytes */

/* FT_MEXP's page-tab row (ROW_ITEM).  Entry focus must land here, not on the
 * stock tab bar (55): there the firmware's pager swallows Left/Right and shows
 * an empty physical page; from this row the sup receives them and repages. */
#define ME_FOCUS_ROW 3451u

/* The MHF2 resident hook owns the slot inside the same combined FSB4 block:
 * slot = hook_body + 0x2000.  The UI writes the request (magic/blend/state,
 * the selected frames' exact paths and the output path, plus their numeric
 * tails for the Play fallback); the hook resolves the playback entry and
 * writes capture/merge counts, the ring of recent captures with their exact
 * stems and folders, the jump state and results.  This table is duplicated in
 * src/mexp_hook_sup.S, spec §1. */
#define ME_SLOT_OFF    0x2000u
#define ME_SLOT_BYTES  0x200u
#define ME_SLOT_WORDS  0x80u
/* The combined builder pads the C body to this file offset and puts the ARM
 * hook install entry there; sup_entry calls it through this fixed offset.  The
 * install copies the hook body to block + align8(file_len) + ME_HOOK_BSS_OFF,
 * i.e. state_of(block) + ME_HOOK_BSS_OFF. */
#define ME_HOOK_INSTALL_OFF 0x4000u
#define ME_HOOK_BSS_OFF 0x1000u
#define ME_SLOT_MAGIC  0x3246484Du   /* "MHF2" */
#define ME_HOOK_ID     0x3246484Du   /* "MHF2" */
#define ME_SLOT_CAPTURE 0x04u
#define ME_SLOT_MERGE   0x08u
#define ME_SLOT_STATE   0x0Cu
#define ME_SLOT_FRAMES  0x10u
#define ME_SLOT_BLEND   0x14u
#define ME_SLOT_ACC     0x18u
#define ME_SLOT_SRC     0x1Cu
#define ME_SLOT_OUT     0x20u
#define ME_SLOT_OUTSIZE 0x24u
#define ME_SLOT_ENCS    0x28u
#define ME_SLOT_HANDLE  0x2Cu
#define ME_SLOT_MARK    0x30u
#define ME_SLOT_FILENO  0x34u
#define ME_SLOT_LASTDEST 0x38u
#define ME_SLOT_RING_COUNT 0x3Cu
#define ME_SLOT_RING_HEAD  0x40u
#define ME_SLOT_RING       0x44u
#define ME_SLOT_SEL_SEQ    0x64u
#define ME_SLOT_SEL_NUM    0x68u
#define ME_SLOT_SEL_VALID  0x6Cu
#define ME_SLOT_SEL_COUNT  0x70u
#define ME_SLOT_SEL_FP     0x74u
#define ME_SLOT_PB_PTR     0x88u
#define ME_SLOT_CUR_FP     0x8Cu
#define ME_SLOT_CUR_IDX    0x90u
#define ME_SLOT_NEXT_IDX   0x94u
#define ME_SLOT_JUMPING    0x98u
#define ME_SLOT_TARGET_FP  0x9Cu
#define ME_SLOT_RETRIES    0xA0u
#define ME_SLOT_LAST_FP    0xA4u
#define ME_SLOT_ENTRY_DONE 0xA8u
#define ME_SLOT_CONSUMED   0xACu
/* UI anchors for the parked merge task (the hook does not clear 0xB0..0xB8).
 * They are re-published on every path that re-arms the slot, never zeroed by
 * slot_zero_request():
 *   0xB0  pointer to the resident "MX_Prog" name in the installed FT4S pack
 *   0xB4  pointer to the resident 32-byte completion-text BSS buffer
 *   0xB8  parked task id, 0 until task_create succeeds */
#define ME_SLOT_PROG_NAME  0xB0u
#define ME_SLOT_TEXT_PTR   0xB4u
#define ME_SLOT_TASK       0xB8u
#define ME_SLOT_MSG        0xBCu

/* Merge-task fields at 0x178: the resident task's buffer pairs, stage/frame/
 * error/progress/heartbeat.  The C only reads the error and the text pointer. */
#define ME_SLOT_T_STAGE   0x178u
#define ME_SLOT_T_FRAME   0x17Cu
#define ME_SLOT_T_ERR     0x180u
#define ME_SLOT_T_WORK    0x184u
#define ME_SLOT_T_WORKH   0x188u
#define ME_SLOT_T_ACC     0x18Cu
#define ME_SLOT_T_ACCH    0x190u
#define ME_SLOT_T_JPEG    0x194u
#define ME_SLOT_T_JPEGH   0x198u
#define ME_SLOT_T_HB      0x19Cu
#define ME_SLOT_T_PROG    0x1A0u

/* Capture identity and merge I/O paths the hook reads back:
 *   0x1A4  exact 8-char stems, newest four, index ((seq - 1) & 3)
 *   0x1C4  u16 camera folder <nnn> for each stem (halfwords, same index)
 *   0x1CC  four C-owned full source paths, same order as S_SEL_FP
 *   0x1DC  C-owned output path; the hook increments digits 19..22 in place
 * The hook accepts a path pointer only inside the C state window
 * [slot-0x3000, slot-0x2000), i.e. struct me_state, so every buffer it reads
 * lives in that struct and S_SEL_PATH/S_OUT_PATH carry its addresses. */
#define ME_SLOT_NAME      0x1A4u
#define ME_SLOT_FOLDER    0x1C4u
#define ME_SLOT_SEL_PATH  0x1CCu
#define ME_SLOT_OUT_PATH  0x1DCu

/* Hook state values shared with the resident hook. */
#define ME_HOOK_IDLE    0
#define ME_HOOK_ARMED   1
#define ME_HOOK_MERGING 2
#define ME_HOOK_DONE    3
#define ME_HOOK_ERROR   4
#define ME_HOOK_WAIT    5   /* armed: ignore the playback-entry transform */
#define ME_HOOK_TASK_REQ 6  /* the parked task should claim this slot */
#define ME_HOOK_TASK_RUN 7  /* the parked task owns the slot */

/* Menu-only merge: the parked task is the primary engine (Phase B2).  When the
 * task could not be created, merge_start falls back to the camera-verified
 * Play flow (state 5). */
#define ME_TASK_FLOW 1

enum {
    ST_IDLE = 0, ST_ARMED, ST_CAPTURED, ST_READY, ST_DEVELOPING, ST_DONE,
    ST_ERROR, ST_MERGING,
};

enum {
    R_TOGGLE = 0, R_RESET, R_STATUS, R_MERGE, R_SELECT, R_BLEND,
};

/* build_mexp_ui.py TEXTS order; it starts with home4_page.HOME_TEXTS. */
enum {
    T_BLANK = 0, T_FOOTER1, T_FOOTER2, T_PAGE_HINT, T_LOADER, T_OFF, T_ON, T_GO,
    T_MULTI = 8, T_FORMAT, T_BLEND, T_RESET, T_STATUS,
    T_JPEG, T_DNG, T_ADD, T_AVERAGE, T_BRIGHTEST,
    T_IDLE, T_ARMED, T_CAPTURED, T_READY, T_DEVELOPING, T_DONE, T_ERROR,
    T_VER, T_PAGE1, T_PAGE2, T_PAGE, T_MERGE, T_SELECT, T_SELPAGE, T_PICK,
    T_NOFRAMES,
    T_DARKEST,      /* 34 "Darkest" */
    T_BLENDPAGE,    /* 35 "FT_MEBL" */
    T_BLENDPICK,    /* 36 "Pick blend" */
};

/* build_fp4.home_vars order, renamed MX_. */
#define V_KEY       0u
#define V_OK        1u
#define V_PAGE      2u
#define V_VERSION   3u
#define V_FOCUS     4u
#define V_TITLE     5u
#define V_ROW0      6u
#define V_HEAD      7u
#define V_GROUP(g)  (8u + (g) * ME_SLOTS)
#define V_N(k)      (V_GROUP(0) + (k))
#define V_A(k)      (V_GROUP(1) + (k))
#define V_I(k, j)   (V_GROUP(2 + (j)) + (k))
#define V_VISIBLE(k) (V_GROUP(5) + (k))
#define V_LOCK(k)   (V_GROUP(6) + (k))
#define V_DEFAULT(k) (V_GROUP(7) + (k))
/* V_GROUP(8) is the retired FT_Choice block: kept in the pack so the
 * variable order does not shift, never posted or watched. */
#define V_MAX(k)    (V_GROUP(9) + (k))
#define V_POPH(k)   (V_GROUP(10) + (k))
#define V_JUMP(k)   (V_GROUP(11) + (k))
#define V_TOG(k)    (V_GROUP(12) + (k))
#define V_TOFF(k)   (V_GROUP(13) + (k))
#define V_TON(k)    (V_GROUP(14) + (k))
#define V_TABS      98u
#define V_TAB(p, k) (V_TABS + (p) * 7u + ((k) - 1u))

/* Variables appended after home_vars(): the dedicated FT_MEPS picker page.
 * The order matches build_mexp_ui.sel_vars() exactly. */
#define V_SEL       126u
#define S_KEY       (V_SEL + 0u)
#define S_OK        (V_SEL + 1u)
#define S_FOCUS     (V_SEL + 2u)
#define S_VER       (V_SEL + 3u)
#define S_VISIBLE(k) (V_SEL + 4u + (k) - 1u)
#define S_N(k)      (V_SEL + 9u + (k) - 1u)
#define S_A(k)      (V_SEL + 14u + (k) - 1u)

/* Variables appended after sel_vars(): the dedicated FT_MEBL blend page.  The
 * order is fixed here and the pack builder matches it exactly. */
#define V_BLEND_PAGE 145u
#define B_KEY   (V_BLEND_PAGE + 0u)  /* 145 */
#define B_OK    (V_BLEND_PAGE + 1u)  /* 146 */
#define B_FOCUS (V_BLEND_PAGE + 2u)  /* 147 */
#define B_VER   (V_BLEND_PAGE + 3u)  /* 148 */
#define B_N(k)  (V_BLEND_PAGE + 4u + (k) - 1u)  /* 149..152 */
#define B_A(k)  (V_BLEND_PAGE + 8u + (k) - 1u)  /* 153..156 */

/* Appended after blend_vars(): MX_Prog is the legacy 0..100 echo.  The parked
 * task no longer posts it -- the task thread only writes S_T_PROG and must not
 * call a GUI setter -- and nothing in the UI is bound to it.  MX_ProgW below is
 * the visible footer bar. */
#define V_PROG 157u
/* The pack's 200 ms timerEvent flips this notifying variable; the sup watches
 * it as the UI-thread tick while the menu page is active. */
#define V_TICK 158u
/* The visible footer progress bar: 0..300 design units (0..100% x 3).  The
 * pack binds it to the fill's objectBase size[0] and drawRect rect[2]; the UI
 * tick relays the task's S_T_PROG (0..100) here as value * 3. */
#define V_PROG_W 159u

struct mrow {
    uint32_t name;        /* text index */
    uint32_t kind;
    uint32_t n;
    uint32_t min;         /* value at choice 0 */
    int *value;
    uint32_t choice[4];
};

struct me_state {
    uint32_t magic;
    const struct sl_svc *svc;
    const void *ui;
    int page;
    int enabled;
    int format;
    int blend;
    int captured;
    int status;
    int hook_present;
    uint32_t hook_ptr;
    int merge_count;
    int merge_state;
    int merge_error;
    int cam_applied;         /* this boot: camera setters already applied */
    int cfg_dirty;           /* values changed since the last file write */

    int sel_count;           /* number of selected frames, 0..ME_MAX_SEL */
    uint32_t sel_fp[ME_MAX_SEL];  /* selected FP numbers, selection order */
    int sel_seq[ME_MAX_SEL];      /* their 1-based capture sequences */
    uint32_t cap_fp[8];      /* ring numbers for the current seq window */
    int cap_base;            /* sequence number of cap_fp[0] */
    int cap_n;               /* 0..8 */
    int merge_total;         /* N at Merge, for "Developing k/N" */
    int sel_auto_base;       /* capture window the automatic selection covers */
    int sel_auto_n;
    int sel_auto_nums;       /* visible frames with a known number in that window */
    int sel_auto_pad;        /* three ints above shift the tail by 12; this pad
                              * keeps cfg_obj's required 8-byte alignment */

    uint32_t prog_name;      /* MX_Prog's name address in the installed pack */
    uint32_t prog_value;     /* 0..100; the page tick relays S_T_PROG here */

    int selected_seq;        /* 1-based capture sequence; 0 = none */
    int selected_num;        /* selected FP number, 0 if unknown */
    uint32_t place[6];       /* 100000..1, filled in init_state */
    char ring_name[5][12];   /* "FPnnnnnn" or "Capture N" */
    char sel_text[12];       /* "*" */
    char sel_name[12];       /* the Select row's value */
    char sel_footer[32];     /* "OK toggle, MENU back" */

    struct me_cfg cfg;       /* persisted enabled/blend (MCF1) */
    uint32_t cfg_obj[16];    /* firmware file object for cfg_write */
    char cfg_path[16];       /* "\fpSup\MEXP.CFG", word-writable BSS */

    char title[16];
    char status_text[32];
    char guide_text[32];
    char prog_text[32];      /* resident completion text for the parked task */
    char uipath[64];

    struct sl_row jump;
    struct mrow rows[ME_ROWS];

    /* Parked merge-task bookkeeping.  Appended here so the 8-byte alignment of
     * cfg_obj and the row table keeps its established offset. */
    uint32_t task_ctsk[7];   /* T_CTSK handed to tk_cre_tsk */
    uint32_t task_id;        /* the parked task's id, 0 until it starts */
    int task_ok;             /* create+start both succeeded */
    uint32_t prog_posted;    /* the MX_ProgW value (raw 0..300) the GUI last accepted */
    int in_refresh;          /* refresh()/tick is posting: ignore the MX_Prog watch */

    /* Capture identity and the exact merge I/O paths.  Appended after every
     * established field so their offsets do not move; the hook reads these
     * back by pointer, and the pointer check is satisfied because the buffers
     * are inside this struct. */
    char cap_name[ME_MAX_SEL][8];     /* exact 8-char stems, newest four */
    uint16_t cap_folder[ME_MAX_SEL];  /* camera folder <nnn> of each stem */
    char sel_path[ME_MAX_SEL][32];    /* \DCIM\<nnn>SIGMA\<stem>.JPG */
    char out_path[32];                /* \DCIM\<nnn>SIGMA\<stem>.JPG */
};

#define ME_ALIGNED4(field) \
    _Static_assert((__builtin_offsetof(struct me_state, field) & 3u) == 0, \
                   #field " must be 4-byte aligned")
#define ME_ALIGNED8(field) \
    _Static_assert((__builtin_offsetof(struct me_state, field) & 7u) == 0, \
                   #field " must be 8-byte aligned")

ME_ALIGNED4(sel_fp);
ME_ALIGNED4(cap_fp);
ME_ALIGNED4(cfg);
ME_ALIGNED8(cfg_obj);
ME_ALIGNED4(cfg_path);
ME_ALIGNED4(task_ctsk);
ME_ALIGNED4(title);
ME_ALIGNED4(status_text);
ME_ALIGNED4(guide_text);
ME_ALIGNED4(prog_text);
ME_ALIGNED4(uipath);
ME_ALIGNED4(cap_name);
ME_ALIGNED4(cap_folder);
ME_ALIGNED4(sel_path);
ME_ALIGNED4(out_path);
/* The hook body is copied to block + align8(file_len) + 0x1000 (HOOK_BSS_OFF);
 * this struct starts at block + align8(file_len), so it must stay below that
 * boundary or the copy would overwrite the C state. */
_Static_assert(sizeof(struct me_state) <= 0x1000,
               "me_state must fit the 0x1000 window before the hook body");
_Static_assert(sizeof(struct me_state) % 4 == 0,
               "me_state must stay word-sized");

/* UI callbacks find the state through a word in .text, as SupManager does. */
__asm__(
    ".text\n"
    ".balign 4\n"
    "mexp_ctx:\n"
    "    .word   0\n");
extern const uint32_t mexp_ctx;

static struct me_state *ctx(void)
{
    return (struct me_state *)(uintptr_t)mexp_ctx;
}

static struct me_state *state_of(void *block)
{
    const struct sl4_header *h = (const struct sl4_header *)block;
    return (struct me_state *)((uintptr_t)block + ((h->file_len + 7u) & ~7u));
}

static void put_word(char *dst, int index, uint32_t word)
{
    ((uint32_t *)dst)[index] = word;
}

static const char *txt(struct me_state *st, uint32_t i)
{
    return st->ui ? fpui_text(st->ui, i) : 0;
}

static void post_i(struct me_state *st, uint32_t i, uint32_t v)
{
    if (st->ui)
        fpui_set(st->ui, i, v);
}

static void post_s(struct me_state *st, uint32_t i, const char *s)
{
    if (st->ui)
        fpui_set_text(st->ui, i, s);
}

/* The combined FSB4 file puts the ARM hook install entry at file offset
 * 0x4000.  Call it before any MHF2 lookup: it patches the three stock sites,
 * zeroes the resident slot, publishes MHF2 and returns the hook-body pointer.
 * The UI-only test build skips the call and uses the fake provider instead. */
typedef uint32_t (*me_hook_install_fn)(void *block, const struct sl_svc *svc);

static uint32_t mexp_install_hook(void *block, const struct sl_svc *svc)
{
#ifdef MEXP_UI_ONLY
    (void)block;
    return svc->find ? (uint32_t)(uintptr_t)svc->find(svc, ME_HOOK_ID) : 0;
#else
    me_hook_install_fn fn =
        (me_hook_install_fn)(uintptr_t)((uintptr_t)block + ME_HOOK_INSTALL_OFF);
    uint32_t body = fn(block, svc);

    if (body)
        return body;
    return svc->find ? (uint32_t)(uintptr_t)svc->find(svc, ME_HOOK_ID) : 0;
#endif
}

static void hook_check(struct me_state *st)
{
    if (!st->hook_present && st->svc && st->svc->find) {
        st->hook_ptr = (uint32_t)(uintptr_t)st->svc->find(st->svc, ME_HOOK_ID);
        st->hook_present = st->hook_ptr != 0;
    }
}

static volatile uint32_t *hook_slot(struct me_state *st)
{
    hook_check(st);
    return st->hook_ptr
               ? (volatile uint32_t *)(uintptr_t)(st->hook_ptr + ME_SLOT_OFF)
               : 0;
}

static volatile uint32_t *slot_ok(struct me_state *st)
{
    volatile uint32_t *p = hook_slot(st);
    return (p && p[0] == ME_SLOT_MAGIC) ? p : 0;
}

#define SLOTW(off) ((off) / 4u)

static int slot_capture(struct me_state *st)
{
    volatile uint32_t *p = slot_ok(st);
    return p ? (int)p[SLOTW(ME_SLOT_CAPTURE)] : 0;
}

static int slot_state(struct me_state *st)
{
    volatile uint32_t *p = slot_ok(st);
    return p ? (int)p[SLOTW(ME_SLOT_STATE)] : 0;
}

static int slot_merge_count(struct me_state *st)
{
    volatile uint32_t *p = slot_ok(st);
    return p ? (int)p[SLOTW(ME_SLOT_MERGE)] : 0;
}

static int slot_ring_count(struct me_state *st)
{
    volatile uint32_t *p = slot_ok(st);
    int n = p ? (int)p[SLOTW(ME_SLOT_RING_COUNT)] : 0;

    if (n < 0)
        n = 0;
    if (n > 8)
        n = 8;
    return n;
}

/* FP number the count hook stored for capture sequence `seq` (1-based).  The
 * ring holds the last eight captures at (seq - 1) & 7; a slot the hook has not
 * filled yet reads 0. */
static uint32_t slot_ring_num(struct me_state *st, int seq)
{
    volatile uint32_t *p = slot_ok(st);

    if (!p || seq < 1)
        return 0;
    return p[SLOTW(ME_SLOT_RING) + (((uint32_t)(seq - 1)) & 7u)];
}

/* Publish the three Phase-0 UI anchors.  slot_zero_request() preserves them,
 * so the install's whole-slot zero on boot is the only time they are empty:
 * sup_entry re-publishes after the pack is installed, and slot_config,
 * slot_clear and mexp_open re-publish on enable, reset and page open.  A
 * warm re-entry clears prog_name first, because the pack address may move. */
static void slot_publish_ui(struct me_state *st)
{
    volatile uint32_t *p;
    const char *name;

    st->prog_name = 0;
    name = st->ui ? fpui_var(st->ui, V_PROG) : 0;
    if (name)
        st->prog_name = (uint32_t)(uintptr_t)name;

    p = hook_slot(st);
    if (!p)
        return;
    p[SLOTW(ME_SLOT_PROG_NAME)] = st->prog_name;
    p[SLOTW(ME_SLOT_TEXT_PTR)] = (uint32_t)(uintptr_t)st->prog_text;
    p[SLOTW(ME_SLOT_TASK)] = st->task_id;
}

/* Create and start the resident merge task (task_entry at the hook body's
 * body_start).  The T_CTSK entry is the body pointer the install
 * published, and only when it is this block's own body -- state_of(block) +
 * ME_HOOK_BSS_OFF.  task_ok stays 0 until create and start both succeed and
 * the returned id is a task id, so mexp_open can retry a failed boot create. */
static void task_create(struct me_state *st)
{
    uint32_t *c = st->task_ctsk;
    int id;

    st->task_ok = 0;
    st->task_id = 0;
    if (!st->hook_ptr || st->hook_ptr != (uint32_t)(uintptr_t)st + ME_HOOK_BSS_OFF)
        return;

    c[0] = 0;                          /* exinf */
    c[1] = 0x41u;                      /* tskatr: TA_HLNG, ring 0 */
    c[2] = st->hook_ptr;               /* task = task_entry at body_start */
    c[3] = ME_TASK_PRI;
    c[4] = ME_TASK_STK;
    put_word((char *)c, 5, 0x6154584Du);   /* "MXTa" */
    put_word((char *)c, 6, 0x00006B73u);   /* "sk" NUL NUL */

    id = FW_TK_CRE_TSK(c);
    if (id < 1 || (uint32_t)id > ME_TASK_ID_MAX)
        return;
    if (FW_TK_STA_TSK(id) != 0)
        return;
    st->task_id = (uint32_t)id;
    st->task_ok = 1;
}

static void refresh(struct me_state *st);

static void status_from_capture(struct me_state *st);

/* --- capture window from the count hook's ring ------------------------ */
/* The count hook records each save's numeric tail in S_RING[8] at
 * (seq - 1) & 7 and reports S_RING_COUNT; the file-open hook records the exact
 * 8-char stem and the camera folder in S_NAME/S_FOLDER at (seq - 1) & 3.
 * That name record set only holds the newest four captures, so the window is
 * min(captured, 4, ring count) sequences.  A record the hook has not filled
 * yet is all zero: cap_name_at reports no name and the picker says
 * "Capture N".  cap_fp keeps the numeric tail for the playback fallback. */
static void cap_refresh(struct me_state *st)
{
    volatile uint32_t *p = slot_ok(st);
    int captured = st->captured;
    int rc, k, i;

    if (captured < 0)
        captured = 0;
    rc = slot_ring_count(st);
    k = captured < ME_MAX_SEL ? captured : ME_MAX_SEL;
    if (k > rc)
        k = rc;

    st->cap_n = k;
    st->cap_base = captured - k + 1;
    for (i = 0; i < k; i++) {
        int seq = st->cap_base + i;
        uint32_t idx = ((uint32_t)(seq - 1)) & 3u;
        uint32_t w;

        st->cap_fp[i] = slot_ring_num(st, seq);
        if (!p) {
            put_word(st->cap_name[i], 0, 0);
            put_word(st->cap_name[i], 1, 0);
            st->cap_folder[i] = 0;
            continue;
        }
        /* names[4][8] and folders[4] are contiguous: both are read as aligned
         * words and split here, never as an unaligned struct access. */
        w = p[SLOTW(ME_SLOT_NAME) + idx * 2u];
        put_word(st->cap_name[i], 0, w);
        w = p[SLOTW(ME_SLOT_NAME) + idx * 2u + 1u];
        put_word(st->cap_name[i], 1, w);
        w = p[SLOTW(ME_SLOT_FOLDER) + (idx >> 1)];
        st->cap_folder[i] = (uint16_t)((idx & 1u) ? (w >> 16) : w);
    }
}

static uint32_t cap_num(struct me_state *st, int seq)
{
    if (seq < st->cap_base || seq >= st->cap_base + st->cap_n)
        return 0;
    return st->cap_fp[seq - st->cap_base];
}

/* Exact 8-char stem for a sequence in the window, or 0 when the record is
 * still all zero (the save's file open was rejected or has not run yet).
 * Out of line: the eight-byte check is otherwise inlined at five sites and
 * the C body has to fit the fixed 0x4000 hook split. */
static const char *cap_name_at(struct me_state *st, int seq)
    __attribute__((noinline));
static const char *cap_name_at(struct me_state *st, int seq)
{
    const char *d;
    int i;

    if (seq < st->cap_base || seq >= st->cap_base + st->cap_n)
        return 0;
    d = st->cap_name[seq - st->cap_base];
    for (i = 0; i < 8; i++)
        if (d[i])
            return d;
    return 0;
}

/* --- selection model --------------------------------------------------- */
/* The selection is keyed by capture sequence, unique inside the window, so two
 * frames with the same four-digit tail in different folders stay distinct and
 * independently selectable.  sel_fp keeps each frame's numeric tail for the
 * playback fallback. */
static int seq_in_window(struct me_state *st, int seq)
{
    return seq >= st->cap_base && seq < st->cap_base + st->cap_n;
}

static int selection_find(struct me_state *st, int seq)
{
    int i;

    for (i = 0; i < st->sel_count; i++)
        if (st->sel_seq[i] == seq)
            return i;
    return -1;
}

static void selection_clear(struct me_state *st)
{
    int i;

    st->sel_count = 0;
    for (i = 0; i < ME_MAX_SEL; i++) {
        st->sel_fp[i] = 0;
        st->sel_seq[i] = 0;
    }
    st->selected_seq = 0;
    st->selected_num = 0;
    st->sel_auto_base = 0;
    st->sel_auto_n = 0;
    st->sel_auto_nums = 0;
}

static void selection_sync(struct me_state *st)
{
    volatile uint32_t *p;

    if (st->sel_count > 0) {
        st->selected_seq = st->sel_seq[0];
        st->selected_num = (int)st->sel_fp[0];
    } else {
        st->selected_seq = 0;
        st->selected_num = 0;
    }
    p = hook_slot(st);
    if (!p)
        return;
    p[SLOTW(ME_SLOT_SEL_SEQ)] = (uint32_t)st->selected_seq;
    p[SLOTW(ME_SLOT_SEL_NUM)] = (uint32_t)st->selected_num;
    p[SLOTW(ME_SLOT_SEL_VALID)] = st->sel_count > 0 ? 1u : 0u;
}

/* The picker's capture window: rows 1-4 are the newest four sequences, so the
 * visible range is start..start+ME_MAX_SEL-1. */
static int sel_start(struct me_state *st)
{
    int count = st->captured;

    return count > (int)ME_MAX_SEL ? count - ((int)ME_MAX_SEL - 1) : 1;
}

/* Default selection: every visible frame with a known name is selected
 * whenever the capture window changes (a save, or a late name record).  A
 * user toggle persists while the window stays the same. */
static void selection_default(struct me_state *st)
{
    int count = st->captured;
    int start = sel_start(st);
    int nums = 0;
    int n = 0;
    int k;

    for (k = 0; k < (int)ME_MAX_SEL; k++) {
        int seq = start + k;

        if (seq >= 1 && seq <= count && cap_name_at(st, seq))
            nums++;
    }
    if (st->cap_base == st->sel_auto_base && st->cap_n == st->sel_auto_n &&
        nums == st->sel_auto_nums)
        return;
    st->sel_auto_base = st->cap_base;
    st->sel_auto_n = st->cap_n;
    st->sel_auto_nums = nums;

    for (k = 0; k < (int)ME_MAX_SEL; k++) {
        int seq = start + k;

        if (seq < 1 || seq > count || !cap_name_at(st, seq))
            continue;
        st->sel_fp[n] = cap_num(st, seq);
        st->sel_seq[n] = seq;
        n++;
    }
    st->sel_count = n;
    selection_sync(st);
}

/* Drop selected sequences that are no longer in the current cap window. */
static void selection_revalidate(struct me_state *st)
{
    int i, j = 0;

    for (i = 0; i < st->sel_count; i++) {
        if (!seq_in_window(st, st->sel_seq[i]))
            continue;
        st->sel_fp[j] = st->sel_fp[i];
        st->sel_seq[j] = st->sel_seq[i];
        j++;
    }
    st->sel_count = j;
    selection_sync(st);
}

static int selection_ok(struct me_state *st) __attribute__((noinline));
static int selection_ok(struct me_state *st)
{
    int i;

    if (st->sel_count < 2 || st->sel_count > ME_MAX_SEL)
        return 0;
    for (i = 0; i < st->sel_count; i++)
        if (!cap_name_at(st, st->sel_seq[i]))
            return 0;
    return 1;
}

/* The camera Play flow jumps by numeric file number and cannot address two
 * frames whose tails collide across folders, nor a tail of 0000.  The parked
 * task reads the exact paths instead, so only the fallback is gated. */
static int playback_selectable(struct me_state *st)
{
    int i, j;

    for (i = 0; i < st->sel_count; i++) {
        if (st->sel_fp[i] == 0u)
            return 0;
        for (j = 0; j < i; j++)
            if (st->sel_fp[j] == st->sel_fp[i])
                return 0;
    }
    return 1;
}

static void selection_toggle(struct me_state *st, int seq)
{
    int i, idx;

    if (!cap_name_at(st, seq))
        return;
    idx = selection_find(st, seq);
    if (idx >= 0) {
        for (i = idx; i + 1 < st->sel_count; i++) {
            st->sel_fp[i] = st->sel_fp[i + 1];
            st->sel_seq[i] = st->sel_seq[i + 1];
        }
        st->sel_fp[st->sel_count - 1] = 0;
        st->sel_seq[st->sel_count - 1] = 0;
        st->sel_count--;
    } else if (st->sel_count < ME_MAX_SEL) {
        st->sel_fp[st->sel_count] = cap_num(st, seq);
        st->sel_seq[st->sel_count] = seq;
        st->sel_count++;
    } else {
        return;
    }
    st->merge_error = 0;
    selection_sync(st);
    status_from_capture(st);
    refresh(st);
}

/* --- slot request ------------------------------------------------------ */
static void slot_zero(volatile uint32_t *p, uint32_t off, uint32_t words)
{
    uint32_t i;

    for (i = 0; i < words; i++)
        p[SLOTW(off) + i] = 0;
}

/* Zero every request/result field except the accumulator and its allocator
 * handle (S_ACC/S_HANDLE).  The hook allocates them per merge and frees and
 * clears them on its success/error/not-merging paths, so the UI leaves a live
 * handle alone instead of clobbering it mid-merge. */
static void slot_zero_request(volatile uint32_t *p)
{
    slot_zero(p, ME_SLOT_CAPTURE, 2u);              /* capture, merge */
    slot_zero(p, ME_SLOT_OUT, 3u);                  /* out, outsize, encs */
    slot_zero(p, ME_SLOT_RING_COUNT, 10u);          /* count, head, ring[8] */
    slot_zero(p, ME_SLOT_SEL_SEQ, 3u);              /* legacy seq/num/valid */
    slot_zero(p, ME_SLOT_SEL_COUNT, 1u + 5u);  /* slot keeps 5 FP words */
    slot_zero(p, ME_SLOT_PB_PTR, 10u);              /* PB_PTR..CONSUMED */
    slot_zero(p, ME_SLOT_MSG, ME_MSG_WORDS);
    slot_zero(p, 0x178u, 0x22u);   /* task fields, names, folders, paths */
}

static void slot_config(struct me_state *st)
{
    volatile uint32_t *p;

    /* The hook_install path always re-zeroes the slot's request/result fields,
     * so a boot or warm re-entry must drop the capture window and selection
     * with it: otherwise the UI would show stale captures over an empty ring. */
    st->captured = 0;
    st->cap_n = 0;
    st->cap_base = 0;
    selection_clear(st);

    st->merge_count = 0;
    st->merge_state = st->enabled ? ME_HOOK_ARMED : ME_HOOK_IDLE;
    st->prog_value = 0;
    p = hook_slot(st);
    if (!p)
        return;
    p[0] = ME_SLOT_MAGIC;
    slot_zero_request(p);
    /* No frame target: the selection is the only merge count. */
    p[SLOTW(ME_SLOT_FRAMES)] = 0;
    p[SLOTW(ME_SLOT_BLEND)] = (uint32_t)st->blend;
    p[SLOTW(ME_SLOT_STATE)] = (uint32_t)st->merge_state;
    slot_publish_ui(st);
}

static void slot_clear(struct me_state *st)
{
    volatile uint32_t *p;

    st->merge_count = 0;
    st->merge_state = ME_HOOK_IDLE;
    st->prog_value = 0;
    p = hook_slot(st);
    if (!p)
        return;
    p[0] = ME_SLOT_MAGIC;
    slot_zero_request(p);
    p[SLOTW(ME_SLOT_STATE)] = ME_HOOK_IDLE;
    slot_publish_ui(st);
}

/* Three zero-padded digits, packed as three bytes (d0 | d1<<8 | d2<<16).  The
 * divisors come from the runtime place[] table: a constant 100/10 here would
 * be turned into a magic-multiply sequence and the C body has to fit the fixed
 * 0x4000 hook split.  Out of line so the two callers share one copy. */
static uint32_t folder3(struct me_state *st, uint32_t v)
    __attribute__((noinline));
static uint32_t folder3(struct me_state *st, uint32_t v)
{
    uint32_t h = 0, t = 0;

    while (v >= st->place[3]) {     /* 100 */
        v -= st->place[3];
        h++;
    }
    while (v >= st->place[4]) {     /* 10 */
        v -= st->place[4];
        t++;
    }
    return ((uint32_t)'0' + h) | (((uint32_t)'0' + t) << 8) |
           (((uint32_t)'0' + v) << 16);
}

/* \DCIM\<nnn>SIGMA\<8-char stem>.JPG, the exact path the parked task reads
 * back.  27 characters plus NUL, inside sel_path[32].  The stem is eight raw
 * bytes inside a 4-aligned cap_name row, read as two packed words; every
 * store is an aligned word (the \.JPG tail would otherwise become an
 * unaligned str.w -- the v0.2.0 freeze). */
static void src_path_build(char *d, uint32_t f3, const char *name)
{
    const uint32_t *nw = (const uint32_t *)(const void *)name;

    put_word(d, 0, 0x4943445Cu);                          /* "\DCI" */
    put_word(d, 1, 0x00005C4Du | ((f3 & 0xFFFFu) << 16)); /* "M\dd" */
    put_word(d, 2, (f3 >> 16) | 0x47495300u);             /* "dSIG" */
    put_word(d, 3, 0x005C414Du | ((nw[0] & 0xFFu) << 24)); /* "MA\n" */
    put_word(d, 4, (nw[0] >> 8) | (nw[1] << 24));         /* "nnnn" */
    put_word(d, 5, (nw[1] >> 8) | 0x2E000000u);           /* "nnn." */
    put_word(d, 6, 0x0047504Au);                          /* "JPG\0" */
}

/* The camera stem is four prefix bytes plus four ASCII digits.  cap_name rows
 * are word-aligned, so the prefix is one word read. */
static uint32_t name_prefix(const char *name)
{
    return *(const uint32_t *)(const void *)name;
}

static uint32_t name_tail(const char *name)
{
    const char *t = name + 4;

    return (uint32_t)(t[0] - '0') * 1000u + (uint32_t)(t[1] - '0') * 100u +
           (uint32_t)(t[2] - '0') * 10u + (uint32_t)(t[3] - '0');
}

/* Four zero-padded ASCII digits packed little-endian, using the runtime
 * place[] table (no integer division). */
static uint32_t digits4(struct me_state *st, uint32_t v)
{
    uint32_t d = 0;
    int i;

    for (i = 0; i < 4; i++) {
        uint32_t n = 0;

        while (v >= st->place[i + 2]) {
            v -= st->place[i + 2];
            n++;
        }
        d |= ((uint32_t)('0' + n)) << (8 * i);
    }
    return d;
}

/* \DCIM\<nnn>SIGMA\<4-char prefix><4 digits>.JPG, the hook's output path.  The
 * folder and prefix are the first selected frame's, so the merged result lands
 * in its source's name system.  The four digits are the last used tail: the
 * hook increments them before its first open, producing max+1. */
static void out_path_build(char *d, uint32_t f3, uint32_t prefix, uint32_t num)
{
    put_word(d, 0, 0x4943445Cu);                          /* "\DCI" */
    put_word(d, 1, 0x00005C4Du | ((f3 & 0xFFFFu) << 16)); /* "M\dd" */
    put_word(d, 2, (f3 >> 16) | 0x47495300u);             /* "dSIG" */
    put_word(d, 3, 0x005C414Du | ((prefix & 0xFFu) << 24)); /* "MA\n" */
    put_word(d, 4, (prefix >> 8) | (num << 24));          /* "nnnn" */
    put_word(d, 5, (num >> 8) | 0x2E000000u);             /* "nnn." */
    put_word(d, 6, 0x0047504Au);                          /* "JPG\0" */
}

static int slot_arm_merge(struct me_state *st, int task)
{
    volatile uint32_t *p;
    int i, f0;
    uint32_t prefix, last;

    hook_check(st);
    if (!st->hook_present || !st->enabled || !selection_ok(st))
        return 0;

    /* Exact per-frame source paths and the output path, built into this
     * struct before the pointers are published.  The hook accepts a path
     * pointer only from [slot-0x3000, slot-0x2000), i.e. from me_state, so
     * these buffers must stay here.  S_SEL_FP keeps the numeric tails for the
     * camera Play fallback; duplicate tails across folders are distinct here. */
    for (i = 0; i < st->sel_count; i++) {
        int seq = st->sel_seq[i];
        int f = seq - st->cap_base;

        src_path_build(st->sel_path[i], folder3(st, st->cap_folder[f]),
                       st->cap_name[f]);
    }
    /* The output follows the first selected source's folder and 4-char
     * prefix.  The next free tail is one past the highest selected tail that
     * shares that prefix (mixed prefixes ignore the other names).  write_output
     * increments the digits before its first open, so seed the last used tail;
     * a max of 9999 wraps the increment to 0001, not 0000. */
    f0 = st->sel_seq[0] - st->cap_base;
    prefix = name_prefix(st->cap_name[f0]);
    last = name_tail(st->cap_name[f0]);
    for (i = 1; i < st->sel_count; i++) {
        int f = st->sel_seq[i] - st->cap_base;
        uint32_t t;

        if (name_prefix(st->cap_name[f]) != prefix)
            continue;
        t = name_tail(st->cap_name[f]);
        if (t > last)
            last = t;
    }
    out_path_build(st->out_path, folder3(st, st->cap_folder[f0]), prefix,
                   digits4(st, last >= 9999u ? 0u : last));

    p = hook_slot(st);
    if (!p)
        return 0;
    p[0] = ME_SLOT_MAGIC;
    p[SLOTW(ME_SLOT_MERGE)] = 0;
    p[SLOTW(ME_SLOT_LASTDEST)] = 0;
    p[SLOTW(ME_SLOT_FILENO)] = 0;
    p[SLOTW(ME_SLOT_FRAMES)] = (uint32_t)st->sel_count;
    p[SLOTW(ME_SLOT_BLEND)] = (uint32_t)st->blend;
    p[SLOTW(ME_SLOT_SEL_SEQ)] = (uint32_t)st->selected_seq;
    p[SLOTW(ME_SLOT_SEL_NUM)] = (uint32_t)st->selected_num;
    p[SLOTW(ME_SLOT_SEL_VALID)] = 1u;
    p[SLOTW(ME_SLOT_SEL_COUNT)] = (uint32_t)st->sel_count;
    for (i = 0; i < 5; i++)          /* clear the whole slot FP array */
        p[SLOTW(ME_SLOT_SEL_FP) + i] = 0;
    for (i = 0; i < st->sel_count; i++)
        p[SLOTW(ME_SLOT_SEL_FP) + i] = st->sel_fp[i];
    for (i = 0; i < ME_MAX_SEL; i++) /* clear the whole path pointer array */
        p[SLOTW(ME_SLOT_SEL_PATH) + i] = 0;
    for (i = 0; i < st->sel_count; i++)
        p[SLOTW(ME_SLOT_SEL_PATH) + i] =
            (uint32_t)(uintptr_t)st->sel_path[i];
    p[SLOTW(ME_SLOT_OUT_PATH)] = (uint32_t)(uintptr_t)st->out_path;
    p[SLOTW(ME_SLOT_PB_PTR)] = 0;   /* the hook resolves it in playback */
    p[SLOTW(ME_SLOT_CUR_FP)] = 0;
    p[SLOTW(ME_SLOT_CUR_IDX)] = 0xFFFFFFFFu;
    p[SLOTW(ME_SLOT_NEXT_IDX)] = 0;
    p[SLOTW(ME_SLOT_JUMPING)] = 0;
    p[SLOTW(ME_SLOT_TARGET_FP)] = 0;
    p[SLOTW(ME_SLOT_RETRIES)] = 0;
    p[SLOTW(ME_SLOT_LAST_FP)] = 0;
    p[SLOTW(ME_SLOT_ENTRY_DONE)] = 0;
    p[SLOTW(ME_SLOT_CONSUMED)] = 0;
    /* A new request must not expose the previous run's stage/progress: the UI
     * tick reads S_T_PROG in state 6/7, so a stale 100 would jump the bar, and
     * a pre-claim wedge stays distinguishable from a running merge.  Only the
     * diagnostic words are cleared; the task-owned buffers at 0x184..0x198 are
     * left for task_run. */
    p[SLOTW(ME_SLOT_T_STAGE)] = 0;
    p[SLOTW(ME_SLOT_T_FRAME)] = 0;
    p[SLOTW(ME_SLOT_T_ERR)] = 0;
    p[SLOTW(ME_SLOT_T_HB)] = 0;
    p[SLOTW(ME_SLOT_T_PROG)] = 0;
    slot_zero(p, ME_SLOT_MSG, ME_MSG_WORDS);
    __sync_synchronize();
    /* task: the parked task claims the slot (state 6) and runs the merge from
     * there; otherwise the camera-verified Play path waits at state 5. */
    p[SLOTW(ME_SLOT_STATE)] = (uint32_t)(task ? ME_HOOK_TASK_REQ : ME_HOOK_WAIT);

    st->merge_total = st->sel_count;
    st->merge_count = 0;
    st->merge_state = task ? ME_HOOK_TASK_REQ : ME_HOOK_WAIT;
    if (task) {
        st->prog_value = 0;
        post_i(st, V_PROG_W, 0);   /* the bar restarts at zero */
        st->prog_posted = 0;
    }
    return 1;
}

/* The camera menu setters alone.  Kept separate from slot_config(): opening
 * the page re-applies them after a persisted On without clearing the capture
 * window, and the boot thread no longer calls them (camera 2026-12-09). */
static int camera_setters(void)
{
    void *obj = FW_GET_OBJ();

    if (!obj)
        return 0;
    FW_SET_HDR(obj, 0, 1);
    FW_SET_FILL(obj, 0, 1);
    FW_SET_BKT_SUP(obj, 0, 1);     /* separate presses, no AE bracket */
    return 1;
}

static void status_set(struct me_state *st, int status)
{
    st->status = status;
    if (status == ST_CAPTURED) {
        int n = st->captured;
        st->status_text[0] = 'C';
        st->status_text[1] = 'a';
        st->status_text[2] = 'p';
        st->status_text[3] = 't';
        st->status_text[4] = 'u';
        st->status_text[5] = 'r';
        st->status_text[6] = 'e';
        st->status_text[7] = 'd';
        st->status_text[8] = ' ';
        st->status_text[9] = (char)('0' + (n > 9 ? 9 : n));
        st->status_text[10] = 0;
    } else if (status == ST_MERGING) {
        const char *s = "Developing ";
        int i = 0;
        int n = st->merge_count;
        int f = st->merge_total;
        while (s[i]) {
            st->status_text[i] = s[i];
            i++;
        }
        st->status_text[i++] = (char)('0' + (n > 9 ? 9 : n));
        st->status_text[i++] = '/';
        st->status_text[i++] = (char)('0' + (f > 9 ? 9 : f));
        st->status_text[i] = 0;
    } else if (status == ST_DONE) {
        /* The merge result is a BSS string: the pack's "Done" was too vague. */
        const char *s = "Merged";
        int i = 0;

        while (s[i]) {
            st->status_text[i] = s[i];
            i++;
        }
        st->status_text[i] = 0;
    }
}

static const char *status_ptr(struct me_state *st)
{
    if (st->status == ST_CAPTURED || st->status == ST_MERGING ||
        st->status == ST_DONE)
        return st->status_text;
    return txt(st, (uint32_t)T_IDLE + (uint32_t)st->status);
}

/* The hook owns the slot while a merge is armed or running; the UI must not
 * clear/rewrite the request (Reset) or reopen the picker mid-merge. */
static int merge_busy(struct me_state *st)
{
    return st->merge_state == ME_HOOK_WAIT ||
           st->merge_state == ME_HOOK_MERGING ||
           st->merge_state == ME_HOOK_TASK_REQ ||
           st->merge_state == ME_HOOK_TASK_RUN;
}

/* Reset may cancel an armed-but-not-started merge (state WAIT) and a task
 * request that has not been claimed; it must not clear the slot while the hook
 * or the parked task is actually running. */
static int merge_running(struct me_state *st)
{
    return st->merge_state == ME_HOOK_MERGING ||
           st->merge_state == ME_HOOK_TASK_RUN;
}

/* READY means "the explicit selection can be merged".  The captured count is
 * only a progress report; the selection is the sole merge count. */
static void status_from_capture(struct me_state *st)
{
    /* A finished merge keeps its message until a new Merge replaces it.  The
     * picker/Blend paths call this to recompute Ready/Captured; while the hook
     * still reports DONE that recomputation would overwrite "Merged". */
    if (st->status == ST_DONE && slot_state(st) == ME_HOOK_DONE)
        return;
    if (selection_ok(st))
        status_set(st, ST_READY);
    else if (st->captured > 0)
        status_set(st, ST_CAPTURED);
    else
        status_set(st, ST_ARMED);
}

/* Copy a short guard/guide message into BSS (the UI keeps the pointer). */
static void guide_set(struct me_state *st, const char *s)
{
    uint32_t i = 0;

    while (s[i] && i < sizeof(st->guide_text) - 1u) {
        st->guide_text[i] = s[i];
        i++;
    }
    st->guide_text[i] = 0;
}

/* The armed-but-idle footer: one Play press starts the merge, and a second
 * Play press leaves playback.  Do not use the half shutter (S1) to leave
 * playback after a merge: the stock S1 teardown wedges the screen manager
 * with a custom loader page beneath it (camera 2026-12-09).  Built in BSS so
 * the pack needs no text. */
static void guide_wait(struct me_state *st)
{
    guide_set(st, "Play to merge");
}

/* The hook's error path publishes a short completion text through slot[0xB4]
 * (the C's resident prog_text buffer).  Copy it into guide_text so the footer
 * shows it, and fall back to "Error" when nothing was written. */
static void guide_from_slot(struct me_state *st)
{
    volatile uint32_t *p = slot_ok(st);
    const char *s = 0;
    uint32_t i = 0;

    if (p && p[SLOTW(ME_SLOT_TEXT_PTR)])
        s = (const char *)(uintptr_t)p[SLOTW(ME_SLOT_TEXT_PTR)];
    if (!s || !s[0]) {
        guide_set(st, "Error");
        return;
    }
    while (s[i] && i < sizeof(st->guide_text) - 1u) {
        st->guide_text[i] = s[i];
        i++;
    }
    st->guide_text[i] = 0;
}

/* The merge-success footer: "Saved <basename>", where the basename is the last
 * 12 characters of the C-owned output path (the 8-char stem plus ".JPG").  The
 * hook rewrites the four digits in place before each open, so this is the name
 * actually written; the prefix is whatever the first source used.  No number
 * formatting happens here, and S_FILENO is not consulted.  Byte stores keep
 * every guide_text access safe (the path's 15-byte offset is not word
 * aligned).  "Saved " + 12 characters + NUL is 19 bytes, inside
 * guide_text[32]. */
static void guide_saved(struct me_state *st)
{
    volatile char *d = st->guide_text + 6;
    const volatile char *s = st->out_path + 15;
    int i;

    put_word(st->guide_text, 0, 0x65766153u);            /* "Save" */
    st->guide_text[4] = 'd';
    st->guide_text[5] = ' ';
    /* Volatile byte accesses: the path offset 15 is not word aligned and the
     * compiler would otherwise fold this into ldr.w/str.w (the v0.2.0 class
     * of unaligned access the alignment test rejects). */
    for (i = 0; i < 12; i++)
        d[i] = s[i];
    st->guide_text[18] = 0;
}

static const char *footer_text(struct me_state *st)
{
    if (st->merge_error)
        return st->guide_text;
    if (st->status == ST_DONE) {
        guide_saved(st);
        return st->guide_text;
    }
    if (st->merge_count == 0 && st->merge_state == ME_HOOK_WAIT) {
        guide_wait(st);
        return st->guide_text;
    }
    return txt(st, T_PAGE_HINT);
}

/* Logical row for a physical page slot (1..5), or -1 when the slot is empty.
 * page 1: Multi Exposure, Merge, Select, Blend, Status; page 2: Reset in
 * slot 1, slots 2-5 hidden.  A function, not a static const table: the v4
 * loader maps .text only, so a table would land in .rodata and never load. */
static int row_at(int page, uint32_t slot)
{
    if (page == 0)
        return slot >= 1u && slot <= 5u ? (int)slot - 1 : -1;
    if (page == 1)
        return slot == 1u ? 5 : -1;
    return -1;
}

static void init_rows(struct me_state *st)
{
    uint32_t i;

    for (i = 0; i < ME_ROWS; i++) {
        st->rows[i].name = T_BLANK;
        st->rows[i].kind = R_STATUS;
        st->rows[i].n = 0;
        st->rows[i].min = 0;
        st->rows[i].value = 0;
        st->rows[i].choice[0] = T_BLANK;
        st->rows[i].choice[1] = T_BLANK;
        st->rows[i].choice[2] = T_BLANK;
        st->rows[i].choice[3] = T_BLANK;
    }

    st->rows[0].name = T_MULTI;
    st->rows[0].kind = R_TOGGLE;
    st->rows[0].n = 2;
    st->rows[0].value = &st->enabled;
    st->rows[0].choice[0] = T_OFF;
    st->rows[0].choice[1] = T_ON;

    st->rows[1].name = T_MERGE;
    st->rows[1].kind = R_MERGE;

    st->rows[2].name = T_SELECT;
    st->rows[2].kind = R_SELECT;

    st->rows[3].name = T_BLEND;
    st->rows[3].kind = R_BLEND;
    st->rows[3].n = 4;
    st->rows[3].value = &st->blend;
    st->rows[3].choice[0] = T_ADD;
    st->rows[3].choice[1] = T_AVERAGE;
    st->rows[3].choice[2] = T_BRIGHTEST;
    st->rows[3].choice[3] = T_DARKEST;

    st->rows[4].name = T_STATUS;
    st->rows[4].kind = R_STATUS;

    st->rows[5].name = T_RESET;
    st->rows[5].kind = R_RESET;
}

static void init_state(struct me_state *st)
{
    uint32_t *p = (uint32_t *)st;
    uint32_t n = sizeof(*st) / 4;
    uint32_t i;

    for (i = 0; i < n; i++)
        p[i] = 0;

    st->magic = ME_MAGIC;
    st->format = 0;
    st->blend = 1;
    st->status = ST_IDLE;

    st->place[0] = 100000u;
    st->place[1] = 10000u;
    st->place[2] = 1000u;
    st->place[3] = 100u;
    st->place[4] = 10u;
    st->place[5] = 1u;
    st->sel_text[0] = '*';
    st->sel_text[1] = 0;

    /* "\fpSup\MEXP.CFG" in BSS: the v4 loader maps .text only. */
    put_word(st->cfg_path, 0, 0x5370665Cu);   /* "\fpS" */
    put_word(st->cfg_path, 1, 0x4D5C7075u);   /* "up\M" */
    put_word(st->cfg_path, 2, 0x2E505845u);   /* "EXP." */
    put_word(st->cfg_path, 3, 0x00474643u);   /* "CFG\0" */

    /* "OK toggle, MENU back" */
    st->sel_footer[0] = 'O';
    st->sel_footer[1] = 'K';
    st->sel_footer[2] = ' ';
    st->sel_footer[3] = 't';
    st->sel_footer[4] = 'o';
    st->sel_footer[5] = 'g';
    st->sel_footer[6] = 'g';
    st->sel_footer[7] = 'l';
    st->sel_footer[8] = 'e';
    st->sel_footer[9] = ',';
    st->sel_footer[10] = ' ';
    st->sel_footer[11] = 'M';
    st->sel_footer[12] = 'E';
    st->sel_footer[13] = 'N';
    st->sel_footer[14] = 'U';
    st->sel_footer[15] = ' ';
    st->sel_footer[16] = 'b';
    st->sel_footer[17] = 'a';
    st->sel_footer[18] = 'c';
    st->sel_footer[19] = 'k';
    st->sel_footer[20] = 0;

    st->cap_base = 0;
    st->cap_n = 0;
    st->merge_total = 0;

    /* "Multi Exposure" */
    put_word(st->title, 0, 0x746C754Du);
    put_word(st->title, 1, 0x78452069u);
    put_word(st->title, 2, 0x75736F70u);
    put_word(st->title, 3, 0x00006572u);

    init_rows(st);
}

/* --- \fpSup\MEXP.CFG ---------------------------------------------------- */
static void cfg_defaults(struct me_state *st)
{
    st->cfg.magic = ME_CFG_MAGIC;
    st->cfg.enabled = 0u;
    st->cfg.blend = 1u;
    st->cfg.version = ME_CFG_VERSION;
    st->cfg.check = st->cfg.magic ^ st->cfg.enabled ^ st->cfg.blend ^
                    st->cfg.version;
}

static int cfg_valid(const struct me_cfg *c)
{
    return c->magic == ME_CFG_MAGIC && c->version == ME_CFG_VERSION &&
           c->enabled <= 1u && c->blend <= 3u &&
           c->check == (c->magic ^ c->enabled ^ c->blend ^ c->version);
}

/* Rewrite the file from the in-RAM fields, mirroring the loader's own card
 * writer (svc_disabled_set): f_ctor with DRIVE_SD, mode 7 create/overwrite,
 * f_write, f_close, f_dtor.  The camera file API returns nonzero on success;
 * a failed write leaves the RAM values in force.  This is the only runtime
 * file write in the UI; it must not add a manager/volume lookup. */
static int cfg_write(struct me_state *st)
{
    uint32_t i;
    int ok;

    if (!st->svc)
        return 0;
    st->cfg.magic = ME_CFG_MAGIC;
    st->cfg.version = ME_CFG_VERSION;
    st->cfg.check = st->cfg.magic ^ st->cfg.enabled ^ st->cfg.blend ^
                    st->cfg.version;
    for (i = 0; i < 16u; i++)
        st->cfg_obj[i] = 0;

    FW_FCTOR(st->cfg_obj, ME_DRIVE_SD);
    ok = FW_FOPEN(st->cfg_obj, st->cfg_path, 7u) != 0;
    if (ok)
        ok = FW_FWRITE(st->cfg_obj, &st->cfg, sizeof st->cfg) != 0;
    FW_FCLOSE(st->cfg_obj);
    FW_FDTOR(st->cfg_obj, 2u);
    st->cfg_dirty = ok ? 0 : 1;
    return ok;
}

/* Read before slot_config(); a missing or invalid file is replaced with the
 * defaults, and the RAM defaults stay in force if that write fails. */
static void cfg_load(struct me_state *st)
{
    int n = -1;

    cfg_defaults(st);
    if (st->svc && st->svc->file_read)
        n = st->svc->file_read(st->svc, st->cfg_path, &st->cfg,
                               (uint32_t)sizeof st->cfg);
    if (n == (int)sizeof st->cfg && cfg_valid(&st->cfg)) {
        st->cfg_dirty = 0;
    } else {
        cfg_defaults(st);
        (void)cfg_write(st);       /* sets cfg_dirty on failure */
    }
    st->enabled = (int)st->cfg.enabled;
    st->blend = (int)st->cfg.blend;
}

static void slot_blank(struct me_state *st, uint32_t k)
{
    uint32_t j;

    post_i(st, V_VISIBLE(k), 0);
    post_i(st, V_LOCK(k), 1);
    post_s(st, V_N(k), txt(st, T_BLANK));
    post_s(st, V_A(k), txt(st, T_BLANK));
    for (j = 0; j < 3; j++)
        post_s(st, V_I(k, j), txt(st, T_BLANK));
    post_i(st, V_DEFAULT(k), 0);
    post_i(st, V_MAX(k), 0);
    post_i(st, V_POPH(k), 0);
    post_i(st, V_JUMP(k), 0);
    post_i(st, V_TOG(k), 0);
    post_i(st, V_TOFF(k), 0);
    post_i(st, V_TON(k), 0);
}

/* The 8-char capture stem (FP009262, SDIM9263, ...) for a sequence in the
 * window, or "Capture N" while the file-open hook has not filled the record.
 * A stem is exactly eight bytes with no terminator in the slot. */
static void name_build(struct me_state *st, char *d, int seq)
{
    const char *name = cap_name_at(st, seq);
    int i;

    if (name) {
        for (i = 0; i < 8; i++)
            d[i] = name[i];
        d[8] = 0;
    } else {
        d[0] = 'C';
        d[1] = 'a';
        d[2] = 'p';
        d[3] = 't';
        d[4] = 'u';
        d[5] = 'r';
        d[6] = 'e';
        d[7] = ' ';
        d[8] = (char)('0' + (seq > 9 ? 9 : seq));
        d[9] = 0;
    }
}

/* The Select row's value on FT_MEXP: "None" or "N selected". */
static void sel_name_build(struct me_state *st)
{
    volatile char *d = st->sel_name;

    if (st->sel_count == 0) {
        d[0] = 'N';
        d[1] = 'o';
        d[2] = 'n';
        d[3] = 'e';
        d[4] = 0;
    } else {
        int n = st->sel_count > 9 ? 9 : st->sel_count;

        d[0] = (char)('0' + n);
        d[1] = ' ';
        d[2] = 's';
        d[3] = 'e';
        d[4] = 'l';
        d[5] = 'e';
        d[6] = 'c';
        d[7] = 't';
        d[8] = 'e';
        d[9] = 'd';
        d[10] = 0;
    }
}

static void blend_page_fill(struct me_state *st);
static void blend_page_open(struct me_state *st);
static uint32_t blend_key(uintptr_t desc);

/* FT_MEPS: rows 1..4 are the newest four capture sequences.  Each row shows
 * the exact 8-char stem the file-open hook recorded ("Capture N" when the
 * record is still all zero) and a "*" when that sequence is selected.  OK
 * toggles and stays on the page; MENU is the only way back.  With no captures
 * row 1 stays visible as the focus/MENU anchor; row 5 is retired: kept in the
 * pack and never shown. */
static void select_page_fill(struct me_state *st)
{
    int count = st->captured;
    int start = sel_start(st);
    uint32_t k;

    for (k = 1; k <= (uint32_t)ME_MAX_SEL; k++) {
        int seq = start + (int)k - 1;

        if (seq >= 1 && seq <= count) {
            name_build(st, st->ring_name[k - 1u], seq);
            post_i(st, S_VISIBLE(k), 1);
            post_s(st, S_N(k), st->ring_name[k - 1u]);
            post_s(st, S_A(k),
                   selection_find(st, seq) >= 0
                       ? st->sel_text
                       : txt(st, T_BLANK));
        } else {
            st->ring_name[k - 1u][0] = 0;
            post_i(st, S_VISIBLE(k), 0);
            post_s(st, S_N(k), txt(st, T_BLANK));
            post_s(st, S_A(k), txt(st, T_BLANK));
        }
    }
    st->ring_name[4][0] = 0;
    post_i(st, S_VISIBLE(5), 0);
    post_s(st, S_N(5), txt(st, T_BLANK));
    post_s(st, S_A(5), txt(st, T_BLANK));

    if (count > 0) {
        post_s(st, S_OK, st->sel_footer);
    } else {
        /* No captures: keep a visible focus anchor so MENU stays reachable. */
        post_i(st, S_VISIBLE(1), 1);
        post_s(st, S_N(1), txt(st, T_NOFRAMES));
        post_s(st, S_A(1), txt(st, T_BLANK));
        post_s(st, S_OK, txt(st, T_PICK));
    }
}

static void select_page_open(struct me_state *st)
{
    refresh(st);
    cap_refresh(st);
    selection_default(st);
    selection_revalidate(st);
    select_page_fill(st);
    /* Anchor entry focus on row 1 even when the previous picker session left
     * MS_Focus on a row that is now hidden (an empty or shorter list).  Row 1
     * stays visible with no captures as the "No frames" anchor, so MENU is
     * always reachable: with no focused row the page's MENU action disappears
     * and MENU cannot return (camera finding).  Row 1 keeps the stock Y5_1 ids. */
    fpui_set(st->ui, S_FOCUS, ME_FOCUS_ROW);
    fpui_open(st->svc, txt(st, T_SELPAGE));
}

/* FT_MEBL: the four blend choices as popup-free jump rows.  The row whose
 * index equals st->blend shows "*" in the value column; OK opens the page and
 * a row key picks that blend and returns to FT_MEXP. */
static void blend_page_fill(struct me_state *st)
{
    uint32_t k;

    for (k = 1; k <= 4; k++) {
        post_s(st, B_N(k), txt(st, st->rows[3].choice[k - 1u]));
        post_s(st, B_A(k),
               st->blend == (int)(k - 1u) ? st->sel_text : txt(st, T_BLANK));
    }
    post_s(st, B_OK, txt(st, T_BLENDPICK));
}

static void blend_page_open(struct me_state *st)
{
    if (merge_busy(st))
        return;
    blend_page_fill(st);
    fpui_set(st->ui, B_FOCUS, ME_FOCUS_ROW);
    fpui_open(st->svc, txt(st, T_BLENDPAGE));
}

/* FT_MEBL row OK: its key is 1..4.  A pick writes the slot's blend field and
 * returns to the main page; MENU is the pack's Return request. */
static uint32_t blend_key(uintptr_t desc)
{
    struct me_state *st = ctx();
    uint32_t key;

    if (!st || !st->ui)
        return 0;

    key = fpui_value(desc);
    if (key >= 1u && key <= 4u && !merge_busy(st)) {
        volatile uint32_t *p;
        int old = st->blend;

        st->blend = (int)key - 1;
        st->cfg.blend = (uint32_t)st->blend;
        st->merge_error = 0;
        p = hook_slot(st);
        if (p)
            p[SLOTW(ME_SLOT_BLEND)] = (uint32_t)st->blend;
        if (st->enabled)
            status_from_capture(st);
        else
            status_set(st, ST_IDLE);
        if (st->blend != old)
            (void)cfg_write(st);
        refresh(st);
        fpui_set(st->ui, B_KEY, 0);
        fpui_open(st->svc, txt(st, T_PAGE));
    } else {
        fpui_set(st->ui, B_KEY, 0);
    }
    return 0;
}

/* Drive the visible footer progress bar from the UI thread.  MX_ProgW (159) is
 * the bar in 0..300 design units (0..100% x 3), bound to the fill's
 * objectBase size[0] and drawRect rect[2].  MX_Prog (157) is the legacy 0..100
 * echo: the parked task no longer posts it, and the C never posts it either. */
/* Post the current progress value if it changed.  The caller decides whether
 * posting is allowed (refresh never posts while the hook/task is busy; the page
 * tick relays the task's S_T_PROG during 6/7).  The bar value is the 0..100
 * echo scaled into the pack's 0..300 design units. */
static void prog_emit(struct me_state *st)
{
    uint32_t raw;
    int saved;

    if (!st->ui)
        return;
    raw = (uint32_t)st->prog_value * 3u;
    if (raw == st->prog_posted)
        return;
    saved = st->in_refresh;
    st->in_refresh = 1;
    post_i(st, V_PROG_W, raw);
    st->prog_posted = raw;
    st->in_refresh = saved;
}

static void prog_post(struct me_state *st)
{
    if (merge_busy(st))
        return;
    prog_emit(st);
}

/* MX_Prog (V_PROG 157) watcher: kept as a UI-thread trigger.  The parked task
 * no longer posts MX_Prog (it only writes S_T_PROG), so this fires only if a
 * driver posts it notifyingly.  It clamps to 0..100 and, on a terminal slot
 * state or a changed merge count/state, refreshes the page: the menu then
 * shows Developing k/N, Merged/Saved or the task's error text.  The visible bar
 * is MX_ProgW (159), posted by prog_emit on the tick; in_refresh suppresses
 * this watcher while that post runs. */
static uint32_t prog_key(uintptr_t desc)
{
    struct me_state *st = ctx();
    uint32_t v, hs, mc;

    if (!st || st->in_refresh)
        return 0;
    v = fpui_value(desc);
    if (v > 100u)
        v = 100u;
    st->prog_value = v;

    hs = (uint32_t)slot_state(st);
    mc = (uint32_t)slot_merge_count(st);
    if ((hs == (uint32_t)ME_HOOK_ERROR && !st->merge_error) ||
        (hs == (uint32_t)ME_HOOK_DONE && st->merge_state != ME_HOOK_DONE) ||
        (int)hs != st->merge_state || (int)mc != st->merge_count) {
        int saved = st->in_refresh;

        st->in_refresh = 1;
        refresh(st);
        st->in_refresh = saved;
    }
    return 0;
}

/* Page tick: the pack's timerEvent flips MX_Tick through the notifying setter,
 * so this runs on the UI thread about five times a second while the menu page
 * is active.  The parked task runs without any GUI call and only writes
 * S_T_PROG, so the tick is the primary driver for its states: it publishes the
 * Status row, the footer and (only on change) the visible footer bar MX_ProgW
 * (159, 0..300 design units).  MX_Prog (157) stays the legacy echo; the C never
 * posts it.  The tick stays light: no row loop, no page/text repaint.
 *
 *   6/7  Developing k/N from S_MERGE, bar from S_T_PROG (x3 -> MX_ProgW)
 *   3    Merged / "Saved <basename>", bar 300
 *   4    Error and the task's slot-0xB4 text (bar keeps its last value)
 *   2/5  the legacy playback states: left to the playback/refresh paths
 */
static uint32_t mexp_tick(uintptr_t desc)
{
    struct me_state *st = ctx();
    volatile uint32_t *p;
    int hs, saved;

    (void)desc;
    if (!st || !st->ui || st->in_refresh)
        return 0;
    p = slot_ok(st);
    if (!p)
        return 0;
    hs = (int)p[SLOTW(ME_SLOT_STATE)];

    saved = st->in_refresh;
    st->in_refresh = 1;

    if (hs == ME_HOOK_ERROR) {
        st->merge_state = hs;
        if (!st->merge_error) {
            guide_from_slot(st);
            st->merge_error = 1;
            status_set(st, ST_ERROR);
            post_s(st, V_A(5), status_ptr(st));
            post_s(st, V_OK, footer_text(st));
        }
    } else if (hs == ME_HOOK_DONE) {
        st->merge_state = hs;
        if (st->status != ST_DONE) {
            status_set(st, ST_DONE);
            post_s(st, V_A(5), status_ptr(st));
            post_s(st, V_OK, footer_text(st));
        }
        st->prog_value = 100;
        prog_emit(st);
    } else if (hs == ME_HOOK_TASK_REQ || hs == ME_HOOK_TASK_RUN) {
        uint32_t pp = p[SLOTW(ME_SLOT_T_PROG)];
        int mc = (int)p[SLOTW(ME_SLOT_MERGE)];
        int changed = st->merge_state != hs || st->merge_count != mc;

        st->merge_state = hs;
        if (st->merge_total == 0)
            st->merge_total = st->sel_count;
        st->merge_count = mc;
        if (pp > 100u)
            pp = 100u;
        if (changed) {
            status_set(st, ST_MERGING);
            post_s(st, V_A(5), status_ptr(st));
            post_s(st, V_OK, footer_text(st));
        }
        st->prog_value = pp;
        prog_emit(st);
    }

    st->in_refresh = saved;
    return 0;
}

/* The compiled body must fit the fixed 0x4000 hook split.  refresh() is the
 * size hot spot because -O2 unrolls the five-slot row loop and its
 * three-item value loops; minsize keeps the same logic in a loop.
 */
static void refresh(struct me_state *st) __attribute__((minsize));
static void refresh(struct me_state *st)
{
    uint32_t k;

    if (!st->ui)
        return;

    if (st->enabled && st->hook_present && !st->merge_error) {
        int hs = slot_state(st);
        int n;

        st->merge_state = hs;
        if (hs == ME_HOOK_ERROR) {
            /* The hook/ task published why it failed; the footer shows it. */
            guide_from_slot(st);
            st->merge_error = 1;
            status_set(st, ST_ERROR);
        } else if (hs == ME_HOOK_DONE) {
            status_set(st, ST_DONE);
        } else if (hs == ME_HOOK_WAIT || hs == ME_HOOK_MERGING ||
                   hs == ME_HOOK_TASK_REQ || hs == ME_HOOK_TASK_RUN) {
            if (st->merge_total == 0)
                st->merge_total = st->sel_count;
            st->merge_count = slot_merge_count(st);
            status_set(st, ST_MERGING);
        } else {
            n = slot_capture(st);
            if (n != st->captured) {
                st->captured = n;
                /* A new capture sequence clears the finished merge bar: the
                 * hook re-arms lazily on the first save after a merge, and
                 * the bar must restart with that sequence. */
                st->prog_value = 0;
                cap_refresh(st);
                selection_default(st);
                selection_revalidate(st);
                status_from_capture(st);
            } else if (st->status >= ST_DEVELOPING) {
                status_from_capture(st);
            }
        }
    } else if (st->merge_error) {
        status_set(st, ST_ERROR);
    }

    /* slot 0 is the title row while paged */
    post_i(st, V_VISIBLE(0), 0);
    post_i(st, V_LOCK(0), 1);

    for (k = 1; k < ME_SLOTS; k++) {
        int i = row_at(st->page, k);
        struct mrow *r;
        uint32_t j;
        uint32_t sel = 0;

        if (i < 0) {
            slot_blank(st, k);
            continue;
        }

        r = &st->rows[i];
        post_i(st, V_VISIBLE(k), 1);
        post_i(st, V_LOCK(k), 0);
        post_s(st, V_N(k), txt(st, r->name));

        if (r->kind == R_TOGGLE) {
            /* Single-press On/Off; the row is a popup-free jump row (key 42),
             * so no Max/PopH/items and no native popup. */
            uint32_t v = (uint32_t)*r->value;
            if (v < r->min)
                v = r->min;
            sel = v - r->min;
            if (sel >= r->n)
                sel = r->n - 1u;
            post_s(st, V_A(k), txt(st, r->choice[sel]));
            post_i(st, V_DEFAULT(k), 0);
            post_i(st, V_MAX(k), 0);
            post_i(st, V_POPH(k), 0);
            for (j = 0; j < 3; j++)
                post_s(st, V_I(k, j), txt(st, T_BLANK));
        } else if (r->kind == R_BLEND) {
            uint32_t v = (uint32_t)*r->value;

            if (v > 3u)
                v = 1u;
            sel = v;
            post_s(st, V_A(k), txt(st, r->choice[sel]));
            post_i(st, V_DEFAULT(k), sel);
            post_i(st, V_MAX(k), 0);
            post_i(st, V_POPH(k), 0);
            for (j = 0; j < 3; j++)
                post_s(st, V_I(k, j), txt(st, T_BLANK));
        } else {
            const char *value = txt(st, T_BLANK);

            if (r->kind == R_STATUS) {
                value = status_ptr(st);
            } else if (r->kind == R_SELECT) {
                sel_name_build(st);
                value = st->sel_name;
            }
            post_s(st, V_A(k), value);
            post_i(st, V_DEFAULT(k), 0);
            post_i(st, V_MAX(k), 0);
            post_i(st, V_POPH(k), 0);
            for (j = 0; j < 3; j++)
                post_s(st, V_I(k, j), txt(st, T_BLANK));
        }

        post_i(st, V_JUMP(k),
               (r->kind == R_TOGGLE || r->kind == R_SELECT ||
                r->kind == R_BLEND) ? 1u : 0u);
        post_i(st, V_TOG(k), 0);
        post_i(st, V_TOFF(k), 0);
        post_i(st, V_TON(k), 0);
    }

    post_s(st, V_PAGE, txt(st, st->page == 0 ? T_PAGE1 : T_PAGE2));
    post_i(st, V_TITLE, 1);          /* paged: title row visible */
    post_i(st, V_HEAD, 0);
    post_s(st, V_VERSION, txt(st, T_VER));
    post_s(st, V_OK, footer_text(st));
    /* The visible footer bar MX_ProgW (159) is 0 when idle.  prog_emit scales
     * the 0..100 echo into 0..300 design units and posts only on change.  While
     * the hook or the parked task owns the merge, refresh must not post the
     * bar: prog_post gates on merge_busy.  MX_Prog (157) is the legacy echo;
     * the task only writes S_T_PROG and never posts it here. */
    if (st->prog_value > 100u)
        st->prog_value = 100u;
    prog_post(st);

    for (k = 1; k <= 7; k++) {
        post_i(st, V_TAB(0, k), k <= ME_PAGES ? 1 : 0);
        post_i(st, V_TAB(1, k), k == (uint32_t)st->page + 1u ? 1 : 0);
        post_i(st, V_TAB(2, k), (k - 1u) * 512u);
        post_i(st, V_TAB(3, k), 512u);
    }
}

static void page_set(struct me_state *st, int p)
{
    if (p < 0 || p >= (int)ME_PAGES)
        return;
    st->page = p;
    refresh(st);
    /* Keep focus on the page-tab row (3451): Down then starts at slot 1 and
     * Left/Right stay with the sup instead of the stock pager. */
    fpui_set(st->ui, V_FOCUS, ME_FOCUS_ROW);
}

static void merge_start(struct me_state *st)
{
    if (merge_busy(st))
        return;

    refresh(st);
    cap_refresh(st);
    selection_default(st);
    selection_revalidate(st);

    if (!st->hook_present || !st->enabled) {
        st->merge_error = 1;
        guide_set(st, "Enable first");
        status_set(st, ST_ERROR);
        refresh(st);
        return;
    }
    /* No named capture is a numbers problem first: a count-hook save whose
     * file open was rejected (SDIM prefix, odd stem) leaves the name record
     * all zero, so cap_n can be positive while nothing is selectable. */
    if (st->cap_n == 0 || st->sel_auto_nums == 0) {
        st->merge_error = 1;
        guide_set(st, "No numbers");
        status_set(st, ST_ERROR);
        refresh(st);
        return;
    }
    if (st->sel_count < 2) {
        st->merge_error = 1;
        guide_set(st, "Pick 2-4");
        status_set(st, ST_ERROR);
        refresh(st);
        return;
    }
    if (!selection_ok(st)) {
        st->merge_error = 1;
        guide_set(st, "No numbers");
        status_set(st, ST_ERROR);
        refresh(st);
        return;
    }
    /* The Play fallback (task_ok = 0) can only jump by numeric file number:
     * it cannot address two frames whose tails collide across folders, nor a
     * name whose tail is 0000.  Refuse cleanly instead of arming a merge the
     * hook would abort at state 4. */
    if (!st->task_ok && !playback_selectable(st)) {
        st->merge_error = 1;
        guide_set(st, "Playback unsupported");
        status_set(st, ST_ERROR);
        refresh(st);
        return;
    }

    if (!slot_arm_merge(st, ME_TASK_FLOW && st->task_ok)) {
        st->merge_error = 1;
        guide_set(st, "Merge busy");
        status_set(st, ST_ERROR);
        refresh(st);
        return;
    }
    st->merge_error = 0;
    st->merge_count = 0;
    st->merge_total = st->sel_count;
    status_set(st, ST_MERGING);
    refresh(st);
}

/* FT_MEPS row OK: its key is 1..4 (the list rows' own FT_Key contract).  A
 * toggle stays on the picker; MENU is the pack's Return request.  Row 5 is
 * never visible, so key 5 is ignored. */
static uint32_t meps_key(uintptr_t desc)
{
    struct me_state *st = ctx();
    uint32_t key;

    if (!st || !st->ui)
        return 0;

    key = fpui_value(desc);
    if (key >= 1u && key <= (uint32_t)ME_MAX_SEL) {
        int count = st->captured;
        int start = sel_start(st);
        int seq = start + (int)key - 1;

        if (seq >= 1 && seq <= count)
            selection_toggle(st, seq);
        select_page_fill(st);
        refresh(st);
    }

    fpui_set(st->ui, S_KEY, 0);
    return 0;
}

/* Single-press On/Off (page-1 slot 1, key 42): reset the capture window and
 * selection, re-arm the slot, apply the camera setters, persist the choice. */
static void enabled_set(struct me_state *st, int on)
{
    st->enabled = on ? 1 : 0;
    st->cfg.enabled = (uint32_t)st->enabled;
    st->captured = 0;
    st->merge_error = 0;
    selection_clear(st);
    st->cap_n = 0;
    st->cap_base = 0;
    slot_config(st);
    st->cam_applied = camera_setters() ? st->enabled : 0;
    status_set(st, st->enabled ? ST_ARMED : ST_IDLE);
    (void)cfg_write(st);
    refresh(st);
}

/* Reset row: back to Idle with no captures or selection.  The hook's own
 * handle/output fields survive; slot_clear leaves S_ACC/S_HANDLE for the
 * hook to free and clear on its next non-merging pass. */
static void mexp_reset(struct me_state *st)
{
    int was_on = st->enabled || st->cfg.enabled != 0u;

    st->enabled = 0;
    st->cfg.enabled = 0u;
    st->captured = 0;
    st->merge_count = 0;
    st->merge_state = 0;
    st->merge_error = 0;
    selection_clear(st);
    st->cap_n = 0;
    st->cap_base = 0;
    slot_clear(st);
    camera_setters();
    st->cam_applied = 0;
    status_set(st, ST_IDLE);
    if (was_on)
        (void)cfg_write(st);
    refresh(st);
}

static uint32_t mexp_key(uintptr_t desc)
{
    struct me_state *st = ctx();
    uint32_t key;

    if (!st || !st->ui)
        return 0;

    key = fpui_value(desc);
    if (key == 10u || key == 11u) {
        page_set(st, st->page + (key == 11u ? 1 : -1));
    } else if (key >= 42u && key <= 46u) {
        int i = row_at(st->page, key - 41u);

        if (i >= 0) {
            switch (st->rows[i].kind) {
            case R_TOGGLE:
                if (!merge_busy(st))
                    enabled_set(st, !st->enabled);
                break;
            case R_SELECT:
                if (!merge_busy(st))
                    select_page_open(st);
                break;
            case R_BLEND:
                if (!merge_busy(st))
                    blend_page_open(st);
                break;
            case R_MERGE:
                merge_start(st);
                break;
            case R_RESET:
                if (!merge_running(st))
                    mexp_reset(st);
                break;
            default:
                break;
            }
        }
    }

    fpui_set(st->ui, V_KEY, 0);
    return 0;
}

static int mexp_open(void *arg)
{
    struct me_state *st = (struct me_state *)arg;

    if (!st->ui)
        return SL_BADARG;

    st->page = 0;
    slot_publish_ui(st);
    /* A boot-thread task_create can fail while the pack is still settling;
     * retry once per page open and re-publish when it works. */
    if (!st->task_ok) {
        task_create(st);
        if (st->task_ok)
            slot_publish_ui(st);
    }
    selection_revalidate(st);
    /* Persisted On: apply HDR/fill/bracket off here, on the UI thread, not on
     * the boot thread.  A failed lookup retries on the next page open. */
    if (st->enabled && !st->cam_applied && camera_setters())
        st->cam_applied = 1;
    if (st->cfg_dirty)
        (void)cfg_write(st);       /* retry a failed save on a safe UI entry */
    if (!st->merge_error) {
        if (st->enabled && st->hook_present &&
            slot_state(st) == ME_HOOK_DONE)
            status_set(st, ST_DONE);
        else if (st->enabled && st->captured > 0)
            status_from_capture(st);
        else
            status_set(st, st->enabled ? ST_ARMED : ST_IDLE);
    }
    refresh(st);
    fpui_set(st->ui, V_FOCUS, ME_FOCUS_ROW);   /* the page-tab row, not the tab bar */
    return fpui_open(st->svc, txt(st, T_PAGE));
}

/* "\fpSup\MultiExposure_v0.9.1.BIN" -> "\fpSup\UI\..." */
static int ui_path(char *out, const char *self)
{
    uint32_t n = 0;
    uint32_t cut = 0;
    uint32_t o = 0;
    uint32_t i;

    while (self[n]) {
        if (self[n] == '\\')
            cut = n;
        n++;
    }
    if (!cut || n + 4u > 64u)
        return 0;

    for (i = 0; i <= cut; i++)
        out[o++] = self[i];
    out[o++] = 'U';
    out[o++] = 'I';
    out[o++] = '\\';
    for (i = cut + 1u; i <= n; i++)
        out[o++] = self[i];
    return 1;
}

/* The FT4S pack build.py appended to this same FSB4 file, viewed through the
 * block's alias.  The loader passes the cached alias (SL_F_CACHED_OK), so the
 * pack is already where fpui_install() wants it; the uncached range guard is
 * only for a loader that runs the sup uncached.  No copy, no publish: the
 * loader published the block before sup_entry. */
static const void *mexp_embedded_ui(void *block, uint32_t file_len)
{
    uintptr_t p;
    uint32_t a;

    if (!ME_UI_PACK_SIZE || ME_UI_PACK_OFF > file_len ||
        ME_UI_PACK_SIZE > file_len - ME_UI_PACK_OFF)
        return 0;
    p = (uintptr_t)block + ME_UI_PACK_OFF;
    a = (uint32_t)p;
    if (a < SL_ALIAS) {
        if (a < 0x40000000u || a >= 0x80000000u)
            return 0;
        p = (uintptr_t)(a + SL_ALIAS);
    }
    return fpui_file((const void *)p) ? (const void *)p : 0;
}

int sup_entry(void *block, const struct sl_svc *svc, const char *path)
{
    const struct sl4_header *h = (const struct sl4_header *)block;
    struct me_state *st = state_of(block);
    const void *ui;

    if (st->magic != ME_MAGIC)
        init_state(st);

    st->svc = svc;
    st->ui = 0;
    st->page = 0;
    /* Read \fpSup\MEXP.CFG before slot_config: the install re-zeroes the slot,
     * so the persisted On/Off and Blend must be in RAM first.  Missing/invalid
     * files are replaced with the defaults; a failed card access leaves the
     * RAM defaults. */
    cfg_load(st);
    st->hook_ptr = mexp_install_hook(block, svc);
    st->hook_present = st->hook_ptr != 0;
    /* The install re-zeroes the slot on every boot.  Re-sync it to the
     * persisted On/Off choice so a warm re-entry does not show On over an idle
     * slot, and drop the capture window/selection the slot no longer holds. */
    slot_config(st);
    /* Do not run the camera setters on the boot thread: the persisted-On boot
     * apply was the intermittent boot instability.  mexp_open() applies them on
     * the UI thread once the camera is up. */
    st->cam_applied = 0;

    st->jump.kind = SL_ROW_JUMP;
    st->jump.n_choices = 0;
    st->jump.title = st->title;
    st->jump.value = 0;
    st->jump.get = 0;
    st->jump.set = 0;
    st->jump.choices = 0;
    st->jump.open = mexp_open;
    st->jump.arg = st;
    if (svc->page_add(svc, &st->jump) < 0)
        return SL_RELEASE;

    if (svc->version < 6u)
        return SL_KEEP;

    ui = mexp_embedded_ui(block, h->file_len);
    if (ui && fpui_install(svc, ui) != 0)
        ui = 0;
    if (!ui) {
        if (!ui_path(st->uipath, path))
            return SL_KEEP;
        ui = fpui_read(svc, st->uipath);
        if (!ui || fpui_install(svc, ui))
            return SL_KEEP;
    }

    st->ui = ui;
    slot_publish_ui(st);      /* only now is the pack's MX_Prog name known */
    /* Park the merge task only after the pack is installed: its completion
     * text needs slot 0xB4.  A failed create is retried on the next page
     * open. */
    task_create(st);
    slot_publish_ui(st);      /* 0xB8 now carries the task id */
    *(volatile uint32_t *)(uintptr_t)&mexp_ctx = (uint32_t)(uintptr_t)st;
    fpui_watch(ui, V_KEY, &mexp_key);
    fpui_watch(ui, S_KEY, &meps_key);
    fpui_watch(ui, B_KEY, &blend_key);
    fpui_watch(ui, V_PROG, &prog_key);
    fpui_watch(ui, V_TICK, &mexp_tick);
    refresh(st);

    return SL_KEEP;
}
