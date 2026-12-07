"""Design cineei2_zve10m2_v1 (ZV-E10 II 1.02, research, OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE):
Cine EI / Cine EI Quick / Base ISO (800/2500) / Exposure Index in appFw.so RAM.

  APPFW=<appFw.so> python gen_cineei2_zve10m2.py APPFW OUT_DIR ->
      OUT_DIR/expected_ci_cineei2_zve10m2_v1.h and OUT_DIR/cineei2_zve10m2_v1.json

What it generates (every address verified directly against ZV-E10 II 1.02 appFw.so):
  * 192-byte RX cave (4 active clamp/force islands + nop tail) in the dead .rela.dyn
    ABS64 tail at 0x01602030..0x016020f0 (aligned %24 == 0 with .rela.dyn 0xed18 and %16 == 0).
  * 4 hook instruction words in .text:
      - bk4_clamp_1 (0x03270ed0): clamps Backup stack payload > 1 to 1 when w23 == 0x561 (leaves [x25] caller mirror intact)
      - bk4_clamp_2 (0x03270f70): clamps Backup buffer payload > 1 to 1 when w23 == 0x561 (leaves [x25] caller mirror intact)
      - step8_seq_1 (0x02dde604, sequence_set_iso_speed_rate): forces ISO speed rate index 0xe (800) / 0x13 (2500) when Log Shooting in {2,3}
      - step8_seq_2 (0x02ddde54, sequence_set_manual_exposure_setting_continue): forces ISO speed rate index 0xe (800) / 0x13 (2500) when Log Shooting in {2,3}
  * Support table predicate (CI_NPRED = 1): SUP_TABLE[0x561] (0x04aafba0) fn 0x026dcf28 -> 0x026dcfb4 (ALWAYS_YES: mov w0,#1; ret);
    {0x562, 0x563, 0x612..0x616, 0x7ac, 0x1b62..0x1b64} already allow all Cine EI / Base ISO values.
  * 60 menu column-3 (GL) visibility bytes in .data.rel.ro (PT_GNU_RELRO), copied from column 15 (LAX, FX30 dual base ISO 800/2500):
      - Log Shooting (0x561 rows 2/3 Cine EI Quick & Cine EI), Base ISO 800/2500 (0x612), EI Auto/Low/High (0x614..0x616).
  * Live Base ISO High (0x09ffac90, pid 0x1b63) patched to 0x13 (2500) with original saved in UNDO for bit-exact putback.
  * 75 HAITA inhibit counter entries (0x09f33c00 + 4*id) matching NAME_OK.
  * 6 cell inhibit spans (117 bytes) derived from CELL_TABLE (0x049689f8 + 16*pid + 8) for {0x561, 0x612..0x616}.
  * Code and table guards around every hook, support entry, visibility reader, and parameter getter.
"""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
NAME = "cineei2_zve10m2_v1"

RX_END = 0x046374C8
RELRO_LO = 0x046484B8
RELRO_HI = 0x050FB000
DATA_LO = 0x046484B8
BSS_END = 0x0B7BA000
FOFF = 0x10000

TAKEN = {
    "shutterangle3_cave": (0x01600008, 0x01602000),
    "bkclamp3_cave": (0x01602120, 0x01602200),
    "shutterangle3_bss": (0x0B7BA000, 0x0B7BB000),
    "bkclamp3_slots": (0x0B7B9D20, 0x0B7B9D40),
}
CAVE_START = 0x01602030
CAVE_SIZE = 192  # 8 * 24 = 12 * 16 bytes

UNDO_VA = 0x0B7B9C00
UNDO_SIZE = 256

RAM_LOG_VA = 0x09F84A90
RAM_LOG_MIRROR_VA = 0x09F84A98
RAM_LOG_INIT_VA = 0x0A3A6000
RAM_BASE_ISO_VA = 0x09F863B8
RAM_BASE_ISO_HIGH_VA = 0x09FFAC90
BASE_ISO_HIGH_TARGET = 0x13  # 2500 ISO (index 0x13)

SUPPORT = 0x04AA7A88
SUP_CHECK = 0x026DD110
ALWAYS_YES = 0x026DCFB4
PRED_OLD_FN = 0x026DCF28
PRED_PIDS = (0x561,)

