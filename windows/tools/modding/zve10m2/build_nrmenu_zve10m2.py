#!/usr/bin/env python3
"""Build nrmenu_zve10m2_v1 design JSON and expected_pb_nrmenu_zve10m2_v1.h for ZV-E10 II (ZV-E10M2) 1.02."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
SRC_C = HERE / "nr_menu_zve10m2.c"
DESIGNS_DIR = ROOT / "windows/tools/modding/designs"
DESIGN_OUT = DESIGNS_DIR / "nrmenu_zve10m2_v1.json"
HEADER_OUT = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper/expected_pb_nrmenu_zve10m2_v1.h"

RW_DELTA = 0x10000
APPFW_SHA256 = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
PB_BUILD = "zve10m2102nrmenuv1async0000000001"
FORBIDDEN_U32 = (0x01B0568C, 0x01B72F70, 0x01B87DB4, 0x01B0553C)
FORBIDDEN_STRINGS = (b"/setting/mode", b"Backup.bin", b"Backup_write", b"ld.so.preload", b"/dev/pcidma")

# ---------------------------------------------------------------------------
# ZV-E10 II 1.02 verified seg0 (VA == file offset) & seg1 (VA == file offset + 0x10000)
# ---------------------------------------------------------------------------
S0_GUARDS = [
    (0x0000000, "7f454c46020101030000000000000000", "appFw.so ELF64 header magic"),
    (0x2316258, "00e001511fdc1f71e0879f1ac0035fd6", "2560p fn1 guard before 0x2316268"),
    (0x2316278, "e10982521f00016be0879f1ac0035fd6", "2560p fn1 guard after 0x2316274"),
    (0x2ADD8F8, "e3df81522080437a2000805209010054", "2560p fn2 guard before 0x2add908"),
    (0x2ADD914, "e0079f1a00080011c0035fd660008052", "2560p fn2 guard after 0x2add910"),
    (0x3798EF4, "0300000074600002",                 "Custom Key Shooting grp 3 gid=3 guard"),
]

S0_PATCHES = [
    (0x2316268, "1fc02171", "00c02151", "2560p fn1: cmp w0,#0x870 -> sub w0,w0,#0x870"),
    (0x231626C, "e0179f1a", "1f400671", "2560p fn1: cset -> cmp w0,#0x190 (<=2560)"),
    (0x2316270, "c0035fd6", "fcffff17", "2560p fn1: ret -> b 0x2316260"),
    (0x2316274, "00c42151", "00042851", "2560p fn1: sub w0,w0,#0x871 -> sub w0,w0,#0xa01"),
    (0x2ADD908, "5fc02171", "5f002871", "2560p fn2: cmp w2,#0x870 -> cmp w2,#0xa00"),
    (0x2ADD910, "2000407a", "2090407a", "2560p fn2: ccmp eq -> ccmp ls"),
    (0x3799400, "00000000", "ef030000", "Custom Key Shooting grp 3 slot 5 = leaf 0x3ef (1007)"),
    (0x379942E, "0000000000000000000000000000", "0101000000010101000000010000", "Custom Key slot 5 col-3 key types"),
    (0x3798EFC, "05000000", "06000000", "Custom Key Shooting grp 3 count 5 -> 6 (last)"),
]

DS_GUARDS = [
    (0x4FF2C68, "0100002001000020", "leaf 1007 +0x18 ev=(0x20000001, 0x20000001) guard"),
    (0x4FF2CA0, "05000000",         "leaf 1007 +0x50 row count 5 guard"),
    (0x4FF2CB4, "c1070000",         "leaf 1007 +0x64 setting 0x7c1 guard"),
    (0x4FF54A8, "00000000c1070000", "row 3132 +0x58 val=0, setting=0x7c1"),
    (0x4FF5558, "01000000c1070000", "row 3133 +0x58 val=1, setting=0x7c1"),
    (0x4FF5608, "02000000c1070000", "row 3134 +0x58 val=2, setting=0x7c1"),
    (0x4FF56B8, "03000000c1070000", "row 3135 +0x58 val=3, setting=0x7c1"),
    (0x4FF5768, "04000000c1070000", "row 3136 +0x58 val=4, setting=0x7c1"),
]

DS_PATCHES = [
    (0x4FF5472, "0000", "0100", "row 3132 +0x22 col-3 flag 0 -> 1"),
    (0x4FF5522, "0000", "0100", "row 3133 +0x22 col-3 flag 0 -> 1"),
    (0x4FF55D2, "0000", "0100", "row 3134 +0x22 col-3 flag 0 -> 1"),
    (0x4FF5682, "0000", "0100", "row 3135 +0x22 col-3 flag 0 -> 1"),
    (0x4FF5732, "0000", "0100", "row 3136 +0x22 col-3 flag 0 -> 1"),
    (0x4FF2C74, "6d040000", "c1000000", "leaf 1007 key selector screen 0x46d -> 0xc1"),
    (0x4FF2C82, "0000",     "0100",     "leaf 1007 +0x32 col-3 flag 0 -> 1 (last)"),
]

DS_LABELS = [
    (0x4FF2C50, "3f8e0002", "leaf 1007 +0x0 (title) -> Video NR"),
    (0x4FF5454, "628c0002", "row 3132 +0x4 (text) -> Stock NR"),
    (0x4FF5504, "a1870002", "row 3133 +0x4 (text) -> NR Off"),
    (0x4FF55B4, "9e870002", "row 3134 +0x4 (text) -> NR+LIM Off"),
    (0x4FF5664, "9f870002", "row 3135 +0x4 (text) -> 3DNR Off"),
    (0x4FF5714, "a0870002", "row 3136 +0x4 (text) -> Spatial Off"),
]

PTR_SPECS = [
    (0x4FF2CC8, 0x1B0568C, "nr_get",    "leaf 1007 +0x78 getter"),
    (0x4FF2CD0, 0x1B72F70, "nr_set",    "leaf 1007 +0x80 setter"),
    (0x4FF2CD8, 0x1B87DB4, "nr_commit", "leaf 1007 +0x88 commit"),
    (0x4FF2CF8, 0x1B0553C, "nr_avail",  "leaf 1007 +0xa8 availability"),
    (0x4FF54E0, 0x1B05654, "nr_avail",  "row 3132 +0x90 inhibit"),
    (0x4FF5590, 0x1B0561C, "nr_avail",  "row 3133 +0x90 inhibit"),
    (0x4FF5640, 0x1B055E4, "nr_avail",  "row 3134 +0x90 inhibit"),
    (0x4FF56F0, 0x1B055AC, "nr_avail",  "row 3135 +0x90 inhibit"),
    (0x4FF57A0, 0x1B05574, "nr_avail",  "row 3136 +0x90 inhibit"),
]

TREES = [
    (0x938B860, 1007, 313, 3, "ckey_grp: leaf 1007 (0x3ef) -> Shooting grp 3"),
]


def _zig_cmd() -> list[str]:
    win_py = ROOT / "windows/work/venv_zig/Scripts/python.exe"
    if win_py.is_file():
        return [str(win_py), "-m", "ziglang"]
    return [sys.executable, "-m", "ziglang"]


def compile_block() -> tuple[bytes, dict[str, int]]:
    zig = _zig_cmd()
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        lds = td_p / "pb.lds"
        lds.write_text(
            "SECTIONS {\n"
            "  . = 0;\n"
            "  .text : { *(.text.0hdr) *(.text*) *(.rodata*) }\n"
            "  /DISCARD/ : { *(.comment) *(.note*) *(.ARM*) *(.eh_frame*) }\n"
            "}\n",
            encoding="utf8",
        )
        obj1 = td_p / "nr_menu_1.o"
        elf1 = td_p / "nr_menu_1.elf"
        obj2 = td_p / "nr_menu_2.o"
        elf2 = td_p / "nr_menu_2.elf"
        bin2 = td_p / "nr_menu.bin"

        base_flags = [
            *zig, "cc", "-target", "aarch64-linux-gnu", "-std=gnu11", "-Oz",
            "-Wall", "-Wextra", "-Werror", "-ffreestanding", "-nostdlib",
            "-fno-stack-protector", "-fno-asynchronous-unwind-tables",
            "-fpie", "-c", str(SRC_C),
        ]
        link_flags = [*zig, "ld.lld", "-nostdlib", "-T", str(lds), "--omagic"]

        subprocess.run(
            [*base_flags, "-DNR_E_AVAIL=0", "-DNR_E_GET=0", "-DNR_E_SET=0", "-DNR_E_COMMIT=0", "-DNR_E_COND=0", "-o", str(obj1)],
            check=True,
        )
        subprocess.run([*link_flags, str(obj1), "-o", str(elf1)], check=True)
        sym1 = _parse_elf_symbols(elf1)

        subprocess.run(
            [
                *base_flags,
                f"-DNR_E_AVAIL={sym1['nr_avail']}",
                f"-DNR_E_GET={sym1['nr_get']}",
                f"-DNR_E_SET={sym1['nr_set']}",
                f"-DNR_E_COMMIT={sym1['nr_commit']}",
                f"-DNR_E_COND={sym1['nr_cond']}",
                "-o", str(obj2),
            ],
            check=True,
        )
        subprocess.run([*link_flags, str(obj2), "-o", str(elf2)], check=True)
        sym2 = _parse_elf_symbols(elf2)
        if sym1 != sym2:
            raise SystemExit(f"Symbol shift between pass 1 and pass 2: {sym1} != {sym2}")

        from elftools.elf.elffile import ELFFile
        with elf2.open("rb") as f:
            ef = ELFFile(f)
            text_sec = ef.get_section_by_name(".text")
            blob = text_sec.data()
        bin2.write_bytes(blob)

    for u in FORBIDDEN_U32:
        if struct.pack("<I", u) in blob:
            raise SystemExit(f"Forbidden native address 0x{u:08x} found in compiled PB_BLOCK")
    for s in FORBIDDEN_STRINGS:
        if s in blob:
            raise SystemExit(f"Forbidden string {s!r} found in compiled PB_BLOCK")

    return blob, sym2


def _parse_elf_symbols(elf_path: Path) -> dict[str, int]:
    from elftools.elf.elffile import ELFFile
    out: dict[str, int] = {}
    with elf_path.open("rb") as f:
        ef = ELFFile(f)
        symtab = ef.get_section_by_name(".symtab")
        for s in symtab.iter_symbols():
            if s.name in ("nr_avail", "nr_get", "nr_set", "nr_commit", "nr_cond"):
                out[s.name] = int(s["st_value"])
    if len(out) != 5:
        raise SystemExit(f"Missing symbols in {elf_path}: {out}")
    return out


def verify_appfw(appfw_path: Path) -> None:
    from elftools.elf.elffile import ELFFile
    raw = appfw_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != APPFW_SHA256:
        raise SystemExit(f"appFw.so SHA-256 mismatch: {sha} != {APPFW_SHA256}")

    for off, hx, note in S0_GUARDS:
        exp = bytes.fromhex(hx)
        if raw[off : off + len(exp)] != exp:
            raise SystemExit(f"seg0 guard mismatch at {off:#x} ({note}): got {raw[off:off+len(exp)].hex()}")
    for off, old_h, _, note in S0_PATCHES:
        exp = bytes.fromhex(old_h)
        if raw[off : off + len(exp)] != exp:
            raise SystemExit(f"seg0 site mismatch at {off:#x} ({note}): got {raw[off:off+len(exp)].hex()}")

    for va, hx, note in DS_GUARDS:
        fo = va - RW_DELTA
        exp = bytes.fromhex(hx)
        if raw[fo : fo + len(exp)] != exp:
            raise SystemExit(f"DS guard mismatch at VA {va:#x} ({note}): got {raw[fo:fo+len(exp)].hex()}")
    for va, old_h, _, note in DS_PATCHES:
        fo = va - RW_DELTA
        exp = bytes.fromhex(old_h)
        if raw[fo : fo + len(exp)] != exp:
            raise SystemExit(f"DS site mismatch at VA {va:#x} ({note}): got {raw[fo:fo+len(exp)].hex()}")
    for va, old_h, note in DS_LABELS:
        fo = va - RW_DELTA
        exp = bytes.fromhex(old_h)
        if raw[fo : fo + len(exp)] != exp:
            raise SystemExit(f"DS label mismatch at VA {va:#x} ({note}): got {raw[fo:fo+len(exp)].hex()}")
    for va, old_t, _, note in PTR_SPECS:
        fo = va - RW_DELTA
        val = struct.unpack_from("<Q", raw, fo)[0]
        if val != old_t:
            raise SystemExit(f"PTR mismatch at VA {va:#x} ({note}): got {val:#x} != {old_t:#x}")

    ef = ELFFile(io.BytesIO(raw))
    relro = next(s for s in ef.iter_segments() if s["p_type"] == "PT_GNU_RELRO")
    relocated, relative = set(), {}
    for sname in (".rela.dyn", ".rela.plt"):
        for r in ef.get_section_by_name(sname).iter_relocations():
            off = r["r_offset"]
            relocated.update(range(off, off + 8))
            if r["r_info_type"] == 1027:
                relative[off] = r["r_addend"]
    for va, old_h, note in [(v, o, n) for v, o, _, n in DS_PATCHES] + list(DS_LABELS):
        ln = len(bytes.fromhex(old_h))
        assert relro["p_vaddr"] <= va and va + ln <= relro["p_vaddr"] + relro["p_memsz"], note
        assert not (relocated & set(range(va, va + ln))), f"DS overlaps relocation at {va:#x} ({note})"
    for va, old_t, _, note in PTR_SPECS:
        assert relro["p_vaddr"] <= va and va + 8 <= relro["p_vaddr"] + relro["p_memsz"], note
        assert va in relative and relative[va] == old_t, f"PTR not R_AARCH64_RELATIVE at {va:#x} ({note})"


def _pad16(b: bytes) -> str:
    arr = list(b) + [0] * (16 - len(b))
    return "{ " + ", ".join(f"0x{x:02x}" for x in arr) + " }"


def write_outputs(blob: bytes, syms: dict[str, int]) -> None:
    design = {
        "schema_version": 1,
        "design": "nrmenu_zve10m2_v1",
        "build": "zve10m2_102",
        "camera": "ZV-E10M2 (ZV-E10 II), firmware 1.02",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware",
        "architecture": "v2_async",
        "persistent_writes": False,
        "target_library": "appFw.so",
        "artifact_sha256": {"appFw.so": APPFW_SHA256},
        "custom_key_slot": {"tab": "Shooting", "group_va": "0x3798ef4", "gid": 3, "slot": 5, "leaf": 1007, "model_idx": 3},
        "block": {
            "bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "symbols": {k: hex(v) for k, v in syms.items()},
        },
        "s0_guards": [{"va": hex(o), "file_off": hex(o), "bytes": h, "note": n} for o, h, n in S0_GUARDS],
        "s0_patches": [{"va": hex(o), "file_off": hex(o), "old": old_h, "new": new_h, "note": n} for o, old_h, new_h, n in S0_PATCHES],
        "ds_guards": [{"va": hex(va), "file_off": hex(va - RW_DELTA), "bytes": h, "note": n} for va, h, n in DS_GUARDS],
        "ds_patches": [{"va": hex(va), "file_off": hex(va - RW_DELTA), "old": old_h, "new": new_h, "note": n} for va, old_h, new_h, n in DS_PATCHES],
        "ds_labels": [{"va": hex(va), "file_off": hex(va - RW_DELTA), "old": old_h, "note": n} for va, old_h, n in DS_LABELS],
        "ptrs": [{"va": hex(va), "file_off": hex(va - RW_DELTA), "old_target": hex(ot), "symbol": s, "new_off": hex(syms[s]), "note": n} for va, ot, s, n in PTR_SPECS],
        "trees": [{"va": hex(va), "key": k, "old": o, "new": nw, "note": n} for va, k, o, nw, n in TREES],
    }
    DESIGN_OUT.parent.mkdir(parents=True, exist_ok=True)
    DESIGN_OUT.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")

    s0_rows = [
        f"    {{ 0x{o:x}, {len(bytes.fromhex(h))}, 0, {_pad16(bytes.fromhex(h))}, {_pad16(b'')} }}, /* {n} */"
        for o, h, n in S0_GUARDS
    ] + [
        f"    {{ 0x{o:x}, {len(bytes.fromhex(old_h))}, 1, {_pad16(bytes.fromhex(old_h))}, {_pad16(bytes.fromhex(new_h))} }}, /* {n} */"
        for o, old_h, new_h, n in S0_PATCHES
    ]

    ds_entries = [
        (va, len(bytes.fromhex(h)), 0, bytes.fromhex(h), b"", n)
        for va, h, n in DS_GUARDS
    ] + [
        (va, len(bytes.fromhex(old_h)), 2, bytes.fromhex(old_h), bytes.fromhex(old_h), n)
        for va, old_h, n in DS_LABELS
    ] + [
        (va, len(bytes.fromhex(old_h)), 1, bytes.fromhex(old_h), bytes.fromhex(new_h), n)
        for va, old_h, new_h, n in DS_PATCHES
    ]
    ds_rows = [
        f"    {{ 0x{va:x}, {ln}, {kind}, {_pad16(old_b)}, {_pad16(new_b)} }}, /* {n} */"
        for va, ln, kind, old_b, new_b, n in ds_entries
    ]
    ds_foffs = ", ".join(f"0x{va - RW_DELTA:x}" for va, *_ in ds_entries)

    ptr_rows = [
        f"    {{ 0x{va:x}, 0x{va - RW_DELTA:x}, 0x{ot:x}, 0x{syms[sym]:x} }}, /* {n} */"
        for va, ot, sym, n in PTR_SPECS
    ]
    tree_rows = [
        f"    {{ 0x{va:x}, {k}, {old_v}, {new_v} }}, /* {n} */"
        for va, k, old_v, new_v, n in TREES
    ]
    block_rows = []
    for i in range(0, len(blob), 16):
        chunk = blob[i : i + 16]
        block_rows.append("    " + ", ".join(f"0x{b:02x}" for b in chunk) + ",")

    pb_max = max(len(s0_rows), len(ds_rows), len(ptr_rows), len(tree_rows), 32)
    lines = [
        "/* Generated by windows/tools/modding/zve10m2/build_nrmenu_zve10m2.py. Do not edit. */",
        f"/* appFw.so {APPFW_SHA256[:16]}... (ZV-E10M2 1.02). PB_BLOCK={len(blob)} B. */",
        '#define PB_DESIGN "nrmenu_zve10m2_v1"',
        '#define PB_LIB "appFw.so"',
        f'#define PB_BUILD "{PB_BUILD}"',
        f"#define PB_N_S0 {len(s0_rows)}",
        f"#define PB_N_DS {len(ds_rows)}",
        f"#define PB_N_PTR {len(ptr_rows)}",
        f"#define PB_N_TREE {len(tree_rows)}",
        f"#define PB_MAX {pb_max}",
        f"static const struct pb_site pb_s0[{len(s0_rows)}] = {{",
        *s0_rows,
        "};",
        f"static const struct pb_site pb_ds[{len(ds_rows)}] = {{",
        *ds_rows,
        "};",
        f"static const volatile u32 pb_ds_foff[{len(ds_entries)}] = {{ {ds_foffs} }};",
        f"static const struct pb_ptr pb_ptr[{len(ptr_rows)}] = {{",
        *ptr_rows,
        "};",
        f"static const volatile struct pb_treev pb_trees[{len(tree_rows)}] = {{",
        *tree_rows,
        "};",
        f"#define PB_BLOCK_BYTES {len(blob)}UL",
        f"static const u8 pb_block[{len(blob)}] = {{",
        *block_rows,
        "};",
        "",
    ]
    HEADER_OUT.write_text("\n".join(lines), encoding="utf8")


def main() -> int:
    ap = argparse.ArgumentParser()
    cands = []
    for k in ("ZVE10M2_APPFW", "ZVE10II_APPFW"):
        if k in os.environ:
            cands.append(Path(os.environ[k]))
    for env in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR", "ZVE10II_FW_DEV", "ZVE10II_FW"):
        if env in os.environ:
            cands.append(Path(os.environ[env]) / "nflasha15_unpacked/lib/appFw.so")
            cands.append(Path(os.environ[env]) / "nflasha15/lib/appFw.so")
    default_appfw = next((p for p in cands if p.is_file()), None)
    ap.add_argument("--appfw", type=Path, default=default_appfw)
    args = ap.parse_args()
    if args.appfw is not None:
        verify_appfw(args.appfw)
    blob, syms = compile_block()
    write_outputs(blob, syms)
    print(f"Wrote {DESIGN_OUT} and {HEADER_OUT} (PB_BLOCK={len(blob)} B, syms={syms})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
