"""Generate verified 4-byte-aligned ZV-E10 II (ZV-E10M2) 1.02 De-Squeeze AF & Tracking Box Fix (offline-emulated only).

Outputs:
  - windows/tools/modding/designs/desqueeze_af_zve10m2_v1.json (A49 check, A50 apply, A51 putback)
  - windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_desqueeze_af_zve10m2_v1.h

Why anamorphic_17_18x is NOT included for ZV-E10 II (1.02):
  Sony ZV-E10 II (1.02) has no built-in De-Squeeze Display setting in appFw.so
  (PRM_setting_de_squeeze_disp and SetDeSqueeze are absent from appFw.so; EXTERN_VAL_DE_SQUEEZE_DISP_
  strings exist only as unused leftovers). Native on-camera de-squeeze ratios are provided by
  dsqmenu_zve10m2_v1 (U37/U38) on main rather than SetDeSqueeze.

Status: OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10 II (1.02); volatile RAM only.
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

CP_BASE = 0x108000
CP_SHA256 = "99a1d5ac2f1c873cb560cdb8983c9f001fcdf3efbc1f0b68a323fbfb86f7331c"

# Strictly inside executable .text dead-zero tail (< 0x00bc4000 .rodata),
# strictly after hdmi32_pro (<= 0x00bc3554 + guard) and strictly before ddxbase (>= 0x00bc3f30).
D_PRE_GUARD_VA = 0x00BC35F0
D_CODE_VA = 0x00BC3600
D_LIMIT = 0x00BC3700

AF_ENTRY_VA = 0x00128644
AF_INLINE_VA = 0x00128648
AF_INLINE_LIMIT = 0x001286F0  # leaves >= 16B untouched before 0x128702 exit
AF_EXIT_VA = 0x00128702

TRK_ENTRY_VA = 0x001295C8
TRK_INLINE_VA = 0x001295CC
TRK_INLINE_LIMIT = 0x00129678  # leaves >= 16B untouched before 0x12968a exit
TRK_EXIT_VA = 0x0012968A

REPO = Path(__file__).resolve().parents[4]
DESIGNS_DIR = REPO / "windows/tools/modding/designs"
HELPER_DIR = REPO / "windows/tools/camera_tests/CT6_memory_read_check/helper"
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)


def default_cpapp() -> Path:
    for var in ("ZVE10II_CPAPP_B", "ZVE10II_CPAPP", "ZVE10M2_CPAPP_B", "ZVE10M2_CPAPP"):
        env = os.environ.get(var)
        if env:
            return Path(env)
    for var in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR"):
        fw_dir = os.environ.get(var)
        if fw_dir:
            for rel in ("nflasha8_unpacked/cpapp-b.bin", "nflasha8/cpapp-b.bin", "cpapp-b.bin"):
                cand = Path(fw_dir) / rel
                if cand.is_file():
                    return cand
    p1 = REPO / "windows/work/extracted/zve10m2_102/0700_part_image/dev/nflasha8/cpapp-b.bin"
    if p1.is_file():
        return p1
    return REPO / "windows/work/extracted/zve10m2_102/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin"


def find_zig_cc():
    r = subprocess.run([sys.executable, "-c", "import ziglang"], capture_output=True)
    if r.returncode == 0:
        return [sys.executable, "-m", "ziglang", "cc"]
    for name in ("python-zig", "zig"):
        exe = shutil.which(name)
        if exe:
            return [exe, "cc"]
    raise RuntimeError("No zig compiler found")


def read_cp(cp: bytes, va: int, n: int) -> bytes:
    off = va - CP_BASE
    assert 0 <= off and off + n <= len(cp)
    return cp[off : off + n]


def _read_cstr(blob: bytes, start: int) -> str:
    end = blob.find(b"\x00", start)
    assert end >= start and end - start < 256
    return blob[start:end].decode("ascii", "ignore")


def assemble_thumb2(zig_cc, asm_src: str, base_addr: int, syms: dict) -> tuple:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        s_path = td_p / "cave.S"
        ld_path = td_p / "cave.ld"
        elf_path = td_p / "cave.elf"
        s_path.write_text(asm_src, encoding="ascii")
        ld_lines = [f"{k} = {v:#x};" for k, v in syms.items()]
        ld_lines.append(f"SECTIONS {{ . = {base_addr:#x}; .text : {{ *(.text*) }} }}")
        ld_path.write_text("\n".join(ld_lines) + "\n", encoding="ascii")
        subprocess.run(
            zig_cc
            + [
                "-target",
                "arm-linux-gnueabihf",
                "-mthumb",
                "-mcpu=cortex_a9",
                "-mfpu=vfpv3-d16",
                "-nostdlib",
                f"-Wl,-T,{ld_path}",
                "-Wl,-e,0",
                str(s_path),
                "-o",
                str(elf_path),
            ],
            check=True,
        )
        elf = elf_path.read_bytes()

    e_shoff = struct.unpack_from("<I", elf, 32)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", elf, 46)
    shdrs = [struct.unpack_from("<10I", elf, e_shoff + i * e_shentsize) for i in range(e_shnum)]
    shstr_off = shdrs[e_shstrndx][4]

    text_bytes = symtab = strtab_off = None
    for sh in shdrs:
        name = _read_cstr(elf, shstr_off + sh[0])
        if name == ".text":
            assert sh[3] == base_addr
            text_bytes = elf[sh[4] : sh[4] + sh[5]]
        elif sh[1] == 2:
            symtab = sh
        elif name == ".strtab":
            strtab_off = sh[4]
    assert text_bytes is not None and symtab is not None and strtab_off is not None
    sym_map = {}
    for off in range(0, symtab[5], symtab[9]):
        st_name, st_value = struct.unpack_from("<II", elf, symtab[4] + off)
        if st_name:
            sym_map[_read_cstr(elf, strtab_off + st_name)] = st_value
    return text_bytes, sym_map


def pad4_thumb(code: bytes, start_va: int) -> bytes:
    assert len(code) % 2 == 0 and start_va % 4 == 0
    if len(code) % 4 != 0:
        code += b"\x00\xbf"  # nop
    insns = list(MD.disasm(code, start_va))
    assert sum(i.size for i in insns) == len(code), f"bad disasm in cave at {start_va:#x}"
    pos = start_va
    for ins in insns:
        assert pos == ins.address
        pos += ins.size
    return code


def build_desqueeze_af_zve10m2(cp: bytes, zig_cc) -> dict:
    assert all(b == 0 for b in read_cp(cp, D_PRE_GUARD_VA, D_LIMIT - D_PRE_GUARD_VA + 16)), "D cave not zero"
    assert [struct.unpack_from("<I", read_cp(cp, 0xC44960 + 4 * i, 4))[0] for i in range(8)] == [2, 1, 0, 3, 0, 3, 0, 4]
    assert struct.unpack("<d", read_cp(cp, 0x128710, 8))[0] == 480.0
    assert struct.unpack("<d", read_cp(cp, 0x128718, 8))[0] == 640.0
    assert struct.unpack("<d", read_cp(cp, 0x129698, 8))[0] == 480.0
    assert struct.unpack("<d", read_cp(cp, 0x1296A0, 8))[0] == 640.0

    # 1. Assemble shared d_check_bounds into the .text tail cave (0x00bc3600..0x00bc3700).
    cave_asm = r"""
