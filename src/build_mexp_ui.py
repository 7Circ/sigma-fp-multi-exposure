#!/usr/bin/env python3
"""Build the Multi Exposure submenu page pack (FT4S) for Loader v4.

    python3 build_mexp_ui.py [--out FILE]

The page is a copy of the fpSup home page structure (title row + five slots,
paged) with its variables renamed MX_ so it cannot collide with FPSUP.BIN.
The C sup installs it with fpsup_ui and fills the slots.  build.py appends this
pack to the combined sup, so the default output is the v0.9.0 UI pack that the
single-BIN build consumes.

v0.9.0: page 1 slot 1 (Multi Exposure) is a popup-free jump/key row (key 42,
MX_Jump1=1) for the single-press On/Off toggle.  FT_MEPS has no select-all row:
rows 1-4 are the newest four captures and row 5 is retired (kept in the pack,
never shown).  The sup selects the visible frames by default when the capture
window changes.
"""

import argparse
import pathlib
import struct
import sys

HERE = pathlib.Path(__file__).resolve().parent
FPSUP = pathlib.Path("/tmp/opencode/fpSup")
TAB = FPSUP / "fpSup" / "uishare" / "tab"
sys.path.insert(0, str(TAB))
sys.path.insert(0, str(FPSUP / "fpSup" / "loader-v4"))
sys.path.insert(0, str(FPSUP / "research" / "ui" / "tools" / "arm_text"))

import build_fp4 as B  # noqa: E402
import ft6_page as F  # noqa: E402
import home4_page as H  # noqa: E402
import manage_page as MP  # noqa: E402
from ft6_page import put, u32  # noqa: E402

PAGE = "FT_MEXP"
SEL_PAGE = "FT_MEPS"
BLEND_PAGE = "FT_MEBL"
MACHINE = B.HOME_MACHINE
GO_VAR = "FT_Go"
PROG_VAR = "MX_Prog"
PROG_W_VAR = "MX_ProgW"
TICK_VAR = "MX_Tick"
TICK_MS = 200

# The first eight entries must match home4_page.HOME_TEXTS because
# home_vars() uses their indices for the first values.  The rest are ours.
TEXTS = list(B.HOME_TEXTS) + [
    "Multi Exposure",  # T_MULTI 8
    "Format",
    "Blend",
    "Reset",
    "Status",
    "JPEG",
    "DNG",
    "Add",
    "Average",
    "Brightest",
    "Idle",
    "Armed",
    "Captured",
    "Ready",
    "Developing",
    "Done",
    "Error",
    "v0.9.0",
    "1 / 2",
    "2 / 2",
    PAGE,  # the name fpui_open() gets from this page's text table
    "Merge",
    "Select",
    "FT_MEPS",  # T_SELPAGE: the dedicated capture-picker page's name
    "Pick frame",
    "No frames",
    "Darkest",
    "FT_MEBL",  # T_BLENDPAGE: the blend picker page's name
    "Pick blend",
]


def enter_on_row(pg, target):
    """Entry focus on the page-tab row (ROW_ITEM), not the stock tab bar.

    enter_on_tabs() lands entry focus on TAB_FOCUS (55), the stock tab bar.
    There the firmware's own pager swallows Left/Right and flips to an empty
    physical page (blank screen); only the page-tab row's own Left/Right events
    write FT_Key, which the sup watches.  For this custom page the sup owns the
    slots, so entry must land on the row that pages them (camera 2026-12-03).
    """
    seq = pg.seq
    at = next(
        i
        for i, r in enumerate(seq)
        if len(r) >= 32
        and u32(r, 0) == 0x10006
        and F.pool_name(pg, r) == "screenEvent"
        and any(
            F.pool_name(pg, a) == "controlFocus"
            for a in seq[i + 1 : i + 1 + u32(r, 16)]
        )
    )
    ev = seq[at]
    acts = seq[at + 1 : at + 1 + u32(ev, 16)]
    focus = next(a for a in acts if F.pool_name(pg, a) == "controlFocus")
    F.check(
        u32(focus, 28) == 1 and pg.pool.text(u32(focus, 40)) == MP.FOCUS,
        "screen-enter focus is not first / not FT_Focus",
    )
    for a in acts:
        put(a, 28, u32(a, 28) + 1)
    w = pg.write(u32(focus, 20), u32(focus, 24), 1, MP.FOCUS, target)
    seq.insert(at + 1, w)
    pg.added.append(w)  # counted in the allocation header
    put(ev, 16, u32(ev, 16) + 1)


