"""Design ftpbytes_zve10m2_v1 (ZV-E10 II 1.02; part of the FTP settings UI v2 stack):
clear the 36 per-item and per-choice AppData inhibit bytes of FTP_PAGE (0x04fa3688) in .bss.

  APPFW=<appFw.so> python gen_ftpbytes_zve10m2.py APPFW AV_CAM_BIN OUT_DIR

Walks leaf 0x04fa3688 (pid 0x6ba, 23 items, keys 0x25e..0x274) and its tiny lock/getter/
ldrb/unlock availability functions (item +0xa8, choice +0x90), resolving every getter's
AppData state cell in .bss (0x09f87b7c..0x09f87d0e).

Left out (matching verified cold-boot AppData state & real exclusion rules):
  - 0x25f (Connection Method): held by real exclusion rules (USB LAN / tethering options)
  - 0x260, 0x261: launch_ftp_tethering_connection ("Connect USB-LAN / Connect to Computer", #14); both share byte 0x09f87bc4
  - 0x265, 0x26e: non-class-5 items (0 at cold boot; choices of 0x265 live in 0x0a356dd2..dd8)
  - 0x266, 0x26c (+0xb0 getters at 0x0a356d5a / 0x0a356d5f): 0 at cold boot
"""
import hashlib
import json
import struct
import sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
AVCAM_SHA = "e5c82df3a5f4e43fd6f60b958589967bfada9fc7ab57e6a46f7fa9763cb6c766"
RELRO_LO = 0x046484B8
FOFF = 0x10000

LEAF = 0x04FA3688
EXPECT_COUNT = 23
REC_STRIDE = 0xB0
SKIP_OBJECTS = {0x25F, 0x260, 0x261, 0x265, 0x26E}  # 0x25f Connection Method; 0x260/0x261 USB-LAN (#14); 0x265/0x26e live byte 0 at boot
LOCK, UNLOCK = 0x02B8284C, 0x02B82458

AV_GUARDS = [(0x3A648C, 16), (0x3A84B8, 16)]
AV_FIRST, AV_BYTES = 0x3A6000, 0x3000
BASE_CODE_GUARDS = [0x00000000, LOCK, UNLOCK]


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


def decode(z, rel):
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    u32 = lambda va: struct.unpack_from("<I", z, fo(va))[0]
    u64 = lambda va: struct.unpack_from("<Q", z, fo(va))[0]

    def q(va):
        if va in rel:
            typ, add = rel[va]
            if typ == 1027:
                return add
        return u64(va)

    def getter_addr(g):
        regs = {}
        for i in md.disasm(z[g:g + 0x30], g):
            ops = [x.strip() for x in i.op_str.split(",")]
            if i.mnemonic == "adrp":
                regs[ops[0]] = int(ops[1].lstrip("#"), 0)
            elif i.mnemonic == "add" and ops[1] in regs:
                v = int(ops[2].lstrip("#"), 0)
                if len(ops) > 3 and "lsl" in ops[3]:
                    v <<= int(ops[3].split("#")[1], 0)
                regs[ops[0]] = regs[ops[1]] + v
            elif i.mnemonic == "ret":
                break
        return regs["x0"]

    def tiny(fn):
        getter = off = None
        n = 0
        for i in md.disasm(z[fn:fn + 0x60], fn):
            n += 1
            if i.mnemonic == "bl":
                t = int(i.op_str.lstrip("#"), 0)
                if t not in (LOCK, UNLOCK):
                    getter = t
            if i.mnemonic == "ldrb" and "w20" in i.op_str:
                off = int(i.op_str.split("#")[-1].rstrip("]"), 0) if "#" in i.op_str else 0
            if i.mnemonic == "ret":
                break
        return (getter_addr(getter) + off, getter) if getter and off is not None and n < 20 else None

    out = []
    cnt = u32(LEAF + 0x60)
    assert cnt == EXPECT_COUNT
    for k in range(cnt):
        ent = LEAF + 0x70 + 16 * k
        key = u64(ent)
        ptr = q(ent + 8)
        a8 = q(ptr + 0xA8) if (ptr + 0xA8) in rel else 0
        b0 = q(ptr + 0xB0) if (ptr + 0xB0) in rel else 0
        if a8:
            t = tiny(a8)
            if t:
                out.append(("item %#x" % key, t[0], key, a8, t[1]))
        elif b0:
            t = tiny(b0)
            if t:
                out.append(("item %#x (+0xb0)" % key, t[0], key, b0, t[1]))
        n = u32(ptr + 0x50)
        arr = q(ptr + 0x58) if n else 0
        for r in range(n):
            rec = arr + REC_STRIDE * r
            fn = q(rec + 0x90) if (rec + 0x90) in rel else 0
            if fn:
                t = tiny(fn)
                if t:
                    out.append(("item %#x choice %d (option %d)" % (key, r, u32(rec)), t[0], key, fn, t[1]))
    return out


