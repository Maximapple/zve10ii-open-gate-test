"""Generate ftpbkclamp_zve10m2_v1.json and expected_pb_ftpbkclamp_zve10m2_v1.h (ZV-E10 II 1.02).

  APPFW=<appFw.so> python gen_ftpbkclamp_zve10m2.py ZVE10M2_APPFW OUT_DIR

Clamps flash Backup_write of BKID_FTP_FUNCTION (0x02cf0c27) and
BKID_AUTO_FTP_TRANSFER (0x02cf0c05) from 0x00 (ON) to 0x01 (OFF), keeping FTP ON
strictly RAM-only in volatile memory with zero flash persistence.

Uses 0 bytes of BSS RAM (places read-only CONST_OFF inside dead .rela.dyn tail
0x01602210..0x016022a0) and leaves Backup_write@PLT[0] (0x016109b0) untouched,
composing cleanly with bkclamp3_zve10m2_v1 (0x01602120..0x01602200) in any order.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
WRAPPER = 0x031B49F8
WRAPPER_CALLERS = (0x02CD0A50, 0x02CD1598, 0x02CE1F94)
CALLER4_BRANCH = 0x02CE2374  # mov x1, x22 (just before bkclamp3's [0x2ce2378..0x2ce2388] guard)
CALLER4_BL = 0x02CE237C      # bl WRAPPER (left untouched so bkclamp3 sees stock bytes)
CALLER4_RET = 0x02CE2380     # WORKER_RET expected by bkclamp3
THREAD_STP = 0x031B4974      # stp x4, x5, [x29, #0x30] in Backup thread 0x031b4920
BKID_FTP_FUNC = 0x02CF0C27
BKID_AUTO_FTP = 0x02CF0C05

TAKEN_CAVES = (
    (0x01600008, 0x01602000),  # shutterangle3
    (0x01602030, 0x016020F0),  # cineei2
    (0x01602120, 0x01602200),  # bkclamp3
)


def u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def hx(b):
    return ", ".join("0x%02x" % x for x in b.ljust(16, b"\0"))


def b_imm(pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 25) <= d < (1 << 25)
    return 0x14000000 | (d & 0x3FFFFFF)


def bl_imm(pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 25) <= d < (1 << 25)
    return 0x94000000 | (d & 0x3FFFFFF)


def bcond(pc, to, cond):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 18) <= d < (1 << 18)
    return 0x54000000 | ((d & 0x7FFFF) << 5) | cond


def cbz_x(rt, pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 18) <= d < (1 << 18)
    return 0xB4000000 | ((d & 0x7FFFF) << 5) | rt


def cbnz_w(rt, pc, to):
    d = (to - pc) // 4
    assert (to - pc) % 4 == 0 and -(1 << 18) <= d < (1 << 18)
    return 0x35000000 | ((d & 0x7FFFF) << 5) | rt


def adr(rd, pc, to):
    d = to - pc
    assert -(1 << 20) <= d < (1 << 20)
    return 0x10000000 | ((d & 3) << 29) | (((d >> 2) & 0x7FFFF) << 5) | rd


def adrp(rd, pc, to):
    dp = (to & ~0xFFF) - (pc & ~0xFFF)
    assert dp % 4096 == 0
    imm = dp >> 12
    assert -(1 << 20) <= imm < (1 << 20)
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def add_imm(rd, rn, imm):
    assert 0 <= imm < 0x1000
    return 0x91000000 | (imm << 10) | (rn << 5) | rd


def movz_w(rd, imm):
    return 0x52800000 | (imm << 5) | rd


def movk_w16(rd, imm):
    return 0x72A00000 | (imm << 5) | rd


def movk_w0(rd, imm):
    return 0x72800000 | (imm << 5) | rd


def cmp_w(rn, rm):
    return 0x6B00001F | (rm << 16) | (rn << 5)


def main(appfw_path, out_dir):
    z = Path(appfw_path).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not the ZV-E10 II 1.02 appFw.so"

    shoff = struct.unpack_from("<Q", z, 0x28)[0]
    es, nsec, si = struct.unpack_from("<HHH", z, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", z, shoff + i * es) for i in range(nsec)]
    nm = lambda s: z[secs[si][4] + s:z.index(b"\0", secs[si][4] + s)].decode()
    by = {nm(s[0]): s for s in secs}
    rela = by[".rela.dyn"]

    cave = next(a for a in range(0x01602200, 0x01602400, 16) if (a - rela[3]) % 24 == 0)
    cave_size = 144  # 6 * 24-byte ABS64 records = 9 * 16 bytes
    assert rela[3] <= cave and cave + cave_size <= rela[3] + rela[5]
    assert all(cave + cave_size <= lo or hi <= cave for lo, hi in TAKEN_CAVES), "cave overlaps existing wave"
    assert all(
        (struct.unpack_from("<Q", z, cave + 8 + 24 * k)[0] & 0xFFFFFFFF) == 0x101
        and struct.unpack_from("<q", z, cave + 16 + 24 * k)[0] == 0
        for k in range(cave_size // 24)
    ), "non-dead entry in .rela.dyn cave"

    # Verify WRAPPER has all 4 expected callers in .text (first 3 direct bl, 4th via CALLER4_BRANCH -> bl)
    text_sec = by[".text"]
    ts, te = text_sec[3], text_sec[3] + text_sec[5]
    found_callers = [
        va for va in range(ts, te, 4)
        if u32(z, va) == bl_imm(va, WRAPPER)
    ]
    assert tuple(found_callers) == WRAPPER_CALLERS + (CALLER4_BL,), f"callers mismatch: {[hex(x) for x in found_callers]}"
    assert u32(z, CALLER4_BRANCH) == 0xAA1603E1, f"{CALLER4_BRANCH:#x} is not mov x1, x22"
    assert u32(z, CALLER4_BRANCH + 4) == 0xB94006E0, f"{CALLER4_BRANCH+4:#x} is not ldr w0, [x23, #4]"
    assert u32(z, THREAD_STP) == 0xA90317A4, f"{THREAD_STP:#x} is not stp x4, x5, [x29, #0x30]"

    island_wrapper = cave
    island_thread = cave + 12 * 4
    island_caller4 = cave + 24 * 4
    const_off = cave + 30 * 4
    assert const_off % 8 == 0

    ldrb_w14_x1 = 0x3940002E
    tst_w5_ff = 0x72001CBF
    orr_x5_x5_1 = 0xB24000A5
    stp_x4_x5_x29_30 = 0xA90317A4

    w = []
    pc = lambda: cave + 4 * len(w)

    # island_wrapper (+0x00, 12 words): checks BKID (w0) in {0x02cf0c27, 0x02cf0c05}
    w.append(movz_w(15, BKID_FTP_FUNC & 0xFFFF))     # 0
    w.append(movk_w16(15, BKID_FTP_FUNC >> 16))      # 1
    w.append(cmp_w(0, 15))                           # 2
    w.append(bcond(pc(), cave + 7 * 4, 0))           # 3  b.eq check_buf
    w.append(movk_w0(15, BKID_AUTO_FTP & 0xFFFF))    # 4  upper bits stay 0x02cf
    w.append(cmp_w(0, 15))                           # 5
    w.append(bcond(pc(), cave + 11 * 4, 1))          # 6  b.ne orig_wrapper
    w.append(cbz_x(1, pc(), cave + 11 * 4))          # 7  cbz x1, orig_wrapper
    w.append(ldrb_w14_x1)                            # 8
    w.append(cbnz_w(14, pc(), cave + 11 * 4))        # 9  cbnz w14, orig_wrapper
    w.append(adr(1, pc(), const_off))                # 10 adr x1, CONST_OFF
    w.append(b_imm(pc(), WRAPPER))                   # 11 b WRAPPER

    assert pc() == island_thread
    # island_thread (+0x30, 12 words): checks BKID (w4) in {0x02cf0c27, 0x02cf0c05}
    w.append(movz_w(15, BKID_FTP_FUNC & 0xFFFF))     # 12
    w.append(movk_w16(15, BKID_FTP_FUNC >> 16))      # 13
    w.append(cmp_w(4, 15))                           # 14
    w.append(bcond(pc(), cave + 19 * 4, 0))          # 15 b.eq check_val
    w.append(movk_w0(15, BKID_AUTO_FTP & 0xFFFF))    # 16
    w.append(cmp_w(4, 15))                           # 17
    w.append(bcond(pc(), cave + 22 * 4, 1))          # 18 b.ne orig_stp
    w.append(tst_w5_ff)                              # 19 tst w5, #0xff
    w.append(bcond(pc(), cave + 22 * 4, 1))          # 20 b.ne orig_stp
    w.append(orr_x5_x5_1)                            # 21 orr x5, x5, #1
    w.append(stp_x4_x5_x29_30)                       # 22
    w.append(b_imm(pc(), THREAD_STP + 4))            # 23 b THREAD_STP+4

    assert pc() == island_caller4
    # island_caller4 (+0x60, 5 words + 1 nop): executes CALLER4_BRANCH/CALLER4_BRANCH+4, sets x30 = CALLER4_RET for bkclamp3, enters island_wrapper
    w.append(0xAA1603E1)                             # 24 mov x1, x22
    w.append(0xB94006E0)                             # 25 ldr w0, [x23, #4]
    w.append(adrp(30, pc(), CALLER4_RET))            # 26 adrp x30, 0x02ce2000
    w.append(add_imm(30, 30, CALLER4_RET & 0xFFF))   # 27 add x30, x30, #0x380
    w.append(b_imm(pc(), island_wrapper))            # 28 b island_wrapper
    w.append(0xD503201F)                             # 29 nop

    assert pc() == const_off
    w.append(1)                                      # 30: 0x00000001 (OFF)
    w.append(0)                                      # 31

    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    dis = list(md.disasm(b"".join(struct.pack("<I", x) for x in w[:30]), cave))
    assert len(dis) == 30
    assert [i.mnemonic for i in dis[:12]] == [
        "mov", "movk", "cmp", "b.eq", "movk", "cmp", "b.ne", "cbz", "ldrb", "cbnz", "adr", "b"
    ]
    assert [i.mnemonic for i in dis[12:24]] == [
        "mov", "movk", "cmp", "b.eq", "movk", "cmp", "b.ne", "tst", "b.ne", "orr", "stp", "b"
    ]
    assert [i.mnemonic for i in dis[24:30]] == ["mov", "ldr", "adrp", "add", "b", "nop"]
    assert dis[19].op_str == "w5, #0xff"
    assert dis[21].op_str == "x5, x5, #1"
    assert dis[22].op_str == "x4, x5, [x29, #0x30]"

    old_cave = z[cave:cave + cave_size]
    new_cave = bytearray(old_cave)
    for idx, val in enumerate(w):
        struct.pack_into("<I", new_cave, 4 * idx, val)

    guards = [
        (0, 16, 0, z[0:16], b""),
        (WRAPPER, 16, 0, z[WRAPPER:WRAPPER + 16], b""),
        (THREAD_STP - 8, 8, 0, z[THREAD_STP - 8:THREAD_STP], b""),
        (THREAD_STP + 4, 8, 0, z[THREAD_STP + 4:THREAD_STP + 12], b""),
        (CALLER4_BRANCH - 8, 8, 0, z[CALLER4_BRANCH - 8:CALLER4_BRANCH], b""),
    ]
    for c in WRAPPER_CALLERS:
        guards.append((c - 8, 8, 0, z[c - 8:c], b""))

    sites, patches = [], []
    for o in range(0, cave_size, 16):
        n = min(16, cave_size - o)
        s, cn = old_cave[o:o + n], bytes(new_cave[o:o + n])
        sites.append((cave + o, n, 1 if s != cn else 0, s, cn if s != cn else b""))
        if s != cn:
            patches.append(dict(
                binary="appFw.so", kind="T-cave", file_off=hex(cave + o), va=hex(cave + o),
                old=s.hex(), new=cn.hex(), code=True,
                note="ftpbkclamp island + CONST_OFF (dead .rela.dyn)",
            ))

    for c in WRAPPER_CALLERS:
        so = z[c:c + 4]
        sn = struct.pack("<I", bl_imm(c, island_wrapper))
        sites.append((c, 4, 1, so, sn))
        patches.append(dict(
            binary="appFw.so", kind="T-hook", file_off=hex(c), va=hex(c),
            old=so.hex(), new=sn.hex(), code=True,
            note="hook_ftpbkclamp_wrapper_caller_%#x" % c,
        ))

    so_c4 = z[CALLER4_BRANCH:CALLER4_BRANCH + 4]
    sn_c4 = struct.pack("<I", b_imm(CALLER4_BRANCH, island_caller4))
    sites.append((CALLER4_BRANCH, 4, 1, so_c4, sn_c4))
    patches.append(dict(
        binary="appFw.so", kind="T-hook", file_off=hex(CALLER4_BRANCH), va=hex(CALLER4_BRANCH),
        old=so_c4.hex(), new=sn_c4.hex(), code=True,
        note="hook_ftpbkclamp_caller4_mov_%#x" % CALLER4_BRANCH,
    ))

    so_t = z[THREAD_STP:THREAD_STP + 4]
    sn_t = struct.pack("<I", b_imm(THREAD_STP, island_thread))
    sites.append((THREAD_STP, 4, 1, so_t, sn_t))
    patches.append(dict(
        binary="appFw.so", kind="T-hook", file_off=hex(THREAD_STP), va=hex(THREAD_STP),
        old=so_t.hex(), new=sn_t.hex(), code=True,
        note="hook_ftpbkclamp_backup_thread_stp",
    ))

    allsites = guards + sites
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    h = [
        "/* Generated by gen_ftpbkclamp_zve10m2.py ftpbkclamp_zve10m2_v1, every byte checked against appFw.so %s... (ZV-E10 II, 1.02). */" % ZVE10M2_SHA[:16],
        '#define PB_DESIGN "ftpbkclamp_zve10m2_v1"',
        '#define PB_LIB "appFw.so"',
        "#define PB_N_S0 %d" % len(allsites),
        "#define PB_N_DS 0",
        "#define PB_N_PTR 0",
        "#define PB_N_TREE 0",
        "#define PB_MAX 256",
        "static const struct pb_site pb_s0[%d] = {" % len(allsites),
    ]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (v, n, k, hx(s), hx(cn)) for v, n, k, s, cn in allsites]
    h += [
        "};",
        "static const struct pb_site pb_ds[1] = { { 0, 0, 0, { 0 }, { 0 } } };",
        "static const volatile u32 pb_ds_foff[1] = { 0 };",
        "static const struct pb_ptr pb_ptr[1] = { { 0, 0, 0, 0 } };",
        "static const volatile struct pb_treev pb_trees[1] = { { 0, 0, 0, 0 } };",
        "#define PB_BLOCK_BYTES 8UL",
        "static const u8 pb_block[8] = { 0 };",
    ]
    (out / "expected_pb_ftpbkclamp_zve10m2_v1.h").write_text("\n".join(h) + "\n", encoding="ascii")

    design = dict(
        design="ftpbkclamp_zve10m2_v1",
        build="zve10m2_102",
        camera="ZV-E10 II, firmware 1.02",
        title="FTP Backup-only clamp: flash Backup_write of FTP_FUNCTION (0x02cf0c27) and AUTO_FTP_TRANSFER (0x02cf0c05) with low byte 0x00 (ON) is stored as 0x01 (OFF); caller buffers and live RAM untouched; 0 bytes BSS; composes cleanly with bkclamp3",
        source="own design",
        artifact_sha256={"appFw.so": ZVE10M2_SHA},
        hooks=[hex(c) for c in WRAPPER_CALLERS] + [hex(CALLER4_BRANCH), hex(THREAD_STP)],
        ram=[],
        window=[hex(cave), hex(cave + cave_size)],
        bkids=[hex(BKID_FTP_FUNC), hex(BKID_AUTO_FTP)],
        patches=patches,
        not_checked=["on a camera"],
    )
    (out / "ftpbkclamp_zve10m2_v1.json").write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
    print("wrote", out / "ftpbkclamp_zve10m2_v1.json", "and", out / "expected_pb_ftpbkclamp_zve10m2_v1.h",
          "(%d guards, %d sites, cave 0x%x..0x%x)" % (len(guards), len(sites), cave, cave + cave_size))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