def divert_focus(pg, frm, to):
    """Move every controlFocus that targets `frm` to `to`.

    With entry on the page-tab row, UP from it would still reach the stock tab
    bar (55) and its pager; retarget those jumps at the row itself so the bar
    is unreachable and L/R always pages through the sup.
    """
    n = 0
    for r in pg.seq:
        if len(r) >= 44 and F.pool_name(pg, r) == "controlFocus" and u32(r, 40) == frm:
            put(r, 40, to)
            n += 1
    print(f"diverted {n} controlFocus {frm} -> {to}")


def retarget_up(pg, target, to):
    """Point every row's Up keyEvent at `to` instead of `target`.

    The donor's rows do not step up one row: each Up is a controlFocus to the
    page root (object 1), which the firmware resolves to the header tab bar
    (55) -- and that bar's Left/Right flip the stock pager to an empty physical
    page.  Redirecting Up at the page-tab row makes the top row a stop, so 55
    is never focused.  (controlFocus to 1 here is the root, not a target=1 row;
    Down uses a targetless controlFocus, i.e. "next", and is left alone.)
    """
    seq = pg.seq
    i = 0
    n = 0
    while i < len(seq):
        r = seq[i]
        if (
            len(r) >= 24
            and u32(r, 0) == 0x10006
            and F.pool_name(pg, r) == "keyEvent"
            and pg.pool.text(u32(r, 20)) == "Up"
        ):
            cnt = u32(r, 16)
            for a in seq[i + 1 : i + 1 + cnt]:
                if (
                    len(a) >= 44
                    and F.pool_name(pg, a) == "controlFocus"
                    and u32(a, 40) == target
                ):
                    put(a, 40, to)
                    n += 1
            i += 1 + cnt
        else:
            i += 1
    print(f"retargeted {n} Up controlFocus {target} -> {to}")


def inert_keys(pg, objid, keys):
    """Drop every action from `objid`'s listed keyEvents, making them no-ops.

    Focus 55 (the stock tab bar) is still part of the donor's focus graph and
    can be reached with Up; its Left/Right carry controlAppState "Menu01" /
    "Menu12", the stock pager flip that shows an empty physical page.  The sup
    owns paging through the page-tab row, so the bar's horizontal keys are
    cleared: whatever reaches 55, Left/Right can no longer leave the page.
    (Do not touch Up/Down there; they only move focus.)
    """
    seq = pg.seq
    i = 0
    removed = 0
    while i < len(seq):
        r = seq[i]
        if (
            len(r) >= 24
            and u32(r, 0) == 0x10006
            and F.pool_name(pg, r) == "keyEvent"
            and u32(r, 24) == objid
            and pg.pool.text(u32(r, 20)) in keys
        ):
            cnt = u32(r, 16)
            del seq[i + 1 : i + 1 + cnt]
            put(r, 16, 0)
            removed += cnt
            i += 1
        else:
            i += 1
    print(f"inert_keys obj {objid} {sorted(keys)}: removed {removed} actions")


def rename(name):
    """FT_* -> MX_*, except the main page's FT_Go request variable and the
    global logo image names registered by FPSUP.BIN."""
    if name.startswith("FT_") and name != GO_VAR and not name.startswith("FT_LOGO64_"):
        return "MX_" + name[3:]
    return name