CELL_TABLE = 0x049689F8
SPAN_PIDS = (0x561, 0x612, 0x613, 0x614, 0x615, 0x616)
LEAF_INDEX_VA = 0x04650E00
UI_PIDS = (0x561, 0x562, 0x563, 0x612, 0x613, 0x614, 0x615, 0x616, 0x7AC)

COUNTERS = 0x09F33C00
COUNTER_NAMES = 0x04BB9C68
N_COUNTERS = 26606
CTR_MAX_OLD = 3

NAME_OK = re.compile(
    r"^(PRM_setting_base_iso$|PRM_setting_base_iso_switch_ei$|PRM_setting_exposure_index_base_iso_(auto|low|high)$|"
    r"VAL_setting_log_shooting_LOG_SHOOTING_CINE_EI(_QUICK)?$|"
    r"VAL_setting_base_iso_BASE_ISO_(LOW|HIGH)$|"
    r"VAL_setting_base_iso_switch_ei_EXPOSURE_INDEX_BASE_ISO_\d+_EI$|"
    r"VAL_setting_exposure_index_base_iso_(auto|low|high)_EXPOSURE_INDEX_BASE_ISO_\d+_EI$)"
)

ISLAND_OK = {"cmp", "b.ls", "b.ne", "b.eq", "mov", "str", "ldr", "adrp", "csel", "b", "nop"}


def fo(va):
    return va - FOFF if va >= RELRO_LO else va


def b_insn(pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 25) <= d < (1 << 25)
    return 0x14000000 | (d & 0x3FFFFFF)


def bcond_insn(pc, to, cond):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 18) <= d < (1 << 18)
    return 0x54000000 | ((d & 0x7FFFF) << 5) | cond


