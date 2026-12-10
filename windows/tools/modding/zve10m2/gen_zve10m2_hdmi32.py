"""Generate verified 4-byte-aligned ZV-E10 II (ZV-E10M2) 1.02 HDMI 3:2 & Cinema OSD designs (offline-emulated only).

Outputs:
  - windows/tools/modding/designs/hdmi32_zve10m2_v1.json (M43 check, M44 apply, M45 putback)
  - windows/tools/modding/designs/hdmi32_pro_zve10m2_v1.json (Q46 check, Q47 apply, Q48 putback)
  - windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_hdmi32_zve10m2_v1.h
  - windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_hdmi32_pro_zve10m2_v1.h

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
# sensor control (0x1459e94) + 0x53c: current drive mode ID (0x830, 0x880, 0x890, 0x8c0, 0x8d0, etc.)
DRV_GLOBAL = 0x0145A3D0
# Strictly inside executable .text dead-zero tail 0x00bc33d0..0x00bc4000 (< .rodata),
# leaving >= 0x00bc3600 free for desqueeze_af and >= 0x00bc3f30 untouched for ddxbase.
HDMI32_PRE_GUARD = 0x00BC3400
HDMI32_CAVE_WINDOW = (0x00BC3410, 0x00BC3460)
PRO_PRE_GUARD = 0x00BC3470
PRO_CAVE_WINDOW = (0x00BC3480, 0x00BC35C0)

REPO = Path(__file__).resolve().parents[4]
DESIGNS_DIR = REPO / "windows/tools/modding/designs"
HELPER_DIR = REPO / "windows/tools/camera_tests/CT6_memory_read_check/helper"
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)


def default_cpapp() -> Path:
    for var in ("ZVE10M2_CPAPP_B", "ZVE10M2_CPAPP", "ZVE10II_CPAPP_B", "ZVE10II_CPAPP"):
        env = os.environ.get(var)
        if env:
            return Path(env)
    for var in ("ZVE10M2_FW_DIR", "ZVE10II_FW_DIR"):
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


def hx(b: bytes) -> str:
    return ", ".join(f"0x{x:02x}" for x in b)


def disasm_list(code: bytes, addr: int):
    return [(i.address, i.bytes, i.mnemonic, i.op_str) for i in MD.disasm(code, addr)]


def assert_disasm_full(code: bytes, addr: int, expected_mnemonics=None):
    insns = disasm_list(code, addr)
    covered = sum(len(b) for _, b, _, _ in insns)
    assert covered == len(code), f"disassembly incomplete at {addr:#x}: {covered}/{len(code)}"
    if expected_mnemonics is not None:
        got = [f"{m} {o}".strip() for _, _, m, o in insns]
        assert got == expected_mnemonics, f"at {addr:#x}: got {got}, expected {expected_mnemonics}"
    return insns


def encode_thumb_b(pc_addr: int, target: int) -> bytes:
    diff = target - (pc_addr + 4)
    assert diff % 2 == 0 and -2048 <= diff <= 2046, f"b out of range: {pc_addr:#x} -> {target:#x}"
    return struct.pack("<H", 0xE000 | ((diff >> 1) & 0x7FF))


def encode_thumb_bcc(pc_addr: int, cond: int, target: int) -> bytes:
    diff = target - (pc_addr + 4)
    assert diff % 2 == 0 and -256 <= diff <= 254, f"bcc out of range: {pc_addr:#x} -> {target:#x}"
    return struct.pack("<H", 0xD000 | (cond << 8) | ((diff >> 1) & 0xFF))


def encode_thumb2_branch(pc_addr: int, target: int, link: bool) -> bytes:
    diff = target - (pc_addr + 4)
    assert diff % 2 == 0 and -(1 << 24) <= diff < (1 << 24), f"b/bl out of range: {pc_addr:#x} -> {target:#x}"
    s = (diff >> 24) & 1
    i1 = (diff >> 23) & 1
    i2 = (diff >> 22) & 1
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    imm10 = (diff >> 12) & 0x3FF
    imm11 = (diff >> 1) & 0x7FF
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = (0xD000 if link else 0x9000) | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack("<HH", hw1, hw2)


def encode_thumb2_b_w(pc_addr: int, target: int) -> bytes:
    return encode_thumb2_branch(pc_addr, target, link=False)


def encode_thumb2_bl(pc_addr: int, target: int) -> bytes:
    return encode_thumb2_branch(pc_addr, target, link=True)


def check_no_straddling_32bit(code: bytes, base_addr: int):
    for addr, b, mnem, op in disasm_list(code, base_addr):
        if len(b) == 4:
            assert addr % 4 == 0, f"32-bit Thumb-2 '{mnem} {op}' at {addr:#x} crosses 4-byte boundary"


def _read_cstr(blob: bytes, start: int) -> str:
    end = blob.find(b"\x00", start)
    assert end >= start and end - start < 256, f"unterminated cstr at {start:#x}"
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


def build_hdmi32_zve10m2_v1(img: bytes, zig_cc):
    """Build 4B-aligned sites and guards for hdmi32_zve10m2_v1 (disjoint from lcdfill_zve10m2_v1 and dsqmenu_zve10m2_v1)."""
    rd = lambda a, n: img[a - CP_BASE : a - CP_BASE + n]

    # 1. picture_ratio (0x1e0738): 0x1e07ac..0x1e07c4 (6 aligned 4B words).
    #    Keep 0x1e07ac `2dd2` (bhs #0x1e080a) untouched; patch 0x1e07ae..0x1e07c4.
    #    Leaves 0x1e076c..0x1e0774 untouched (used by dsqmenu_zve10m2_v1), and
    #    disjoint from lcdfill_zve10m2_v1 (0x1e044c, 0xe37638/3c, 0xe376b0/b4).
    stock_pict = rd(0x1E07AC, 24)
    assert_disasm_full(
        stock_pict,
        0x1E07AC,
        [
            "bhs #0x1e080a",
            "movs r0, #0",
            "strh.w r1, [ip, #4]",
            "b #0x1e0812",
            "movs r0, #0",
            "strh.w r0, [ip]",
            "strh.w r0, [ip, #2]",
            "lsrs r0, r1, #0x10",
            "b #0x1e0800",
        ],
    )
    assert_disasm_full(rd(0x1E0740, 4), 0x1E0740, ["cmp r3, #5", "bhi #0x1e07b6"])
    assert_disasm_full(rd(0x1E078C, 4), 0x1E078C, ["cmp r3, #2", "bne #0x1e07b6"])
    assert_disasm_full(
        rd(0x1E07F6, 18),
        0x1E07F6,
        ["movs r2, #0", "strh.w r2, [ip]", "strh.w r2, [ip, #2]", "strh.w r1, [ip, #4]", "strh.w r0, [ip, #6]"],
    )

    new_pict = (
        stock_pict[:2]
        + bytes.fromhex("080c")
        + encode_thumb_b(0x1E07B0, 0x1E07F6)
        + bytes.fromhex("0320")
        + encode_thumb_b(0x1E07B4, 0x1E0790)
        + bytes.fromhex("022a")
        + encode_thumb_bcc(0x1E07B8, 1, 0x1E07AE)
        + bytes.fromhex("002b")
        + bytes.fromhex("4ff0020e")
        + encode_thumb_bcc(0x1E07C0, 0, 0x1E07B2)
        + encode_thumb_b(0x1E07C2, 0x1E07AE)
    )
    assert len(new_pict) == 24
    assert_disasm_full(
        new_pict,
        0x1E07AC,
        [
            "bhs #0x1e080a",
            "lsrs r0, r1, #0x10",
            "b #0x1e07f6",
            "movs r0, #3",
            "b #0x1e0790",
            "cmp r2, #2",
            "bne #0x1e07ae",
            "cmp r3, #0",
            "mov.w lr, #2",
            "beq #0x1e07b2",
            "b #0x1e07ae",
        ],
    )
    check_no_straddling_32bit(new_pict, 0x1E07AC)
    # Two-phase chained write at 0x1e07b0 so every intermediate state is valid:
    # Phase 1 replaces stock `strh r1, [ip,#4]; b #0x1e0812` (which would write 1920 after 0x1e07ac writes 1080) with
    # `lsrs r0, r1, #0x10; b #0x1e07f6` (which cleanly writes full 0,0,w,h via 0x1e07f6) BEFORE 0x1e07ac runs.
    # Phase 2 then writes final `0x21e00320` (`movs r0, #3; b #0x1e07f6`) AFTER 0x1e07b4 redirects 0x1e07b6 -> 0x1e0790.
    phase1_0x1e07b0 = bytes.fromhex("080c") + encode_thumb_b(0x1E07B2, 0x1E07F6)
    assert_disasm_full(phase1_0x1e07b0, 0x1E07B0, ["lsrs r0, r1, #0x10", "b #0x1e07f6"])
    phase1_0x1e07b4 = stock_pict[8:10] + encode_thumb_b(0x1E07B6, 0x1E07AE)
    assert_disasm_full(phase1_0x1e07b4, 0x1E07B4, ["b #0x1e0812", "b #0x1e07ae"])
    pict_entries = [
        (0x1E07B0, stock_pict[4:8], phase1_0x1e07b0, "phase-1 safe fallback (full frame via 0x1e07f6) before 0x1e07ac"),
        (0x1E07AC, stock_pict[0:4], new_pict[0:4], "picture_ratio 3:2 HDMI pillarbox word"),
        (0x1E07B4, stock_pict[8:12], phase1_0x1e07b4, "phase-1 guard (0x1e07b6 -> 0x1e07ae full frame) isolating 0x1e07b8..0x1e07c2"),
        (0x1E07C0, stock_pict[20:24], new_pict[20:24], "picture_ratio 3:2 HDMI pillarbox word"),
        (0x1E07BC, stock_pict[16:20], new_pict[16:20], "picture_ratio 3:2 HDMI pillarbox word"),
        (0x1E07B8, stock_pict[12:16], new_pict[12:16], "picture_ratio 3:2 HDMI pillarbox word"),
        (0x1E07B0, phase1_0x1e07b0, new_pict[4:8], "phase-2 arm (b #0x1e07f6; movs r0,#3) before atomic commit"),
        (0x1E07B4, phase1_0x1e07b4, new_pict[8:12], "phase-2 commit (b #0x1e0790; cmp r2,#2)"),
    ]

    # 2. hdmi_desqueeze_ratio (0x1e0b38) — ZV-E10 II supports 1.3x (1), 1.5x (2), 1.8x (3), 2.0x (4).
    #    On ZV-E10 II, r5 is numerator and r4 is denominator (`r1 * r5 / r4`).
    #    In stock code 2 (1.5x, panel_aspect == 2 @ 0x1e0bec) shared 0x1e0bf8 with code 4 (2.0x).
    #    We put a 20-byte cave at 0x00bc3410 so code 2 aspect 2 uses 4/9 while 0x1e0bf8 holds 1/3 for 2.0x.
    hd_cave_addr = HDMI32_CAVE_WINDOW[0]
    hd_cave_syms = {
        "ret_15_fallback": 0x1E0BF2 + 1,
        "ret_c1a": 0x1E0C1A + 1,
        "ret_c7a": 0x1E0C7A + 1,
    }
    hd_cave_asm = """