def select_row(pg, k):
    """Main page slot k: a popup-free JUMP row (Y5_1 donor) showing the slot's
    FT_N<k> / FT_A<k> and its FT_Jump<k> arrow, its Right/OK writing
    FT_Key = 41 + k."""
    out, m = MP.jump_row(pg, k, " ", focus=MP.FOCUS)
    item = m[F.ROW_ITEM]
    name = m[F.ROW_NAME]
    # Name: the slot's name variable instead of the literal.
    t = out[F.comp(out, F.by_object(out)[name], "drawText", pg.pool)]
    f = F.text_field(t, pg.pool, pg.schemas)[0]
    put(t, f, 0)
    t[f + 4] = 0
    pg.bind(out, name, f"FT_N{k}", u32(t, 24), "text")
    by = F.by_object(out)
    kids = {
        pg.pool.text(u32(out[by[o][0]], 28)): o
        for o in by
        if pg.objs.get(next(old for old, new in m.items() if new == o), {}).get(
            "parent"
        )
        == F.ROW_ITEM
    }
    # The donor row's one visible affordance here is Icon02 = font_G_3dot
    # ("opens another page"), which the JUMP row keeps: it sits in the same
    # right column as the value.  Move it offscreen, as build_page does for
    # the stock title dot; Cursor01 (the focus cursor) stays.
    dots = kids["Icon02"]
    img = out[F.comp(out, by[dots], "drawImage", pg.pool)]
    images = [
        off
        for off, kind in F.P.typed_fields(bytes(img), pg.pool, pg.schemas)
        if kind in ("str", "text") and pg.pool.text(u32(img, off)) == "font_G_3dot"
    ]
    F.check(len(images) == 1, 'the "..." image name')
    db = F.comp(out, F.by_object(out)[dots], "objectBase", pg.pool)
    MP.move_hidden(out[db])
    F.check(
        struct.unpack_from(">f", out[db], 32)[0] == 3000.0,
        "the three-dot indicator is still on the row",
    )
    # The More arrow marks a page jump.  home4_page.setting_row binds the
    # Cursor02 font_G_option image (m[30019]); this row's KEEP_ROW donor has
    # no 30019, so its arrow is the Cursor01 font_G_option child (object 3457,
    # x = 978).  Bind its opacity too: the C posts V_JUMP = 1 for R_SELECT /
    # R_BLEND, and without a binding nothing consumes it.
    arrow = m[3457]
    ab = out[F.comp(out, F.by_object(out)[arrow], "objectBase", pg.pool)]
    aimg = out[F.comp(out, F.by_object(out)[arrow], "drawImage", pg.pool)]
    aimg_names = [
        pg.pool.text(u32(aimg, off))
        for off, kind in F.P.typed_fields(bytes(aimg), pg.pool, pg.schemas)
        if kind in ("str", "text")
    ]
    F.check("font_G_option" in aimg_names, f"jump arrow image is {aimg_names!r}")
    pg.bind(out, arrow, f"FT_Jump{k}", u32(ab, 24), "opacity", 1)
    by = F.by_object(out)  # the binding insert shifted record indices
    # Value: IconText01 in the setting rows' value field (home4_page.setting_row:
    # objectBase (460, 20, 404, 40), drawText 404 x 40 right-aligned), so long
    # Status strings end at x = 864 instead of under the row's right edge.
    it = kids["IconText01"]
    ib = F.comp(out, by[it], "objectBase", pg.pool)
    nb = bytearray(out[F.comp(out, by[name], "objectBase", pg.pool)])
    F.check(
        u32(out[ib], 28) == 0x43 and u32(nb, 28) == 3 and len(nb) == 48,
        "objectBase forms",
    )
    put(nb, 20, it)
    struct.pack_into(">4f", nb, 32, 460.0, 20.0, 404.0, 40.0)
    out[ib] = nb
    # The camera's UI engine does not render pack text through the donor
    # drawText extended with an alignment field: build the setting rows' value
    # form instead (home4_page.setting_row), as a new record owned by
    # IconText01, so page 2's pack-pointer status strings draw too.
    at = F.comp(out, F.by_object(out)[it], "drawText", pg.pool)
    text = bytearray(
        pg.raw[F.comp(pg.raw, pg.src[MP.POPUP_TEXT[0]], "drawText", pg.pool)]
    )
    put(text, 24, u32(out[at], 24))
    put(text, 32, 0)
    text[36] = 0
    t = MP.label_text(pg, text, it, 32, 0x9A9A9AFF, 404, 40)
    put(t, 45, 3)  # right-aligned, as the setting rows' value field
    out[at] = t
    pg.bind(out, it, f"FT_A{k}", u32(t, 24), "text")
    for key in ("Right", "OK"):
        pg.event(
            out,
            item,
            key,
            lambda ev: [pg.write(item, ev, 1, MP.PAGE_KEY, 41 + k)],
        )
    return out


