"""Design bkclamp3_zve10m2_v1 (ZV-E10 II 1.02, research, OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE):
the Backup-only clamp for Log Shooting (ported from zve1/pr50-cineei bkclamp3_zv_v1 & a6700 bkclamp3_a6700_v1).

  APPFW=<appFw.so> python gen_bkw3_zve10m2.py APPFW OUT_DIR ->
      OUT_DIR/expected_pb_bkclamp3_zve10m2_v1.h and OUT_DIR/bkclamp3_zve10m2_v1.json

BEHAVIOUR:
  The island (36 instructions, 144 bytes in the dead .rela.dyn ABS64 tail at 0x01602120..0x016021b0)
  hooks the first word of Backup_write@PLT (0x016109b0). Uses x14..x17 + flags only (plus
  `mov x2, x16` on clamp), no stack, no calls.
  When w1 is BKID 0x02cf1022 (pid 0x561 Log Shooting, offset 0, size 1), x2 != NULL, low byte
  of *x2 is 2 (Cine EI Quick) or 3 (Cine EI), and return address (x30 - lib_base) matches either:
    - WORKER_RET (0x02ce2380): Backup request worker returning from wrapper 0x031b49f8, or
    - THREAD_RET (0x031b49bc): Backup thread call at 0x031b49b8,
  it copies the 8 payload bytes into a private 8-byte .bss slot (0x0b7b9d20 or 0x0b7b9d28, inside
  the kernel-mapped trailing .bss page of PT_LOAD 1) with low byte clamped to 1 (Flexible ISO),
  and redirects x2 to that private slot.
  The caller buffer *x2 and live RAM Log Shooting cell are NEVER modified.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
NAME = "bkclamp3_zve10m2_v1"

STUB = 0x016109B0
STUB_PAGE = 0x050FB000
STUB_GOT_OFF = 0xCC0
THREAD_CALL = 0x031B49B8
THREAD_RET = 0x031B49BC
WRAPPER = 0x031B49F8
WORKER_RET = 0x02CE2380
BKID_A = 0x02CF1022

DIRECT_SITES = (
    0x31B4E3C, 0x31B5000, 0x31B5014, 0x31B5070, 0x31B50CC,
    0x31B5128, 0x31B5704, 0x31B5848, 0x31B617C, 0x31B6190,
    0x31B61A4, 0x31B61EC, 0x31B6200, 0x31B6DC8, 0x31B7198,
)

SLOT_PAGE = 0x0B7B9000
SLOT_A_OFF = 0xD20  # 0x0b7b9d20 (request worker)
SLOT_B_OFF = 0xD28  # 0x0b7b9d28 (Backup thread)

TAKEN = {
    "shutterangle3_cave": (0x01600008, 0x01602000),
    "cineei2_cave": (0x01602030, 0x016020F0),
    "shutterangle3_bss": (0x0B7BA000, 0x0B7BB000),
    "cineei2_undo": (0x0B7B9C00, 0x0B7B9D00),
}
CAVE_START = 0x01602120
CAVE_SIZE = 144  # 36 instructions = 6 * 24-byte .rela.dyn records

WANT = [
    "mov", "movk", "sub", "cmp", "b.hs", "cbz", "ldrb", "sub", "cmp", "b.hs",
    "adr", "mov", "movk", "sub", "sub", "mov", "movk", "cmp", "b.eq",
    "mov", "movk", "cmp", "b.ne", "adrp", "add", "b", "adrp", "add",
    "ldr", "lsr", "lsl", "orr", "str", "mov", "adrp", "b",
]


def u32(z, a):
    return struct.unpack_from("<I", z, a)[0]


def adrp(rd, pc, page):
    assert page % 0x1000 == 0
    imm = (page >> 12) - (pc >> 12)
    assert -(1 << 20) <= imm < (1 << 20)
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def adr(rd, pc, to):
    d = to - pc
    assert -(1 << 20) <= d < (1 << 20)
    return 0x10000000 | ((d & 3) << 29) | (((d >> 2) & 0x7FFFF) << 5) | rd


def b(pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 25) <= d < (1 << 25)
    return 0x14000000 | (d & 0x3FFFFFF)


def bcond(pc, to, cond):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 18) <= d < (1 << 18)
    return 0x54000000 | ((d & 0x7FFFF) << 5) | cond


def cbz(rt, pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 18) <= d < (1 << 18)
    return 0xB4000000 | ((d & 0x7FFFF) << 5) | rt


def ldr_x(rt, rn, off):
    assert off % 8 == 0 and 0 <= off < 0x8000
    return 0xF9400000 | ((off // 8) << 10) | (rn << 5) | rt


def str_x(rt, rn, off):
    assert off % 8 == 0 and 0 <= off < 0x8000
    return 0xF9000000 | ((off // 8) << 10) | (rn << 5) | rt


def ldrb_w(rt, rn):
    return 0x39400000 | (rn << 5) | rt


def movz_w(rd, imm):
    assert 0 <= imm < 0x10000
    return 0x52800000 | (imm << 5) | rd


def movk_w16(rd, imm):
    assert 0 <= imm < 0x10000
    return 0x72A00000 | (imm << 5) | rd


CC_EQ, CC_NE, CC_HS = 0, 1, 2


def island_clamp3(base):
    w, fix = [], {}
    pc = lambda: base + 4 * len(w)

    def br(name, cond, rt=None):
        fix[len(w)] = (name, cond, rt)
        w.append(0)

    w.append(movz_w(15, BKID_A & 0xFFFF))                                  # 0  mov w15, #0x1022
    w.append(movk_w16(15, BKID_A >> 16))                                   # 1  movk w15, #0x2cf, lsl #16 -> 0x02cf1022
    w.append(0x4B000000 | (15 << 16) | (1 << 5) | 14)                      # 2  sub w14, w1, w15
    w.append(0x71000400 | (14 << 5) | 31)                                  # 3  cmp w14, #1 (strictly BKID_A)
    br("END", CC_HS)                                                       # 4  b.hs END
    br("END", None, 2)                                                     # 5  cbz x2, END
    w.append(ldrb_w(14, 2))                                                # 6  ldrb w14, [x2]
    w.append(0x51000800 | (14 << 5) | 14)                                  # 7  sub w14, w14, #2
    w.append(0x71000800 | (14 << 5) | 31)                                  # 8  cmp w14, #2
    br("END", CC_HS)                                                       # 9  b.hs END
    link = base + 4 * len(w)
    w.append(adr(15, pc(), pc()))                                          # 10 adr x15, .
    w.append(movz_w(17, link & 0xFFFF))                                    # 11
    w.append(movk_w16(17, link >> 16))                                     # 12
    w.append(0xCB000000 | (17 << 16) | (15 << 5) | 15)                     # 13 sub x15, x15, x17 -> appFw.so lo
    w.append(0xCB000000 | (15 << 16) | (30 << 5) | 14)                     # 14 sub x14, x30, x15 -> return offset
    w.append(movz_w(17, WORKER_RET & 0xFFFF))                              # 15
    w.append(movk_w16(17, WORKER_RET >> 16))                               # 16
    w.append(0xEB00001F | (17 << 16) | (14 << 5))                          # 17 cmp x14, x17
    br("SLOTA", CC_EQ)                                                     # 18 b.eq SLOTA
    w.append(movz_w(17, THREAD_RET & 0xFFFF))                              # 19
    w.append(movk_w16(17, THREAD_RET >> 16))                               # 20
    w.append(0xEB00001F | (17 << 16) | (14 << 5))                          # 21 cmp x14, x17
    br("END", CC_NE)                                                       # 22 b.ne END
    w.append(adrp(16, pc(), SLOT_PAGE))                                    # 23 adrp x16, 0x0b7b9000
    w.append(0x91000000 | (SLOT_B_OFF << 10) | (16 << 5) | 16)             # 24 add x16, x16, #0xd28
    br("COPY", None)                                                       # 25 b COPY
    lab = {"SLOTA": len(w)}
    w.append(adrp(16, pc(), SLOT_PAGE))                                    # 26 adrp x16, 0x0b7b9000
    w.append(0x91000000 | (SLOT_A_OFF << 10) | (16 << 5) | 16)             # 27 add x16, x16, #0xd20
    lab["COPY"] = len(w)
    w.append(ldr_x(14, 2, 0))                                              # 28 ldr x14, [x2]
    w.append(0xD340FC00 | (8 << 16) | (14 << 5) | 14)                      # 29 lsr x14, x14, #8
    w.append(0xD3400000 | (56 << 16) | (55 << 10) | (14 << 5) | 14)        # 30 lsl x14, x14, #8
    w.append(0xB2400000 | (14 << 5) | 14)                                  # 31 orr x14, x14, #1
    w.append(str_x(14, 16, 0))                                             # 32 str x14, [x16]
    w.append(0xAA1003E2)                                                   # 33 mov x2, x16
    lab["END"] = len(w)
    w.append(adrp(16, pc(), STUB_PAGE))                                    # 34 adrp x16, 0x50fb000
    w.append(b(pc(), STUB + 4))                                            # 35 b 0x16109b4

    for k, (name, cond, rt) in fix.items():
        to = base + 4 * lab[name]
        if name == "COPY" and cond is None and rt is None:
            w[k] = b(base + 4 * k, to)
        elif rt is not None:
            w[k] = cbz(rt, base + 4 * k, to)
        else:
            w[k] = bcond(base + 4 * k, to, cond)
    assert len(w) == 36
    return w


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


def check_funnel(z):
    assert u32(z, STUB) == adrp(16, STUB, STUB_PAGE), f"stub[0] mismatch: {u32(z, STUB):#x}"
    assert u32(z, STUB + 4) == (0xF9400000 | ((STUB_GOT_OFF // 8) << 10) | (16 << 5) | 17)
    assert u32(z, STUB + 8) == (0x91000000 | (STUB_GOT_OFF << 10) | (16 << 5) | 16)
    assert u32(z, STUB + 12) == 0xD61F0220  # br x17
    assert u32(z, THREAD_CALL) == (0x94000000 | (((STUB - THREAD_CALL) // 4) & 0x3FFFFFF))
    assert u32(z, WRAPPER + 12) == b(WRAPPER + 12, STUB)
    assert u32(z, WORKER_RET - 4) == (0x94000000 | (((WRAPPER - (WORKER_RET - 4)) // 4) & 0x3FFFFFF))
    for site in DIRECT_SITES:
        assert u32(z, site) in (
            0x94000000 | (((STUB - site) // 4) & 0x3FFFFFF),
            b(site, STUB),
        ), f"direct site {site:#x} does not call/jump to STUB"
        vals = {}
        for k in range(20, 0, -1):
            w = u32(z, site - 4 * k)
            if (w & 0xFF800000) == 0x52800000:
                reg = w & 31
                hw = (w >> 21) & 3
                vals[reg] = ((w >> 5) & 0xFFFF) << (16 * hw)
            elif (w & 0xFF800000) == 0x72800000:
                reg = w & 31
                hw = (w >> 21) & 3
                if reg in vals:
                    vals[reg] |= ((w >> 5) & 0xFFFF) << (16 * hw)
            elif (w & 0xFFE0FFE0) == 0x2A0003E0:
                rd = w & 31
                rm = (w >> 16) & 31
                if rm in vals:
                    vals[rd] = vals[rm]
        ids = [v for r, v in vals.items() if r in (0, 1) and v > 0xFFFF]
        assert ids and BKID_A not in ids, f"direct site {site:#x} has BKID_A: {ids}"


def fmt_bytes(b):
    return "{ " + ", ".join("0x%02x" % x for x in b) + " }"


def build(z, out_dir):
    check_funnel(z)
    rela = rela_section(z)
    r_va, r_sz = rela[3], rela[5]
    cave = CAVE_START
    assert (cave - r_va) % 24 == 0 and cave % 16 == 0
    assert r_va <= cave and cave + CAVE_SIZE <= r_va + r_sz
    assert CAVE_SIZE % 24 == 0
    for k in range(CAVE_SIZE // 24):
        info = u32(z, cave + 8 + 24 * k)
        add = struct.unpack_from("<q", z, cave + 16 + 24 * k)[0]
        assert info == 0x101 and add == 0, f"non-ABS64 reloc at {cave + 24*k:#x}"

    for tn, (tl, th) in TAKEN.items():
        assert not (cave < th and tl < cave + CAVE_SIZE), f"cave overlaps {tn}"
        s_lo, s_hi = SLOT_PAGE + SLOT_A_OFF, SLOT_PAGE + SLOT_B_OFF + 8
        assert not (s_lo < th and tl < s_hi), f"slots overlap {tn}"

    words = island_clamp3(cave)
    assert len(words) * 4 == CAVE_SIZE
    old_cave = z[cave:cave + CAVE_SIZE]
    new_cave = b"".join(struct.pack("<I", w) for w in words)

    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    dis = list(md.disasm(new_cave, cave))
    assert [d.mnemonic for d in dis] == WANT
    assert dis[-1].op_str == f"#0x{STUB + 4:x}"
    assert dis[-2].op_str == f"x16, #0x{STUB_PAGE:x}"
    stores = [d for d in dis if d.mnemonic == "str"]
    assert len(stores) == 1 and stores[0].op_str == "x14, [x16]"
    for d in dis:
        if d.mnemonic not in ("str", "b", "b.hs", "b.eq", "b.ne", "cbz", "cmp"):
            allowed = ("x14", "w14", "x15", "w15", "x16", "w16", "x17", "w17") + (
                ("x2",) if (d.mnemonic == "mov" and d.op_str == "x2, x16") else ()
            )
            assert d.op_str.split(",")[0].strip() in allowed, f"bad reg at {d.address:#x}: {d.mnemonic} {d.op_str}"
        assert d.mnemonic not in ("bl", "blr", "br", "ret", "svc", "msr", "mrs", "stp", "ldp")
        assert "sp" not in d.op_str

    hook_old = z[STUB:STUB + 4]
    hook_new = struct.pack("<I", b(STUB, cave))

    guards = [
        (0x0, 16),
        (STUB + 4, 12),
        (THREAD_CALL - 8, 16),
        (WRAPPER, 16),
        (WORKER_RET - 8, 16),
    ]

    pb_s0 = []
    patches = []
    for va, n in guards:
        pb_s0.append((va, n, 0, z[va:va + n], bytes(16)))
    for o in range(0, CAVE_SIZE, 16):
        n = min(16, CAVE_SIZE - o)
        va = cave + o
        st, nw = old_cave[o:o + n], new_cave[o:o + n]
        pb_s0.append((va, n, 1, st, nw))
        patches.append(dict(
            binary="appFw.so", kind="S-cave", file_off=hex(va), va=hex(va),
            old=st.hex(), new=nw.hex(), code=True, note="bkclamp3 cave chunk (.rela.dyn ABS64 tail)"
        ))
    pb_s0.append((STUB, 4, 1, hook_old, hook_new))
    patches.append(dict(
        binary="appFw.so", kind="S-hook", file_off=hex(STUB), va=hex(STUB),
        old=hook_old.hex(), new=hook_new.hex(), code=True, note="Backup_write@PLT[0] -> bkclamp3 cave"
    ))

    h = [
        f"/* Generated by gen_bkw3_zve10m2.py ({NAME}, OFFLINE-EMULATED ONLY - NOT YET TESTED ON PHYSICAL HARDWARE). Do not edit. */",
        f"/* appFw.so {ZVE10M2_SHA[:16]}... (ZV-E10 II 1.02). kind 1: site, kind 0: guard. Cave chunks first, STUB hook last. */",
        f'#define PB_DESIGN "{NAME}"',
        '#define PB_LIB "appFw.so"',
        f"#define PB_N_S0 {len(pb_s0)}",
        "#define PB_N_DS 0",
        "#define PB_N_PTR 0",
        "#define PB_N_TREE 0",
        "#define PB_MAX 32",
        f"static const struct pb_site pb_s0[{len(pb_s0)}] = {{",
    ]
    for va, n, kind, st, nw in pb_s0:
        st_p = st + bytes(16 - len(st))
        nw_p = nw + bytes(16 - len(nw))
        h.append(f"    {{ {va:#x}, {n}, {kind}, {fmt_bytes(st_p)}, {fmt_bytes(nw_p)} }},")
    h += [
        "};",
        "static const struct pb_site pb_ds[1] = { { 0, 0, 0, { 0 }, { 0 } } };",
        "static const u32 pb_ds_foff[1] = { 0 };",
        "static const struct pb_ptr pb_ptr[1] = { { 0, 0, 0, 0 } };",
        "static const struct pb_treev pb_trees[1] = { { 0, 0, 0, 0 } };",
        "#define PB_BLOCK_BYTES 0",
        "static const u8 pb_block[1] = { 0 };",
    ]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"expected_pb_{NAME}.h").write_bytes(("\n".join(h) + "\n").encode("ascii"))

    des = dict(
        design=NAME,
        build="zve10m2_102",
        camera="ZV-E10 II (ZV-E10M2), firmware 1.02",
        title="Backup-only clamp, third generation (OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE): clamps saved Log Shooting payload 2/3 -> 1 in Backup_write for the two known callers without touching caller buffer or live RAM",
        source="own design ported from zve1/pr50-cineei bkclamp3_zv_v1 & a6700 bkclamp3_a6700_v1",
        artifact_sha256={"appFw.so": ZVE10M2_SHA},
        hooks=[hex(STUB)],
        window=[hex(cave), hex(cave + CAVE_SIZE)],
        ram=[hex(SLOT_PAGE + SLOT_A_OFF), hex(SLOT_PAGE + SLOT_B_OFF + 8)],
        bkids=[hex(BKID_A)],
        callers=dict(worker_ret=hex(WORKER_RET), thread_ret=hex(THREAD_RET), thread_call=hex(THREAD_CALL), wrapper=hex(WRAPPER)),
        patches=patches,
        not_checked=["on physical ZV-E10 II hardware (OFFLINE-EMULATED ONLY)"],
    )
    (out / f"{NAME}.json").write_bytes((json.dumps(des, indent=1) + "\n").encode("utf8"))
    print(f"{NAME}: cave {cave:#x}..{cave + CAVE_SIZE:#x} ({CAVE_SIZE}B), slots {SLOT_PAGE + SLOT_A_OFF:#x}/{SLOT_PAGE + SLOT_B_OFF:#x}, {len(pb_s0)} pb_s0 entries ({len(patches)} sites)")


def main():
    if len(sys.argv) < 3:
        raise SystemExit("usage: gen_bkw3_zve10m2.py APPFW OUT_DIR")
    z = Path(sys.argv[1]).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not ZV-E10 II 1.02 appFw.so"
    build(z, sys.argv[2])


if __name__ == "__main__":
    main()
