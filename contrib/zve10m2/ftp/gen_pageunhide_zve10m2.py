"""Design ftpcols2_zve10m2_v1 & ftprecs2_zve10m2_v1 (ZV-E10 II 1.02): enable column 3 (GL)
from column 15 on a menu leaf (FTP_PAGE 0x04fa3688, pid 0x6ba):
  - mode 'cols': leaf + item column-3 words (13 sites)
  - mode 'recs': choice record column-3 words (27 sites)

  python gen_pageunhide_zve10m2.py LEAF SRC_COLUMN MODE NAME ZVE10M2_APPFW AV_CAM_BIN OUT_DIR

Uses readcheck.c levels 19 / 20 with MP_LD=1, plain kind=0 guards (no relocs), and kind=1 sites.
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
COLUMN = 3
LEAF_WORDS, ITEM_WORDS, REC_WORDS = 0x3A, 0x2C, 0x1C
REC_STRIDE = 0xB0

CODE_GUARDS = [
    (0x00000000, 16),
    (0x01755800, 16),
    (0x01B113FC, 16),
    (0x01B11434, 16),
    (0x01B52178, 16),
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
    out = {}
    for o in range(rela[4], rela[4] + rela[5], 24):
        off, info, add = struct.unpack_from("<QQq", z, o)
        out[off] = (info & 0xFFFFFFFF, add)
    return out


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


def main(leaf_s, src_s, mode, name, zve_path, av_path, out_dir):
    leaf, src = int(leaf_s, 0), int(src_s)
    assert mode in ("cols", "recs")
    z, av = Path(zve_path).read_bytes(), Path(av_path).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not the ZV-E10 II 1.02 appFw.so"
    assert hashlib.sha256(av).hexdigest() == AVCAM_SHA, "not the ZV-E10 II 1.02 av-cam.bin"
    rel = relocs(z)
    u16 = lambda va: struct.unpack_from("<H", z, fo(va))[0]
    u32 = lambda va: struct.unpack_from("<I", z, fo(va))[0]
    u64 = lambda va: struct.unpack_from("<Q", z, fo(va))[0]

    n_items = u32(leaf + 0x60)
    assert 1 <= n_items <= 200
    items = []
    for k in range(n_items):
        ent = leaf + 0x70 + 16 * k
        assert (ent + 8) in rel
        items.append((u64(ent), u64(ent + 8)))
    objs = sorted({p for _, p in items})

    patches, entries, spans = [], [], []
    if mode == "cols":
        # Exclude key 0x260 (0x500f1a8, launch_ftp_tethering_connection) and its [0x9f7da98]==0 twin
        # key 0x262 (0x5003cd8), which render "Connect USB-LAN / Connect to Computer" (#14).
        SKIP_ITEMS = {0x500F1A8, 0x5003CD8}
        sites = [(leaf + LEAF_WORDS + 2 * COLUMN, leaf + LEAF_WORDS + 2 * src, "leaf")]
        sites += [(p + ITEM_WORDS + 2 * COLUMN, p + ITEM_WORDS + 2 * src, "item %#x" % p)
                  for p in objs if p not in SKIP_ITEMS]
        sites = [s for s in sites if u16(s[0]) == 0 and u16(s[1]) == 1]
        for va, sv, what in sites:
            assert RELRO_LO <= va < RELRO_HI and u16(va) == 0 and u16(sv) == 1
            assert all(r not in rel for r in range(va - 8, va + 10))
            patches.append(dict(binary="appFw.so", kind="data", file_off=hex(fo(va)), va=hex(va),
                                old="0000", new="0100", code=False, note=what))
            entries.append((va, 2, 1, b"\0\0", b"\1\0", what[:60]))
        spans.append((leaf + LEAF_WORDS, leaf + LEAF_WORDS + 38))
        for p in objs:
            if any(int(q["va"], 16) == p + ITEM_WORDS + 2 * COLUMN for q in patches):
                spans.append((p + ITEM_WORDS, p + ITEM_WORDS + 38))
    else:
        # Exclude USB_ETHER (rec 1, 0x4ff8c80) and USB_TETHERING (rec 2, 0x4ff8d30) on Connection Method
        # (0x4fecc30, key 0x25f): ZV-E10 II lacks USB-LAN/tethering launch support and crashes when opened (#14).
        SKIP_RECS = {(0x4FECC30, 1), (0x4FECC30, 2)}
        for obj in objs:
            cnt, arr = u32(obj + 0x50), u64(obj + 0x58)
            for j in range(cnt):
                if (obj, j) in SKIP_RECS:
                    continue
                rec = arr + REC_STRIDE * j
                site = rec + REC_WORDS + 2 * COLUMN
                src_va = rec + REC_WORDS + 2 * src
                if u16(site) == 0 and u16(src_va) == 1:
                    assert RELRO_LO <= site < RELRO_HI
                    assert all(r not in rel for r in range(site - 8, site + 10))
                    note = "object %#x record %d" % (obj, j)
                    patches.append(dict(binary="appFw.so", kind="data", file_off=hex(fo(site)), va=hex(site),
                                        old="0000", new="0100", code=False, note=note))
                    entries.append((site, 2, 1, b"\0\0", b"\1\0", note[:60]))
                    spans.append((rec + REC_WORDS, rec + REC_WORDS + 38))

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
        "/* Generated by gen_pageunhide_zve10m2.py from %s.json (ZV-E10 II 1.02). Do not edit. */" % name,
        "/* appFw.so %s... (1.02). kind 1: %s leaf %#x col-%d words (0->1 from col-%d); kind 0: guard. */"
        % (ZVE10M2_SHA[:16], mode, leaf, COLUMN, src),
        '#define MP_DESIGN "%s"' % name,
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
    (out / ("expected_mp_%s.h" % name)).write_text("\n".join(h) + "\n", encoding="ascii")

    design = dict(
        design=name,
        build="zve10m2_102",
        camera="ZV-E10 II, firmware 1.02",
        title="ZV-E10 II 1.02: class-column flag of column %d for leaf %#x (%s), copied from column %d (%d words)"
        % (COLUMN, leaf, mode, src, len(patches)),
        library="appFw.so",
        mechanism="readcheck.c levels 19 / 20 with MP_LD",
        artifact_sha256={"appFw.so": ZVE10M2_SHA, "av-cam.bin": AVCAM_SHA},
        class_column={"column": COLUMN, "copied_from_column": src, "leaf_descriptor": hex(leaf), "mode": mode},
        patches=patches,
        not_checked=["on a camera"],
    )
    (out / ("%s.json" % name)).write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
    print("wrote", out / ("%s.json" % name), "and", out / ("expected_mp_%s.h" % name),
          "(%d patches, %d ld entries)" % (len(patches), len(entries)))


if __name__ == "__main__":
    if len(sys.argv) != 8:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