def footer_rect(pg, parent, name, color, x, y, w, h):
    """A plain filled rectangle object under `parent`: objectBase + drawRect.

    The objectBase copies the rows' Name box and keeps its 0x3 presence mask
    (position + size only -- no is-visible/opacity/clip bits), so the rect is
    laid out and painted as written.  The drawRect is manage_page.fill_rect's
    native do-fill form, rect in object-local units.
    """
    oid = pg.take_id()
    names = pg.pool
    F.check(names.find(name) is not None, f"stock object name {name!r} missing")
    head = bytearray(pg.raw[pg.src[F.ROW_NAME][0]])
    put(head, 20, oid)
    put(head, 24, parent)
    put(head, 8, 2)  # objectBase + drawRect
    put(head, 16, 0)
    put(head, 28, names.find(name))
    base = F.owned(
        pg.raw[F.comp(pg.raw, pg.src[F.ROW_NAME], "objectBase", pg.pool)], oid
    )
    F.check(len(base) == 48, "objectBase donor changed size")
    put(base, 28, 3)  # position + size only
    struct.pack_into(">4f", base, 32, float(x), float(y), float(w), float(h))
    draw = MP.fill_rect(pg, oid, color, float(w), float(h))
    return [head, base, draw], oid


def progress_bar(pg):
    """Page 1's visible progress bar: the footer band's track and fill.

    The old bar was the row container's last child, so it painted behind the
    Status row and crossed its text line.  The footer band is free (hint text
    ends at x = 538, version starts at 901), and the stock backdrop BG is the
    footer's last child: siblings paint front-to-back in record order, so the
    bar's records go before the track's, and both go immediately before the
    BG's head record to land on top of the backdrop.

    The fill binds MX_ProgW (0..300 design units, 0..100% x 3) to the two
    fields the stock pages bind their tab width to: objectBase size[0]
    (layout) and the drawRect's rect[2] (paint) -- FT_TabWidth's sub-index
    form (manage_page.page_tabs).  The track is a plain 300 x 16 rectangle
    with no bindings.
    """
    footer = next(
        (
            oid
            for oid, v in pg.objs.items()
            if v["name"] == "Footer"
            and pg.objs.get(v["parent"], {}).get("name") == "Footers"
        ),
        None,
    )
    F.check(footer is not None, "no Footer object under Footers")
    F.check(footer == 72, f"the footer is object {footer}, not 72")
    bg = next(
        (
            oid
            for oid, v in pg.objs.items()
            if v["parent"] == footer and v["name"] == "BG"
        ),
        None,
    )
    F.check(bg is not None, "the footer has no BG backdrop")
    footer_head = next(
        i for i, r in enumerate(pg.seq) if u32(r, 0) == 0x10003 and u32(r, 20) == footer
    )
    kids = [
        (i, u32(r, 20))
        for i, r in enumerate(pg.seq)
        if u32(r, 0) == 0x10003 and u32(r, 24) == footer
    ]
    F.check(
        len(kids) == u32(pg.seq[footer_head], 16),
        "the footer's child count disagrees with its records",
    )
    F.check(kids[-1][1] == bg, "the footer BG is no longer its last child")

    bar, bar_oid = footer_rect(pg, footer, "ProgressBar", MP.ACCENT, 570, 42, 0, 16)
    pg.bind_sub(bar, bar_oid, PROG_W_VAR, u32(bar[1], 24), "size", 0)
    pg.bind_sub(bar, bar_oid, PROG_W_VAR, u32(bar[2], 24), "rect", 2)
    track, _ = footer_rect(pg, footer, "Bar", 0x222222FF, 570, 42, 300, 16)

    at = kids[-1][0]  # before the backdrop: the fill and track paint on top
    pg.seq[at:at] = bar + track
    pg.added += bar + track
    put(pg.seq[footer_head], 16, u32(pg.seq[footer_head], 16) + 2)


def timer_donor(pg):
    """Y5_4_1's repeating timerEvent: timeout=800, repeat=1.

    A timerEvent (0x10006) is a timer the GUI runs: mask at +32, timeout at
    +36, repeat at +40 (the first property values).  This donor has mask 3, so
    both are present; its one action (changePropertyByControl) is replaced.
    """
    for rec in F.N.split(F.SL.set_bytes("Y5_4_1")):
        d = rec.to_bytes()
        if (
            u32(d, 0) == 0x10006
            and pg.pool.text(u32(d, 8)) == "timerEvent"
            and u32(d, 32) == 3
            and u32(d, 40) == 1
        ):
            return bytearray(d)
    raise SystemExit("no repeating timerEvent donor in Y5_4_1")


