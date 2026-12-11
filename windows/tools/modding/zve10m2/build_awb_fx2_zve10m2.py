#!/usr/bin/env python3
"""Build awb_fx2_zve10m2_v1 design JSON and C headers for ZV-E10 II 1.02 (OFFLINE-EMULATED ONLY)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

CP_BASE = 0x108000
DESIGN = "awb_fx2_zve10m2_v1"

# Coprocessor VA sites verified in ZV-E10 II 1.02 cpapp-b.bin
# (99a1d5ac2f1c873cb560cdb8983c9f001fcdf3efbc1f0b68a323fbfb86f7331c).
#
# Stock consumer at 0x242350..0x242372 (r3 = priority mode: 2 White, 1 Ambience, else Std):
#   0x242350: 01 2b        cmp      r3, #1
#   0x242352: 06 90        str      r0, [sp, #0x18]
#   0x242354: 06 d0        beq      #0x242364
#   0x242356: 02 2b        cmp      r3, #2
#   0x242358: 09 d1        bne      #0x24236e
#   0x24235a: 9a f8 30 19  ldrb.w   r1, [sl, #0x930]   ; White gain step (signed byte)
#   0x24235e: 9a f8 32 39  ldrb.w   r3, [sl, #0x932]
#   0x242362: 06 e0        b        #0x242372
#   0x242364: 9a f8 31 19  ldrb.w   r1, [sl, #0x931]   ; Ambience gain step (signed byte)
#   0x242368: 9a f8 33 39  ldrb.w   r3, [sl, #0x933]
#   0x24236c: 01 e0        b        #0x242372
#
# Ordering invariant:
#   Write 0x24235c BEFORE 0x242358 on apply (and 0x242358 BEFORE 0x24235c on putback) so
#   halfword 0x24235a..0x24235d stays `9af8 6101` (`ldrb.w r0, [sl, #0x161]`), reading readable
#   `sl + 0x161` into dead `r0` (immediately clobbered by `ldrb.w r0, [sl, #0x903]` or `#0x912`)
#   and never faults or stalls while live coprocessor executes across DMA writes.
#   All 3 sites sit inside the single 64-byte L1 I-cache line 0x242340..0x24237f.

SITES = [
    (
        0x24235C,
        "30199af8",
        "61019af8",
        "second half of White `mov.w r1, #0x61` (written first)",
    ),
    (
        0x242358,
        "09d19af8",
        "09d14ff0",
        "bne 0x24236e + first half of White `mov.w r1, #0x61` (+97)",
    ),
    (
        0x242364,
        "9af83119",
        "4ff0ff01",
        "Ambience `ldrb.w r1, [sl, #0x931]` -> `mov.w r1, #0xff` (-1)",
    ),
]

GUARDS = [
    (0x242348, 16, "AWB priority compare prologue before White branch"),
    (0x242360, 4, "untouched tail of ldrb.w r3, [sl, #0x932] and b 0x242372"),
    (0x242368, 16, "AWB priority epilogue after Ambience branch"),
    (0x242384, 16, "cbz r4, 0x2423e2 branch and first non-zero path loads"),
    (0x2423E2, 4, "cbz target ldrb.w r0, [sl, #0x912] clobbering dead r0"),
]


def _default_cpapp() -> Path:
    for key in ("ZVE10M2_CPAPP_B", "ZVE10II_CPAPP_B"):
        env = os.environ.get(key)
        if env and Path(env).is_file():
            return Path(env)
    for key in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR"):
        fw = os.environ.get(key)
        if fw:
            for rel in ("nflasha8_unpacked/cpapp-b.bin", "nflasha8/cpapp-b.bin"):
                p = Path(fw) / rel
                if p.is_file():
                    return p
    return Path("/nonexistent/cpapp-b.bin")


def _fmt_bytes(b: bytes, pad: int = 0) -> str:
    arr = list(b) + [0] * (pad - len(b))
    return "{ " + ", ".join("0x%02x" % x for x in arr) + " }"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cpapp", type=Path, default=_default_cpapp())
    args = ap.parse_args()

    cp = args.cpapp.read_bytes()
    sha = hashlib.sha256(cp).hexdigest()
    repo = Path(__file__).resolve().parents[4]
    designs_dir = repo / "windows/tools/modding/designs"
    helper_dir = repo / "windows/tools/camera_tests/CT6_memory_read_check/helper"
    helper_zve10m2 = repo / "windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2"

    site_entries = []
    for addr, stock_hex, new_hex, desc in SITES:
        off = addr - CP_BASE
        stock_b = cp[off : off + 4]
        assert stock_b.hex() == stock_hex, (hex(addr), stock_b.hex(), stock_hex)
        site_entries.append({
            "address": "0x%06x" % addr,
            "file_off": "0x%06x" % off,
            "len": 4,
            "stock": stock_hex,
            "new": new_hex,
            "note": desc,
        })

    guard_entries = []
    for addr, ln, desc in GUARDS:
        off = addr - CP_BASE
        b = cp[off : off + ln]
        guard_entries.append({
            "address": "0x%06x" % addr,
            "file_off": "0x%06x" % off,
            "len": ln,
            "bytes": b.hex(),
            "note": desc,
        })

    design_obj = {
        "design": DESIGN,
        "model": "ZV-E10M2",
        "build": "zve10m2_102",
        "status": "OFFLINE-EMULATED ONLY -- not yet tested on physical ZV-E10 II hardware",
        "persistent_writes": False,
        "emulated_image": "cpapp-b.bin",
        "emulated_image_sha256": sha,
        "load_base": "0x%06x" % CP_BASE,
        "l1_icache_line": "0x242340..0x24237f",
        "priority_tuning": {"white_step": 97, "ambience_step": -1},
        "sites": site_entries,
        "guards": guard_entries,
    }
    (designs_dir / f"{DESIGN}.json").write_text(json.dumps(design_obj, indent=2) + "\n", encoding="utf8")

    # Write expected_words_awb_fx2_zve10m2_v1.h (level 16 apply order != level 17 putback order!)
    hdr_lines = [
        "/* Generated by windows/tools/modding/zve10m2/build_awb_fx2_zve10m2.py. Do not edit. */",
        f"/* cpapp-b.bin {sha[:16]}... (ZV-E10 II 1.02): {len(SITES)} sites, {len(GUARDS)} guards. */",
        f'#define WORDS_DESIGN "{DESIGN}"',
        "struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };",
        "#if LEVEL == 17",
        "/* Putback writes 0x242358 before 0x24235c so intermediate 0x24235a stays ldrb.w r0, [sl, #0x161]. */",
        "static const struct ram_word ram_words[] = {",
    ]
    for e in reversed(site_entries):
        hdr_lines.append(
            f'    {{ {e["address"]}, {_fmt_bytes(bytes.fromhex(e["stock"]))}, {_fmt_bytes(bytes.fromhex(e["new"]))} }}, /* {e["note"]} */'
        )
    hdr_lines += [
        "};",
        "#else",
        "/* Apply writes 0x24235c before 0x242358 for the same safe intermediate Thumb-2 instruction. */",
        "static const struct ram_word ram_words[] = {",
    ]
    for e in site_entries:
        hdr_lines.append(
            f'    {{ {e["address"]}, {_fmt_bytes(bytes.fromhex(e["stock"]))}, {_fmt_bytes(bytes.fromhex(e["new"]))} }}, /* {e["note"]} */'
        )
    hdr_lines += [
        "};",
        "#endif",
        "struct ram_guard { u32 address; u32 len; u8 bytes[16]; };",
        "static const struct ram_guard ram_guards[] = {",
    ]
    for g in guard_entries:
        hdr_lines.append(
            f'    {{ {g["address"]}, {g["len"]}, {_fmt_bytes(bytes.fromhex(g["bytes"]), 16)} }}, /* {g["note"]} */'
        )
    hdr_lines.append("};")
    (helper_dir / f"expected_words_{DESIGN}.h").write_text("\n".join(hdr_lines) + "\n", encoding="utf8")

    # Write expected_awb_check_zve10m2_v1.h for level 15 cp_words_check_zve10m2.c
    chk_lines = [
        "/* Generated by windows/tools/modding/zve10m2/build_awb_fx2_zve10m2.py. Do not edit. */",
        f"/* Read-only check table (cpapp-b.bin {sha[:16]}...): {len(SITES)} site(s), {len(GUARDS)} guard(s). */",
        "struct chk_word { u32 address; u8 stock[4]; u8 changed[4]; };",
        "static const struct chk_word chk_words[] = {",
    ]
    for e in site_entries:
        chk_lines.append(
            f'    {{ {e["address"]}, {_fmt_bytes(bytes.fromhex(e["stock"]))}, {_fmt_bytes(bytes.fromhex(e["new"]))} }}, /* {e["note"]} */'
        )
    chk_lines += [
        "};",
        "struct chk_guard { u32 address; u32 len; u8 bytes[16]; };",
        "static const struct chk_guard chk_guards[] = {",
    ]
    for g in guard_entries:
        chk_lines.append(
            f'    {{ {g["address"]}, {g["len"]}, {_fmt_bytes(bytes.fromhex(g["bytes"]), 16)} }}, /* {g["note"]} */'
        )
    chk_lines.append("};")
    (helper_zve10m2 / "expected_awb_check_zve10m2_v1.h").write_text("\n".join(chk_lines) + "\n", encoding="utf8")
    print(f"Wrote {DESIGN}.json and headers ({sha[:16]}...)")


if __name__ == "__main__":
    main()