def adrp_insn(rd, pc, page):
    assert page % 0x1000 == 0
    imm = (page >> 12) - (pc >> 12)
    assert -(1 << 20) <= imm < (1 << 20)
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def ldr_w_imm(rt, rn, off):
    assert off % 4 == 0 and 0 <= off < 0x4000
    return 0xB9400000 | ((off // 4) << 10) | (rn << 5) | rt


def str_w_imm(rt, rn, off):
    assert off % 4 == 0 and 0 <= off < 0x4000
    return 0xB9000000 | ((off // 4) << 10) | (rn << 5) | rt


def cmp_w_imm(rn, imm12):
    assert 0 <= imm12 < 0x1000
    return 0x7100001F | (imm12 << 10) | (rn << 5)


def movz_w(rd, imm16):
    return 0x52800000 | (imm16 << 5) | rd


def csel_w(rd, rn, rm, cond):
    return 0x1A800000 | (rm << 16) | (cond << 12) | (rn << 5) | rd


CC_EQ, CC_NE, CC_LS = 0, 1, 9
NOP = 0xD503201F


def build_islands(cave_va):
    """Assemble all 4 hook islands sequentially starting at cave_va, padded to CAVE_SIZE."""
    words = []
    hooks = []

    def cur_va():
        return cave_va + 4 * len(words)

    # Island 1: bk4_clamp_1 at 0x03270ed0 (stock: ldr w0, [x25] = 0xb9400320; w23 = pid)
    va1 = 0x03270ED0
    t1 = cur_va()
    words.append(ldr_w_imm(0, 25, 0))                         # ldr w0, [x25]
    words.append(cmp_w_imm(23, 0x561))                        # cmp w23, #0x561
    words.append(bcond_insn(cur_va(), cur_va() + 16, CC_NE))  # b.ne +16 (to b)
    words.append(cmp_w_imm(0, 1))                             # cmp w0, #1
    words.append(bcond_insn(cur_va(), cur_va() + 8, CC_LS))   # b.ls +8 (to b)
    words.append(movz_w(0, 1))                                # mov w0, #1
    words.append(b_insn(cur_va(), va1 + 4))                   # b 0x03270ed4
    hooks.append((va1, 0xB9400320, b_insn(va1, t1), "bk4_clamp_1", t1))

    # Island 2: bk4_clamp_2 at 0x03270f70 (stock: ldr w3, [x25] = 0xb9400323; w23 = pid)
    va2 = 0x03270F70
    t2 = cur_va()
    words.append(ldr_w_imm(3, 25, 0))                         # ldr w3, [x25]
    words.append(cmp_w_imm(23, 0x561))                        # cmp w23, #0x561
    words.append(bcond_insn(cur_va(), cur_va() + 16, CC_NE))  # b.ne +16 (to b)
    words.append(cmp_w_imm(3, 1))                             # cmp w3, #1
    words.append(bcond_insn(cur_va(), cur_va() + 8, CC_LS))   # b.ls +8 (to b)
    words.append(movz_w(3, 1))                                # mov w3, #1
    words.append(b_insn(cur_va(), va2 + 4))                   # b 0x03270f74
    hooks.append((va2, 0xB9400323, b_insn(va2, t2), "bk4_clamp_2", t2))

    # Island 3 & 4: step8_seq_1 (0x02dde604, sequence_set_iso_speed_rate) and
    #               step8_seq_2 (0x02ddde54, sequence_set_manual_exposure_setting_continue)
    # Reads live RAM_LOG_VA (0x09f84a90) and RAM_BASE_ISO_VA (0x09f863b8), forces ISO 800 (0xe) / 2500 (0x13).
    for va, store_off, stock_w, hname in (
        (0x02DDE604, 0x28, 0xB9002A60, "step8_seq_1"),
        (0x02DDDE54, 0x24, 0xB9002660, "step8_seq_2"),
    ):
        t = cur_va()
        words.append(adrp_insn(9, cur_va(), RAM_LOG_VA & ~0xFFF))
        words.append(ldr_w_imm(9, 9, RAM_LOG_VA & 0xFFF))
        words.append(cmp_w_imm(9, 2))
        words.append(bcond_insn(cur_va(), cur_va() + 12, CC_EQ))   # b.eq L_force
        words.append(cmp_w_imm(9, 3))
        words.append(bcond_insn(cur_va(), cur_va() + 28, CC_NE))   # b.ne L_store
        # L_force:
        words.append(adrp_insn(10, cur_va(), RAM_BASE_ISO_VA & ~0xFFF))
        words.append(ldr_w_imm(10, 10, RAM_BASE_ISO_VA & 0xFFF))
        words.append(movz_w(0, 0xE))                               # ISO 800
        words.append(movz_w(11, 0x13))                             # ISO 2500
        words.append(cmp_w_imm(10, 1))
        words.append(csel_w(0, 11, 0, CC_EQ))                      # csel w0, w11, w0, eq
        # L_store:
        words.append(str_w_imm(0, 19, store_off))
        words.append(b_insn(cur_va(), va + 4))
        hooks.append((va, stock_w, b_insn(va, t), hname, t))

    assert len(words) * 4 <= CAVE_SIZE, f"cave overflow: {len(words)*4} > {CAVE_SIZE}"
    while len(words) * 4 < CAVE_SIZE:
        words.append(NOP)
    patch = b"".join(struct.pack("<I", w) for w in words)
    return patch, hooks


def rela_section(z):
    shoff = struct.unpack_from("<Q", z, 0x28)[0]
    es, n, si = struct.unpack_from("<HHH", z, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", z, shoff + i * es) for i in range(n)]
    shstr = secs[si][4]

    def nm(s):
        end = z.find(b"\x00", shstr + s, shstr + s + 128)
        assert end >= 0
        return z[shstr + s:end].decode()

    return [s for s in secs if nm(s[0]) == ".rela.dyn"][0]


def main(appfw_path, out_dir):
    z = Path(appfw_path).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not ZV-E10 II 1.02 appFw.so"
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)

    rela = rela_section(z)
    rel = {}
    for k in range(rela[5] // 24):
        off, info, add = struct.unpack_from("<QQq", z, rela[4] + 24 * k)
        if (info & 0xFFFFFFFF) == 1027:
            rel[off] = add

    u64 = lambda va: rel[va] if va in rel else struct.unpack_from("<Q", z, fo(va))[0]
    u32 = lambda va: struct.unpack_from("<I", z, fo(va))[0]
    u16 = lambda va: struct.unpack_from("<H", z, fo(va))[0]

    checks = []

    def check(cond, msg):
        assert cond, "CHECK FAILED: " + msg
        checks.append(msg)

    # 1. RX Cave in .rela.dyn ABS64 tail
    r_va, r_sz = rela[3], rela[5]
    cave_va = CAVE_START
    check((cave_va - r_va) % 24 == 0 and cave_va % 16 == 0, "cave 24B-reloc & 16B aligned")
    check(r_va <= cave_va and cave_va + CAVE_SIZE <= r_va + r_sz, ".rela.dyn covers cave")
    for k in range(CAVE_SIZE // 24):
        info = u32(cave_va + 8 + 24 * k)
        add = struct.unpack_from("<q", z, cave_va + 16 + 24 * k)[0]
        check(info == 0x101 and add == 0, f"dead ABS64 reloc at {cave_va + 24*k:#x}")
    for tn, (tl, th) in TAKEN.items():
        check(not (cave_va < th and tl < cave_va + CAVE_SIZE), f"cave clear of {tn}")
        check(not (UNDO_VA < th and tl < UNDO_VA + UNDO_SIZE), f"undo clear of {tn}")

    cave_stock = z[cave_va:cave_va + CAVE_SIZE]
    cave_patch, hooks = build_islands(cave_va)

    dis = list(md.disasm(cave_patch, cave_va))
    check(len(dis) == CAVE_SIZE // 4, "all cave words decode cleanly")
    for d in dis:
        check(d.mnemonic in ISLAND_OK, f"clean mnemonic {d.mnemonic} at {d.address:#x}")
        check("sp" not in d.op_str, f"no sp ref at {d.address:#x}")

    # 2. Verify hooks match stock ZV-E10 II instructions
    for hva, sw, nw, hname, target in hooks:
        check(u32(hva) == sw, f"{hname} stock word matches {sw:#x}")
        check(target < RX_END and hva < RX_END, f"{hname} within RX segment")
        check(nw != sw, f"{hname} branches to {target:#x}")

    # 3. Support table predicates: 0x561 fn -> ALWAYS_YES (0x026dcfb4); others already ALWAYS_YES or [1,1,..]
    preds = []
    for pid in PRED_PIDS:
        p_va = SUPPORT + pid * 0x18
        old_fn = rel.get(p_va, 0)
        check(old_fn == PRED_OLD_FN, f"SUP[{pid:#x}] fn == {PRED_OLD_FN:#x}")
        check(u32(ALWAYS_YES) == 0x52800020 and u32(ALWAYS_YES + 4) == 0xD65F03C0, "ALWAYS_YES is mov w0,#1; ret")
        preds.append((p_va, old_fn, ALWAYS_YES, f"SUP_TABLE[{pid:#x}] fn -> ALWAYS_YES"))
    check(len(preds) == 1, "CI_NPRED == 1")

    # 4. Menu column 3 (GL, ZV-E10 II) visibility bytes in .data.rel.ro copied from column 15 (LAX, 800/2500)
    ui = []
    seen_ui = set()

    def add_ui(va, note):
        check(va not in seen_ui, f"unique ui byte {va:#x}")
        seen_ui.add(va)
        c3 = z[fo(va)]
        c15 = z[fo(va + 24)]  # +2*(15 - 3) = +24
        check(RELRO_LO <= va < RELRO_HI and c3 == 0 and c15 == 1, f"{note}: c3=0 c15=1 in RELRO at {va:#x}")
        ui.append((va, 0, 1, note))

    leaf_map = {}
    for i in range(1200):
        idx, ptr = struct.unpack_from("<QQ", z, fo(LEAF_INDEX_VA + 16 * i))
        if not (RELRO_LO <= ptr < RELRO_HI):
            break
        pid = u32(ptr + 0x64)
        if pid in UI_PIDS:
            leaf_map[pid] = (idx, ptr)
    check(len(leaf_map) == len(UI_PIDS), f"all {len(UI_PIDS)} UI leaves found")

    for pid in UI_PIDS:
        _idx, lptr = leaf_map[pid]
        if u16(lptr + 0x2C + 30) == 1 and u16(lptr + 0x2C + 6) == 0:
            add_ui(lptr + 0x2C + 6, f"leaf {pid:#x} c3")
        nrows = u32(lptr + 0x50)
        r0 = u64(lptr + 0x58)
        for r in range(nrows):
            rva = r0 + r * 0xB0
            if u16(rva + 0x1C + 30) == 1 and u16(rva + 0x1C + 6) == 0:
                add_ui(rva + 0x1C + 6, f"row {pid:#x}[{r}] c3")

    check(len(ui) == 60, f"expected 60 UI bytes (col 15 LAX -> col 3 GL), got {len(ui)}")

    # 5. Cell spans (CELL_TABLE 0x049689f8 + 16*pid + 8 -> {base, cnt, ptrs...})
    spans = []
    bit = 0
    for pid in SPAN_PIDS:
        info = u64(CELL_TABLE + pid * 16 + 8)
        sv, cnt = u64(info), u32(info + 8)
        ptrs = [u64(info + 16 + 8 * k) for k in range(cnt)]
        check(ptrs == [sv + 1 + k for k in range(cnt)], f"pid {pid:#x} contiguous cell pointers")
        span_len = cnt + 1
        spans.append((sv, span_len, bit, pid))
        bit += span_len
    nflag = bit
    check(nflag == 117, f"cell spans total {nflag} == 117 bytes")
    srt = sorted((s[0], s[1]) for s in spans)
    check(all(srt[k][0] + srt[k][1] <= srt[k + 1][0] for k in range(len(srt) - 1)), "spans disjoint")
    check(all(DATA_LO <= a and a + ln <= BSS_END and not (UNDO_VA <= a < UNDO_VA + UNDO_SIZE) for a, ln in srt),
          "spans in BSS clear of UNDO")
    check(not any(a <= RAM_LOG_VA < a + ln or a <= RAM_LOG_MIRROR_VA < a + ln or
                  a <= RAM_BASE_ISO_VA < a + ln or a <= RAM_BASE_ISO_HIGH_VA < a + ln for a, ln in srt),
          "spans clear of live parameter ints")

    # 6. Counters (75 NAME_OK IDs)
    names = {}
    for i in range(N_COUNTERS):
        p = rel.get(COUNTER_NAMES + i * 8, 0)
        if p and p < RX_END:
            end = z.find(b"\x00", fo(p), fo(p) + 256)
            if end >= 0:
                names[i] = z[fo(p):end].decode("ascii", "replace")
    sel = sorted(i for i, nme in names.items() if NAME_OK.match(nme))
    check(len(sel) == 75, f"expected 75 NAME_OK counters, got {len(sel)}")
    nctr = len(sel)
    check(COUNTERS + 4 * max(sel) + 4 <= UNDO_VA, "counters clear of UNDO")

    hx = lambda b: ", ".join("0x%02x" % x for x in b)
    mask_ctr_bytes = (nctr + 7) // 8
    mask_flag_bytes = (nflag + 7) // 8
    mask_ctr_padded = ((mask_ctr_bytes + 15) // 16) * 16
    mask_flag_padded = ((mask_flag_bytes + 15) // 16) * 16
    undo_bytes = 48 + mask_ctr_padded + mask_flag_padded
    assert undo_bytes <= UNDO_SIZE
    jmax = CAVE_SIZE // 16 + len(preds) + len(ui) + nctr + nflag + undo_bytes // 16 + len(hooks) + 8 + 16

    # 7. Guards (code prologues, hook neighbors, getter prologues, support table)
    guard_vas = [
        (0x00000000, 16),
        (0x03270ED0 - 16, 16),
        (0x03270ED4, 12),
        (0x03270F70 - 16, 16),
        (0x03270F74, 12),
        (0x02DDE604 - 16, 16),
        (0x02DDE608, 12),
        (0x02DDDE54 - 16, 16),
        (0x02DDDE58, 12),
        (SUP_CHECK, 16),
        (SUP_CHECK + 16, 16),
        (ALWAYS_YES, 8),
        (0x03270E80, 16),
        (0x01AC9C4C, 16),
        (0x01AC9C68, 16),
        (0x026946E0, 16),
        (0x02696284, 16),
        (0x026961E4, 16),
        (0x026B880C, 16),
    ]
    guard_vas.append((SUPPORT + 0x561 * 0x18 + 16, 8))  # cnt == 4
    for pid in (0x612, 0x613, 0x614, 0x615, 0x616):
        guard_vas.append((SUPPORT + pid * 0x18 + 8, 16))  # arr == 0, cnt == 0
    guards = [(va, ln, z[fo(va):fo(va) + ln]) for va, ln in guard_vas]

    h = [
        f"/* Generated by gen_cineei2_zve10m2.py ({NAME}, OFFLINE-EMULATED ONLY - NOT YET TESTED ON PHYSICAL HARDWARE). Do not edit. */",
        f"#define CI_DESIGN \"{NAME}\"",
        f"#define CI_CAVE_VA {cave_va:#x}u",
        f"#define CI_CAVE_SIZE {CAVE_SIZE}u",
        f"#define CI_UNDO_VA {UNDO_VA:#x}u",
        f"#define CI_UNDO_SIZE {UNDO_SIZE}u",
        f"#define CI_RAM_LOG_VA {RAM_LOG_VA:#x}u",
        f"#define CI_RAM_LOG_MIRROR_VA {RAM_LOG_MIRROR_VA:#x}u",
        f"#define CI_RAM_LOG_INIT_VA {RAM_LOG_INIT_VA:#x}u",
        f"#define CI_RAM_BASE_ISO_VA {RAM_BASE_ISO_VA:#x}u",
        f"#define CI_RAM_BASE_ISO_HIGH_VA {RAM_BASE_ISO_HIGH_VA:#x}u",
        f"#define CI_BASE_ISO_HIGH_TARGET {BASE_ISO_HIGH_TARGET:#x}u",
        f"#define CI_RX_END {RX_END:#x}u",
        f"#define CI_CTR_MAX_OLD {CTR_MAX_OLD}u",
        f"#define CI_NHOOK {len(hooks)}u",
        f"#define CI_NUI {len(ui)}u",
        f"#define CI_NPRED {len(preds)}u",
        f"#define CI_NCTR {nctr}u",
        f"#define CI_NSPAN {len(spans)}u",
        f"#define CI_NFLAG {nflag}u",
        f"#define CI_FLAG_STOCK 1u",
        f"#define CI_FLAG_TARGET 0u",
        f"#define CI_NGUARD {len(guards)}u",
        f"#define CI_JMAX {jmax}u",
        f"#define CI_UNDO_MASK_AT 48u",
        f"#define CI_UNDO_FLAG_AT {48 + mask_ctr_padded}u",
        f"#define CI_UNDO_BYTES {undo_bytes}u",
        "struct ci_hook { u32 va; u32 old; u32 nw; };",
        "struct ci_ui { u32 va; u8 old; u8 nw; };",
        "struct ci_pred { u32 va; u32 old_off; u32 nw_off; };",
        "struct ci_ctr { u32 va; u32 id; };",
        "struct ci_span { u32 va; u16 len; u16 bit_base; };",
        "struct ci_guard { u32 va; u8 len; u8 bytes[16]; };",
        "static const u8 ci_cave_stock[CI_CAVE_SIZE] = {",
    ]
    h += ["    " + hx(cave_stock[i:i + 16]) + "," for i in range(0, CAVE_SIZE, 16)]
    h += ["};", "static const u8 ci_cave_patch[CI_CAVE_SIZE] = {"]
    h += ["    " + hx(cave_patch[i:i + 16]) + "," for i in range(0, CAVE_SIZE, 16)]
    h += ["};", "static const struct ci_hook ci_hooks[CI_NHOOK] = {"]
    h += [f"    {{ {va:#x}u, {sw:#x}u, {nw:#x}u }}, /* {hn} -> {tg:#x} */" for va, sw, nw, hn, tg in hooks]
    h += ["};", "static const struct ci_ui ci_ui[CI_NUI] = {"]
    h += [f"    {{ {va:#x}u, {o}u, {n}u }}, /* {nt} */" for va, o, n, nt in ui]
    h += ["};", "static const struct ci_pred ci_preds[CI_NPRED] = {"]
    h += [f"    {{ {va:#x}u, {o:#x}u, {n:#x}u }}, /* {nt} */" for va, o, n, nt in preds]
    h += ["};", "static const struct ci_ctr ci_ctrs[CI_NCTR] = {"]
    h += [f"    {{ {COUNTERS + 4*i:#x}u, {i}u }},   /* {names[i]} */" for i in sel]
    h += ["};", "static const struct ci_span ci_spans[CI_NSPAN] = {"]
    h += [f"    {{ {sv:#x}u, {ln}u, {bb}u }}, /* pid {pid:#x} */" for sv, ln, bb, pid in spans]
    h += ["};", "static const struct ci_guard ci_guards[CI_NGUARD] = {"]
    for va, ln, gb in guards:
        pad = gb + b"\x00" * (16 - ln)
        h.append(f"    {{ {va:#x}u, {ln}u, {{ {hx(pad)} }} }},")
    h += ["};"]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"expected_ci_{NAME}.h").write_bytes(("\n".join(h) + "\n").encode("ascii"))

    patches = []
    for u in range(0, CAVE_SIZE, 16):
        patches.append(dict(binary="appFw.so", kind="cave", va=hex(cave_va + u),
                            old=cave_stock[u:u + 16].hex(), new=cave_patch[u:u + 16].hex(), code=True))
    for va, sw, nw, hn, tg in hooks:
        patches.append(dict(binary="appFw.so", kind="hook", va=hex(va),
                            old=f"{sw:#x}", new=f"{nw:#x}", code=True, note=f"{hn} -> {tg:#x}"))
    for va, o, n, nt in preds:
        patches.append(dict(binary="appFw.so", kind="D-pred", va=hex(va),
                            old=f"{o:#x}", new=f"{n:#x}", code=False, note=nt))
    for va, o, n, nt in ui:
        patches.append(dict(binary="appFw.so", kind="C-ui", va=hex(va),
                            old=f"{o:#x}", new=f"{n:#x}", code=False, note=nt))
    for i in sel:
        patches.append(dict(binary="appFw.so", kind="A-ctr", va=hex(COUNTERS + 4 * i),
                            id=i, name=names[i], op="-1", code=False))
    for sv, ln, bb, pid in spans:
        patches.append(dict(binary="appFw.so", kind="B-cell", va=hex(sv),
                            len=ln, pid=hex(pid), old=1, new=0, code=False))
    patches.append(dict(binary="appFw.so", kind="B-bih", va=hex(RAM_BASE_ISO_HIGH_VA),
                        old="stock", new=f"{BASE_ISO_HIGH_TARGET:#x}", code=False, note="pid 0x1b63 Base ISO High -> 2500"))

    doc = dict(
        design=NAME,
        build="zve10m2_102",
        camera="Sony ZV-E10 II (ZV-E10M2), firmware 1.02",
        title="Cine EI / Cine EI Quick / Base ISO (800/2500) / Exposure Index in appFw.so RAM (menu + SUP[0x561] + HAITA + ISO step8 + bk4 clamp + Base ISO High 2500)",
        license="GPL-3.0",
        generated_by="contrib/zve10m2/cineei/cineei2/gen_cineei2_zve10m2.py",
        artifact_sha256={"appFw.so": ZVE10M2_SHA},
        rx_cave={"base": hex(cave_va), "size": CAVE_SIZE},
        undo_area={"base": hex(UNDO_VA), "size": UNDO_SIZE},
        hooks=len(hooks),
        ui_bytes=len(ui),
        predicates=len(preds),
        counters=nctr,
        spans=len(spans),
        flag_bytes=nflag,
        checks=checks,
        patches=patches,
        status="OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE",
    )
    (out / f"{NAME}.json").write_bytes((json.dumps(doc, indent=2) + "\n").encode("utf8"))
    print(f"wrote {NAME}: {len(hooks)} hooks, {len(preds)} pred, {len(ui)} UI, {nctr} ctrs, {len(spans)} spans ({nflag}B), {len(guards)} guards")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