def change_donor(pg):
    """MainY5's appVariableChangeEvent on submenu_width: type 3, one action.

    A change event (0x10006): variable-name at +36 (5-byte text: offset +
    resolver flag), type at +41.  Re-owning it and swapping its action for a
    controlAppVariable is how the page keeps MX_Tick alternating.
    """
    for d in pg.raw:
        if (
            u32(d, 0) == 0x10006
            and pg.pool.text(u32(d, 8)) == "appVariableChangeEvent"
            and len(d) == 45
            and u32(d, 32) == 3
            and pg.pool.text(u32(d, 36)) == "submenu_width"
        ):
            return bytearray(d)
    raise SystemExit("no appVariableChangeEvent donor on submenu_width")


def control_timer(pg, owner, event, order, target, operation):
    """A controlTimer action: start (0) / stop (1) / toggle (2) the timerEvent
    owned by object `target` (CUSTOM_QS timer 10679/10680).

    MainY5's donors carry object-id only (mask 1); the operation word is
    appended and the mask raised to 3.  The descriptor at 0xC2E015F0 spells
    the enum: "Start\\nStop\\nToggle".
    """
    src = next(
        r
        for r in pg.raw
        if u32(r, 0) == 0x10009
        and pg.pool.text(u32(r, 8)) == "controlTimer"
        and u32(r, 32) == 1
    )
    rec = bytearray(src) + b"\0\0\0\0"  # the operation word
    put(rec, 4, len(rec))  # the record size counts the bytes
    put(rec, 20, owner)
    put(rec, 24, event)
    put(rec, 28, order)
    put(rec, 32, 3)  # object-id + operation
    put(rec, 36, target)  # the timerEvent's owner object
    put(rec, 40, operation)
    return rec


def add_timer(pg):
    """A 200 ms repeating tick on the page root, visible to a sup watcher.

    The GUI fires the timerEvent's controlAppVariable every TICK_MS, writing
    MX_Tick=1 through the notifying setter.  Because appVariableChangeEvent is
    change-triggered, a same-value write would stop calling the sup; the
    change event on MX_Tick writes 0 straight back, so each tick is one 0->1
    change (and a 1->0 reset).  The sup then sees a per-tick UI-thread call
    without any key press; MX_Tick itself is bound to nothing (invisible).

    A timer is inert until a controlTimer starts it, so a Start action is
    appended to the page-entry screenEvent (the one enter_on_row edits; stock
    type-1 events are where real pages start their timers).  MainY5 has no
    onscreenleave event, so no Stop is wired here: the timer keeps running
    after FT_MEXP is left (see the report).
    """
    root = next(k for k, v in pg.objs.items() if v["parent"] == 0)
    by = F.by_object(pg.seq)
    at = by[root][-1] + 1
    local = max(F.P.local_ids(pg.seq, by[root]) | {0}) + 1

    timer = timer_donor(pg)
    put(timer, 16, 1)  # one action
    put(timer, 24, root)
    put(timer, 28, local)
    put(timer, 32, 3)  # timeout + repeat present
    put(timer, 36, TICK_MS)
    put(timer, 40, 1)  # repeating
    tick = pg.write(root, local, 1, TICK_VAR, 1)

    change = change_donor(pg)
    put(change, 16, 1)  # one action
    put(change, 24, root)
    put(change, 28, local + 1)
    pg.private(change, 36, TICK_VAR)
    clear = pg.write(root, local + 1, 1, TICK_VAR, 0)

    recs = [timer, tick, change, clear]
    pg.seq[at:at] = recs
    pg.added += recs
    obj = by[root][0]
    put(pg.seq[obj], 8, u32(pg.seq[obj], 8) + 2)

    # Start the timer when the page opens: the screenEvent enter_on_row edits.
    at_enter = next(
        i
        for i, r in enumerate(pg.seq)
        if len(r) >= 32
        and u32(r, 0) == 0x10006
        and F.pool_name(pg, r) == "screenEvent"
        and any(
            F.pool_name(pg, a) == "controlFocus"
            for a in pg.seq[i + 1 : i + 1 + u32(r, 16)]
        )
    )
    ev = pg.seq[at_enter]
    n = u32(ev, 16)
    order = (
        max(
            (u32(pg.seq[j], 28) for j in range(at_enter + 1, at_enter + 1 + n)),
            default=0,
        )
        + 1
    )
    start = control_timer(pg, u32(ev, 24), u32(ev, 28), order, root, 0)
    pg.seq.insert(at_enter + 1 + n, start)
    put(ev, 16, n + 1)
    pg.added.append(start)


