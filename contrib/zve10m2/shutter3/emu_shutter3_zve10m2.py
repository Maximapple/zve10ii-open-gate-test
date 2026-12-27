"""Unicorn ARM64 functional and ELF lifecycle emulation for shutterangle3_zve10m2_v1."""
import struct
from pathlib import Path
from typing import Dict, List, Tuple

from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc
from unicorn import arm64_const as A

from consts_zve10m2 import (
    ADDR_BUILD_VALID_LIST,
    ADDR_CTRL_LOCK,
    ADDR_CTRL_UNLOCK,
    ADDR_FILE_FORMAT_SYNC,
    ADDR_FOOTER_TOUCH_RET,
    ADDR_FOOTER_TOUCH_SHUTTER,
    ADDR_KEY_REMAP_BL,
    ADDR_KEY_REMAP_FN,
    ADDR_LOCK_ACQUIRE,
    ADDR_LOCK_RELEASE,
    ADDR_MEMSET_PLT,
    ADDR_MODEL_NOTIFY,
    ADDR_MOVIE_FPS_SYNC,
    ADDR_MP_DESC_MODE_BL,
    ADDR_OSD_FORMAT,
    ADDR_OSD_LV1,
    ADDR_OSD_LV1_JOIN,
    ADDR_OSD_LV2,
    ADDR_OSD_LV2_JOIN,
    ADDR_OSD_LV3,
    ADDR_OSD_LV3_JOIN,
    ADDR_OSD_TOKEN_SET_STR,
    ADDR_OSD_TOKEN_SLOT,
    ADDR_OSD_VIEW_MP,
    ADDR_OSD_VIEW_MP_JOIN,
    ADDR_SET_SHUT_SEQ,
    ADDR_SHUTTER_TABLE,
    ADDR_SQ_FPS_SYNC,
    ADDR_TOKEN_LIST_CLEAR,
    ADDR_VIEW_MP_UPDATE,
    ADDR_VIEW_MP_UPDATE_DRAW,
    ADDR_VIEW_MP_UPDATE_RET,
    ADDR_WIDGET_GET_MODE,
    ADDR_WIDGET_SET_MODE,
    ANGLES_OSD,
    APPFW_MAPPED,
    DEFAULT_ANGLE_IDX,
    KEY_CUR_SHUTTER,
    KEY_NONE,
    OFF_ANGLE_IDX,
    OFF_ENABLED,
    OSD_FOOTER_PAT,
    OSD_HALIGN_CENTER,
    OSD_RAW_STR_PAT,
    OSD_SENTINEL,
    RET_BYPASS_ABS_A,
    RET_BYPASS_ABS_B,
    RET_BYPASS_MODE_SYNC,
    RW_STATE_BASE,
    RX_CAVE_BASE,
    RX_CAVE_LIMIT,
    SHUTTER_TABLE_COUNT,
    STATE_MAGIC,
    TOGGLE_KEY_C1,
    TOGGLE_KEY_C1_OFF,
    TOGGLE_KEY_C1_REPEAT,
)

X = lambda n: getattr(A, f"UC_ARM64_REG_X{n}")
W = lambda n: getattr(A, f"UC_ARM64_REG_W{n}")