.syntax unified
.thumb
.text
.global hd15_aspect2_stub
.thumb_func
hd15_aspect2_stub:
    beq 1f
    cmp r0, #5
    bne 2f
    b.w ret_15_fallback
2:
    b.w ret_c7a
1:
    movs r5, #4
    movs r4, #9
    b.w ret_c1a
.balign 4
"""
    hd_cave, hd_syms = assemble_thumb2(zig_cc, hd_cave_asm, hd_cave_addr, hd_cave_syms)
    assert len(hd_cave) % 4 == 0 and hd_cave_addr + len(hd_cave) <= HDMI32_CAVE_WINDOW[1]
    assert rd(HDMI32_PRE_GUARD, 16 + len(hd_cave) + 16) == b"\x00" * (16 + len(hd_cave) + 16)
    assert_disasm_full(hd_cave, hd_cave_addr)

    #    1.3x (code 1): 0x1e0b70..0x1e0b74 (45/104 -> 20/39) and 0x1e0c80..0x1e0c84 (45/104 -> 20/39)
    stock_hd13a = rd(0x1E0B70, 4)
    assert_disasm_full(stock_hd13a, 0x1E0B70, ["movs r5, #0x2d", "movs r4, #0x68"])
    new_hd13a = bytes.fromhex("14252724")
    assert_disasm_full(new_hd13a, 0x1E0B70, ["movs r5, #0x14", "movs r4, #0x27"])

    stock_hd13b = rd(0x1E0C80, 4)
    assert_disasm_full(stock_hd13b, 0x1E0C80, ["movs r5, #0x2d", "movs r4, #0x68"])
    new_hd13b = bytes.fromhex("14252724")
    assert_disasm_full(new_hd13b, 0x1E0C80, ["movs r5, #0x14", "movs r4, #0x27"])

    #    1.5x (code 2): 0x1e0b8c..0x1e0b94 (3/8 -> 4/9; keep 0x1e0b8c `bhi` and 0x1e0b92 `tbb` prefix `dfe8`)
    stock_hd15a = rd(0x1E0B8C, 8)
    assert_disasm_full(stock_hd15a[:-2], 0x1E0B8C, ["bhi #0x1e0bdc", "movs r5, #3", "movs r4, #8"])
    assert_disasm_full(rd(0x1E0B92, 4), 0x1E0B92, ["tbb [pc, r0]"])
    new_hd15a = stock_hd15a[:2] + bytes.fromhex("04250924") + stock_hd15a[6:8]
    assert_disasm_full(new_hd15a[:-2], 0x1E0B8C, ["bhi #0x1e0bdc", "movs r5, #4", "movs r4, #9"])

    #    1.5x aspect == 2 branch @ 0x1e0bec..0x1e0bf0 (4B aligned `beq #0x1e0bf8; cmp r0, #5` -> `b.w hd15_aspect2_stub`)
    stock_hd15b = rd(0x1E0BEC, 4)
    assert_disasm_full(stock_hd15b, 0x1E0BEC, ["beq #0x1e0bf8", "cmp r0, #5"])
    new_hd15b = encode_thumb2_b_w(0x1E0BEC, hd_syms["hd15_aspect2_stub"] & ~1)
    assert_disasm_full(new_hd15b, 0x1E0BEC, [f"b.w #{hd_syms['hd15_aspect2_stub'] & ~1:#x}"])

    #    1.8x (code 3): 0x1e0bac..0x1e0bb0 (5/16 -> 10/27) and 0x1e0c84..0x1e0c8c (5/16 -> 10/27; keep `b #0x1e0c1a`)
    stock_hd18a = rd(0x1E0BAC, 4)
    assert_disasm_full(stock_hd18a, 0x1E0BAC, ["movs r5, #5", "movs r4, #0x10"])
    new_hd18a = bytes.fromhex("0a251b24")
    assert_disasm_full(new_hd18a, 0x1E0BAC, ["movs r5, #0xa", "movs r4, #0x1b"])

    stock_hd18b = rd(0x1E0C84, 8)
    assert_disasm_full(stock_hd18b, 0x1E0C84, ["b #0x1e0c1a", "movs r5, #5", "movs r4, #0x10", "b #0x1e0c1a"])
    new_hd18b = stock_hd18b[:2] + bytes.fromhex("0a251b24") + stock_hd18b[6:8]
    assert_disasm_full(new_hd18b, 0x1E0C84, ["b #0x1e0c1a", "movs r5, #0xa", "movs r4, #0x1b", "b #0x1e0c1a"])

    #    2.0x (code 4): 0x1e0bf8..0x1e0bfc (3/8 -> 1/3 for uncropped 3:2 x 2.0x = 3:1 whole frame)
    stock_hd20 = rd(0x1E0BF8, 4)
    assert_disasm_full(stock_hd20, 0x1E0BF8, ["movs r5, #3", "movs r4, #8"])
    new_hd20 = bytes.fromhex("01250324")
    assert_disasm_full(new_hd20, 0x1E0BF8, ["movs r5, #1", "movs r4, #3"])

    # 3. Disable 2.0x 4:3 centre crop cleanly on HDMI path (0x68e0d8 % 4 == 0, r6 == 1 HDMI):
    stock_crop = rd(0x68E0D8, 4)
    assert_disasm_full(rd(0x68E0D4, 4), 0x68E0D4, ["cmp r6, #1", "bne #0x68e10c"])
    assert_disasm_full(stock_crop, 0x68E0D8, ["cmp r0, #4", "bne #0x68e1d8"])
    new_crop = stock_crop[:2] + encode_thumb_b(0x68E0DA, 0x68E1D8)
    assert_disasm_full(new_crop, 0x68E0D8, ["cmp r0, #4", "b #0x68e1d8"])

    # Ordered sites: cave first (before 0x1e0bec), then 0x1e0bec (redirects 1.5x aspect 2 off 0x1e0bf8 BEFORE 0x1e0bf8 changes!),
    # then 1.3x/1.5x/1.8x/2.0x ratio words, crop bypass, and picture_ratio (with 0x1e07b4 last).
    sites = [
        {
            "ram_address": hex(hd_cave_addr + off),
            "old": "00000000",
            "new": hd_cave[off : off + 4].hex(),
            "note": f"hdmi_desqueeze_ratio 1.5x aspect==2 cave word +{off:#x}",
        }
        for off in range(0, len(hd_cave), 4)
    ]
    for base, stock_b, new_b, label in (
        (0x1E0BEC, stock_hd15b, new_hd15b, "hdmi_desqueeze_ratio 1.5x aspect==2 redirect to 4/9 cave"),
        (0x1E0BF8, stock_hd20, new_hd20, "hdmi_desqueeze_ratio 2.0x (code 4): 3/8 -> 1/3 (3:1 whole frame)"),
        (0x1E0B90, stock_hd15a[4:8], new_hd15a[4:8], "hdmi_desqueeze_ratio 1.5x (code 2): den 8 -> 9"),
        (0x1E0B8C, stock_hd15a[0:4], new_hd15a[0:4], "hdmi_desqueeze_ratio 1.5x (code 2): num 3 -> 4"),
        (0x1E0B70, stock_hd13a, new_hd13a, "hdmi_desqueeze_ratio 1.3x (code 1): 45/104 -> 20/39"),
        (0x1E0C80, stock_hd13b, new_hd13b, "hdmi_desqueeze_ratio 1.3x alt path: 45/104 -> 20/39"),
        (0x1E0BAC, stock_hd18a, new_hd18a, "hdmi_desqueeze_ratio 1.8x (code 3): 5/16 -> 10/27"),
        (0x1E0C88, stock_hd18b[4:8], new_hd18b[4:8], "hdmi_desqueeze_ratio 1.8x alt path: den 16 -> 27 (shrink before num->10)"),
        (0x1E0C84, stock_hd18b[0:4], new_hd18b[0:4], "hdmi_desqueeze_ratio 1.8x alt path: num 5 -> 10"),
        (0x68E0D8, stock_crop, new_crop, "desqueeze 2.0x 4:3 HDMI centre crop disabled (0x68e0da bne->b)"),
    ):
        sites.append({
            "ram_address": hex(base),
            "old": stock_b.hex(),
            "new": new_b.hex(),
            "note": f"{label} @ {base:#x}",
        })
    for a, old_b, new_b, label in pict_entries:
        sites.append({
            "ram_address": hex(a),
            "old": old_b.hex(),
            "new": new_b.hex(),
            "note": f"{label} @ {a:#x} (4B aligned)",
        })

    guard_specs = [
        (HDMI32_PRE_GUARD, 16, "zero guard immediately before hdmi32 cave"),
        (hd_cave_addr + len(hd_cave), 16, "zero guard immediately after hdmi32 cave"),
        (0x1E079C, 16, "picture_ratio rounding before 0x1e07ac"),
        (0x1E07C4, 16, "picture_ratio panel aspect 16:9/3:2 after 0x1e07c0"),
        (0x1E0B60, 16, "hdmi_desqueeze_ratio 1.3x dispatch before 0x1e0b70"),
        (0x1E0B74, 16, "hdmi_desqueeze_ratio 1.3x tbb table + 1.5x lookup before 0x1e0b8c"),
        (0x1E0BDC, 16, "hdmi_desqueeze_ratio 1.5x fallback check before 0x1e0bec"),
        (0x1E0BFC, 16, "hdmi_desqueeze_ratio 1.8x fallback check after 0x1e0bf8"),
        (0x1E0C70, 16, "hdmi_desqueeze_ratio epilogue before 0x1e0c80"),
        (0x68E0C8, 16, "desqueeze 2.0x crop HDMI check immediately before 0x68e0d8"),
        (0x68E0DC, 12, "desqueeze 2.0x crop body immediately after 0x68e0d8"),
    ]
    guards = [{"ram_address": hex(a), "bytes": rd(a, n).hex(), "note": note} for a, n, note in guard_specs]

    return {
        "schema_version": 1,
        "design": "hdmi32_zve10m2_v1",
        "build": "zve10m2_102",
        "kind": "ram_words",
        "camera": "ZV-E10 II (ZV-E10M2), firmware 1.02",
        "title": "Clean 3:2 pillarboxed HDMI (1620x1080 / 3240x2160) & uncropped 3:2 anamorphic HDMI de-squeeze (volatile cpapp RAM)",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10 II (1.02); volatile RAM only",
        "target_binary": "cpapp-b.bin",
        "artifact_sha256": CP_SHA256,
        "generated_by": "windows/tools/modding/zve10m2/gen_zve10m2_hdmi32.py",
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
            "hdmi32_pro_zve10m2_v1",
            "desqueeze_af_zve10m2_v1",
        ],
        "summary": {
            "sites": len(sites),
            "bytes": len(sites) * 4,
            "guards": len(guards),
            "cave_range": [hex(hd_cave_addr), hex(hd_cave_addr + len(hd_cave))],
            "cave_bytes": len(hd_cave),
            "all_words_4byte_aligned": True,
            "zero_torn_thumb2_halfwords": True,
        },
        "sites": sites,
        "guards": guards,
    }


def build_hdmi32_pro_zve10m2_v1(img: bytes, zig_cc):
    """Build 4B-aligned cave + hooks for hdmi32_pro_zve10m2_v1 (Cinema OSD on HDMI)."""
    rd = lambda a, n: img[a - CP_BASE : a - CP_BASE + n]
    cave_addr = PRO_CAVE_WINDOW[0]
    drv_lo = DRV_GLOBAL & 0xFFFF
    drv_hi = (DRV_GLOBAL >> 16) & 0xFFFF

    syms_in = {
        "fn_is_dsq": 0x6A1488 + 1,
        "ret_vdf_dsq": 0x1E09F2 + 1,
        "ret_vdf_stock": 0x1E0958 + 1,
        "ret_vdf_end": 0x1E0A18 + 1,
    }
    asm = f"""