def build_page(img, pool):
    """home4_page.build_home with a custom header and a Return MENU action."""
    pg = MP.Management(img, pool)
    MP.manager_header(pg, "Multi Exposure", head_var="FT_HeadOn", title_y=MP.V4_TITLE_Y)
    out, m = MP.jump_row(pg, 0, " ", focus=MP.FOCUS)
    title = out[F.comp(out, F.by_object(out)[m[F.KEEP_ROW]], "objectBase", pool)]
    for prop in ("opacity", "is-visible"):
        pg.bind(out, m[F.KEEP_ROW], "FT_Title", u32(title, 24), prop, 1)
    MP.page_tabs(pg, out, m[F.ROW_ITEM])
    for old in (10062, 3457):
        r = out[F.comp(out, F.by_object(out)[m[old]], "drawImage", pool)]
        put(r, 32, pool.find("blank"))
    MP.move_hidden(out[F.comp(out, F.by_object(out)[m[3456]], "objectBase", pool)])
    pg.append_action(
        out,
        m[F.ROW_ITEM],
        "focusEvent",
        "FocusOn",
        lambda ev, order: pg.write(m[F.ROW_ITEM], ev, order, MP.PAGE_KEY, 31),
    )
    for key, code in (("Left", MP.PREVIOUS), ("Right", MP.NEXT)):
        pg.event(
            out,
            m[F.ROW_ITEM],
            key,
            lambda event, code=code: [
                pg.write(m[F.ROW_ITEM], event, 1, MP.PAGE_KEY, code)
            ],
        )
    MP.menu_return(pg, out)
    pg.add(out)

    row0 = 0
    for k in range(H.SLOTS):
        if k in (1, 3, 4):
            # Slot 1 Multi Exposure: single-press On/Off (key 42, no popup).
            # Slots 3/4 Select and Blend: popup-free jump rows.
            out = select_row(pg, k)
        else:
            out, rm = H.setting_row(pg, k)
            row0 = row0 or rm[MP.SELECT]
        pg.add(out)

    add_timer(pg)

    pg.root_focus(MP.FOCUS)
    enter_on_row(pg, F.ROW_ITEM)
    divert_focus(pg, 55, F.ROW_ITEM)  # dial self-focus 55 -> row
    retarget_up(pg, 1, F.ROW_ITEM)  # Up (root=1) -> row; 55 unreachable
    inert_keys(pg, 55, ("Left", "Right"))  # tab bar's pager keys -> no-op
    MP.enter_write(pg, GO_VAR, 0)  # clear the fpSup page's open request
    MP.chrome(pg)
    progress_bar(pg)  # the footer's OK/version texts exist; splice before its BG
    MP.colour_clips(pg)
    page, refs = pg.finish()
    return page, [(o, rename(t)) for o, t in refs], row0


def sel_rename(name):
    """FT_* -> MS_* for the selection page; its state column FT_S<k> -> MS_A<k>.

    The clone binds the value column to FT_S<k> (ft6_page.state_var); the
    digit starts at index 4, after the FT_S prefix.  Testing name[3:] left the
    bindings as MS_S<k> while the sup posts MS_A<k>, so the camera showed blank
    value fields (no "*" checkmark).
    """
    if name.startswith("FT_S") and name[4:].isdigit():
        return "MS_A" + name[4:]
    if name.startswith("FT_"):
        return "MS_" + name[3:]
    return name


