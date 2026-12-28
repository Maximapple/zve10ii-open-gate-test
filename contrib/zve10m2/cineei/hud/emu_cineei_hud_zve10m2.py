#!/usr/bin/env python3
"""Offline Unicorn ARM64 verification for cineei_hud_zve10m2_v1 (H36/H37/H38).

Verifies both:
  1. Compiled libJit_zve10m2_cineei_hud_{36,37,38}.so lifecycle against real appFw.so
     (check READY, guard-tamper refusal with 0 writes, apply DONE, check APPLIED,
     idempotent NOTHING TO DO, putback DONE bit-for-bit stock restore).
  2. Real translator_mp_iso_sensitivity::translate (0x2298848..0x229889c) execution
     for (log_shooting, log_movie) in (0,1), (1,1), (2,1), (3,1), (2,0), (3,0):
     stock sets hide_flag_50 = 1 for (2,1) and (3,1); patched sets 0 for all cases.

OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM64, UC_HOOK_INTR, UC_MODE_ARM, Uc
from unicorn import arm64_const as A

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
S3 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check" / "helper_zve10m2"
DESIGN_PATH = HERE / "cineei_hud_zve10m2_v1.json"

APPFW_SHA256 = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
SEG1_VA_START = 0x046484B8
SEG1_DELTA = 0x10000
FUNC_START = 0x02298848
FUNC_STOP = 0x0229889C


def _build_pages(raw: bytes, design: dict) -> dict[int, bytearray]:
    pages: dict[int, bytearray] = {}
    addrs = [(int(g["file_off"], 16), g["len"]) for g in design["guards"]]
    addrs += [(int(p["file_off"], 16), p["len"]) for p in design["patches"]]
    for off, ln in addrs:
        for i in range(ln):
            pg = (off + i) & ~0xFFF
            if pg not in pages:
                pages[pg] = bytearray(raw[pg:pg + 0x1000].ljust(0x1000, b"\x00"))
    return pages


def _read_pages(pages: dict[int, bytearray], off: int, n: int) -> bytes:
    return bytes(pages[(off + i) & ~0xFFF][(off + i) & 0xFFF] for i in range(n))


def _emulate_so(so_path: Path, pages: dict[int, bytearray]) -> tuple[str, int]:
    AP_BASE = 0x10000000
    SEG0_END = AP_BASE + 0x046374C8
    SEG1_BEG = AP_BASE + SEG1_VA_START
    SEG1_END = AP_BASE + 0x0B7B9BA0
    ELF_BASE = 0x28000000
    STACK_TOP = 0x290F0000
    STOP_ADDR = 0x2A000000

    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    mu.mem_map(ELF_BASE, 0x40000)
    mu.mem_map(0x29000000, 0x100000)
    mu.mem_map(STOP_ADDR, 0x1000)
    mu.mem_write(STOP_ADDR, b"\xc0\x03\x5f\xd6")

    raw = so_path.read_bytes()
    with so_path.open("rb") as f:
        ef = ELFFile(f)
        for seg in ef.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                mu.mem_write(ELF_BASE + seg["p_vaddr"], raw[seg["p_offset"]:seg["p_offset"] + seg["p_filesz"]])
        rela = ef.get_section_by_name(".rela.dyn")
        if rela:
            for r in rela.iter_relocations():
                if r["r_info_type"] == 1027:
                    mu.mem_write(ELF_BASE + r["r_offset"], struct.pack("<Q", ELF_BASE + r["r_addend"]))
        ia_sec = ef.get_section_by_name(".init_array")
        ia = mu.mem_read(ELF_BASE + ia_sec["sh_addr"], ia_sec["sh_size"])
        inits = [struct.unpack_from("<Q", ia, i)[0] for i in range(0, len(ia), 8) if struct.unpack_from("<Q", ia, i)[0]]

    maps_bytes = (
        f"{AP_BASE:x}-{SEG0_END:x} r-xp 00000000 00:00 1 /usr/lib/appFw.so\n"
        f"{SEG1_BEG:x}-{SEG1_END:x} rw-p 046384b8 00:00 1 /usr/lib/appFw.so\n"
    ).encode("ascii")
    fds: dict[int, tuple[str, int]] = {}
    nxt = [10]
    out = bytearray()
    pwrites = [0]

    def cstr(ptr: int) -> str:
        buf = bytearray()
        for i in range(256):
            b = bytes(mu.mem_read(ptr + i, 1))
            if b == b"\x00":
                break
            buf.extend(b)
        return buf.decode("utf-8", "replace")

    def on_intr(uc, intno, _):
        if intno != 2:
            uc.emu_stop()
            return
        nr = uc.reg_read(A.UC_ARM64_REG_X8)
        a0 = uc.reg_read(A.UC_ARM64_REG_X0)
        a1 = uc.reg_read(A.UC_ARM64_REG_X1)
        a2 = uc.reg_read(A.UC_ARM64_REG_X2)
        a3 = uc.reg_read(A.UC_ARM64_REG_X3)
        if nr == 56:
            fd = nxt[0]
            nxt[0] += 1
            fds[fd] = (cstr(a1), 0)
            uc.reg_write(A.UC_ARM64_REG_X0, fd)
        elif nr == 57:
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr == 63:
            path, pos = fds.get(a0, ("", 0))
            if path.endswith("/proc/self/maps"):
                chunk = maps_bytes[pos:pos + a2]
                fds[a0] = (path, pos + len(chunk))
                uc.mem_write(a1, chunk)
                uc.reg_write(A.UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr == 64:
            out.extend(bytes(uc.mem_read(a1, a2)))
            uc.reg_write(A.UC_ARM64_REG_X0, a2)
        elif nr == 67:
            off = a3 - AP_BASE
            foff = off if off < SEG1_VA_START else off - SEG1_DELTA
            uc.mem_write(a1, _read_pages(pages, foff, a2))
            uc.reg_write(A.UC_ARM64_REG_X0, a2)
        elif nr == 68:
            pwrites[0] += 1
            off = a3 - AP_BASE
            foff = off if off < SEG1_VA_START else off - SEG1_DELTA
            data = bytes(uc.mem_read(a1, a2))
            for i, b in enumerate(data):
                pages[(foff + i) & ~0xFFF][(foff + i) & 0xFFF] = b
            uc.reg_write(A.UC_ARM64_REG_X0, a2)
        elif nr == 175:
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        else:
            uc.reg_write(A.UC_ARM64_REG_X0, (-38) & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, on_intr)
    for init_va in inits:
        mu.reg_write(A.UC_ARM64_REG_SP, STACK_TOP)
        mu.reg_write(A.UC_ARM64_REG_X30, STOP_ADDR)
        mu.emu_start(init_va, STOP_ADDR, count=2_000_000)
    return out.decode("utf-8", "replace"), pwrites[0]


def _run_translate_hide_flag(raw: bytes, site_bytes: bytes, log_shooting: int, log_movie: int) -> int:
    """Execute the real slice of translator_mp_iso_sensitivity::translate from 0x2298868..0x229889c."""
    # Start right after prologue/frame setup where x3 = settings obj and x20 = out obj.
    # Inspect the exact bytes starting at 0x2298868 using real appFw.so.
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    lo = FUNC_START & ~0xFFF
    mu.mem_map(lo, 0x2000)
    code = bytearray(raw[lo:lo + 0x2000])
    site_off = 0x0229888C - lo
    code[site_off:site_off + 4] = site_bytes
    mu.mem_write(lo, bytes(code))

    data = 0x70000000
    mu.mem_map(data, 0x4000)
    x3 = data + 0x1000
    x20 = data + 0x2000
    # Pre-fill hide_flag_50 with 0xAA to prove it is actively written by strb at 0x2298898
    mu.mem_write(x20 + 0x50, b"\xaa")
    mu.mem_write(x3 + 0x388, struct.pack("<I", log_shooting))
    mu.mem_write(x3 + 0x3D0, struct.pack("<I", log_movie))
    mu.reg_write(A.UC_ARM64_REG_SP, data + 0x3800)
    mu.reg_write(A.UC_ARM64_REG_X1, x20)
    mu.reg_write(A.UC_ARM64_REG_X3, x3)
    mu.emu_start(FUNC_START, FUNC_STOP, count=64)
    return mu.mem_read(x20 + 0x50, 1)[0]


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} /path/to/zve10m2_102/appFw.so")
    raw = Path(sys.argv[1]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == APPFW_SHA256, "appFw.so SHA-256 mismatch"
    design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))

    so36 = S3 / "libJit_zve10m2_cineei_hud_36.so"
    so37 = S3 / "libJit_zve10m2_cineei_hud_37.so"
    so38 = S3 / "libJit_zve10m2_cineei_hud_38.so"

    pages = _build_pages(raw, design)
    stock_snap = {k: bytes(v) for k, v in pages.items()}

    # 1. Check READY (0 writes)
    txt, pw = _emulate_so(so36, pages)
    assert pw == 0 and "== level 36 verdict: READY:" in txt, (pw, txt)

    # 2. Tampered guard refuses (0 writes)
    bad = _build_pages(raw, design)
    g_off = int(design["guards"][1]["file_off"], 16)
    bad[g_off & ~0xFFF][g_off & 0xFFF] ^= 0xFF
    txt, pw = _emulate_so(so37, bad)
    assert pw == 0 and "!! refused:" in txt, (pw, txt)

    # 3. Apply DONE
    txt, pw = _emulate_so(so37, pages)
    assert pw > 0 and "DONE: every site holds the target bytes (apply)" in txt, (pw, txt)
    p = design["patches"][0]
    assert _read_pages(pages, int(p["file_off"], 16), 4).hex() == p["new"]

    # 4. Check APPLIED (0 writes)
    txt, pw = _emulate_so(so36, pages)
    assert pw == 0 and "== level 36 verdict: APPLIED:" in txt, (pw, txt)

    # 5. Idempotent apply NOTHING TO DO (0 writes)
    txt, pw = _emulate_so(so37, pages)
    assert pw == 0 and "NOTHING TO DO:" in txt, (pw, txt)

    # 6. Putback DONE (bit-for-bit stock restore)
    txt, pw = _emulate_so(so38, pages)
    assert pw > 0 and "DONE: every site holds the target bytes (put back)" in txt, (pw, txt)
    for k, v in stock_snap.items():
        assert bytes(pages[k]) == v

    # 7. Real translator_mp_iso_sensitivity::translate execution (stock vs patched)
    old_b = bytes.fromhex(p["old"])
    new_b = bytes.fromhex(p["new"])
    cases = [
        (0, 1, 0),
        (1, 1, 0),
        (2, 1, 1),
        (3, 1, 1),
        (2, 0, 0),
        (3, 0, 0),
    ]
    for log_s, log_m, want_stock in cases:
        got_stock = _run_translate_hide_flag(raw, old_b, log_s, log_m)
        got_patch = _run_translate_hide_flag(raw, new_b, log_s, log_m)
        assert got_stock == want_stock, f"stock ({log_s},{log_m}): {got_stock} != {want_stock}"
        assert got_patch == 0, f"patch ({log_s},{log_m}): {got_patch} != 0"
        print(f"translate(log={log_s}, movie={log_m}): stock hide_50={got_stock} -> patched hide_50={got_patch}")

    print("ALL PASS cineei_hud_zve10m2_v1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