def emu_logic(z: bytes, cave_new: bytes, labels: Dict[str, int], hook_specs, log: List[str]) -> None:
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A.UC_ARM64_REG_CPACR_EL1) | (3 << 20))

    code_regions = [
        (0x015FF000, 0x00004000),  # .rela.dyn RX cave (0x01600008)
        (0x0160F000, 0x00004000),  # ADDR_MEMSET_PLT / WIDGET_GET_MODE / WIDGET_SET_MODE
        (0x0174F000, 0x00004000),  # ADDR_KEY_REMAP_FN (0x01751C14) + 0x0174FDF0 + 0x017507B4
        (0x01757000, 0x00002000),  # post-remap 0x01757C6C
        (0x0176A000, 0x00002000),  # ADDR_TOKEN_LIST_CLEAR (0x0176AEC4)
        (0x01793000, 0x00002000),  # ADDR_OSD_TOKEN_SET_STR (0x01793108)
        (0x017D0000, 0x00003000),  # view_mp_shutter_speed, update, desc, sync
        (0x017EC000, 0x00002000),  # ADDR_OSD_TOKEN_SLOT (0x017EC0B4)
        (0x01A6F000, 0x00002000),  # bypass ABS A/B
        (0x01B8B000, 0x00002000),  # bypass mode sync
        (0x01D95000, 0x00002000),  # ADDR_KEY_REMAP_BL
        (0x02051000, 0x00002000),  # LV1
        (0x02056000, 0x00002000),  # LV2
        (0x0205D000, 0x00002000),  # LV3
        (0x0225D000, 0x00002000),  # ADDR_FOOTER_TOUCH_SHUTTER
        (0x0228E000, 0x00002000),  # ADDR_OSD_FORMAT
        (0x02398000, 0x00002000),  # ADDR_MODEL_NOTIFY
        (0x023AC000, 0x00002000),  # ADDR_CTRL_LOCK/UNLOCK
        (0x02461000, 0x00004000),  # FILE_FORMAT / MOVIE_FPS / SQ_FPS sync
        (0x02483000, 0x00002000),  # ADDR_SET_SHUT_SEQ
        (0x02690000, 0x0002C000),  # pure leaf getters (0x02690D18..0x026BA440)
        (0x02ADC000, 0x00008000),  # SYSMODE_IS_SQ + real BUILD_VALID_LIST (0x02AE2498)
        (0x02B82000, 0x00002000),  # LOCK_ACQUIRE / LOCK_RELEASE
        (0x0411C000, 0x00002000),  # real ZV-E10 II 1.02 shutter table (0x0411C460)
    ]
    for base, sz in code_regions:
        mu.mem_map(base, sz)
        mu.mem_write(base, z[base:base + sz])
    mu.mem_write(RX_CAVE_BASE, cave_new)
    for _, va, new_b in hook_specs:
        mu.mem_write(va, new_b)

    mu.mem_map(RW_STATE_BASE & ~0xFFF, 0x1000)
    mu.mem_map(0x09F60000, 0xB0000)
    mu.mem_map(0x10000000, 0x40000)
    STOP = 0x1003F000
    STACK = 0x1002F000
    mu.mem_write(0x10000000, bytes(0x20000))

    G_CUR_SHUT = 0x09F7EF00
    G_FILE_FORMAT = 0x09F83270
    G_MOVIE_FPS_BASE = 0x09F832C0
    G_SQ_FPS = 0x09F83C50
    G_FLEX_TV = 0x09F86518
    G_EXP_MODE = 0x09F865C0
    G_SYSMODE = 0x09F95F00
    G_LIMIT_MODE = 0x0A002910

    def extract_hw_shutters(exp_mode: int) -> List[Tuple[int, int]]:
        out = []
        in_range = False
        for i in range(SHUTTER_TABLE_COUNT):
            off = ADDR_SHUTTER_TABLE + i * 0x20
            numer, denom, _, packed = struct.unpack_from("<IIII", z, off)
            f18, f19, f1a = z[off + 0x18], z[off + 0x19], z[off + 0x1A]
            if (numer, denom) == (1, 4):
                in_range = True
            if not in_range:
                continue
            step_ok = ((f18 != 0) if exp_mode != 0 else (f19 != 0)) and (f1a == 0)
            if (numer, denom) in ((1, 4), (1, 8000)) or step_ok:
                out.append((packed >> 16, packed & 0xFFFF))
            if (numer, denom) == (1, 8000):
                break
        return out

    HW_SHUTTERS = {1: extract_hw_shutters(1), 0: extract_hw_shutters(0)}
    for em in (0, 1):
        for phantom in ((1, 24), (1, 48), (1, 96)):
            assert phantom not in HW_SHUTTERS[em]

    events = {
        "locks": 0, "unlocks": 0,
        "set_shut_seq_orig": [], "fps_sync_orig": 0, "ff_sync_orig": 0, "sq_sync_orig": 0,
        "key_remap_orig": 0, "osd_fmt_orig": 0, "view_mp_orig": 0,
        "lv1_orig": 0, "lv2_orig": 0, "lv3_orig": 0,
        "view_mp_update_draw": 0, "view_mp_update_hide": 0,
        "widget_set": [], "widget_get": 0,
        "footer_orig": 0, "footer_ret": 0, "notifies": [],
        "osd_set_str": [],
    }

    def set_cur_shutter(num: int, den: int) -> None:
        full = bytearray(32)
        struct.pack_into("<IIIIIIII", full, 0, num, den, 0, 0, 1, 8000, 1, 4)
        mu.mem_write(G_CUR_SHUT, bytes(full))

    def get_cur_shutter() -> Tuple[int, int]:
        return struct.unpack("<II", mu.mem_read(G_CUR_SHUT, 8))

    def step_cur_shutter(delta: int) -> None:
        em = struct.unpack("<I", mu.mem_read(G_EXP_MODE, 4))[0]
        cur = get_cur_shutter()
        if cur[0] * 3 > cur[1]:
            cur = (10 * cur[0] // cur[1], 10)
        tbl = HW_SHUTTERS[em]
        idx = tbl.index(cur)
        nxt = max(0, min(len(tbl) - 1, idx + delta))
        n, d = tbl[nxt]
        set_cur_shutter(n, d)

    def set_movie_fps(ff: int, fps_val: int, invalid: bool = False) -> None:
        mu.mem_write(G_FILE_FORMAT, struct.pack("<III", 0xC if invalid else ff, 0, ff))
        if 5 <= ff <= 11:
            slot = G_MOVIE_FPS_BASE + (ff - 5) * 0x28
            mu.mem_write(slot, struct.pack("<III", 7 if invalid else fps_val, 0, fps_val))

    def set_sq_fps(sq_idx: int, invalid: bool = False) -> None:
        mu.mem_write(G_SQ_FPS, struct.pack("<III", 16 if invalid else sq_idx, 0, sq_idx))

    def stop_ret(val=None) -> None:
        if val is not None:
            mu.reg_write(X(0), val & 0xFFFFFFFFFFFFFFFF)
        mu.reg_write(A.UC_ARM64_REG_PC, mu.reg_read(A.UC_ARM64_REG_LR))

    def stub_hook(uc, addr, _sz, _user) -> None:
        if addr == ADDR_LOCK_ACQUIRE:
            events["locks"] += 1
            stop_ret()
        elif addr == ADDR_LOCK_RELEASE:
            events["unlocks"] += 1
            stop_ret()
        elif addr == ADDR_CTRL_LOCK:
            events["locks"] += 1
            stop_ret()
        elif addr == ADDR_CTRL_UNLOCK:
            events["unlocks"] += 1
            stop_ret()
        elif addr == ADDR_MODEL_NOTIFY:
            events["notifies"].append(uc.reg_read(W(0)))
            stop_ret()
        elif addr == ADDR_MEMSET_PLT:
            dst = uc.reg_read(X(0))
            val = uc.reg_read(W(1)) & 0xFF
            n = uc.reg_read(X(2))
            uc.mem_write(dst, bytes([val]) * n)
            stop_ret(dst)
        elif addr == ADDR_TOKEN_LIST_CLEAR:
            tl = uc.reg_read(X(0))
            uc.mem_write(tl + 0x2D0, struct.pack("<I", 0))
            stop_ret()
        elif addr == ADDR_OSD_TOKEN_SLOT:
            tl = uc.reg_read(X(0))
            idx = uc.reg_read(W(1))
            uc.mem_write(tl + 0x2D0, struct.pack("<I", idx + 1))
            stop_ret(tl + idx * 0x90)
        elif addr == ADDR_OSD_TOKEN_SET_STR:
            tok_ptr = uc.reg_read(X(0))
            s_ptr = uc.reg_read(X(1))
            raw = bytes(uc.mem_read(s_ptr, 64)).split(b"\x00", 1)[0]
            uc.mem_write(tok_ptr, struct.pack("<I", 1))
            uc.mem_write(tok_ptr + 4, raw + b"\x00")
            uc.mem_write(tok_ptr + 0x84, struct.pack("<I", len(raw)))
            events["osd_set_str"].append((tok_ptr, raw.decode("utf-8", errors="replace")))
            stop_ret(len(raw))
        elif addr == ADDR_WIDGET_SET_MODE:
            events["widget_set"].append((uc.reg_read(X(0)), uc.reg_read(W(1))))
            stop_ret()
        elif addr == ADDR_WIDGET_GET_MODE:
            events["widget_get"] += 1
            stop_ret(1)
        elif addr == ADDR_SET_SHUT_SEQ + 4:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x70)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            delta = uc.reg_read(W(1))
            if delta >= 0x80000000:
                delta -= 0x100000000
            step_cur_shutter(delta)
            events["set_shut_seq_orig"].append((delta, uc.reg_read(W(2))))
            uc.reg_write(X(0), 1)
        elif addr == ADDR_MOVIE_FPS_SYNC + 4:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x90)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            events["fps_sync_orig"] += 1
        elif addr == ADDR_FILE_FORMAT_SYNC + 4:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x80)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            events["ff_sync_orig"] += 1
        elif addr == ADDR_SQ_FPS_SYNC + 4:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x80)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            events["sq_sync_orig"] += 1
        elif addr in (RET_BYPASS_MODE_SYNC, RET_BYPASS_ABS_A, RET_BYPASS_ABS_B):
            uc.reg_write(A.UC_ARM64_REG_PC, STOP)
        elif addr == ADDR_KEY_REMAP_BL + 4:
            uc.reg_write(A.UC_ARM64_REG_PC, STOP)
        elif addr == 0x017507B4:
            stop_ret(0)
        elif addr == 0x0174FDF0:
            # Custom-key lookup stub inside 0x01751C14: simulate C1 mapped to custom func 0x02070001
            out_ptr = uc.reg_read(X(1))
            in_ptr = uc.reg_read(X(2))
            kc = struct.unpack("<I", uc.mem_read(in_ptr, 4))[0]
            uc.mem_write(out_ptr, struct.pack("<I", 0x02070001 if kc == TOGGLE_KEY_C1 else KEY_NONE))
            stop_ret()
        elif addr == 0x01757C6C:
            events["key_post_remap_reached"] = events.get("key_post_remap_reached", 0) + 1
            stop_ret(0)
        elif addr == 0x01D95CBC or addr == 0x01D95BCC:
            events["key_remap_exit"] = events.get("key_remap_exit", 0) + 1
            uc.reg_write(A.UC_ARM64_REG_PC, STOP)
        elif addr == ADDR_OSD_FORMAT + 4:
            events["osd_fmt_orig"] += 1
            stop_ret()
        elif addr == ADDR_OSD_VIEW_MP + 4:
            events["view_mp_orig"] += 1
            stop_ret()
        elif addr == ADDR_OSD_LV1 + 4:
            events["lv1_orig"] += 1
            stop_ret()
        elif addr == ADDR_OSD_LV2 + 4:
            events["lv2_orig"] += 1
            stop_ret()
        elif addr == ADDR_OSD_LV3 + 4:
            events["lv3_orig"] += 1
            stop_ret()
        elif addr == ADDR_VIEW_MP_UPDATE_DRAW:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            x19 = struct.unpack("<Q", uc.mem_read(sp + 0x10, 8))[0]
            x21 = struct.unpack("<Q", uc.mem_read(sp + 0x20, 8))[0]
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(X(19), x19)
            uc.reg_write(X(21), x21)
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x40)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            events["view_mp_update_draw"] += 1
        elif addr == ADDR_VIEW_MP_UPDATE_RET:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            x19 = struct.unpack("<Q", uc.mem_read(sp + 0x10, 8))[0]
            x21 = struct.unpack("<Q", uc.mem_read(sp + 0x20, 8))[0]
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(X(19), x19)
            uc.reg_write(X(21), x21)
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x40)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            events["view_mp_update_hide"] += 1
        elif addr == ADDR_FOOTER_TOUCH_SHUTTER + 4:
            events["footer_orig"] += 1
            stop_ret()
        elif addr == ADDR_FOOTER_TOUCH_RET:
            sp = uc.reg_read(A.UC_ARM64_REG_SP)
            lr = struct.unpack("<Q", uc.mem_read(sp + 8, 8))[0]
            uc.reg_write(A.UC_ARM64_REG_SP, sp + 0x40)
            uc.reg_write(A.UC_ARM64_REG_PC, lr)
            events["footer_ret"] += 1
        elif addr == ADDR_OSD_VIEW_MP_JOIN:
            events["view_mp_join_w0"] = uc.reg_read(W(0))
            stop_ret()
        elif addr == ADDR_OSD_LV1_JOIN:
            events["lv1_join_w0"] = uc.reg_read(W(0))
            stop_ret()
        elif addr == ADDR_OSD_LV2_JOIN:
            events["lv2_join_w0"] = uc.reg_read(W(0))
            stop_ret()
        elif addr == ADDR_OSD_LV3_JOIN:
            events["lv3_join_w0"] = uc.reg_read(W(0))
            stop_ret()

    mu.hook_add(UC_HOOK_CODE, stub_hook)

    def call(entry: int, x0=0, x1=0, x2=0, x3=0, x19=0, x20=0, x21=0, x29=0, lr=STOP, regs=None):
        mu.reg_write(A.UC_ARM64_REG_SP, STACK)
        mu.reg_write(A.UC_ARM64_REG_LR, lr)
        mu.reg_write(X(0), x0)
        mu.reg_write(X(1), x1)
        mu.reg_write(X(2), x2)
        mu.reg_write(X(3), x3)
        mu.reg_write(X(19), x19)
        mu.reg_write(X(20), x20)
        mu.reg_write(X(21), x21)
        mu.reg_write(X(29), x29)
        if regs:
            for rn, rv in regs.items():
                mu.reg_write(rn, rv)
        mu.emu_start(entry, STOP, count=2_000_000)
        assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP
        return mu.reg_read(X(0))

    # A1: Default state, MOVIE_FPS/FileFormat/S&Q sync, C1 toggle
    mu.mem_write(G_SYSMODE, struct.pack("<I", 15))
    mu.mem_write(G_FLEX_TV, struct.pack("<I", 0))
    mu.mem_write(G_EXP_MODE, struct.pack("<I", 1))
    mu.mem_write(G_LIMIT_MODE, struct.pack("<I", 0))
    set_movie_fps(7, 4)  # ff=7, 23.98p
    set_cur_shutter(1, 100)

    st = call(labels["fn_get_state"])
    assert st == RW_STATE_BASE
    assert struct.unpack("<III", mu.mem_read(st, 12)) == (STATE_MAGIC, 1, DEFAULT_ANGLE_IDX)

    call(labels["hook_movie_fps_sync"])
    assert get_cur_shutter() == (1, 50)
    assert events["fps_sync_orig"] == 1
    assert KEY_CUR_SHUTTER in events["notifies"]

    # File format 6 + INVALID (ff=0xC->6, fps=7->0 = 59.94p -> 1/125)
    set_movie_fps(6, 0, invalid=True)
    call(labels["hook_file_format_sync"])
    assert get_cur_shutter() == (1, 125)
    assert events["ff_sync_orig"] == 1

    # S&Q mode (sysmode=20, sq_fps=0 -> 240fps -> 1/500 at 180 deg)
    mu.mem_write(G_SYSMODE, struct.pack("<I", 20))
    set_sq_fps(0)
    call(labels["hook_sq_fps_sync"])
    assert get_cur_shutter() == (1, 500)
    assert events["sq_sync_orig"] == 1

    # S&Q invalid flag fallback (sq=16 -> [x0, #8] = 5 -> 50fps -> 1/100)
    set_sq_fps(5, invalid=True)
    call(labels["hook_sq_fps_sync"])
    assert get_cur_shutter() == (1, 100)

    # C1 toggle in movie manual mode through real 0x01D95B68..0x01D95CBC (pre-remap hook at 0x01D95BB0):
    # 0x01751C14 remaps C1 -> 0x02070001 if reached; pre-remap hook intercepts C1 first and clears both
    # [x20,#0] (&[x29,#0x1f8]) and [x21,#0] (&[x29,#0x80]) to KEY_NONE so 0x01D95BB8 exits via 0x01D95CBC.
    KEY_PKT = 0x10010000
    KEY_OUT = 0x10010400
    KEY_RAW = 0x10010800
    mu.mem_write(G_SYSMODE, struct.pack("<I", 15))
    set_movie_fps(7, 4)

    def run_key_dispatch(kc: int):
        mu.mem_write(KEY_RAW, struct.pack("<IIII", 1, 0, kc, 0))
        x29_base = STACK - 0x2E0
        mu.mem_write(x29_base + 0x1F0, struct.pack("<I", 0))
        mu.mem_write(x29_base + 0x1F8, struct.pack("<I", kc))
        mu.mem_write(x29_base + 0x80, struct.pack("<I", KEY_NONE))
        mu.reg_write(A.UC_ARM64_REG_SP, x29_base)
        mu.reg_write(X(29), x29_base)
        mu.reg_write(X(20), x29_base + 0x1F0)
        mu.reg_write(X(21), 0)
        mu.reg_write(X(24), KEY_RAW - 8)
        mu.reg_write(X(25), 0)
        mu.reg_write(X(27), 0x10012000)
        mu.reg_write(A.UC_ARM64_REG_LR, STOP)
        mu.emu_start(0x01D95B68, STOP, count=200_000)
        assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP
        buf_k = struct.unpack("<I", mu.mem_read(x29_base + 0x1F8, 4))[0]
        out_k = struct.unpack("<I", mu.mem_read(x29_base + 0x80, 4))[0]
        return buf_k, out_k

    # Regression check: stock 0x01751C14 would remap C1 -> 0x02070001 if not intercepted before 0x01D95BB0
    mu.mem_write(KEY_PKT, struct.pack("<I", TOGGLE_KEY_C1))
    mu.mem_write(KEY_OUT, struct.pack("<I", KEY_NONE))
    mu.mem_write(KEY_RAW, struct.pack("<I", TOGGLE_KEY_C1))
    call(ADDR_KEY_REMAP_FN, x0=0x10012058, x1=KEY_PKT, x2=KEY_OUT, x3=KEY_RAW)
    assert struct.unpack("<I", mu.mem_read(KEY_PKT, 4))[0] == 0x02070001

    # Movie manual: C1 press toggles OFF and suppresses both buf_key & out_key to KEY_NONE
    buf_k, out_k = run_key_dispatch(TOGGLE_KEY_C1)
    assert struct.unpack("<I", mu.mem_read(st + OFF_ENABLED, 4))[0] == 0
    assert buf_k == KEY_NONE and out_k == KEY_NONE
    for k_extra in (TOGGLE_KEY_C1_OFF, TOGGLE_KEY_C1_REPEAT):
        buf_k, out_k = run_key_dispatch(k_extra)
        assert buf_k == KEY_NONE and out_k == KEY_NONE
    assert events.get("key_post_remap_reached", 0) == 0

    # Stills mode: C1 passes straight through to 0x01751C14 custom remapper (0x02070001)
    mu.mem_write(G_SYSMODE, struct.pack("<I", 1))
    buf_k, _ = run_key_dispatch(TOGGLE_KEY_C1)
    assert buf_k == 0x02070001

    # Back to movie mode, C1 toggles ON -> 180 deg @ 23.98p -> 1/50
    mu.mem_write(G_SYSMODE, struct.pack("<I", 15))
    buf_k, out_k = run_key_dispatch(TOGGLE_KEY_C1)
    assert buf_k == KEY_NONE and out_k == KEY_NONE
    assert struct.unpack("<I", mu.mem_read(st + OFF_ENABLED, 4))[0] == 1
    assert get_cur_shutter() == (1, 50)
    log.append("PASS A1 state/C1/FPS: Movie/FileFormat/S&Q sync, attr+8 fallback, pre-remap C1 toggle + stills remapper passthrough")

    # A2: Angle stepping (including w2=1 dial/button callers) + clamping + 3 LR bypasses
    for _ in range(30):
        call(ADDR_SET_SHUT_SEQ, x0=0x10013000, x1=1, x2=1)  # w2=1 must step angle too!
    assert struct.unpack("<I", mu.mem_read(st + OFF_ANGLE_IDX, 4))[0] == 18
    assert get_cur_shutter() == (1, 1600)
    for _ in range(30):
        call(ADDR_SET_SHUT_SEQ, x0=0x10013000, x1=0xFFFFFFFF, x2=0)
    assert struct.unpack("<I", mu.mem_read(st + OFF_ANGLE_IDX, 4))[0] == 0
    assert get_cur_shutter() == (1, 25)
    for _ in range(6):
        call(ADDR_SET_SHUT_SEQ, x0=0x10013000, x1=1, x2=1)
    assert struct.unpack("<I", mu.mem_read(st + OFF_ANGLE_IDX, 4))[0] == 6
    assert get_cur_shutter() == (1, 50)

    before_orig = len(events["set_shut_seq_orig"])
    for bp in (RET_BYPASS_MODE_SYNC, RET_BYPASS_ABS_A, RET_BYPASS_ABS_B):
        call(ADDR_SET_SHUT_SEQ, x0=0x10013000, x1=1, x2=0, lr=bp)
    assert len(events["set_shut_seq_orig"]) == before_orig + 3
    log.append("PASS A2 stepping/bypasses: w2=0/1 dial step 360..5.6 clamp, real BUILD_VALID_LIST quantization, 3 LR bypasses")

    # A3: Mode gating & lock-free dual-plane OSD
    for sm, ftv, exp in (
        (15, 0, 1), (16, 0, 1), (20, 0, 1), (21, 0, 1),
        (27, 1, 1), (28, 1, 1), (27, 0, 0), (28, 0, 0),
        (14, 0, 0), (1, 0, 0),
    ):
        mu.mem_write(G_SYSMODE, struct.pack("<I", sm))
        mu.mem_write(G_FLEX_TV, struct.pack("<I", ftv))
        assert call(labels["fn_is_movie_manual_tv_lockfree"]) == exp

    mu.mem_write(G_SYSMODE, struct.pack("<I", 15))
    mu.mem_write(G_FLEX_TV, struct.pack("<I", 0))
    locks_before = events["locks"]
    OSD_OBJ = 0x10014000
    mu.mem_write(OSD_OBJ, bytes(0x400))
    mu.reg_write(A.UC_ARM64_REG_SP, STACK - 0x30)
    mu.mem_write(STACK - 0x30, struct.pack("<QQQQQ", 0, STOP, 0, 0, 0))
    mu.reg_write(X(19), OSD_OBJ)
    mu.reg_write(X(21), OSD_OBJ + 0x4C)
    mu.reg_write(A.UC_ARM64_REG_PC, ADDR_OSD_FORMAT)
    mu.emu_start(ADDR_OSD_FORMAT, STOP, count=200_000)
    assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP
    assert events["locks"] == locks_before
    assert mu.mem_read(OSD_OBJ + 0x4B, 1)[0] == OSD_SENTINEL
    assert events["osd_set_str"][-1][1] == "180\u00b0"
    assert struct.unpack("<I", mu.mem_read(OSD_OBJ + 0x4C + 0x2D0, 4))[0] == 1

    # View MP OSD (x19 = x20 + 0x778, sentinel at [x20, #0x2c3]) + LV1/2/3
    VMP_X20 = 0x10015000
    VMP_X19 = VMP_X20 + 0x778
    mu.mem_write(VMP_X20, bytes(0x1000))
    mu.mem_write(VMP_X20 + 0x2C3, bytes([OSD_SENTINEL]))
    mu.mem_write(VMP_X20 + 0x294, struct.pack("<I", 100))
    call(ADDR_OSD_VIEW_MP, x19=VMP_X19, x20=VMP_X20)
    assert (events.get("view_mp_join_w0") & 0xFFFF) == (OSD_RAW_STR_PAT & 0xFFFF)
    assert struct.unpack("<I", mu.mem_read(VMP_X19 + 0x4C, 4))[0] == OSD_HALIGN_CENTER
    assert struct.unpack("<I", mu.mem_read(VMP_X19 + 0x20, 4))[0] == 94

    LV_FRM = 0x10017000
    mu.mem_write(LV_FRM + 0x83, bytes([OSD_SENTINEL]))
    call(ADDR_OSD_LV1, x29=LV_FRM)
    call(ADDR_OSD_LV2, x29=LV_FRM)
    call(ADDR_OSD_LV3, x29=LV_FRM)
    assert (events.get("lv1_join_w0") & 0xFFFF) == (OSD_RAW_STR_PAT & 0xFFFF)
    assert (events.get("lv2_join_w0") & 0xFFFF) == (OSD_RAW_STR_PAT & 0xFFFF)
    assert (events.get("lv3_join_w0") & 0xFFFF) == (OSD_RAW_STR_PAT & 0xFFFF)

    # FooterTouch standalone formatter ([x3, #0xbc4] valid shutter byte; inside 0x40-byte 0x0225cfec frame)
    FTR_OBJ = 0x10018000
    FTR_VAL = 0x10018800
    mu.mem_write(FTR_OBJ, bytes(0x400))
    mu.mem_write(FTR_VAL, bytes(0x1000))
    mu.mem_write(FTR_VAL + 0xBC4, bytes([1]))
    mu.mem_write(FTR_VAL + 0xBC8, struct.pack("<II", 1, 50))
    mu.reg_write(A.UC_ARM64_REG_SP, STACK - 0x40)
    mu.mem_write(STACK - 0x40, struct.pack("<QQQQ", 0, STOP, FTR_OBJ, 0))
    mu.reg_write(X(1), FTR_OBJ)
    mu.reg_write(X(3), FTR_VAL)
    mu.reg_write(X(19), FTR_OBJ)
    mu.reg_write(A.UC_ARM64_REG_PC, ADDR_FOOTER_TOUCH_SHUTTER)
    mu.emu_start(ADDR_FOOTER_TOUCH_SHUTTER, STOP, count=200_000)
    assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP
    assert struct.unpack("<I", mu.mem_read(FTR_OBJ + 0x30, 4))[0] == OSD_FOOTER_PAT
    assert struct.unpack("<I", mu.mem_read(FTR_OBJ + 0x58 + 0x2D0, 4))[0] == 1
    assert events["osd_set_str"][-1] == (FTR_OBJ + 0x58, "180\u00b0")
    assert events["footer_ret"] == 1

    # MP widget desc/sync mode override ([x0, #0x208] == 5 and [x0, #0x2c3] == 0x41)
    MP_W = 0x10019000
    mu.mem_write(MP_W, bytes(0x600))
    mu.mem_write(MP_W + 0x208, struct.pack("<I", 5))
    mu.mem_write(MP_W + 0x2C3, bytes([OSD_SENTINEL]))
    assert call(labels["hook_mp_get_mode"], x0=MP_W) == 3
    mu.mem_write(MP_W + 0x208, struct.pack("<I", 4))
    assert call(labels["hook_mp_get_mode"], x0=MP_W) == 1

    # View MP update hide vs draw
    mu.reg_write(A.UC_ARM64_REG_SP, STACK - 0x40)
    mu.mem_write(STACK - 0x40, struct.pack("<QQQQ", 0, STOP, MP_W, 0))
    mu.mem_write(MP_W + 0x2A4, bytes([1]))
    mu.mem_write(MP_W + 0x2B4, bytes([1]))
    mu.reg_write(X(19), MP_W)
    mu.reg_write(A.UC_ARM64_REG_PC, ADDR_VIEW_MP_UPDATE)
    mu.emu_start(ADDR_VIEW_MP_UPDATE, STOP, count=200_000)
    assert events["widget_set"][-1] == (MP_W + 0x5A0, 3)

    mu.reg_write(A.UC_ARM64_REG_SP, STACK - 0x40)
    mu.mem_write(STACK - 0x40, struct.pack("<QQQQ", 0, STOP, MP_W, 0))
    mu.mem_write(MP_W + 0x2B4, bytes([0]))
    mu.reg_write(X(19), MP_W)
    mu.reg_write(A.UC_ARM64_REG_PC, ADDR_VIEW_MP_UPDATE)
    mu.emu_start(ADDR_VIEW_MP_UPDATE, STOP, count=200_000)
    assert events["view_mp_update_draw"] == 1
    assert events["locks"] == events["unlocks"]
    log.append("PASS A3/A4 OSD & Flex gating: lock-free dual-plane 180° OSD, LV1-3, MP hide/mode=3, FooterTouch, balanced locks")

    # A5: Verify real shutter table quantization + all 19 "${v1}" OSD strings @ 25p, 50p, 23.98p, 59.94p
    assert OSD_RAW_STR_PAT == 0x0200A0C2 and OSD_FOOTER_PAT == 0x0200A0B3
    for ff_idx, fps_val, min_denom in ((7, 3, 25), (7, 1, 50), (7, 4, 25), (7, 0, 50)):
        set_movie_fps(ff_idx, fps_val)
        call(ADDR_SET_SHUT_SEQ, x0=0x10013000, x1=(-30) & 0xFFFFFFFF, x2=1)
        seen_osd = []
        for angle_idx in range(len(ANGLES_OSD)):
            assert struct.unpack("<I", mu.mem_read(st + OFF_ANGLE_IDX, 4))[0] == angle_idx
            n, d = get_cur_shutter()
            assert (n, d) in HW_SHUTTERS[1] and n == 1 and d >= min_denom
            mu.mem_write(OSD_OBJ, bytes(0x400))
            mu.reg_write(A.UC_ARM64_REG_SP, STACK - 0x30)
            mu.mem_write(STACK - 0x30, struct.pack("<QQQQQ", 0, STOP, 0, 0, 0))
            mu.reg_write(X(19), OSD_OBJ)
            mu.reg_write(X(21), OSD_OBJ + 0x4C)
            mu.reg_write(A.UC_ARM64_REG_PC, ADDR_OSD_FORMAT)
            mu.emu_start(ADDR_OSD_FORMAT, STOP, count=200_000)
            assert mu.mem_read(OSD_OBJ + 0x4B, 1)[0] == OSD_SENTINEL
            seen_osd.append(events["osd_set_str"][-1][1])
            mu.reg_write(A.UC_ARM64_REG_SP, STACK - 0x40)
            mu.mem_write(STACK - 0x40, struct.pack("<QQQQ", 0, STOP, FTR_OBJ, 0))
            mu.reg_write(X(1), FTR_OBJ)
            mu.reg_write(X(3), FTR_VAL)
            mu.reg_write(X(19), FTR_OBJ)
            mu.reg_write(A.UC_ARM64_REG_PC, ADDR_FOOTER_TOUCH_SHUTTER)
            mu.emu_start(ADDR_FOOTER_TOUCH_SHUTTER, STOP, count=200_000)
            assert struct.unpack("<I", mu.mem_read(FTR_OBJ + 0x30, 4))[0] == 0x0200A0B3
            assert events["osd_set_str"][-1][1] == ANGLES_OSD[angle_idx]
            call(ADDR_SET_SHUT_SEQ, x0=0x10013000, x1=1, x2=1)
        assert seen_osd == ANGLES_OSD
    log.append("PASS A5 19-angle full sweep @ 25p/50p/23.98p/59.94p + pure ${v1} OSD check")