def build_select_page(img, pool):
    """FT_MEPS: five popup-free rows cloned from MainY5's Y5_1 row (the donor
    ft6_page.build_list uses for the static list), not the stock popup rows.

    Five rows are cloned, but the sup only ever populates rows 1-4: row 5 is the
    retired select-all slot, kept in the pack so the variable order and the
    ROWS_PARENT count of 5 do not shift, and never shown.

    Each row is a JUMP/ACTION row: its Name is MS_N<k>, its value column
    MS_A<k> (the "*" selection mark), Right/OK write MS_Key = k, and a
    MS_Visible<k> watcher hides empty rows.  MENU asks for Return.  Entry
    focus is MS_Focus (row 1); Up / the stock tab bar are kept off the page so
    it cannot flip to an empty physical tab.
    """
    pg = MP.Management(img, pool)  # MainY5 with its own rows gone and the stock tab bar
    # ft6_page.clone_row wants the group budgets keyed by record index.
    header = F.A.parse_header(F.A.Record(0, pg.recs[0].to_bytes()), pool.text)
    gi = [i for i, r in enumerate(pg.recs) if r.tag == 0x1000B]
    pg.header_groups = {i: header["groups"][n] for n, i in enumerate(gi)}

    rows, items = [], []
    for k in range(1, 6):
        out = F.clone_row(pg, k)
        rows.append(out)
        by = F.by_object(out)
        items.append(
            next(
                o for o in by if pg.pool.text(u32(out[by[o][0]], 28)) == "MenuItem_Jump"
            )
        )

    at = pg.ob()[F.ROWS_PARENT][-1] + 1
    flat = [r for row in rows for r in row]
    pg.seq[at:at] = flat
    pg.added += flat
    put(pg.seq[pg.ob()[F.ROWS_PARENT][0]], 16, 5)

    for k, item in enumerate(items, 1):
        MP.row_visible(pg, f"MS_Visible{k}", item)

    MP.manager_header(pg, "Select frames", title_y=MP.V4_TITLE_Y)
    MP.chrome(pg)
    # MENU anywhere asks for Return (ft6_page.build_list's rewrite).
    i = 0
    while i < len(pg.seq):
        r = pg.seq[i]
        if (
            len(r) >= 24
            and u32(r, 0) == 0x10006
            and F.pool_name(pg, r) == "keyEvent"
            and pg.pool.text(u32(r, 20)) == "Menu"
        ):
            for j in range(i + 1, i + 1 + u32(r, 16)):
                a = pg.seq[j]
                if F.pool_name(pg, a) == "controlAppState":
                    req = bytearray(pg.raw[F.row_actions_raw(pg, F.ROW_ITEM, "Right")])
                    for off in (20, 24, 28):
                        put(req, off, u32(a, off))
                    pg.request(req, "Return")
                    pg.removed.append(bytes(a))
                    pg.added.append(req)
                    pg.seq[j] = req
        i += 1
    retarget_up(pg, 1, F.ROW_ITEM)
    divert_focus(pg, 55, F.ROW_ITEM)
    inert_keys(pg, 55, ("Left", "Right"))
    pg.root_focus("MS_Focus")
    page, refs = pg.finish()
    return page, [(o, sel_rename(t)) for o, t in refs]


def sel_vars():
    """FT_MEPS's variables; the order is src/multiexp.c's V_SEL block."""
    out = [
        (B.VAR_INT, "MS_Key", 0),
        (B.VAR_TEXT, "MS_OK", " "),
        (B.VAR_INT, "MS_Focus", F.ROW_ITEM),
        (B.VAR_TEXT, "MS_Ver", " "),
    ]
    out += [(B.VAR_INT, f"MS_Visible{k}", 1) for k in range(1, 6)]
    out += [(B.VAR_TEXT, f"MS_N{k}", " ") for k in range(1, 6)]
    out += [(B.VAR_TEXT, f"MS_A{k}", " ") for k in range(1, 6)]
    return out


def blend_rename(name):
    """FT_* -> MB_* for the blend picker; its value column FT_S<k> -> MB_A<k>.

    As sel_rename, the clone binds the value column to FT_S<k> (ft6_page.
    state_var), so the digit starts at index 4, after the FT_S prefix.
    """
    if name.startswith("FT_S") and name[4:].isdigit():
        return "MB_A" + name[4:]
    if name.startswith("FT_"):
        return "MB_" + name[3:]
    return name