def main(zve_path, av_path, out_dir):
    z = Path(zve_path).read_bytes()
    av = Path(av_path).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not the ZV-E10 II 1.02 appFw.so"
    assert hashlib.sha256(av).hexdigest() == AVCAM_SHA, "not the ZV-E10 II 1.02 av-cam.bin"
    rel = relocs(z)

    found = decode(z, rel)
    entries, rows, skipped, seen = [], [], [], set()
    for name, va, key, fn, getter in found:
        if key in SKIP_OBJECTS or "(+0xb0)" in name or va in seen:
            reason = (
                "left out (held by real rules / live byte 0)"
                if key in SKIP_OBJECTS or "(+0xb0)" in name
                else "shared byte"
            )
            skipped.append((name, hex(va), reason))
            continue
        seen.add(va)
        assert 0x09F87B7C <= va <= 0x09F87D0E, f"unexpected .bss byte {va:#x} ({name})"
        entries.append((va, 1, 4, b"\x01", b"\x00", "%s fn %#x" % (name, fn)))
        rows.append(dict(name=name, byte=hex(va), function=hex(fn), getter=hex(getter)))

    assert len(entries) == 36, f"expected 36 ftpbytes, got {len(entries)}"
    assert "0x9f87b7c" in [r["byte"] for r in rows]  # item 0x25e (FTP Function)
    entries.sort()

    guards = sorted(set(BASE_CODE_GUARDS) | {int(r["function"], 16) for r in rows[:5]} | {int(r["getter"], 16) for r in rows[:3]})
    lm = [(va, 16, 0, z[fo(va):fo(va) + 16], b"") for va in guards]
    av_e = [(off, ln, 0, av[off:off + ln], b"") for off, ln in sorted(AV_GUARDS)]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    h = [
        "/* Generated by gen_ftpbytes_zve10m2.py from ftpbytes_zve10m2_v1.json (ZV-E10 II 1.02). Do not edit. */",
        "/* appFw.so %s... (1.02). kind 4: 36 FTP page AppData inhibit bytes in .bss (stock=1 -> 0); kind 0: guard. */" % ZVE10M2_SHA[:16],
        '#define MP_DESIGN "ftpbytes_zve10m2_v1"',
        '#define MP_LIB "appFw.so"',
        "#define MP_LD 1",
        "#define MP_MAX 256",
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
    h += ["    0," for _ in entries]
    h += ["};"]
    (out / "expected_mp_ftpbytes_zve10m2_v1.h").write_text("\n".join(h) + "\n", encoding="ascii")

    design = dict(
        design="ftpbytes_zve10m2_v1",
        build="zve10m2_102",
        camera="ZV-E10 II, firmware 1.02",
        title="FTP page per-item/choice AppData inhibit bytes (36 bytes in appFw.so .bss; leaves 0x25f rule-governed, excludes 0x260/0x261 USB-LAN #14)",
        library="appFw.so",
        mechanism="readcheck.c levels 19 / 20 with MP_LD",
        artifact_sha256={"appFw.so": ZVE10M2_SHA, "av-cam.bin": AVCAM_SHA},
        leaf=hex(LEAF),
        rows=rows,
        skipped=skipped,
        not_checked=["on a camera"],
    )
    (out / "ftpbytes_zve10m2_v1.json").write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
    print("wrote", out / "ftpbytes_zve10m2_v1.json", "and", out / "expected_mp_ftpbytes_zve10m2_v1.h",
          "(%d bytes, %d skipped, %d code guards)" % (len(rows), len(skipped), len(lm)))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
