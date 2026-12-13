#!/usr/bin/env python3
"""Generate hs10bit_zve10ii_v1 and ntscpal_zve10ii_v1 design JSONs, PB_H headers, and libJit_zve10m2_{HS,NP}{36,37,38}.so for ZV-E10M2 1.02.

Implements Erlla Method 13 as two independent 100% volatile RAM-only appFw.so step sets:
  1. hs10bit_zve10ii_v1 (HS36/HS37/HS38, 26 sites, 104 bytes: 13 seg0 + 13 .data.rel.ro): suppresses XAVC HS 4:2:2 10bit
     playback environment caution 0x415 -> 0x46d (CAUTION_ID_NO_CAUTION_DISPLAY). Takes effect immediately in RAM.
  2. ntscpal_zve10ii_v1 (NP36/NP37/NP38, 2 sites, 8 bytes): skips "Running on NTSC." (0x344) / "Running on PAL." (0x34c)
     modal checks in rep_boot_controller::init. Applies to warm standby/resume cycles only (not cold boot).

Zero flash, NAND, Backup.bin, or sdboot-loader writes.
OFFLINE-EMULATED ONLY -- not yet tested on physical hardware.

Usage:
  python build_suppress_popups_zve10ii.py [--appfw PATH] [--compile]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
DESIGNS_DIR = ROOT / "windows/tools/modding/designs"
PB_C = HERE / "suppress_popups_pb.c"

APPFW_SHA256 = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
SEG1_DELTA = 0x10000
RODATA_START = 0x3286080

NTSCPAL_PATCHES = [
    ("NTSCPAL-boot-1", 0x01F5A604, 0x01F5A604, "95050034", "2c000014", "rep_boot_controller::init", "cbz w21, #0x1f5a6b4 -> b #0x1f5a6b4 (skip NTSC/PAL modal 1)"),
    ("NTSCPAL-boot-2", 0x01F5AB10, 0x01F5AB10, "55040034", "22000014", "rep_boot_controller::init", "cbz w21, #0x1f5ab98 -> b #0x1f5ab98 (skip NTSC/PAL modal 2)"),
]

NTSCPAL_GUARDS = [
    (0x00000000, 0x00000000, 16, "7f454c46020101030000000000000000", "ELF64 header magic"),
    (0x01F5A5F8, 0x01F5A5F8, 12, "150040b9e00313aa969f3094", "rep_boot_controller::init NTSC/PAL site 1 pre-guard"),
    (0x01F5A608, 0x01F5A608, 16, "f7040034ff060071e004005474c800d0", "rep_boot_controller::init NTSC/PAL site 1 post-guard"),
    (0x01F5AB04, 0x01F5AB04, 12, "150040b9e00313aa539e3094", "rep_boot_controller::init NTSC/PAL site 2 pre-guard"),
    (0x01F5AB14, 0x01F5AB14, 16, "77030034ff060071a003005474c800d0", "rep_boot_controller::init NTSC/PAL site 2 post-guard"),
]

HS10BIT_OPTION_ROW_DATA = [
    (0x0500B3BC, "ad850002ffffffff"),
    (0x0500B51C, "c6850002ffffffff"),
    (0x0501378C, "ad850002ffffffff"),
    (0x050138EC, "c6850002ffffffff"),
    (0x0501A0DC, "b8850002ffffffff"),
    (0x0501A23C, "ad850002ffffffff"),
    (0x05020B1C, "b8850002ffffffff"),
    (0x05020C7C, "ad850002ffffffff"),
    (0x0502640C, "be850002ffffffff"),
    (0x0502B23C, "ad850002ffffffff"),
    (0x0502B39C, "c6850002ffffffff"),
    (0x0502FA4C, "b8850002ffffffff"),
    (0x0502FBAC, "ad850002ffffffff"),
]

HS10BIT_PATCHES = [
    ("HS10-fmt-branch", 0x01A1CC6C, 0x01A1CC6C, "e1050037", "2f000014", "FileFormatSelect", "tbnz w1, #0, #0x1a1cd28 -> b #0x1a1cd28 (skip 0x415 push on 0xbc..0xd2)"),
    ("HS10-get-1",  0x01B8C558, 0x01B8C558, "a1828052", "a18d8052", "caution_getter_1",  "mov w1, #0x415 -> mov w1, #0x46d"),
    ("HS10-get-2",  0x01B8C698, 0x01B8C698, "b4828052", "b48d8052", "caution_getter_2",  "mov w20, #0x415 -> mov w20, #0x46d"),
    ("HS10-get-3",  0x01B8C794, 0x01B8C794, "b4828052", "b48d8052", "caution_getter_3",  "mov w20, #0x415 -> mov w20, #0x46d"),
    ("HS10-get-4",  0x01B8C7D0, 0x01B8C7D0, "a0828052", "a08d8052", "caution_getter_4",  "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-5",  0x01B8C81C, 0x01B8C81C, "a0828052", "a08d8052", "caution_getter_5",  "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-6",  0x01B8C86C, 0x01B8C86C, "a0828052", "a08d8052", "caution_getter_6",  "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-7",  0x01B8C8BC, 0x01B8C8BC, "a0828052", "a08d8052", "caution_getter_7",  "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-8",  0x01B8C8F8, 0x01B8C8F8, "a1828052", "a18d8052", "caution_getter_8",  "mov w1, #0x415 -> mov w1, #0x46d"),
    ("HS10-get-9",  0x01B8C944, 0x01B8C944, "a0828052", "a08d8052", "caution_getter_9",  "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-10", 0x01B8C9F0, 0x01B8C9F0, "a0828052", "a08d8052", "caution_getter_10", "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-11", 0x01B8CA40, 0x01B8CA40, "a0828052", "a08d8052", "caution_getter_11", "mov w0, #0x415 -> mov w0, #0x46d"),
    ("HS10-get-12", 0x01B8CA7C, 0x01B8CA7C, "a1828052", "a18d8052", "caution_getter_12", "mov w1, #0x415 -> mov w1, #0x46d"),
] + [
    (f"HS10-opt-{i:02d}", foff + SEG1_DELTA, foff, "15040000", "6d040000", "option_row_table", "option row caution_id 0x415 -> 0x46d")
    for i, (foff, _pre) in enumerate(HS10BIT_OPTION_ROW_DATA, 1)
]

HS10BIT_GUARDS = [
    (0x00000000, 0x00000000, 16, "7f454c46020101030000000000000000", "ELF64 header magic"),
    (0x01A1CC5C, 0x01A1CC5C, 16, "a11480d20108a0f22124d79ae10321aa", "FileFormatSelect 0xbc..0xd2 pre-guard"),
    (0x01A1CC70, 0x01A1CC70, 16, "a0828052b3a20591b7030191a04300b9", "FileFormatSelect 0xbc..0xd2 post-guard"),
    (0x01B8C550, 0x01B8C550,  8, "c2d73f949f060071", "caution_getter_1 pre-guard"),
    (0x01B8C690, 0x01B8C690,  8, "9f12007120568052", "caution_getter_2 pre-guard"),
    (0x01B8C78C, 0x01B8C78C,  8, "bf32007181f8ff54", "caution_getter_3 pre-guard"),
    (0x01B8C7C8, 0x01B8C7C8,  8, "7f06007121568052", "caution_getter_4 pre-guard"),
    (0x01B8C814, 0x01B8C814,  8, "7f06007121568052", "caution_getter_5 pre-guard"),
    (0x01B8C864, 0x01B8C864,  8, "a08d805241000054", "caution_getter_6 pre-guard"),
    (0x01B8C8B4, 0x01B8C8B4,  8, "a08d805241000054", "caution_getter_7 pre-guard"),
    (0x01B8C8F0, 0x01B8C8F0,  8, "dad63f949f120071", "caution_getter_8 pre-guard"),
    (0x01B8C93C, 0x01B8C93C,  8, "9f02007161868052", "caution_getter_9 pre-guard"),
    (0x01B8C9E8, 0x01B8C9E8,  8, "a08d805241000054", "caution_getter_10 pre-guard"),
    (0x01B8CA38, 0x01B8CA38,  8, "a08d805241000054", "caution_getter_11 pre-guard"),
    (0x01B8CA74, 0x01B8CA74,  8, "79d63f949f120071", "caution_getter_12 pre-guard"),
] + [
    (foff - 8 + SEG1_DELTA, foff - 8, 8, pre, f"option_row_table pre-guard {i:02d}")
    for i, (foff, pre) in enumerate(HS10BIT_OPTION_ROW_DATA, 1)
]

SPECS = {
    "hs10bit_zve10ii_v1": {
        "prefix": "HS",
        "title": "ZV-E10 II 1.02 XAVC HS 4:2:2 10bit caution suppression (0x415 -> 0x46d)",
        "timing_note": "Takes effect immediately in RAM (live in appFw.so memory; cold boot reverts to stock).",
        "caution_ids": {"old": "0x415", "new_no_caution": "0x46d"},
        "patches": HS10BIT_PATCHES,
        "guards": HS10BIT_GUARDS,
    },
    "ntscpal_zve10ii_v1": {
        "prefix": "NP",
        "title": "ZV-E10 II 1.02 NTSC/PAL boot caution suppression (0x344/0x34c)",
        "timing_note": "Applies to warm standby/resume cycles only (not cold boot). Cold boot runs rep_boot_controller::init before USB upload.",
        "caution_ids": {"ntsc": "0x344", "pal": "0x34c", "no_caution": "0x46d"},
        "patches": NTSCPAL_PATCHES,
        "guards": NTSCPAL_GUARDS,
    },
}


def fmt_c_bytes(data: bytes) -> str:
    return "{ " + ", ".join(f"0x{b:02x}" for b in data) + " }"


def verify_layout_and_binary(design_name: str, appfw_path: Path | None) -> None:
    spec = SPECS[design_name]
    patch_spans = [(foff, foff + 4, pid) for pid, _va, foff, _o, _n, _fn, _note in spec["patches"]]
    for i, (s1, e1, n1) in enumerate(patch_spans):
        for s2, e2, n2 in patch_spans[i + 1:]:
            if s1 < e2 and s2 < e1:
                raise SystemExit(f"{design_name}: overlapping patches {n1} and {n2}")
    for va, foff, ln, exp_hex, note in spec["guards"]:
        if len(bytes.fromhex(exp_hex)) != ln:
            raise SystemExit(f"{design_name}: guard length mismatch for {note}")
        for s1, e1, n1 in patch_spans:
            if s1 < foff + ln and foff < e1:
                raise SystemExit(f"{design_name}: guard {note} overlaps patch {n1}")

    if appfw_path is None:
        return
    raw = appfw_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != APPFW_SHA256:
        raise SystemExit(f"appFw.so SHA-256 mismatch: {sha} != {APPFW_SHA256}")
    for va, foff, ln, exp_hex, note in spec["guards"]:
        got = raw[foff:foff + ln].hex()
        if got != exp_hex:
            raise SystemExit(f"{design_name} guard mismatch @ {foff:#x} ({note}): {got} != {exp_hex}")
    for pid, va, foff, old_hex, _new_hex, _fn, _note in spec["patches"]:
        got = raw[foff:foff + 4].hex()
        if got != old_hex:
            raise SystemExit(f"{design_name} old bytes mismatch @ {foff:#x} ({pid}): {got} != {old_hex}")


def write_design(design_name: str) -> str:
    spec = SPECS[design_name]
    design = {
        "schema_version": 1,
        "design": design_name,
        "build": "zve10m2_102",
        "camera": "ZV-E10M2 (ZV-E10 II), firmware 1.02",
        "title": spec["title"],
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware",
        "timing_note": spec["timing_note"],
        "target_library": "appFw.so",
        "persistent_writes": False,
        "caution_ids": spec["caution_ids"],
        "artifact_sha256": {"appFw.so": APPFW_SHA256},
        "patches": [
            {
                "id": pid,
                "binary": "appFw.so",
                "kind": "code" if va < RODATA_START else ("data_rel_ro" if va != foff else "rodata"),
                "function": fn,
                "file_off": f"0x{foff:x}",
                "va": f"0x{va:x}",
                "old": old_hex,
                "new": new_hex,
                "code": va < RODATA_START,
                "note": note,
            }
            for pid, va, foff, old_hex, new_hex, fn, note in spec["patches"]
        ],
        "guards": [
            {
                "binary": "appFw.so",
                "file_off": f"0x{foff:x}",
                "va": f"0x{va:x}",
                "len": ln,
                "expected": exp_hex,
                "note": note,
            }
            for va, foff, ln, exp_hex, note in spec["guards"]
        ],
    }
    txt = json.dumps(design, indent=1) + "\n"
    DESIGNS_DIR.mkdir(parents=True, exist_ok=True)
    (DESIGNS_DIR / f"{design_name}.json").write_text(txt, encoding="utf8")
    (HERE / f"{design_name}.json").write_text(txt, encoding="utf8")
    build_id = hashlib.sha256(txt.encode("utf8")).hexdigest()[:32]

    s0_entries = [
        f"    {{ 0x{va:x}, {ln}, 0, {fmt_c_bytes(bytes.fromhex(exp_hex))}, {{ 0 }} }}, /* guard: {note} */"
        for va, foff, ln, exp_hex, note in spec["guards"] if va == foff
    ] + [
        f"    {{ 0x{va:x}, 4, 1, {fmt_c_bytes(bytes.fromhex(old_hex))}, {fmt_c_bytes(bytes.fromhex(new_hex))} }}, /* {pid} */"
        for pid, va, foff, old_hex, new_hex, _, _ in spec["patches"] if va == foff
    ]

    ds_entries = [
        (foff, f"    {{ 0x{va:x}, {ln}, 0, {fmt_c_bytes(bytes.fromhex(exp_hex))}, {{ 0 }} }}, /* data guard: {note} */")
        for va, foff, ln, exp_hex, note in spec["guards"] if va != foff
    ] + [
        (foff, f"    {{ 0x{va:x}, 4, 1, {fmt_c_bytes(bytes.fromhex(old_hex))}, {fmt_c_bytes(bytes.fromhex(new_hex))} }}, /* {pid} */")
        for pid, va, foff, old_hex, new_hex, _, _ in spec["patches"] if va != foff
    ]

    pb_max = max(64, len(s0_entries) + 8, len(ds_entries) + 8)
    ds_block = (
        [
            f"#define PB_N_DS {len(ds_entries)}",
            "static const struct pb_site pb_ds[PB_N_DS] = {",
            *[line for _, line in ds_entries],
            "};",
            "static const u32 pb_ds_foff[PB_N_DS] = { " + ", ".join(f"0x{foff:x}" for foff, _ in ds_entries) + " };",
        ]
        if ds_entries
        else [
            "#define PB_N_DS 0",
            "static const struct pb_site pb_ds[1] = { { 0 } };",
            "static const u32 pb_ds_foff[1] = { 0 };",
        ]
    )

    hdr = "\n".join([
        "/* Generated by contrib/zve10ii/suppress_popups/build_suppress_popups_zve10ii.py. Do not edit. */",
        f"/* appFw.so {APPFW_SHA256[:16]}... (ZV-E10M2 / ZV-E10 II, firmware 1.02). */",
        f'#define PB_DESIGN "{design_name}"',
        '#define PB_LIB "appFw.so"',
        f'#define PB_BUILD_ID "{build_id}"',
        f"#define PB_N_S0 {len(s0_entries)}",
        ds_block[0],
        "#define PB_N_PTR 0",
        "#define PB_N_TREE 0",
        "#define PB_BLOCK_BYTES 0",
        f"#define PB_MAX {pb_max}",
        "static const struct pb_site pb_s0[PB_N_S0] = {",
        *s0_entries,
        "};",
        *ds_block[1:],
        "static const struct pb_ptr pb_ptr[1] = { { 0 } };",
        "static const struct pb_treev pb_trees[1] = { { 0 } };",
        "static const u8 pb_block[1] = { 0 };",
        "",
    ])
    (HERE / f"expected_pb_{design_name}.h").write_text(hdr, encoding="utf8")
    return build_id


def compile_libs(design_name: str, build_id: str) -> None:
    prefix = SPECS[design_name]["prefix"]
    base_flags = [
        sys.executable, "-m", "ziglang", "cc", "-target", "aarch64-linux-gnu",
        "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
        "-nostdlib", "-ffreestanding", "-fno-stack-protector", "-fno-builtin",
        "-fno-asynchronous-unwind-tables", "-Wl,-soname,libJit.so",
        "-Wl,--no-undefined", "-Wl,-z,now", "-g0", "-s", "-Wl,-z,max-page-size=4096",
    ]
    for lvl in (36, 37, 38):
        out_so = CT6 / "helper_zve10m2" / f"libJit_zve10m2_{prefix}{lvl}.so"
        subprocess.run(
            base_flags + [
                f"-DLEVEL={lvl}",
                f'-DPB_H="expected_pb_{design_name}.h"',
                f'-DPB_BUILD_ID="{build_id}"',
                "-I", str(HERE),
                str(PB_C),
                "-o", str(out_so),
            ],
            check=True,
        )
        sha = hashlib.sha256(out_so.read_bytes()).hexdigest()
        print(f"{design_name} {prefix}{lvl} size={out_so.stat().st_size} sha={sha}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build hs10bit_zve10ii_v1 and ntscpal_zve10ii_v1 designs and .so helpers.")
    ap.add_argument("--appfw", type=Path, default=None, help="Optional ZV-E10 II 1.02 appFw.so path for verification")
    ap.add_argument("--compile", action="store_true", help="Compile libJit_zve10m2_{HS,NP}{36,37,38}.so via ziglang")
    args = ap.parse_args()

    appfw_path = args.appfw or (Path(os.environ["ZVE10II_APPFW"]) if os.environ.get("ZVE10II_APPFW") else None)
    for design_name in SPECS:
        verify_layout_and_binary(design_name, appfw_path)
        build_id = write_design(design_name)
        print(f"wrote {design_name} build_id={build_id}")
        if args.compile:
            compile_libs(design_name, build_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