def build_blend_page(img, pool):
    """FT_MEBL: four popup-free rows (Y5_1 clones) choosing the blend mode.

    Like FT_MEPS but with four rows, none of them hidden: each row's Name is
    MB_N<k>, its value column MB_A<k>, and Right/OK write MB_Key = k.  MENU
    asks for Return; entry focus is MB_Focus (row 1); Up / the stock tab bar
    stay off the page so it cannot flip to an empty physical tab.
    """
    pg = MP.Management(img, pool)  # MainY5 with its own rows gone and the stock tab bar
    # ft6_page.clone_row wants the group budgets keyed by record index.
    header = F.A.parse_header(F.A.Record(0, pg.recs[0].to_bytes()), pool.text)
    gi = [i for i, r in enumerate(pg.recs) if r.tag == 0x1000B]
    pg.header_groups = {i: header["groups"][n] for n, i in enumerate(gi)}

    rows = [F.clone_row(pg, k) for k in range(1, 5)]

    at = pg.ob()[F.ROWS_PARENT][-1] + 1
    flat = [r for row in rows for r in row]
    pg.seq[at:at] = flat
    pg.added += flat
    put(pg.seq[pg.ob()[F.ROWS_PARENT][0]], 16, 4)

    MP.manager_header(pg, "Blend mode", title_y=MP.V4_TITLE_Y)
    MP.chrome(pg)
    MP.colour_clips(pg)
    # MENU anywhere asks for Return (ft6_page.build_list's rewrite).
    i = 0
    while i < len(pg.seq):
        r = pg.seq[i]
        if (
            len(r) >= 24
            and u32(r, 0) == 0x10006
            and F.pool_name(pg, r) == "keyEvent"
            and pg.pool.text(u32(r, 20)) == "Menu"
        ):
            for j in range(i + 1, i + 1 + u32(r, 16)):
                a = pg.seq[j]
                if F.pool_name(pg, a) == "controlAppState":
                    req = bytearray(pg.raw[F.row_actions_raw(pg, F.ROW_ITEM, "Right")])
                    for off in (20, 24, 28):
                        put(req, off, u32(a, off))
                    pg.request(req, "Return")
                    pg.removed.append(bytes(a))
                    pg.added.append(req)
                    pg.seq[j] = req
        i += 1
    retarget_up(pg, 1, F.ROW_ITEM)
    divert_focus(pg, 55, F.ROW_ITEM)
    inert_keys(pg, 55, ("Left", "Right"))
    pg.root_focus("MB_Focus")
    page, refs = pg.finish()
    return page, [(o, blend_rename(t)) for o, t in refs]


def blend_vars():
    """FT_MEBL's variables; the order is src/multiexp.c's V_BLEND block."""
    out = [
        (B.VAR_INT, "MB_Key", 0),
        (B.VAR_TEXT, "MB_OK", " "),
        (B.VAR_INT, "MB_Focus", F.ROW_ITEM),
        (B.VAR_TEXT, "MB_Ver", " "),
    ]
    out += [(B.VAR_TEXT, f"MB_N{k}", " ") for k in range(1, 5)]
    out += [(B.VAR_TEXT, f"MB_A{k}", " ") for k in range(1, 5)]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--out",
        type=pathlib.Path,
        default=HERE / "out" / "MultiExposure_v0.9.0_UI.BIN",
    )
    a = ap.parse_args()

    img = (FPSUP / "out" / "MAIN_c0000000.bin").read_bytes()
    if not img:
        raise SystemExit("missing fpSup/out/MAIN_c0000000.bin")
    _img, pool = F.stock_pool()
    page, refs, row0 = build_page(img, pool)
    spage, srefs = build_select_page(img, pool)
    bpage, brefs = build_blend_page(img, pool)
    variables = [(ty, rename(name), first) for ty, name, first in B.home_vars(row0)]
    variables += sel_vars()
    variables += blend_vars()
    variables.append((B.VAR_INT, PROG_VAR, 0))  # index 157: the task's 0..100 echo
    variables.append((B.VAR_INT, TICK_VAR, 0))  # index 158: the sup's tick
    variables.append((B.VAR_INT, PROG_W_VAR, 0))  # index 159: the footer bar
    data, info = B.ft4_file(
        [
            (PAGE, (page, refs)),
            (SEL_PAGE, (spage, srefs)),
            (BLEND_PAGE, (bpage, brefs)),
        ],
        ((PAGE, B.HOME_PAGE, "Return"),)
        + B.open_transitions(PAGE)
        + (
            (PAGE, SEL_PAGE, SEL_PAGE),
            (SEL_PAGE, PAGE, PAGE),
            (SEL_PAGE, PAGE, "Return"),
            (PAGE, BLEND_PAGE, BLEND_PAGE),
            (BLEND_PAGE, PAGE, PAGE),
            (BLEND_PAGE, PAGE, "Return"),
        ),
        MACHINE,
        variables,
        TEXTS,
    )
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_bytes(data)
    print(
        a.out,
        {k: v for k, v in info.items() if k != "strings"},
        "texts",
        len(TEXTS),
        "vars",
        len(variables),
    )


if __name__ == "__main__":
    main()