.syntax unified
.thumb
.fpu vfpv3-d16
.text

/* pillarbox_rect_3x2(u16 *rect = r0): enforce 3:2 aspect inside rect {{x, y, w, h}} without upscaling */
.global pillarbox_rect_3x2
.thumb_func
pillarbox_rect_3x2:
    ldrh r1, [r0, #4]
    ldrh r2, [r0, #6]
    cbz r1, 9f
    cbz r2, 9f
    lsls r3, r1, #1
    add.w ip, r2, r2, lsl #1
    cmp r3, ip
    beq 9f
    bhi 1f
    movw ip, #0xaaab
    movt ip, #0xaaaa
    umull ip, r3, r3, ip
    lsrs r3, r3, #1
    bic r3, r3, #1
    subs.w ip, r2, r3
    ldrh r2, [r0, #2]
    add.w r2, r2, ip, lsr #1
    bic r2, r2, #1
    strh r2, [r0, #2]
    strh r3, [r0, #6]
9:
    bx lr
1:
    lsrs.w r3, ip, #1
    bic r3, r3, #3
    subs.w ip, r1, r3
    ldrh r1, [r0]
    add.w r1, r1, ip, lsr #1
    bic r1, r1, #1
    strh r1, [r0]
    strh r3, [r0, #4]
    bx lr

/* should_apply_3x2() -> r0 in {{0, 1}}: checks *(u8*)0x1e07b2 == 0x03 (hdmi32_zve10m2_v1; stock 0x04), else open-gate drive mode */
.global should_apply_3x2
.thumb_func
should_apply_3x2:
    movw r0, #0x07b2
    movt r0, #0x001e
    ldrb r0, [r0]
    cmp r0, #3
    beq 2f
    movw r0, #{drv_lo:#x}
    movt r0, #{drv_hi:#x}
    ldrh r0, [r0]
    ubfx r0, r0, #0, #13
    cmp.w r0, #0x830
    beq 2f
    bic r0, r0, #0x50
    cmp.w r0, #0x880
    beq 2f
    movs r0, #0
    bx lr
2:
    movs r0, #1
    bx lr

/* Hook 1 @ 0x1e0954 (cmp r0, #0; bne #0x1e0a18, r0 == *(u16*)(orig_sp + 0x40)): HDMI VDF OSD rect at orig_sp + 0x48; fp = this */
.global h1_vdf_osd
.thumb_func
h1_vdf_osd:
    push {{r0, r1, r2, r3, lr}}
    cbnz r0, 2f
    bl should_apply_3x2
    cbz r0, 3f
    mov r0, fp
    bl fn_is_dsq
    cmp r0, #1
    beq 1f
    add r0, sp, #0x5c
    bl pillarbox_rect_3x2
2:
    pop.w {{r0, r1, r2, r3, lr}}
    b.w ret_vdf_end
1:
    pop.w {{r0, r1, r2, r3, lr}}
    b.w ret_vdf_dsq
3:
    pop.w {{r0, r1, r2, r3, lr}}
    b.w ret_vdf_stock

/* Hook 2 @ 0x68c1d8 (mov r0, r4; blx r2): chunk 0x17 HDMI OSD rect preservation; [orig_sp + 0x20] = panel_aspect */
.global h2_chunk17_osd
.thumb_func
h2_chunk17_osd:
    push {{r1, r2, r3, lr}}
    ldr r0, [sp, #0x30]
    cmp r0, #2
    bne 1f
    bl should_apply_3x2
    cbz r0, 1f
    mov r0, r4
    bl fn_is_dsq
    cmp r0, #1
    beq 1f
    ldr r0, [sp]
    bl pillarbox_rect_3x2
1:
    pop {{r1, r2, r3, lr}}
    mov r0, r4
    bx r2
.balign 4
"""
    cave, syms = assemble_thumb2(zig_cc, asm, cave_addr, syms_in)
    assert len(cave) % 4 == 0
    assert cave_addr + len(cave) <= PRO_CAVE_WINDOW[1], f"cave overflow: {cave_addr + len(cave):#x} > {PRO_CAVE_WINDOW[1]:#x}"
    assert rd(PRO_PRE_GUARD, 16 + len(cave) + 16) == b"\x00" * (16 + len(cave) + 16), "cave region not dead zeros"
    assert_disasm_full(cave, cave_addr)

    old_h1 = rd(0x1E0954, 4)
    assert_disasm_full(old_h1, 0x1E0954, ["cmp r0, #0", "bne #0x1e0a18"])
    new_h1 = encode_thumb2_b_w(0x1E0954, syms["h1_vdf_osd"] & ~1)
    assert_disasm_full(new_h1, 0x1E0954, [f"b.w #{syms['h1_vdf_osd'] & ~1:#x}"])

    old_h2 = rd(0x68C1D8, 4)
    assert_disasm_full(old_h2, 0x68C1D8, ["mov r0, r4", "blx r2"])
    new_h2 = encode_thumb2_bl(0x68C1D8, syms["h2_chunk17_osd"] & ~1)
    assert_disasm_full(new_h2, 0x68C1D8, [f"bl #{syms['h2_chunk17_osd'] & ~1:#x}"])

    assert_disasm_full(rd(0x6A1488, 10), 0x6A1488, ["push {r4, r5, r7, lr}", "add r7, sp, #8", "sub sp, #8", "mov r5, r0", "ldr r0, [r5]"])
    assert_disasm_full(rd(0x1E09F2, 6), 0x1E09F2, ["mov r0, fp", "bl #0x6a1488"])
    assert_disasm_full(rd(0x1E0A18, 10), 0x1E0A18, ["ldr.w r0, [fp]", "movs r1, #1", "ldr.w r2, [r0, #0x4c4]"])

    sites = [
        {
            "ram_address": hex(cave_addr + off),
            "old": "00000000",
            "new": cave[off : off + 4].hex(),
            "note": f"hdmi32_pro_zve10m2_v1 cave word +{off:#x}",
        }
        for off in range(0, len(cave), 4)
    ]
    sites.append({"ram_address": "0x68c1d8", "old": old_h2.hex(), "new": new_h2.hex(), "note": "Hook 2 chunk 0x17: preserve 3:2 HDMI OSD rect when panel_aspect==2 & !dsq"})
    sites.append({"ram_address": "0x1e0954", "old": old_h1.hex(), "new": new_h1.hex(), "note": "Hook 1 VDF HDMI OSD: preserve 3:2 rect when !dsq, else allow de-squeeze"})

    guard_specs = [
        (PRO_PRE_GUARD, "zero guard immediately before pro cave"),
        (cave_addr + len(cave), "zero guard immediately after pro cave (disjoint from desqueeze_af & ddxbase)"),
        (0x1E0944, "VDF HDMI OSD cmp sb,#4 & ldrh [sp,#0x40] before 0x1e0954 hook"),
        (0x1E0958, "VDF HDMI OSD ratio lookup after 0x1e0954 hook"),
        (0x68C070, "chunk 0x17 panel_aspect store [sp, #0x20] + vtable+0x450"),
        (0x68C1C8, "chunk 0x17 osd even-align before 0x68c1d8 hook"),
        (0x68C1DC, "chunk 0x17 post-call register loads after 0x68c1d8 hook"),
        (0x6A1488, "is_desqueeze_enabled entry called by pro cave"),
    ]
    guards = [{"ram_address": hex(a), "bytes": rd(a, 16).hex(), "note": note} for a, note in guard_specs]

    return {
        "schema_version": 1,
        "design": "hdmi32_pro_zve10m2_v1",
        "build": "zve10m2_102",
        "kind": "ram_words",
        "camera": "ZV-E10 II (ZV-E10M2), firmware 1.02",
        "title": "HDMI Cinema OSD / VDF & chunk 0x17 3:2 OSD rect preservation (volatile cpapp RAM)",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10 II (1.02); volatile RAM only",
        "target_binary": "cpapp-b.bin",
        "artifact_sha256": CP_SHA256,
        "generated_by": "windows/tools/modding/zve10m2/gen_zve10m2_hdmi32.py",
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
            "desqueeze_af_zve10m2_v1",
        ],
        "summary": {
            "sites": len(sites),
            "bytes": len(sites) * 4,
            "guards": len(guards),
            "cave_range": [hex(cave_addr), hex(cave_addr + len(cave))],
            "cave_bytes": len(cave),
            "hook_1_vdf": "0x1e0954",
            "hook_2_chunk17": "0x68c1d8",
        },
        "sites": sites,
        "guards": guards,
    }


def write_expected_header(design: dict, out_path: Path):
    name = design["design"]
    sites = design["sites"]
    guards = design["guards"]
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
    seen_tail = {}
    for s in sites:
        a = int(s["ram_address"], 16)
        old_b = bytes.fromhex(s["old"])
        new_b = bytes.fromhex(s["new"])
        assert a % 4 == 0 and len(old_b) == 4 and len(new_b) == 4
        if a in seen_tail:
            assert old_b == seen_tail[a], f"broken chain at {a:#x}: expected old={seen_tail[a].hex()}, got {old_b.hex()}"
        seen_tail[a] = new_b
        lines.append(f"    {{ 0x{a:08x}U, {{ {hx(old_b)} }}, {{ {hx(new_b)} }} }}, /* {s['note']} */")
    lines += ["};", "", "static const struct ram_guard ram_guards[] = {"]
    for g in guards:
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
    for design in (build_hdmi32_zve10m2_v1(img, zig_cc), build_hdmi32_pro_zve10m2_v1(img, zig_cc)):
        out_json = DESIGNS_DIR / f"{design['design']}.json"
        out_h = HELPER_DIR / f"expected_words_{design['design']}.h"
        out_json.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
        write_expected_header(design, out_h)
        print(f"Wrote {out_json} ({design['summary']['sites']} sites, {design['summary']['guards']} guards) and {out_h}")


if __name__ == "__main__":
    main()
