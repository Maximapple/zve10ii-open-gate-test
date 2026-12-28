#!/usr/bin/env python3
"""Generate ogfilesi2560_zve10m2_v1.json and expected_mp_ogfilesi2560_zve10m2_v1.h.

Port of contrib/fx30_xavc_si (native AVC XAVC S-I 4K All-Intra 3840x2560) to
Sony ZV-E10 II (ZV-E10M2, firmware 1.02).

38 patch sites (36 in av-cam.bin + 2 in libmpr.so), 0 byte overlap with
ogfile2560_hs_s_zve10m2_v2.json and ogfile2560_hs_s_zve10m2_v1.json.

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DESIGNS = REPO / "windows" / "tools" / "modding" / "designs"
HELPER = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check" / "helper"

AVCAM_SHA256 = "e5c82df3a5f4e43fd6f60b958589967bfada9fc7ab57e6a46f7fa9763cb6c766"
LIBMPR_SHA256 = "8adab656b6ee3e2cf308c9fa95c8a4509fc23dd23f5474912e9258a48efb8d8b"

DESC = 0x3A8538
DSIZE = 0x88
UNIT = 0x3A8498
CLIP = 0x3A643C
COMB = 0x2A7F80
COMB_ROW_SI = 9
COMB_ROW_OFF = COMB + COMB_ROW_SI * 0x18  # 0x2a8058
COMB_H_OFF = COMB_ROW_OFF + 6             # 0x2a805e
VPRF_MOV_OFF = 0x1FE6C8

SI_DESCS = [
    # (desc_idx, profile_key, height_off, label)
    (109, 105204, 0x3ABF98, "29.97p"),
    (110, 105205, 0x3AC020, "25p"),
    (111, 105206, 0x3AC0A8, "23.98p"),
    (112, 105207, 0x3AC130, "29.97p-qc2"),
    (113, 105208, 0x3AC1B8, "25p-qc2"),
    (114, 105209, 0x3AC240, "23.98p-qc2"),
]
SI_PROF_BASE = 0x3C4858
SI_PROF_STRIDE = 0x100


def hx(b: bytes) -> str:
    return ", ".join(f"0x{x:02x}" for x in b)


def _byte_set(design: dict, binary: str) -> set[int]:
    out: set[int] = set()
    for p in design.get("patches", []):
        if p.get("binary") != binary:
            continue
        off = int(p["file_off"], 16)
        ln = len(bytes.fromhex(p["old"]))
        out.update(range(off, off + ln))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate ogfilesi2560_zve10m2_v1 design and MP header.")
    ap.add_argument("--avcam", type=Path, required=True)
    ap.add_argument("--libmpr", type=Path, required=True)
    args = ap.parse_args()

    av = args.avcam.read_bytes()
    lm = args.libmpr.read_bytes()
    assert hashlib.sha256(av).hexdigest() == AVCAM_SHA256, "av-cam.bin SHA-256 mismatch"
    assert hashlib.sha256(lm).hexdigest() == LIBMPR_SHA256, "libmpr.so SHA-256 mismatch"

    # Verify libmpr PT_LOAD[0] bounds
    phoff, phentsize, phnum = struct.unpack_from("<Q", lm, 0x20)[0], *struct.unpack_from("<HH", lm, 0x36)
    load0 = next(
        struct.unpack_from("<IIQQQQQQ", lm, phoff + k * phentsize)
        for k in range(phnum)
        if struct.unpack_from("<I", lm, phoff + k * phentsize)[0] == 1
    )
    assert load0[2] == 0 and load0[3] == 0 and load0[5] >= COMB_H_OFF + 2

    patches: list[dict] = []
    av_entries: list[tuple[int, int, bytes, bytes]] = []
    lm_entries: list[tuple[int, int, bytes, bytes]] = []
    descriptors: list[dict] = []

    # av-cam.bin guards: UNIT+0x20 (16 B), CLIP+0x50 (16 B), 6 descriptor profile keys (4 B each)
    unit_g = av[UNIT + 0x20:UNIT + 0x30]
    clip_g = av[CLIP + 0x50:CLIP + 0x60]
    assert struct.unpack("<4I", unit_g) == (0x486, 0x474, 0x477, 0x47A)
    assert struct.unpack("<4I", clip_g) == (1, 3840, 2160, 23)
    av_entries.append((UNIT + 0x20, 0, unit_g, b""))
    av_entries.append((CLIP + 0x50, 0, clip_g, b""))

    guards_json: list[dict] = [
        {"binary": "av-cam.bin", "file_off": f"0x{UNIT + 0x20:x}", "bytes": unit_g.hex(), "note": "UNIT+0x20 4K row"},
        {"binary": "av-cam.bin", "file_off": f"0x{CLIP + 0x50:x}", "bytes": clip_g.hex(), "note": "CLIP+0x50 3840x2160 row 5"},
    ]

    for idx, pkey, h_off, label in SI_DESCS:
        d_start = DESC + idx * DSIZE
        assert d_start + 0x78 == h_off
        got_key = struct.unpack_from("<I", av, d_start + 0x28)[0]
        assert got_key == pkey, (idx, got_key, pkey)
        key_b = av[d_start + 0x28:d_start + 0x2C]
        av_entries.append((d_start + 0x28, 0, key_b, b""))
        guards_json.append({
            "binary": "av-cam.bin",
            "file_off": f"0x{d_start + 0x28:x}",
            "bytes": key_b.hex(),
            "note": f"desc[{idx}] profile_key {pkey}",
        })
        assert av[h_off:h_off + 2] == bytes.fromhex("7008")
        av_entries.append((h_off, 1, bytes.fromhex("7008"), bytes.fromhex("000a")))
        patches.append({
            "id": f"SI-desc-{pkey}",
            "binary": "av-cam.bin",
            "kind": "desc-height",
            "file_off": f"0x{h_off:x}",
            "va": f"0x{h_off:x}",
            "old": "7008",
            "new": "000a",
            "code": False,
            "note": f"XAVC S-I 4K desc[{idx}] ({pkey}, {label}): height 2160 -> 2560",
        })
        descriptors.append({"descriptor": idx, "profile_key": pkey, "rate": label, "level_old": 51, "level_new": 60})

    for i, (_, pkey, _, label) in enumerate(SI_DESCS):
        base = SI_PROF_BASE + i * SI_PROF_STRIDE
        specs = [
            (base + 0x06, "7008", "000a", "prof-h06", f"profile {pkey} ({label}) +0x06 height 2160 -> 2560"),
            (base + 0x38, "70080000", "000a0000", "prof-h38", f"profile {pkey} ({label}) +0x38 height 2160 -> 2560"),
            (base + 0x56, "3004", "0005", "prof-mbrows", f"profile {pkey} ({label}) +0x56 core-1 MB rows 1072 -> 1280"),
            (base + 0x90, "7008", "000a", "prof-h90", f"profile {pkey} ({label}) +0x90 height 2160 -> 2560"),
            (base + 0xA7, "33", "3c", "prof-level", f"profile {pkey} ({label}) +0xa7 AVC level 5.1 (0x33) -> 6.0 (0x3c)"),
        ]
        for off, old_h, new_h, kind, note in specs:
            old_b, new_b = bytes.fromhex(old_h), bytes.fromhex(new_h)
            assert av[off:off + len(old_b)] == old_b, (hex(off), av[off:off + len(old_b)].hex(), old_h)
            av_entries.append((off, 1, old_b, new_b))
            patches.append({
                "id": f"SI-{pkey}-{kind}",
                "binary": "av-cam.bin",
                "kind": kind,
                "file_off": f"0x{off:x}",
                "va": f"0x{off:x}",
                "old": old_h,
                "new": new_h,
                "code": False,
                "note": note,
            })

    # libmpr.so: 2 sites + 4 guards
    lm_hdr = lm[:16]
    vprf_pre = lm[VPRF_MOV_OFF - 16:VPRF_MOV_OFF]
    vprf_post = lm[VPRF_MOV_OFF + 4:VPRF_MOV_OFF + 20]
    comb_prefix = lm[COMB_ROW_OFF:COMB_H_OFF]
    assert struct.unpack_from("<2H", lm, COMB_ROW_OFF + 4) == (3840, 2160)
    assert lm[COMB_H_OFF:COMB_H_OFF + 2] == bytes.fromhex("7008")
    assert lm[VPRF_MOV_OFF:VPRF_MOV_OFF + 4] == bytes.fromhex("01f29e52")  # mov w1, #0xf790

    lm_entries.extend([
        (0x0, 0, lm_hdr, b""),
        (VPRF_MOV_OFF - 16, 0, vprf_pre, b""),
        (VPRF_MOV_OFF, 1, bytes.fromhex("01f29e52"), bytes.fromhex("01c09e52")),
        (VPRF_MOV_OFF + 4, 0, vprf_post, b""),
        (COMB_ROW_OFF, 0, comb_prefix, b""),
        (COMB_H_OFF, 1, bytes.fromhex("7008"), bytes.fromhex("000a")),
    ])
    guards_json.extend([
        {"binary": "libmpr.so", "file_off": "0x0", "bytes": lm_hdr.hex(), "note": "ELF64 header"},
        {"binary": "libmpr.so", "file_off": f"0x{VPRF_MOV_OFF - 16:x}", "bytes": vprf_pre.hex(), "note": "pre-guard before 0x1fe6c8"},
        {"binary": "libmpr.so", "file_off": f"0x{VPRF_MOV_OFF + 4:x}", "bytes": vprf_post.hex(), "note": "post-guard after 0x1fe6c8"},
        {"binary": "libmpr.so", "file_off": f"0x{COMB_ROW_OFF:x}", "bytes": comb_prefix.hex(), "note": "g_videoParamComb[9] row prefix"},
    ])
    patches.extend([
        {
            "id": "L1-comb-9",
            "binary": "libmpr.so",
            "kind": "L1-comb",
            "file_off": f"0x{COMB_H_OFF:x}",
            "va": f"0x{COMB_H_OFF:x}",
            "old": "7008",
            "new": "000a",
            "code": False,
            "note": "g_videoParamComb[9] (XAVC S-I 4K All-Intra): height 2160 -> 2560",
        },
        {
            "id": "Opt-vprf-si",
            "binary": "libmpr.so",
            "kind": "Opt-vprf-si",
            "file_off": f"0x{VPRF_MOV_OFF:x}",
            "va": f"0x{VPRF_MOV_OFF:x}",
            "old": "01f29e52",
            "new": "01c09e52",
            "code": True,
            "note": "mov w1, #0xf790 -> mov w1, #0xf600 (-(0x0f000a00) so VPRF UUID accepts 3840x2560; caveat: shifts 4K VPRF check from 2160p to 2560p including stock 16:9/DCI S-I while active)",
        },
    ])

    av_entries.sort()
    lm_entries.sort()
    for name, entries in (("av-cam.bin", av_entries), ("libmpr.so", lm_entries)):
        for k in range(len(entries) - 1):
            a0, _, o0, _ = entries[k]
            a1, _, _, _ = entries[k + 1]
            assert a0 + len(o0) <= a1, f"{name} overlap at {a0:#x} + {len(o0)} > {a1:#x}"

    assert len(patches) == 38, len(patches)
    assert len(av_entries) <= 96 and len(lm_entries) <= 96

    design = {
        "schema_version": 1,
        "design": "ogfilesi2560_zve10m2_v1",
        "build": "zve10m2_102",
        "camera": "ZV-E10 II (ZV-E10M2), firmware 1.02",
        "title": "XAVC S-I 4K All-Intra 3840x2560 encoder-side design (36 av-cam.bin + 2 libmpr.so sites)",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware",
        "persistent_writes": False,
        "artifact_sha256": {
            "libmpr.so": LIBMPR_SHA256,
            "av-cam.bin": AVCAM_SHA256,
        },
        "descriptors": descriptors,
        "libmpr_code_guards": [
            {
                "site": f"0x{VPRF_MOV_OFF:x}",
                "guards": [
                    {"file_off": f"0x{VPRF_MOV_OFF - 16:x}", "bytes": vprf_pre.hex()},
                    {"file_off": f"0x{VPRF_MOV_OFF + 4:x}", "bytes": vprf_post.hex()},
                ],
            }
        ],
        "patches": patches,
        "guards": guards_json,
    }

    # Assert 0 byte overlap with ogfile2560_hs_s_zve10m2_v2.json and v1.json
    for other_name in ("ogfile2560_hs_s_zve10m2_v2.json", "ogfile2560_hs_s_zve10m2_v1.json"):
        other = json.loads((DESIGNS / other_name).read_text(encoding="utf8"))
        for binary in ("av-cam.bin", "libmpr.so"):
            ov = _byte_set(design, binary) & _byte_set(other, binary)
            assert not ov, f"byte overlap with {other_name} in {binary}: {[hex(x) for x in sorted(ov)]}"

    jtxt = json.dumps(design, indent=1) + "\n"
    (HERE / "ogfilesi2560_zve10m2_v1.json").write_bytes(jtxt.encode("utf8"))
    (DESIGNS / "ogfilesi2560_zve10m2_v1.json").write_bytes(jtxt.encode("utf8"))

    first = av_entries[0][0] & ~0xFFF
    last = max(a + len(o) for a, _, o, _ in av_entries)
    span = ((last - first) + 0xFFF) & ~0xFFF
    assert first == 0x3A6000 and span == 0x1F000, (hex(first), hex(span))

    h16 = lambda b: hx(b.ljust(16, b"\0"))
    lines = [
        "/* Generated by contrib/zve10m2/xavc_si/gen_xavcsi_zve10m2.py from ogfilesi2560_zve10m2_v1.json (ZV-E10 II 1.02). Do not edit. */",
        f"/* av-cam.bin {AVCAM_SHA256[:16]}..., libmpr.so {LIBMPR_SHA256[:16]}... (1.02). kind 1: site; kind 0: guard. */",
        '#define MP_DESIGN "ogfilesi2560_zve10m2_v1"',
        f"#define MP_AV_FIRST 0x{first:x}UL                 /* file offset of the first page read of av-cam.bin */",
        f"#define MP_AV_BYTES 0x{span:x}UL                  /* whole pages: every entry of mp_av lies inside */",
        "struct mp_site { u32 off; u8 len; u8 kind; u8 stock[16]; u8 changed[16]; };",
        "static const struct mp_site mp_av[] = {      /* av-cam.bin: file offsets */",
    ]
    for a, kind, o, n in av_entries:
        lines.append(f"    {{ 0x{a:x}, {len(o)}, {kind}, {{ {h16(o)} }}, {{ {h16(n)} }} }},")
    lines.append("};")
    lines.append("static const struct mp_site mp_lm[] = {      /* libmpr.so: file offsets */")
    for a, kind, o, n in lm_entries:
        lines.append(f"    {{ 0x{a:x}, {len(o)}, {kind}, {{ {h16(o)} }}, {{ {h16(n)} }} }},")
    lines.append("};")
    htxt = "\n".join(lines) + "\n"
    (HERE / "expected_mp_ogfilesi2560_zve10m2_v1.h").write_bytes(htxt.encode("utf8"))
    (HELPER / "expected_mp_ogfilesi2560_zve10m2_v1.h").write_bytes(htxt.encode("utf8"))
    print(f"generated ogfilesi2560_zve10m2_v1: 38 sites (av={len(av_entries)} entries, lm={len(lm_entries)} entries), span={first:#x}+{span:#x}, 0 overlaps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