def run_pb_so(so_path: Path, app_mem: bytearray, fail_write=None):
    raw = so_path.read_bytes()
    e_phoff = struct.unpack_from("<Q", raw, 32)[0]
    e_phnum = struct.unpack_from("<H", raw, 56)[0]
    dyn = next(struct.unpack_from("<IIQQQQQQ", raw, e_phoff + i * 56) for i in range(e_phnum)
               if struct.unpack_from("<I", raw, e_phoff + i * 56)[0] == 2)
    dt = {}
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", raw, o)
        if t == 0:
            break
        dt.setdefault(t, v)
    assert 1 not in dt

    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    APP, LIB, STACK, STOP = 0x10000000, 0x20000000, 0x30000000, 0x40000000
    mu.mem_map(APP, APPFW_MAPPED)
    mu.mem_write(APP, bytes(app_mem))
    mu.mem_map(LIB, 0x200000)
    for i in range(e_phnum):
        pt, _, po, pv, _, pf, pm, _ = struct.unpack_from("<IIQQQQQQ", raw, e_phoff + i * 56)
        if pt == 1:
            mu.mem_write(LIB + pv, raw[po:po + pf] + bytes(pm - pf))
    for off in range(dt[7], dt[7] + dt[8], dt[9]):
        r_off, r_inf, r_add = struct.unpack_from("<QQq", raw, off)
        if (r_inf & 0xFFFFFFFF) == 0x403:
            mu.mem_write(LIB + r_off, struct.pack("<Q", LIB + r_add))
    ctor = struct.unpack_from("<Q", mu.mem_read(LIB + dt[25], 8), 0)[0]
    mu.mem_map(STACK, 0x100000)
    mu.mem_map(STOP, 0x1000)

    maps_txt = f"{APP:08x}-{APP + APPFW_MAPPED:08x} r-xp 00000000 00:00 1 /system/lib/appFw.so\n".encode()
    st = {"n": 3, "files": {}, "out": bytearray(), "writes": []}

    def cstr(p: int) -> str:
        b = bytearray()
        while len(b) < 256:
            c = bytes(mu.mem_read(p + len(b), 1))
            if c == b"\0":
                return b.decode()
            b += c
        raise ValueError

    def svc(uc, _i, _u) -> None:
        nr = uc.reg_read(X(8))
        a = [uc.reg_read(X(k)) for k in range(6)]
        if nr == 56:
            p = cstr(a[1])
            fd = st["n"]
            st["n"] += 1
            if p == "/proc/self/maps":
                st["files"][fd] = [p, 0, maps_txt]
                ret = fd
            elif p in ("/proc/self/mem", "/tmp_wbshd/readcheck_result.txt"):
                st["files"][fd] = [p, 0, None]
                ret = fd
            else:
                st["n"] -= 1
                ret = -2
        elif nr == 57:
            assert st["files"].pop(a[0], None) is not None
            ret = 0
        elif nr == 63:
            f = st["files"][a[0]]
            chunk = f[2][f[1]:f[1] + a[2]]
            f[1] += len(chunk)
            uc.mem_write(a[1], chunk)
            ret = len(chunk)
        elif nr == 64:
            assert st["files"][a[0]][0] == "/tmp_wbshd/readcheck_result.txt"
            st["out"] += bytes(uc.mem_read(a[1], a[2]))
            ret = a[2]
        elif nr == 67:
            assert st["files"][a[0]][0] == "/proc/self/mem" and APP <= a[3] and a[3] + a[2] <= APP + APPFW_MAPPED
            uc.mem_write(a[1], bytes(app_mem[a[3] - APP:a[3] - APP + a[2]]))
            ret = a[2]
        elif nr == 68:
            assert st["files"][a[0]][0] == "/proc/self/mem" and APP <= a[3] and a[3] + a[2] <= APP + APPFW_MAPPED
            st["writes"].append(a[3] - APP)
            if fail_write is not None and len(st["writes"]) == fail_write:
                ret = -5
            else:
                data = bytes(uc.mem_read(a[1], a[2]))
                uc.mem_write(a[3], data)
                app_mem[a[3] - APP:a[3] - APP + a[2]] = data
                ret = a[2]
        elif nr in (61, 175):
            ret = 0
        else:
            raise AssertionError(f"unhandled syscall {nr}")
        uc.reg_write(X(0), ret & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, svc)
    mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0xF0000)
    mu.reg_write(A.UC_ARM64_REG_LR, STOP)
    mu.emu_start(ctor, STOP, count=200_000_000)
    assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP and not st["files"]
    return st["out"].decode(), st["writes"]


