"""Build and emulate shutterangle3_zve10m2_v1 for Sony ZV-E10 II (ZV-E10M2) firmware 1.02.

OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, Tuple

from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs

from arm64_asm import Asm, encode_b, encode_bl
from consts_zve10m2 import (
    ADDR_BUILD_VALID_LIST,
    ADDR_CTRL_LOCK,
    ADDR_CTRL_UNLOCK,
    ADDR_FILE_FORMAT_SYNC,
    ADDR_FOOTER_TOUCH_RET,
    ADDR_FOOTER_TOUCH_SHUTTER,
    ADDR_GET_CUR_SHUTTER,
    ADDR_GET_EXP_MODE,
    ADDR_GET_FILE_FORMAT,
    ADDR_GET_FILE_FORMAT_ATTR,
    ADDR_GET_FLEX_TV_MANUAL,
    ADDR_GET_LIMIT_MODE,
    ADDR_GET_MOVIE_FPS_BASE,
    ADDR_GET_SQ_FPS,
    ADDR_GET_SYSMODE,
    ADDR_KEY_REMAP_BL,
    ADDR_KEY_REMAP_FN,
    ADDR_LOCK_ACQUIRE,
    ADDR_LOCK_RELEASE,
    ADDR_MODEL_NOTIFY,
    ADDR_MOVIE_FPS_SYNC,
    ADDR_MP_DESC_MODE_BL,
    ADDR_MP_SYNC_MODE_BL,
    ADDR_OSD_FORMAT,
    ADDR_OSD_FORMAT_EPILOGUE,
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
    ADDR_SQ_FPS_SYNC,
    ADDR_SYSMODE_IS_SQ,
    ADDR_TOKEN_LIST_CLEAR,
    ADDR_VIEW_MP_UPDATE,
    ADDR_VIEW_MP_UPDATE_DRAW,
    ADDR_VIEW_MP_UPDATE_RET,
    ADDR_WIDGET_GET_MODE,
    ADDR_WIDGET_SET_MODE,
    ANGLES_MDEG,
    ANGLES_OSD,
    DEFAULT_ANGLE_IDX,
    DESIGNS,
    HELPER,
    HELPER_ZVE10M2,
    HERE,
    KEY_CUR_SHUTTER,
    KEY_NONE,
    MOVIE_FPS_X100,
    NAME,
    OFF_ACT_DENOM,
    OFF_ACT_NUMER,
    OFF_ANGLE_IDX,
    OFF_APPLY_CNT,
    OFF_ENABLED,
    OFF_GUARD,
    OFF_LAST_FPS,
    OFF_LAST_KEY,
    OFF_MAGIC,
    OFF_MODE_OK,
    OFF_OSD_CNT,
    OFF_TGT_DENOM,
    OFF_TGT_NUMER,
    OFF_TOGGLE_CNT,
    OSD_FOOTER_PAT,
    OSD_HALIGN_CENTER,
    OSD_RAW_STR_PAT,
    OSD_SENTINEL,
    RELA_DYN_OFF,
    RET_BYPASS_ABS_A,
    RET_BYPASS_ABS_B,
    RET_BYPASS_MODE_SYNC,
    RW_STATE_BASE,
    RW_STATE_SIZE,
    RX_CAVE_BASE,
    RX_CAVE_LIMIT,
    SQ_FPS_LIST,
    STATE_MAGIC,
    TOGGLE_KEY_C1,
    ZVE10M2_APPFW_SHA256,
    resolve_appfw,
)
from emu_shutter3_zve10m2 import emu_libs, emu_logic
import struct


def build_cave() -> Tuple[bytes, Dict[str, int]]:
    a = Asm(RX_CAVE_BASE)

    a.label("tbl_angles_mdeg")
    for mdeg in ANGLES_MDEG:
        a.bytes_data(struct.pack("<I", mdeg))

    a.label("tbl_movie_fps_x100")
    for fps in MOVIE_FPS_X100:
        a.bytes_data(struct.pack("<H", fps))

    a.label("tbl_sq_fps")
    a.bytes_data(bytes(SQ_FPS_LIST))

    a.align(4)
    a.label("tbl_angles_osd")
    for s in ANGLES_OSD:
        raw = s.encode("utf-8")
        assert len(raw) < 12
        a.bytes_data(raw.ljust(12, b"\x00"))
    a.align(4)

    # fn_get_state() -> x0 = RW_STATE_BASE
    a.label("fn_get_state")
    a.adrp_add("x0", RW_STATE_BASE)
    a.ldr_uoff("w1", "x0", OFF_MAGIC)
    a.mov_imm("w2", STATE_MAGIC)
    a.cmp_reg("w1", "w2")
    a.b_cond("eq", "get_state_ok")
    a.str_uoff("w2", "x0", OFF_MAGIC)
    a.movz("w1", 1)
    a.str_uoff("w1", "x0", OFF_ENABLED)
    a.movz("w1", DEFAULT_ANGLE_IDX)
    a.str_uoff("w1", "x0", OFF_ANGLE_IDX)
    a.str_uoff("wzr", "x0", OFF_GUARD)
    a.str_uoff("wzr", "x0", OFF_OSD_CNT)
    a.label("get_state_ok")
    a.ret()

    # fn_is_movie_manual_tv_lockfree() -> w0 = 0/1
    a.label("fn_is_movie_manual_tv_lockfree")
    a.stp_pre("x29", "x30", "sp", -0x20)
    a.mov_reg("x29", "sp")
    a.stp_uoff("x19", "x20", "sp", 0x10)
    a.bl(ADDR_GET_SYSMODE)
    a.ldr_uoff("w19", "x0", 0)
    a.bl(ADDR_GET_FLEX_TV_MANUAL)
    a.ldr_uoff("w20", "x0", 0)

    for sm in (15, 16, 20, 21):
        a.cmp_imm("w19", sm)
        a.b_cond("eq", "mtv_true")
    a.cmp_imm("w19", 27)
    a.b_cond("eq", "mtv_flex")
    a.cmp_imm("w19", 28)
    a.b_cond("ne", "mtv_false")
    a.label("mtv_flex")
    a.cmp_imm("w20", 1)
    a.b_cond("eq", "mtv_true")

    a.label("mtv_false")
    a.movz("w0", 0)
    a.b("mtv_done")
    a.label("mtv_true")
    a.movz("w0", 1)
    a.label("mtv_done")
    a.adrp_add("x1", RW_STATE_BASE)
    a.str_uoff("w0", "x1", OFF_MODE_OK)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x20)
    a.ret()

    # fn_get_fps_x100() -> w0 = fps_x100
    a.label("fn_get_fps_x100")
    a.stp_pre("x29", "x30", "sp", -0x40)
    a.mov_reg("x29", "sp")
    a.stp_uoff("x19", "x20", "sp", 0x10)
    a.stp_uoff("x21", "x22", "sp", 0x20)
    a.add_imm("x19", "x29", 0x30)
    a.mov_reg("x0", "x19")
    a.bl(ADDR_LOCK_ACQUIRE)
    a.bl(ADDR_GET_SYSMODE)
    a.ldr_uoff("w20", "x0", 0)
    a.bl(ADDR_GET_FILE_FORMAT)
    a.ldr_uoff("w21", "x0", 0)
    a.cmp_imm("w21", 0xC)
    a.b_cond("ne", "fps_ff_ok")
    a.bl(ADDR_GET_FILE_FORMAT_ATTR)
    a.ldr_uoff("w21", "x0", 0)
    a.label("fps_ff_ok")
    a.mov_reg("x0", "x19")
    a.bl(ADDR_LOCK_RELEASE)

    a.mov_reg("w0", "w20")
    a.bl(ADDR_SYSMODE_IS_SQ)
    a.tst_low8("w0")
    a.b_cond("eq", "fps_is_movie")

    # S&Q path (0..15, 16 == INVALID reading [x0, #8])
    a.mov_reg("x0", "x19")
    a.bl(ADDR_LOCK_ACQUIRE)
    a.bl(ADDR_GET_SQ_FPS)
    a.ldr_uoff("w20", "x0", 0)
    a.cmp_imm("w20", 16)
    a.b_cond("ne", "sq_fps_val_ok")
    a.ldr_uoff("w20", "x0", 8)
    a.label("sq_fps_val_ok")
    a.mov_reg("x0", "x19")
    a.bl(ADDR_LOCK_RELEASE)
    a.cmp_imm("w20", 15)
    a.b_cond("hi", "fps_fallback_2398")
    a.adr("x1", "tbl_sq_fps")
    a.ldrb_idx("w0", "x1", "w20")
    a.movz("w1", 100)
    a.mul("w0", "w0", "w1")
    a.b("fps_done")

    # Movie path (file_format 5..11 -> 0..6, stride 0x28 bytes; FPS 0..6, 7 == INVALID reading [x0, #8])
    a.label("fps_is_movie")
    a.sub_imm("w21", "w21", 5)
    a.cmp_imm("w21", 6)
    a.b_cond("hi", "fps_fallback_2398")
    a.mov_reg("x0", "x19")
    a.bl(ADDR_LOCK_ACQUIRE)
    a.bl(ADDR_GET_MOVIE_FPS_BASE)
    a.movz("w1", 0x28)
    a.mul("w1", "w21", "w1")
    a.add_uxtw("x0", "x0", "w1")
    a.ldr_uoff("w20", "x0", 0)
    a.cmp_imm("w20", 7)
    a.b_cond("ne", "movie_fps_val_ok")
    a.ldr_uoff("w20", "x0", 8)
    a.label("movie_fps_val_ok")
    a.mov_reg("x0", "x19")
    a.bl(ADDR_LOCK_RELEASE)
    a.cmp_imm("w20", 8)
    a.b_cond("hi", "fps_fallback_2398")
    a.adr("x1", "tbl_movie_fps_x100")
    a.ldrh_idx("w0", "x1", "w20")
    a.b("fps_done")

    a.label("fps_fallback_2398")
    a.movz("w0", 2398)
    a.label("fps_done")
    a.ldp_uoff("x21", "x22", "sp", 0x20)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x40)
    a.ret()

    # fn_apply_shutter(): stack [0x000..0x3e8] out_buf (u64 count at +8, u64 entries at +0x158)
    #                           [0x440..0x460] cur_shutter 32B, [0x460..0x470] ctrl_lock, [0x470..0x480] lock_acq
    a.label("fn_apply_shutter")
    a.stp_pre("x29", "x30", "sp", -0x70)
    a.mov_reg("x29", "sp")
    a.stp_uoff("x19", "x20", "sp", 0x10)
    a.stp_uoff("x21", "x22", "sp", 0x20)
    a.stp_uoff("x23", "x24", "sp", 0x30)
    a.stp_uoff("x25", "x26", "sp", 0x40)
    a.stp_uoff("x27", "x28", "sp", 0x50)
    a.sub_imm("sp", "sp", 0x490)

    a.bl("fn_get_state")
    a.mov_reg("x19", "x0")
    a.ldr_uoff("w0", "x19", OFF_GUARD)
    a.cbnz("w0", "apply_ret")
    a.ldr_uoff("w0", "x19", OFF_ENABLED)
    a.cbz("w0", "apply_ret")

    a.bl("fn_is_movie_manual_tv_lockfree")
    a.cbz("w0", "apply_ret")

    a.movz("w0", 1)
    a.str_uoff("w0", "x19", OFF_GUARD)

    a.bl("fn_get_fps_x100")
    a.mov_reg("w20", "w0")
    a.str_uoff("w20", "x19", OFF_LAST_FPS)
    a.ldr_uoff("w21", "x19", OFF_ANGLE_IDX)
    a.cmp_imm("w21", 18)
    a.b_cond("ls", "apply_idx_ok")
    a.movz("w21", DEFAULT_ANGLE_IDX)
    a.str_uoff("w21", "x19", OFF_ANGLE_IDX)
    a.label("apply_idx_ok")
    a.adr("x0", "tbl_angles_mdeg")
    a.ldr_w_idx("w21", "x0", "w21")
    a.movz("w0", 3600)
    a.umull("x22", "w20", "w0")

    a.lsr_imm("x0", "x21", 1)
    a.add_reg("x0", "x22", "x0")
    a.udiv("x0", "x0", "x21")
    a.movz("w1", 1)
    a.str_uoff("w1", "x19", OFF_TGT_NUMER)
    a.str_uoff("w0", "x19", OFF_TGT_DENOM)

    a.add_imm("x20", "sp", 0x470)
    a.mov_reg("x0", "x20")
    a.bl(ADDR_LOCK_ACQUIRE)
    a.bl(ADDR_GET_CUR_SHUTTER)
    a.ldp_uoff("x2", "x3", "x0", 0)
    a.str_uoff("x2", "sp", 0x440)
    a.str_uoff("x3", "sp", 0x448)
    a.ldp_uoff("x4", "x5", "x0", 0x10)
    a.str_uoff("x4", "sp", 0x450)
    a.str_uoff("x5", "sp", 0x458)
    a.ldr_uoff("w23", "x0", 0)
    a.ldr_uoff("w24", "x0", 4)
    a.bl(ADDR_GET_EXP_MODE)
    a.ldr_uoff("w25", "x0", 0)
    a.bl(ADDR_GET_LIMIT_MODE)
    a.ldr_uoff("w26", "x0", 0)
    a.mov_reg("x0", "x20")
    a.bl(ADDR_LOCK_RELEASE)

    a.movz("x27", 0)
    a.mov_imm("w0", 0xFFFF)
    a.cmp_reg("w23", "w0")
    a.b_cond("eq", "cur_norm_done")
    a.add_reg("w0", "w23", "w23", lsl=1)
    a.cmp_reg("w0", "w24")
    a.b_cond("hi", "cur_gt_third")
    a.lsl_imm("x0", "x23", 32)
    a.add_reg("x27", "x24", "x0")
    a.b("cur_norm_done")
    a.label("cur_gt_third")
    a.movz("w0", 10)
    a.umull("x0", "w23", "w0")
    a.udiv("x0", "x0", "x24")
    a.lsl_imm("x0", "x0", 32)
    a.add_imm("x27", "x0", 10)
    a.label("cur_norm_done")

    a.movz("w3", 0)
    a.movz("w4", 0)
    a.mov_reg("w1", "w25")
    a.mov_reg("w2", "w26")
    a.mov_reg("x8", "sp")
    a.add_imm("x0", "sp", 0x440)
    a.bl(ADDR_BUILD_VALID_LIST)

    a.ldr_uoff("x20", "sp", 8)
    a.cbz("x20", "apply_notify_and_clear")
    a.add_imm("x23", "sp", 0x158)
    a.movz("x24", 0)
    a.mov_imm("w25", 0xFFFFFFFF)
    a.movz("w26", 0)
    a.mov_imm("x10", 0x7FFFFFFFFFFFFFFF)
    a.movz("x11", 10000)
    a.mov_imm("x12", 0x7FFFFFFFFFFFFFFF)
    a.mov_imm("w13", 0xFFFFFFFF)
    a.lsr_imm("x14", "x27", 32)
    a.mov_reg("w15", "w27")

    a.label("scan_loop")
    a.ldr_x_idx("x0", "x23", "x24")
    a.cmp_reg("x0", "x27")
    a.b_cond("ne", "scan_not_cur")
    a.mov_reg("w25", "w24")
    a.label("scan_not_cur")
    a.lsr_imm("x1", "x0", 32)
    a.mov_reg("w2", "w0")
    a.mul("x3", "x1", "x22")
    a.mul("x4", "x2", "x21")
    a.cbz("x3", "scan_next")
    a.cbz("x4", "scan_next")
    a.cmp_reg("x3", "x4")
    a.csel("x5", "x3", "x4", "hs")
    a.csel("x6", "x4", "x3", "hs")
    a.mul("x5", "x5", "x11")
    a.udiv("x5", "x5", "x6")
    a.cmp_reg("x5", "x10")
    a.b_cond("hs", "scan_check_cur_near")
    a.mov_reg("x10", "x5")
    a.mov_reg("w26", "w24")
    a.str_uoff("w1", "x19", OFF_ACT_NUMER)
    a.str_uoff("w2", "x19", OFF_ACT_DENOM)

    a.label("scan_check_cur_near")
    a.mul("x3", "x1", "x15")
    a.mul("x4", "x2", "x14")
    a.cbz("x3", "scan_next")
    a.cbz("x4", "scan_next")
    a.cmp_reg("x3", "x4")
    a.csel("x5", "x3", "x4", "hs")
    a.csel("x6", "x4", "x3", "hs")
    a.mul("x5", "x5", "x11")
    a.udiv("x5", "x5", "x6")
    a.cmp_reg("x5", "x12")
    a.b_cond("hs", "scan_next")
    a.mov_reg("x12", "x5")
    a.mov_reg("w13", "w24")

    a.label("scan_next")
    a.add_imm("x24", "x24", 1)
    a.cmp_reg("x24", "x20")
    a.b_cond("lo", "scan_loop")

    a.cmp_imm("w25", 0)
    a.b_cond("ge", "apply_have_cur")
    a.mov_reg("w25", "w13")
    a.cmp_imm("w25", 0)
    a.b_cond("lt", "apply_notify_and_clear")
    a.label("apply_have_cur")
    a.sub_reg("w1", "w26", "w25")
    a.cbz("w1", "apply_notify_and_clear")
    a.mov_reg("x20", "x1")
    a.add_imm("x28", "sp", 0x460)
    a.str_uoff("xzr", "sp", 0x460)
    a.mov_reg("x0", "x28")
    a.bl(ADDR_CTRL_LOCK)
    a.mov_reg("x0", "x28")
    a.mov_reg("w1", "w20")
    a.movz("w2", 0)
    a.bl("tramp_set_shut_seq")
    a.mov_reg("x0", "x28")
    a.bl(ADDR_CTRL_UNLOCK)

    a.ldr_uoff("w0", "x19", OFF_APPLY_CNT)
    a.add_imm("w0", "w0", 1)
    a.str_uoff("w0", "x19", OFF_APPLY_CNT)

    a.label("apply_notify_and_clear")
    a.movz("w0", KEY_CUR_SHUTTER)
    a.bl(ADDR_MODEL_NOTIFY)
    a.str_uoff("wzr", "x19", OFF_GUARD)
    a.label("apply_ret")
    a.add_imm("sp", "sp", 0x490)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_uoff("x21", "x22", "sp", 0x20)
    a.ldp_uoff("x23", "x24", "sp", 0x30)
    a.ldp_uoff("x25", "x26", "sp", 0x40)
    a.ldp_uoff("x27", "x28", "sp", 0x50)
    a.ldp_post("x29", "x30", "sp", 0x70)
    a.ret()

    # HOOK 1: ADDR_SET_SHUT_SEQ (0x024833E0)
    a.label("tramp_set_shut_seq")
    a.stp_pre("x29", "x30", "sp", -0x70)
    a.b(ADDR_SET_SHUT_SEQ + 4)

    a.label("hook_set_shut_seq")
    # Note: do NOT bypass on w2 != 0; ZV-E10 II dial callers (0x021b2eb0, 0x021b3f34, 0x01a7eab0) pass w2=1 wrap flag.
    for ret_va in (RET_BYPASS_MODE_SYNC, RET_BYPASS_ABS_A, RET_BYPASS_ABS_B):
        a.adrp_add("x9", ret_va)
        a.cmp_reg("x30", "x9")
        a.b_cond("eq", "tramp_set_shut_seq")

    a.adrp_add("x9", RW_STATE_BASE)
    a.ldr_uoff("w10", "x9", OFF_MAGIC)
    a.mov_imm("w11", STATE_MAGIC)
    a.cmp_reg("w10", "w11")
    a.b_cond("ne", "shut_seq_slow")
    a.ldr_uoff("w10", "x9", OFF_GUARD)
    a.cbnz("w10", "tramp_set_shut_seq")
    a.ldr_uoff("w10", "x9", OFF_ENABLED)
    a.cbz("w10", "tramp_set_shut_seq")

    a.label("shut_seq_slow")
    a.stp_pre("x29", "x30", "sp", -0x30)
    a.mov_reg("x29", "sp")
    a.stp_uoff("x19", "x20", "sp", 0x10)
    a.str_uoff("w2", "sp", 0x20)
    a.mov_reg("x19", "x0")
    a.mov_reg("w20", "w1")

    a.bl("fn_get_state")
    a.ldr_uoff("w1", "x0", OFF_GUARD)
    a.cbnz("w1", "shut_seq_restore_tramp")
    a.ldr_uoff("w1", "x0", OFF_ENABLED)
    a.cbz("w1", "shut_seq_restore_tramp")
    a.bl("fn_is_movie_manual_tv_lockfree")
    a.cbz("w0", "shut_seq_restore_tramp")

    a.bl("fn_get_state")
    a.ldr_uoff("w2", "x0", OFF_ANGLE_IDX)
    a.cmp_imm("w2", 18)
    a.b_cond("ls", "shut_seq_idx_ok")
    a.movz("w2", DEFAULT_ANGLE_IDX)
    a.label("shut_seq_idx_ok")
    a.cmp_imm("w20", 0)
    a.b_cond("lt", "shut_seq_slower")
    a.cmp_imm("w20", 18)
    a.b_cond("ls", "shut_seq_add_ok")
    a.movz("w20", 18)
    a.label("shut_seq_add_ok")
    a.add_reg("w2", "w2", "w20")
    a.cmp_imm("w2", 18)
    a.b_cond("ls", "shut_seq_store")
    a.movz("w2", 18)
    a.b("shut_seq_store")

    a.label("shut_seq_slower")
    a.sub_reg("w20", "wzr", "w20")
    a.cmp_imm("w20", 18)
    a.b_cond("ls", "shut_seq_sub_ok")
    a.movz("w20", 18)
    a.label("shut_seq_sub_ok")
    a.cmp_reg("w2", "w20")
    a.b_cond("lo", "shut_seq_zero")
    a.sub_reg("w2", "w2", "w20")
    a.b("shut_seq_store")
    a.label("shut_seq_zero")
    a.movz("w2", 0)

    a.label("shut_seq_store")
    a.str_uoff("w2", "x0", OFF_ANGLE_IDX)
    a.bl("fn_apply_shutter")
    a.movz("w0", 1)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x30)
    a.ret()

    a.label("shut_seq_restore_tramp")
    a.mov_reg("x0", "x19")
    a.mov_reg("w1", "w20")
    a.ldr_uoff("w2", "sp", 0x20)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x30)
    a.b("tramp_set_shut_seq")

    # HOOKS 2-4: Movie FPS (-0x90), File format (-0x80), S&Q FPS (-0x80)
    for tag, va, frame in (
        ("movie_fps", ADDR_MOVIE_FPS_SYNC, -0x90),
        ("file_format", ADDR_FILE_FORMAT_SYNC, -0x80),
        ("sq_fps", ADDR_SQ_FPS_SYNC, -0x80),
    ):
        a.label(f"tramp_{tag}_sync")
        a.stp_pre("x29", "x30", "sp", frame)
        a.b(va + 4)

        a.label(f"hook_{tag}_sync")
        a.stp_pre("x29", "x30", "sp", -0x20)
        a.mov_reg("x29", "sp")
        a.bl(f"tramp_{tag}_sync")
        a.bl("fn_get_state")
        a.ldr_uoff("w0", "x0", OFF_ENABLED)
        a.cbz("w0", f"{tag}_sync_ret")
        a.bl("fn_apply_shutter")
        a.label(f"{tag}_sync_ret")
        a.ldp_post("x29", "x30", "sp", 0x20)
        a.ret()

    # HOOK 5: ADDR_KEY_REMAP_BL (0x01D95BB0 -> 0x01751C14)
    a.label("hook_key_remap")
    a.ldr_uoff("w9", "x1", 0)
    a.mov_imm("w10", TOGGLE_KEY_C1)
    a.sub_reg("w11", "w9", "w10")
    a.cmp_imm("w11", 2)
    a.b_cond("hi", "key_pass_fast")

    a.stp_pre("x29", "x30", "sp", -0x40)
    a.mov_reg("x29", "sp")
    a.stp_uoff("x19", "x20", "sp", 0x10)
    a.stp_uoff("x21", "x22", "sp", 0x20)
    a.str_uoff("w4", "sp", 0x30)
    a.str_uoff("w11", "sp", 0x34)
    a.mov_reg("x19", "x0")
    a.mov_reg("x20", "x1")
    a.mov_reg("x21", "x2")
    a.mov_reg("x22", "x3")

    a.bl("fn_is_movie_manual_tv_lockfree")
    a.cbz("w0", "key_pass_restore")

    a.ldr_uoff("w11", "sp", 0x34)
    a.cbnz("w11", "key_consumed")

    a.bl("fn_get_state")
    a.mov_imm("w3", TOGGLE_KEY_C1)
    a.str_uoff("w3", "x0", OFF_LAST_KEY)
    a.ldr_uoff("w1", "x0", OFF_ENABLED)
    a.eor_imm1("w1", "w1")
    a.str_uoff("w1", "x0", OFF_ENABLED)
    a.ldr_uoff("w2", "x0", OFF_TOGGLE_CNT)
    a.add_imm("w2", "w2", 1)
    a.str_uoff("w2", "x0", OFF_TOGGLE_CNT)
    a.cbz("w1", "key_toggled_off")
    a.bl("fn_apply_shutter")
    a.b("key_consumed")

    a.label("key_toggled_off")
    a.movz("w0", KEY_CUR_SHUTTER)
    a.bl(ADDR_MODEL_NOTIFY)

    a.label("key_consumed")
    a.mov_imm("w1", KEY_NONE)
    a.str_uoff("w1", "x20", 0)
    a.str_uoff("w1", "x21", 0)
    a.ldp_uoff("x21", "x22", "sp", 0x20)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x40)
    a.ret()

    a.label("key_pass_restore")
    a.mov_reg("x0", "x19")
    a.mov_reg("x1", "x20")
    a.mov_reg("x2", "x21")
    a.mov_reg("x3", "x22")
    a.ldr_uoff("w4", "sp", 0x30)
    a.ldp_uoff("x21", "x22", "sp", 0x20)
    a.ldp_uoff("x19", "x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x40)
    a.label("key_pass_fast")
    a.b(ADDR_KEY_REMAP_FN)

    # HOOK 6: ADDR_OSD_FORMAT (0x0228EE20)
    a.label("hook_osd_format")
    a.stp_pre("x29", "x30", "sp", -0x20)
    a.mov_reg("x29", "sp")
    a.str_uoff("x20", "sp", 0x10)

    a.strb_uoff("wzr", "x19", 0x4B)
    a.bl("fn_get_state")
    a.mov_reg("x20", "x0")
    a.ldr_uoff("w0", "x20", OFF_ENABLED)
    a.cbz("w0", "osd_fmt_stock")
    a.bl("fn_is_movie_manual_tv_lockfree")
    a.cbz("w0", "osd_fmt_stock")

    a.ldr_uoff("w1", "x20", OFF_ANGLE_IDX)
    a.cmp_imm("w1", 18)
    a.b_cond("ls", "osd_idx_ok")
    a.movz("w1", DEFAULT_ANGLE_IDX)
    a.label("osd_idx_ok")
    a.adr("x2", "tbl_angles_osd")
    a.movz("w3", 12)
    a.mul("w1", "w1", "w3")
    a.add_uxtw("x20", "x2", "w1")

    a.mov_reg("x0", "x21")
    a.movz("w1", 0)
    a.bl(ADDR_OSD_TOKEN_SLOT)
    a.mov_reg("x1", "x20")
    a.bl(ADDR_OSD_TOKEN_SET_STR)

    a.adrp_add("x20", RW_STATE_BASE)
    a.ldr_uoff("w0", "x20", OFF_OSD_CNT)
    a.add_imm("w0", "w0", 1)
    a.str_uoff("w0", "x20", OFF_OSD_CNT)

    a.strb_uoff("wzr", "x19", 0x3C)
    a.movz("w0", OSD_SENTINEL)
    a.strb_uoff("w0", "x19", 0x4B)

    a.ldr_uoff("x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x20)
    a.b(ADDR_OSD_FORMAT_EPILOGUE)

    a.label("osd_fmt_stock")
    a.ldr_uoff("x20", "sp", 0x10)
    a.ldp_post("x29", "x30", "sp", 0x20)
    a.ldrb_uoff("w0", "x19", 0x49)
    a.b(ADDR_OSD_FORMAT + 4)

    # HOOK 7: ADDR_OSD_VIEW_MP (0x017D0724) -- x19 == x20 + 0x778, sentinel [x20, #0x2c3]
    a.label("hook_osd_view_mp")
    a.ldrb_uoff("w0", "x20", 0x2C3)
    a.cmp_imm("w0", OSD_SENTINEL)
    a.b_cond("ne", "view_mp_stock")
    a.mov_imm("w1", OSD_HALIGN_CENTER)
    a.str_uoff("w1", "x19", 0x4C)
    a.ldr_uoff("w1", "x20", 0x294)
    a.cmp_imm("w1", 480)
    a.b_cond("hs", "view_mp_keep_w")
    a.movz("w1", 94)
    a.str_uoff("w1", "x19", 0x20)
    a.label("view_mp_keep_w")
    a.movz("w0", OSD_RAW_STR_PAT & 0xFFFF)
    a.b(ADDR_OSD_VIEW_MP_JOIN)
    a.label("view_mp_stock")
    a.ldrb_uoff("w0", "x20", 0x2C1)
    a.b(ADDR_OSD_VIEW_MP + 4)

    # HOOKS 8-10: LiveView widgets 1/2/3 (stack sentinel [x29, #0x83], stock [x29, #0x81])
    for lbl, va, join_va in (
        ("lv1", ADDR_OSD_LV1, ADDR_OSD_LV1_JOIN),
        ("lv2", ADDR_OSD_LV2, ADDR_OSD_LV2_JOIN),
        ("lv3", ADDR_OSD_LV3, ADDR_OSD_LV3_JOIN),
    ):
        a.label(f"hook_osd_{lbl}")
        a.ldrb_uoff("w0", "x29", 0x83)
        a.cmp_imm("w0", OSD_SENTINEL)
        a.b_cond("ne", f"{lbl}_stock")
        a.movz("w0", OSD_RAW_STR_PAT & 0xFFFF)
        a.b(join_va)
        a.label(f"{lbl}_stock")
        a.ldrb_uoff("w0", "x29", 0x81)
        a.b(va + 4)

    # HOOK 11: ADDR_VIEW_MP_UPDATE (0x017D07F4)
    a.label("hook_view_mp_update")
    a.ldrb_uoff("w0", "x19", 0x2A4)
    a.cbz("w0", "view_mp_update_hide")
    a.ldrb_uoff("w0", "x19", 0x2B4)
    a.cbz("w0", "view_mp_update_draw")
    a.label("view_mp_update_hide")
    a.add_imm("x0", "x19", 0x5A0)
    a.movz("w1", 3)
    a.bl(ADDR_WIDGET_SET_MODE)
    a.b(ADDR_VIEW_MP_UPDATE_RET)
    a.label("view_mp_update_draw")
    a.b(ADDR_VIEW_MP_UPDATE_DRAW)

    # HOOKS 12-13: ADDR_MP_DESC_MODE_BL (0x017D14F4) & ADDR_MP_SYNC_MODE_BL (0x017D16E0)
    a.label("hook_mp_get_mode")
    a.ldr_uoff("w9", "x0", 0x208)
    a.cmp_imm("w9", 5)
    a.b_cond("ne", "mp_get_mode_stock")
    a.ldrb_uoff("w9", "x0", 0x2C3)
    a.cmp_imm("w9", OSD_SENTINEL)
    a.b_cond("ne", "mp_get_mode_stock")
    a.movz("w0", 3)
    a.ret()
    a.label("mp_get_mode_stock")
    a.b(ADDR_WIDGET_GET_MODE)

    # HOOK 14: ADDR_FOOTER_TOUCH_SHUTTER (0x0225D0BC)
    a.label("hook_footer_touch_shutter")
    a.ldrb_uoff("w1", "x3", 0xBC4)
    a.cbz("w1", "footer_touch_stock")
    a.mov_reg("x20", "x3")
    a.bl("fn_get_state")
    a.ldr_uoff("w0", "x0", OFF_ENABLED)
    a.cbz("w0", "footer_touch_stock_restore")
    a.bl("fn_is_movie_manual_tv_lockfree")
    a.cbz("w0", "footer_touch_stock_restore")
    a.bl("fn_get_state")
    a.ldr_uoff("w1", "x0", OFF_ANGLE_IDX)
    a.cmp_imm("w1", 18)
    a.b_cond("ls", "footer_idx_ok")
    a.movz("w1", DEFAULT_ANGLE_IDX)
    a.label("footer_idx_ok")
    a.adr("x2", "tbl_angles_osd")
    a.movz("w3", 12)
    a.mul("w1", "w1", "w3")
    a.add_uxtw("x21", "x2", "w1")
    a.mov_imm("w2", OSD_FOOTER_PAT)
    a.str_uoff("w2", "x19", 0x30)
    a.add_imm("x0", "x19", 0x58)
    a.bl(ADDR_TOKEN_LIST_CLEAR)
    a.add_imm("x0", "x19", 0x58)
    a.movz("w1", 0)
    a.bl(ADDR_OSD_TOKEN_SLOT)
    a.mov_reg("x1", "x21")
    a.bl(ADDR_OSD_TOKEN_SET_STR)
    a.b(ADDR_FOOTER_TOUCH_RET)
    a.label("footer_touch_stock_restore")
    a.mov_reg("x1", "x19")
    a.mov_reg("x3", "x20")
    a.ldrb_uoff("w1", "x3", 0xBC4)
    a.label("footer_touch_stock")
    a.b(ADDR_FOOTER_TOUCH_SHUTTER + 4)

    cave_bytes = a.finalize()
    assert len(cave_bytes) <= (RX_CAVE_LIMIT - RX_CAVE_BASE), (
        f"RX cave overflow: {len(cave_bytes)} > {RX_CAVE_LIMIT - RX_CAVE_BASE}"
    )
    return cave_bytes, a.labels


def build_artifacts(z: bytes):
    cave_bytes, labels = build_cave()
    cave_sz = (len(cave_bytes) + 15) & ~15
    assert RX_CAVE_BASE + cave_sz <= RX_CAVE_LIMIT
    assert (RX_CAVE_BASE - RELA_DYN_OFF) % 24 == 0
    for k in range((cave_sz + 23) // 24):
        assert struct.unpack_from("<I", z, RX_CAVE_BASE + 8 + 24 * k)[0] == 0x101

    cave_new = cave_bytes.ljust(cave_sz, b"\x00")
    cave_old = z[RX_CAVE_BASE:RX_CAVE_BASE + cave_sz]

    hook_specs = [
        ("hook_set_shut_seq",         ADDR_SET_SHUT_SEQ,         encode_b(ADDR_SET_SHUT_SEQ,         labels["hook_set_shut_seq"])),
        ("hook_movie_fps_sync",       ADDR_MOVIE_FPS_SYNC,       encode_b(ADDR_MOVIE_FPS_SYNC,       labels["hook_movie_fps_sync"])),
        ("hook_file_format_sync",     ADDR_FILE_FORMAT_SYNC,     encode_b(ADDR_FILE_FORMAT_SYNC,     labels["hook_file_format_sync"])),
        ("hook_sq_fps_sync",          ADDR_SQ_FPS_SYNC,          encode_b(ADDR_SQ_FPS_SYNC,          labels["hook_sq_fps_sync"])),
        ("hook_key_remap_bl",         ADDR_KEY_REMAP_BL,         encode_bl(ADDR_KEY_REMAP_BL,        labels["hook_key_remap"])),
        ("hook_osd_format",           ADDR_OSD_FORMAT,           encode_b(ADDR_OSD_FORMAT,           labels["hook_osd_format"])),
        ("hook_osd_view_mp",          ADDR_OSD_VIEW_MP,          encode_b(ADDR_OSD_VIEW_MP,          labels["hook_osd_view_mp"])),
        ("hook_osd_lv1",              ADDR_OSD_LV1,              encode_b(ADDR_OSD_LV1,              labels["hook_osd_lv1"])),
        ("hook_osd_lv2",              ADDR_OSD_LV2,              encode_b(ADDR_OSD_LV2,              labels["hook_osd_lv2"])),
        ("hook_osd_lv3",              ADDR_OSD_LV3,              encode_b(ADDR_OSD_LV3,              labels["hook_osd_lv3"])),
        ("hook_view_mp_update",       ADDR_VIEW_MP_UPDATE,       encode_b(ADDR_VIEW_MP_UPDATE,       labels["hook_view_mp_update"])),
        ("hook_mp_desc_mode_bl",      ADDR_MP_DESC_MODE_BL,      encode_bl(ADDR_MP_DESC_MODE_BL,     labels["hook_mp_get_mode"])),
        ("hook_mp_sync_mode_bl",      ADDR_MP_SYNC_MODE_BL,      encode_bl(ADDR_MP_SYNC_MODE_BL,     labels["hook_mp_get_mode"])),
        ("hook_footer_touch_shutter", ADDR_FOOTER_TOUCH_SHUTTER, encode_b(ADDR_FOOTER_TOUCH_SHUTTER, labels["hook_footer_touch_shutter"])),
    ]

    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    expected_mnem = {
        "hook_set_shut_seq": ("stp", "x29, x30, [sp, #-0x70]!"),
        "hook_movie_fps_sync": ("stp", "x29, x30, [sp, #-0x90]!"),
        "hook_file_format_sync": ("stp", "x29, x30, [sp, #-0x80]!"),
        "hook_sq_fps_sync": ("stp", "x29, x30, [sp, #-0x80]!"),
        "hook_key_remap_bl": ("bl", "#0x1751c14"),
        "hook_osd_format": ("ldrb", "w0, [x19, #0x49]"),
        "hook_osd_view_mp": ("ldrb", "w0, [x20, #0x2c1]"),
        "hook_osd_lv1": ("ldrb", "w0, [x29, #0x81]"),
        "hook_osd_lv2": ("ldrb", "w0, [x29, #0x81]"),
        "hook_osd_lv3": ("ldrb", "w0, [x29, #0x81]"),
        "hook_view_mp_update": ("ldrb", "w0, [x19, #0x2b4]"),
        "hook_mp_desc_mode_bl": ("bl", "#0x160f7c0"),
        "hook_mp_sync_mode_bl": ("bl", "#0x160f7c0"),
        "hook_footer_touch_shutter": ("ldrb", "w1, [x3, #0xbc4]"),
    }
    sites = []
    patches = []
    sites.append((0, 16, 0, z[0:16], b""))
    for _, hva, _ in hook_specs:
        g_off = hva + 4
        sites.append((g_off, 12, 0, z[g_off:g_off + 12], b""))
    for o in range(0, cave_sz, 16):
        n = min(16, cave_sz - o)
        s, c = cave_old[o:o + n], cave_new[o:o + n]
        sites.append((RX_CAVE_BASE + o, n, 1 if s != c else 0, s, c if s != c else b""))
        if s != c:
            patches.append({
                "binary": "appFw.so", "kind": "S-cave",
                "file_off": hex(RX_CAVE_BASE + o), "va": hex(RX_CAVE_BASE + o),
                "old": s.hex(), "new": c.hex(), "code": True,
                "note": "code area chunk (dead .rela.dyn ABS64 records)",
            })
    for name, va, new_b in hook_specs:
        old_b = z[va:va + 4]
        ins = list(md.disasm(old_b, va))
        assert len(ins) == 1 and (ins[0].mnemonic, ins[0].op_str) == expected_mnem[name], (name, ins)
        assert old_b != new_b and len(new_b) == 4
        sites.append((va, 4, 1, old_b, new_b))
        patches.append({
            "binary": "appFw.so", "kind": "S-hook",
            "file_off": hex(va), "va": hex(va),
            "old": old_b.hex(), "new": new_b.hex(), "code": True,
            "note": name,
        })
    assert len(sites) <= 256, f"pb_s0 too large: {len(sites)} > 256"

    hx16 = lambda b: ", ".join("0x%02x" % x for x in b.ljust(16, b"\0"))
    h = [
        f"/* Generated by contrib/zve10m2/shutter3/build_shutter3_zve10m2.py ({NAME}). Do not edit. */",
        f"/* appFw.so {ZVE10M2_APPFW_SHA256[:16]}... (ZV-E10 II 1.02). kind 1: site, kind 0: guard. Cave chunks first, 14 hooks last. OFFLINE-EMULATED ONLY. */",
        f'#define PB_DESIGN "{NAME}"',
        '#define PB_LIB "appFw.so"',
        f"#define PB_N_S0 {len(sites)}",
        "#define PB_N_DS 0",
        "#define PB_N_PTR 0",
        "#define PB_N_TREE 0",
        "#define PB_MAX 256",
        f"static const struct pb_site pb_s0[{len(sites)}] = {{",
    ]
    for v, n, k, s, c in sites:
        h.append(f"    {{ 0x{v:x}, {n}, {k}, {{ {hx16(s)} }}, {{ {hx16(c)} }} }},")
    h += [
        "};",
        "static const struct pb_site pb_ds[1] = { { 0, 0, 0, { 0 }, { 0 } } };",
        "static const volatile u32 pb_ds_foff[1] = { 0 };",
        "static const struct pb_ptr pb_ptr[1] = { { 0, 0, 0, 0 } };",
        "static const volatile struct pb_treev pb_trees[1] = { { 0, 0, 0, 0 } };",
        "#define PB_BLOCK_BYTES 8UL",
        "static const u8 pb_block[8] = { 0 };",
    ]
    hdr_text = "\n".join(h) + "\n"

    design = {
        "design": NAME,
        "build": "zve10m2_102",
        "camera": "ZV-E10 II (ZV-E10M2), firmware 1.02",
        "title": "Shutter angle 3: lock-free dual-plane 180-deg OSD + unified set_shut_seq hook + PAL/NTSC/S&Q/Flex-Exp support",
        "license": "GPL-3.0",
        "generated_by": "contrib/zve10m2/shutter3/build_shutter3_zve10m2.py",
        "artifact_sha256": {"appFw.so": ZVE10M2_APPFW_SHA256},
        "rx_cave": {"base": hex(RX_CAVE_BASE), "used_bytes": len(cave_bytes), "padded_bytes": cave_sz},
        "rw_state": {"base": hex(RW_STATE_BASE), "size": RW_STATE_SIZE},
        "hooks": len(hook_specs),
        "pb_entries": len(sites),
        "labels": {k: hex(v) for k, v in labels.items()},
        "patches": patches,
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware",
    }
    return cave_new, labels, hook_specs, sites, design, hdr_text


def compile_libs(hdr_path: Path) -> Dict[int, Tuple[Path, str, int]]:
    cc = [
        sys.executable, "-m", "ziglang", "cc",
        "-target", "aarch64-linux-gnu", "-std=gnu11", "-O1",
        "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
        "-nostdlib", "-ffreestanding", "-fno-stack-protector", "-fno-builtin",
        "-fno-asynchronous-unwind-tables", "-Wl,-soname,libJit.so",
        "-Wl,--no-undefined", "-Wl,-z,now", "-g0", "-s", "-Wl,-z,max-page-size=4096",
    ]
    built = {}
    for lv in (36, 37, 38):
        out = HELPER_ZVE10M2 / f"libJit_zve10m2_sa{lv}.so"
        subprocess.run(
            cc + [f"-DLEVEL={lv}", "-DPB_MAX=256", f'-DPB_H="{hdr_path}"', "-I", str(HELPER), str(HELPER / "readcheck.c"), "-o", str(out)],
            check=True,
        )
        raw = out.read_bytes()
        assert len(raw) <= 65520, f"{out.name} too large: {len(raw)}"
        built[lv] = (out, hashlib.sha256(raw).hexdigest(), len(raw))
    return built


def main() -> None:
    verify_only = "--verify-only" in sys.argv
    app_path = resolve_appfw()
    z = app_path.read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_APPFW_SHA256, f"appFw.so SHA-256 mismatch: {app_path}"
    cave_new, labels, hook_specs, sites, design, hdr_text = build_artifacts(z)

    hdr_path = HELPER / f"expected_pb_{NAME}.h"
    if not verify_only:
        hdr_path.write_bytes(hdr_text.encode("ascii"))
        (HERE / f"expected_pb_{NAME}.h").write_bytes(hdr_text.encode("ascii"))
        jtxt = (json.dumps(design, indent=2) + "\n").encode("utf8")
        (HERE / f"{NAME}.json").write_bytes(jtxt)
        (DESIGNS / f"{NAME}.json").write_bytes(jtxt)
        built = compile_libs(hdr_path)
        for lv, (p, sha, sz) in built.items():
            print(f"BUILT {p.name} (level {lv}): {sz} bytes, sha256={sha}")
    else:
        assert hdr_path.exists()
        built = {
            lv: (HELPER_ZVE10M2 / f"libJit_zve10m2_sa{lv}.so", "", 0)
            for lv in (36, 37, 38)
        }

    log = [f"=== Emulation of {NAME} (libJit_zve10m2_sa36/37/38.so, OFFLINE-EMULATED ONLY) ==="]
    emu_logic(z, cave_new, labels, hook_specs, log)
    emu_libs(z, sites, built, log)
    log.append("ALL PASS")
    out = "\n".join(log) + "\n"
    print(out, end="")
    if not verify_only:
        (HERE / "emulation_result_shutter3_zve10m2.txt").write_bytes(out.encode("utf8"))


if __name__ == "__main__":
    main()
