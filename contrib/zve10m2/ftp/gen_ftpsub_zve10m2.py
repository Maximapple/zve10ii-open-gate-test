"""Design ftpsub_zve10m2_v1 (ZV-E10 II 1.02; part of the FTP settings UI v2 stack):
enable column 3 (GL) from column 15 on SAVELOAD_PAGE (0x04fae830, pid 0x6c8), its
condition objects, and their choice records in appFw.so .data.rel.ro.

  python gen_ftpsub_zve10m2.py ZVE10M2_APPFW AV_CAM_BIN OUT_DIR

Note: uses readcheck.c levels 19 / 20 with MP_LD=1 and plain kind=0 guards
(non-relocated bytes only) + kind=1 two-byte column words.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
AVCAM_SHA = "e5c82df3a5f4e43fd6f60b958589967bfada9fc7ab57e6a46f7fa9763cb6c766"
RELRO_LO, RELRO_HI = 0x046484B8, 0x050FB000
FOFF = 0x10000
COLUMN, SRC_COLUMN = 3, 15
LEAF_WORDS, ITEM_WORDS, REC_WORDS = 0x3A, 0x2C, 0x1C
REC_STRIDE = 0xB0

DESC = 0x04FAE830
CODE_GUARDS = [
    (0x00000000, 16),
    (0x01755800, 16),  # model resolver (returns 19 -> col 3)
    (0x01B12544, 16),  # 0x276 availability (+0xa8)
    (0x01B125EC, 16),  # 0x276 setter (+0x78)
    (0x01B52178, 16),  # getter/common UI helper
]
AV_GUARDS = [(0x3A648C, 16), (0x3A84B8, 16)]
AV_FIRST, AV_BYTES = 0x3A6000, 0x3000


def fo(va):
    return va - FOFF if va >= RELRO_LO else va


def hx(b):
    return ", ".join("0x%02x" % x for x in b.ljust(16, b"\0"))


def relocs(z):
    shoff = struct.unpack_from("<Q", z, 0x28)[0]
    es, n, si = struct.unpack_from("<HHH", z, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", z, shoff + i * es) for i in range(n)]
    nm = lambda s: z[secs[si][4] + s:z.index(b"\0", secs[si][4] + s)].decode()
    rela = [s for s in secs if nm(s[0]) == ".rela.dyn"][0]
    rel = set()
    for o in range(rela[4], rela[4] + rela[5], 24):
        rel.add(struct.unpack_from("<Q", z, o)[0])
    return rel


def guard_plain(z, rel, a, b, skip):
    out, va = [], a
    while va < b:
        if any(s <= va < e for s, e in skip):
            va = max(e for s, e in skip if s <= va < e)
            continue
        if any(r in rel for r in range(va - 7, va + 1)):
            va += 1
            continue
        end = va
        while (
            end < b
            and end - va < 16
            and not any(s <= end < e for s, e in skip)
            and not any(r in rel for r in range(end - 7, end + 1))
        ):
            end += 1
        out.append((va, end - va, 0, z[fo(va):fo(end)], b"", "guard"))
        va = end
    return out


def main(zve_path, av_path, out_dir):
    z, av = Path(zve_path).read_bytes(), Path(av_path).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not the ZV-E10 II 1.02 appFw.so"
    assert hashlib.sha256(av).hexdigest() == AVCAM_SHA, "not the ZV-E10 II 1.02 av-cam.bin"
    rel = relocs(z)
    u16 = lambda va: struct.unpack_from("<H", z, fo(va))[0]
    u32 = lambda va: struct.unpack_from("<I", z, fo(va))[0]
    u64 = lambda va: struct.unpack_from("<Q", z, fo(va))[0]
    assert u32(DESC + 0x18) == 0x6C8 and u32(DESC + 0x60) == 14

    patches, entries, skipped, spans = [], [], [], [(DESC + LEAF_WORDS, DESC + LEAF_WORDS + 38)]

    def add(site, src, note):
        assert RELRO_LO <= site < RELRO_HI
        assert u16(site) == 0 and u16(src) == 1, "unexpected words at %#x" % site
        assert all(not (site - 8 <= r < site + 10) for r in rel), "reloc near %#x" % site
        patches.append(dict(binary="appFw.so", kind="data", file_off=hex(fo(site)), va=hex(site),
                            old="0000", new="0100", code=False, note=note))
        entries.append((site, 2, 1, b"\0\0", b"\1\0", note[:60]))

    add(DESC + LEAF_WORDS + 2 * COLUMN, DESC + LEAF_WORDS + 2 * SRC_COLUMN,
        "descriptor %#x word column %d" % (DESC, COLUMN))

    for k in range(14):
        obj = u64(DESC + 0x70 + 16 * k + 8)
        site = obj + ITEM_WORDS + 2 * COLUMN
        src = obj + ITEM_WORDS + 2 * SRC_COLUMN
        if not (u16(site) == 0 and u16(src) == 1):
            skipped.append(hex(obj))
            continue
        add(site, src, "object %#x word column %d" % (obj, COLUMN))
        spans.append((obj + ITEM_WORDS, obj + ITEM_WORDS + 38))
        cnt, arr = u32(obj + 0x50), u64(obj + 0x58)
        for j in range(cnt):
            rec = arr + REC_STRIDE * j
            rsite = rec + REC_WORDS + 2 * COLUMN
            rsrc = rec + REC_WORDS + 2 * SRC_COLUMN
            if u16(rsite) == 0 and u16(rsrc) == 1:
                add(rsite, rsrc, "object %#x record %d word column %d" % (obj, j, COLUMN))
                spans.append((rec + REC_WORDS, rec + REC_WORDS + 38))
            else:
                skipped.append("%#x rec %d" % (obj, j))

    skip = [(int(p["va"], 16), int(p["va"], 16) + 2) for p in patches]
    for a, b in sorted(spans):
        entries += guard_plain(z, rel, a, b, skip)
    entries.sort()
    assert all(a[0] + a[1] <= b[0] for a, b in zip(entries, entries[1:])), "overlapping ld entries"

    lm = [(va, ln, 0, z[fo(va):fo(va) + ln], b"") for va, ln in sorted(CODE_GUARDS)]
    av_e = [(off, ln, 0, av[off:off + ln], b"") for off, ln in sorted(AV_GUARDS)]

    mp_max = max(256, len(entries) + 32)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    h = [
        "/* Generated by gen_ftpsub_zve10m2.py from ftpsub_zve10m2_v1.json (ZV-E10 II 1.02). Do not edit. */",
        "/* appFw.so %s... (1.02). kind 1: SAVELOAD_PAGE col-%d words (0->1 from col-%d); kind 0: guard. */" % (ZVE10M2_SHA[:16], COLUMN, SRC_COLUMN),
        '#define MP_DESIGN "ftpsub_zve10m2_v1"',
        '#define MP_LIB "appFw.so"',
        "#define MP_LD 1",
        "#define MP_MAX %d" % mp_max,
        "#define MP_AV_FIRST 0x%xUL" % AV_FIRST,
        "#define MP_AV_BYTES 0x%xUL" % AV_BYTES,
        "struct mp_site { u32 off; u8 len; u8 kind; u8 stock[16]; u8 changed[16]; };",
        "static const struct mp_site mp_av[] = {",
    ]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (o, ln, k, hx(s), hx(c)) for o, ln, k, s, c in av_e]
    h += ["};", "static const struct mp_site mp_lm[] = {"]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (va, ln, k, hx(s), hx(c)) for va, ln, k, s, c in lm]
    h += ["};", "static const struct mp_site mp_ld[] = {"]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } },   /* %s */" % (va, ln, k, hx(s), hx(c), note)
          for va, ln, k, s, c, note in entries]
    h += ["};", "static const u32 mp_ld_foff[%d] = {" % len(entries)]
    h += ["    0x%x," % fo(va) for va, *_ in entries]
    h += ["};"]
    (out / "expected_mp_ftpsub_zve10m2_v1.h").write_text("\n".join(h) + "\n", encoding="ascii")

    design = dict(
        design="ftpsub_zve10m2_v1",
        build="zve10m2_102",
        camera="ZV-E10 II, firmware 1.02",
        title="FTP Save/Load settings sub-page (0x04fae830, pid 0x6c8): copy col-15 enablement to col-3 (%d words)" % len(patches),
        library="appFw.so",
        mechanism="readcheck.c levels 19 / 20 with MP_LD",
        artifact_sha256={"appFw.so": ZVE10M2_SHA, "av-cam.bin": AVCAM_SHA},
        class_column={"column": COLUMN, "copied_from_column": SRC_COLUMN, "descriptor": hex(DESC)},
        patches=patches,
        skipped=skipped,
        not_checked=["on a camera"],
    )
    (out / "ftpsub_zve10m2_v1.json").write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
    print("wrote", out / "ftpsub_zve10m2_v1.json", "and", out / "expected_mp_ftpsub_zve10m2_v1.h",
          "(%d patches, %d ld entries)" % (len(patches), len(entries)))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