def emu_libs(z: bytes, sites, built: Dict[int, Tuple[Path, str, int]], log: List[str]) -> None:
    u36, u37, u38 = built[36][0], built[37][0], built[38][0]
    write_offs = [v for v, _, k, _, _ in sites if k == 1]

    mem = bytearray(z[:APPFW_MAPPED])
    rep, w = run_pb_so(u36, mem)
    assert "verdict: READY:" in rep and not w and mem == z[:APPFW_MAPPED], rep
    rep, w = run_pb_so(u37, mem)
    assert "DONE" in rep and w == write_offs, (rep, len(w))
    assert all(off >= 0x017D0000 for off in w[-14:]) and all(RX_CAVE_BASE <= off < RX_CAVE_LIMIT for off in w[:-14])
    applied_snap = bytes(mem)
    rep, w = run_pb_so(u37, mem)
    assert "NOTHING TO DO" in rep and not w and mem == applied_snap, rep
    rep, w = run_pb_so(u38, mem)
    assert "DONE" in rep and w == write_offs[::-1] and mem == z[:APPFW_MAPPED], rep
    rep, w = run_pb_so(u38, mem)
    assert "NOTHING TO DO" in rep and not w, rep
    log.append(f"PASS B1 levels 36/37/38 lifecycle: check 0 writes, apply {len(write_offs)} sites (cave first, 14 hooks last), re-apply no-op, putback reverse bit-exact")

    for what, at in (
        ("ELF guard", 0x04),
        ("cave byte", RX_CAVE_BASE + 0x40),
        ("hook byte (osd_format)", ADDR_OSD_FORMAT),
        ("hook byte (mp_desc)", ADDR_MP_DESC_MODE_BL),
    ):
        bad = bytearray(z[:APPFW_MAPPED])
        bad[at] ^= 1
        snap = bytes(bad)
        rep, w = run_pb_so(u37, bad)
        assert "nothing is written" in rep and not w and bad == snap, (what, rep)
    log.append("PASS B2 refusals: 4 corrupted guard/cave/hook cases refused with 0 writes")

    n_tot = len(write_offs)
    for tag, so, start_img in (("apply", u37, z[:APPFW_MAPPED]), ("putback", u38, applied_snap)):
        for pos in (1, 10, n_tot - 14, n_tot - 13, n_tot):
            m = bytearray(start_img)
            rep, _ = run_pb_so(so, m, fail_write=pos)
            assert "NOT DONE" in rep and m == start_img, (tag, pos, rep)
    log.append("PASS B3 rollback: pwrite failures across cave & hooks roll back bit-exact (apply & putback)")