.syntax unified
.thumb
.fpu vfpv3-d16
.text

/* d_check_bounds(r0=&rect[panel][col], r6=panel_out_idx, r1=X, r2=Y, r3=W, ip=H) -> r0 in {0, 1} */
.global d_check_bounds
.thumb_func
d_check_bounds:
    push {r4, r5, lr}
    cmp r6, #2
    beq zve10m2_check_hdmi

    ldrsh r4, [r0, #0]
    subs r4, r1, r4
    adds r4, r4, #5
    cmp r4, #10
    bhi zve10m2_check_2b

    ldrsh r4, [r0, #4]
    subs r4, r3, r4
    adds r4, r4, #5
    cmp r4, #10
    bhi zve10m2_check_2b

    cmn r2, #5
    blt zve10m2_fail
    cmp ip, #160
    blt zve10m2_fail
    add r4, r2, ip
    movw r5, #485
    cmp r4, r5
    ble zve10m2_ok
    b zve10m2_fail

zve10m2_check_hdmi:
    cmn r1, #5
    blt zve10m2_fail
    cmn r2, #5
    blt zve10m2_fail
    cmp r3, #160
    blt zve10m2_fail
    cmp ip, #160
    blt zve10m2_fail
    add r4, r1, r3
    movw r5, #645
    cmp r4, r5
    bgt zve10m2_fail
    add r4, r2, ip
    movw r5, #485
    cmp r4, r5
    ble zve10m2_ok
    b zve10m2_fail

zve10m2_check_2b:
    subs r4, r1, #60
    cmp r4, #60
    bhi zve10m2_fail
    movw r5, #430
    subs r4, r3, r5
    cmp r4, #70
    bhi zve10m2_fail
    add r4, r3, r1, lsl #1
    subw r4, r4, #632
    cmp r4, #16
    bhi zve10m2_fail
    cmp r2, #100
    blt zve10m2_fail
    cmp ip, #200
    blt zve10m2_fail
    add r4, r2, ip
    movw r5, #380
    cmp r4, r5
    bgt zve10m2_fail

zve10m2_ok:
    movs r0, #1
    pop {r4, r5, pc}
zve10m2_fail:
    movs r0, #0
    pop {r4, r5, pc}
.balign 4
"""
    cave_code, cave_syms = assemble_thumb2(zig_cc, cave_asm, D_CODE_VA, {})
    cave_code = pad4_thumb(cave_code, D_CODE_VA)
    assert D_CODE_VA + len(cave_code) <= D_LIMIT, f"cave overflow: {len(cave_code)}"
    d_check_bounds_va = cave_syms["d_check_bounds"] & ~1

    # 2. Inline body inside cpActAfWindow (0x128648.. -> b.w 0x128702).
    # Entry state at 0x128644: r0=table_idx (0..2), r1=col (0..4), r6=panel_out_idx (0..2),
    # 5 columns x 8 bytes = 40 bytes/row at 0xe37618.
    # VFP inputs: d0=640.0, d1=box_w/osd_w, d3=X, d8=osd_h, d9=box_h, d10=y1.
    af_asm = r"""
.syntax unified
.thumb
.fpu vfpv3-d16
.text
.global af_inline
.thumb_func
af_inline:
    movw r2, #0x7618
    add.w r0, r0, r0, lsl #2
    movt r2, #0xe3
    add.w r0, r2, r0, lsl #3
    add.w r0, r0, r1, lsl #3
    movw r3, #480
    vmov s14, r3
    vcvt.f64.s32 d7, s14
    vdiv.f64 d7, d7, d8
    vmul.f64 d6, d1, d0
    vmul.f64 d4, d7, d10
    vmul.f64 d5, d7, d9
    vcvtr.s32.f64 s0, d3
    vcvtr.s32.f64 s2, d4
    vcvtr.s32.f64 s4, d6
    vcvtr.s32.f64 s6, d5
    vmov r1, s0
    vmov r2, s2
    vmov r3, s4
    vmov ip, s6
    bl d_check_bounds
    b.w af_exit
.balign 4
"""
    af_code, _ = assemble_thumb2(
        zig_cc, af_asm, AF_INLINE_VA, {"d_check_bounds": d_check_bounds_va | 1, "af_exit": AF_EXIT_VA | 1}
    )
    af_code = pad4_thumb(af_code, AF_INLINE_VA)
    assert AF_INLINE_VA + len(af_code) <= AF_INLINE_LIMIT, f"af_inline overflow: {len(af_code)}"

    # 3. Inline body inside cpActTrackingFrame (0x1295cc.. -> b.w 0x12968a).
    # Entry state at 0x1295c8: r0=col (0..4), r5=table_idx (0..2), r8=this+0x4d8,
    # 5 columns x 8 bytes = 40 bytes/row at 0xe37690.
    # VFP inputs: d8=osd_h, d9=y1, d10=box_h, d11=X, d13=box_w/osd_w, d14=640.0.
    trk_asm = r"""
.syntax unified
.thumb
.fpu vfpv3-d16
.text
.global trk_inline
.thumb_func
trk_inline:
    sub.w r4, r8, #0x4d8
    ldrh r4, [r4, #0x1e]
    and r4, r4, #11
    cmp r4, #8
    ite eq
    moveq r6, #2
    movne r6, #0
    movw r2, #0x7690
    movt r2, #0xe3
    add.w r1, r5, r5, lsl #2
    add.w r1, r2, r1, lsl #3
    add.w r0, r1, r0, lsl #3
    movw r3, #480
    vmov s14, r3
    vcvt.f64.s32 d7, s14
    vdiv.f64 d7, d7, d8
    vmul.f64 d3, d13, d14
    vmul.f64 d4, d7, d9
    vmul.f64 d5, d7, d10
    vcvtr.s32.f64 s0, d11
    vcvtr.s32.f64 s2, d4
    vcvtr.s32.f64 s4, d3
    vcvtr.s32.f64 s6, d5
    vmov r1, s0
    vmov r2, s2
    vmov r3, s4
    vmov ip, s6
    bl d_check_bounds
    b.w trk_exit
.balign 4
"""
    trk_code, _ = assemble_thumb2(
        zig_cc, trk_asm, TRK_INLINE_VA, {"d_check_bounds": d_check_bounds_va | 1, "trk_exit": TRK_EXIT_VA | 1}
    )
    trk_code = pad4_thumb(trk_code, TRK_INLINE_VA)
    assert TRK_INLINE_VA + len(trk_code) <= TRK_INLINE_LIMIT, f"trk_inline overflow: {len(trk_code)}"

    af_entry_old = read_cp(cp, AF_ENTRY_VA, 4)
    assert af_entry_old == bytes.fromhex("47f21862"), af_entry_old.hex()
    af_entry_new = bytes.fromhex("00bf00bf")  # nop; nop -> falls into 0x128648

    trk_entry_old = read_cp(cp, TRK_ENTRY_VA, 4)
    assert trk_entry_old == bytes.fromhex("002047f2"), trk_entry_old.hex()
    trk_entry_new = bytes.fromhex("002000bf")  # movs r0, #0; nop -> falls into 0x1295cc

    # Ordered sites: bodies/cave BEFORE entry words on apply; reverse on putback.
    sites = []
    for off in range(0, len(cave_code), 4):
        sites.append({
            "ram_address": hex(D_CODE_VA + off),
            "old": "00000000",
            "new": cave_code[off : off + 4].hex(),
            "note": f"desqueeze_af_zve10m2_v1 d_check_bounds cave word +{off:#x}",
        })
    for off in range(0, len(af_code), 4):
        va = AF_INLINE_VA + off
        sites.append({
            "ram_address": hex(va),
            "old": read_cp(cp, va, 4).hex(),
            "new": af_code[off : off + 4].hex(),
            "note": f"cpActAfWindow inline bounds check +{off:#x}",
        })
    sites.append({
        "ram_address": hex(AF_ENTRY_VA),
        "old": af_entry_old.hex(),
        "new": af_entry_new.hex(),
        "note": "cpActAfWindow entry word: nop; nop into inline bounds check",
    })
    for off in range(0, len(trk_code), 4):
        va = TRK_INLINE_VA + off
        sites.append({
            "ram_address": hex(va),
            "old": read_cp(cp, va, 4).hex(),
            "new": trk_code[off : off + 4].hex(),
            "note": f"cpActTrackingFrame inline bounds check +{off:#x}",
        })
    sites.append({
        "ram_address": hex(TRK_ENTRY_VA),
        "old": trk_entry_old.hex(),
        "new": trk_entry_new.hex(),
        "note": "cpActTrackingFrame entry word: movs r0, #0; nop into inline bounds check",
    })

    for s in sites:
        assert s["old"] != s["new"], f"no-op site (old == new) would make A49 report PARTLY APPLIED on stock: {s}"

    guard_specs = [
        (D_PRE_GUARD_VA, "zero padding before d_check_bounds cave (disjoint from hdmi32_pro)"),
        (D_CODE_VA + len(cave_code), "zero padding after d_check_bounds cave (disjoint from ddxbase)"),
        (0x128634, "cpActAfWindow col lookup before 0x128644 entry"),
        (AF_INLINE_VA + len(af_code), "cpActAfWindow untouched stock bytes after inline check"),
        (0x1295B8, "cpActTrackingFrame col lookup before 0x1295c8 entry"),
        (TRK_INLINE_VA + len(trk_code), "cpActTrackingFrame untouched stock bytes after inline check"),
    ]
    guards = [{"ram_address": hex(a), "bytes": read_cp(cp, a, 16).hex(), "note": note} for a, note in guard_specs]

    return {
        "schema_version": 1,
        "design": "desqueeze_af_zve10m2_v1",
        "build": "zve10m2_102",
        "kind": "ram_words",
        "camera": "ZV-E10 II (ZV-E10M2), firmware 1.02",
        "title": "De-Squeeze AF & Tracking Box Fix + HDMI / Cinema OSD Bounds (volatile cpapp RAM)",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10 II (1.02); volatile RAM only",
        "target_binary": "cpapp-b.bin",
        "artifact_sha256": CP_SHA256,
        "generated_by": "windows/tools/modding/zve10m2/gen_zve10m2_desqueeze_osd.py",
        "persistent_writes": False,
        "ordered": True,
        "compatible_with": [
            "ogsq_zve10m2_v1",
            "ogsqa_zve10m2_v1",
            "outsz2560_zve10m2_v1",
            "ogfile2560_hs_s_zve10m2_v1",
            "ogfile2560_hs_s_zve10m2_v2",
            "lcdfill_zve10m2_v1",
            "dsqmenu_zve10m2_v1",
            "ddxbase_zve10m2_v1",
            "hdmi32_zve10m2_v1",
            "hdmi32_pro_zve10m2_v1",
        ],
        "summary": {
            "sites": len(sites),
            "bytes": len(sites) * 4,
            "guards": len(guards),
            "cave_range": [hex(D_CODE_VA), hex(D_CODE_VA + len(cave_code))],
            "cave_bytes": len(cave_code),
            "af_range": [hex(AF_ENTRY_VA), hex(AF_INLINE_VA + len(af_code))],
            "af_bytes": 4 + len(af_code),
            "trk_range": [hex(TRK_ENTRY_VA), hex(TRK_INLINE_VA + len(trk_code))],
            "trk_bytes": 4 + len(trk_code),
            "anamorphic_17_18x_applicable": False,
            "anamorphic_17_18x_reason": "No SetDeSqueeze / PRM_setting_de_squeeze_disp in appFw.so; dsqmenu_zve10m2_v1 is already on main",
        },
        "sites": sites,
        "guards": guards,
    }


def write_expected_header(design: dict, out_path: Path):
    name = design["design"]
    hx = lambda b: ", ".join(f"0x{x:02x}" for x in b)
    lines = [
        f"/* Auto-generated by {design['generated_by']} for {name}. DO NOT EDIT. */",
        f"/* Status: {design['status']} */",
        "",
        f'#define WORDS_DESIGN "{name}"',
        "#define WORDS_ORDERED 1",
        "",
        "struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };",
        "struct ram_guard { u32 address; u32 len; u8 bytes[16]; };",
        "",
        "static const struct ram_word ram_words[] = {",
    ]
    for s in design["sites"]:
        a = int(s["ram_address"], 16)
        old_b = bytes.fromhex(s["old"])
        new_b = bytes.fromhex(s["new"])
        assert a % 4 == 0 and len(old_b) == 4 and len(new_b) == 4
        lines.append(f"    {{ 0x{a:08x}U, {{ {hx(old_b)} }}, {{ {hx(new_b)} }} }}, /* {s['note']} */")
    lines += ["};", "", "static const struct ram_guard ram_guards[] = {"]
    for g in design["guards"]:
        a = int(g["ram_address"], 16)
        gb = bytes.fromhex(g["bytes"])
        assert len(gb) <= 16
        pad = gb + b"\x00" * (16 - len(gb))
        lines.append(f"    {{ 0x{a:08x}U, {len(gb)}U, {{ {hx(pad)} }} }}, /* {g['note']} */")
    lines += ["};", ""]
    out_path.write_text("\n".join(lines), encoding="utf8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cpapp", type=Path, default=default_cpapp())
    a = ap.parse_args()

    img = a.cpapp.read_bytes()
    assert hashlib.sha256(img).hexdigest() == CP_SHA256, f"cpapp-b.bin sha256 mismatch: {a.cpapp}"
    zig_cc = find_zig_cc()

    DESIGNS_DIR.mkdir(parents=True, exist_ok=True)
    design = build_desqueeze_af_zve10m2(img, zig_cc)
    out_json = DESIGNS_DIR / f"{design['design']}.json"
    out_h = HELPER_DIR / f"expected_words_{design['design']}.h"
    out_json.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
    write_expected_header(design, out_h)
    print(f"Wrote {out_json} ({design['summary']}) and {out_h}")


if __name__ == "__main__":
    main()
