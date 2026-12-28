#!/usr/bin/env python3
"""Self-contained offline Unicorn ARM64 verification for ogfilesi2560_zve10m2_v1 (SI19/SI20).

Verifies:
  1. Real libJit_zve10m2_SI19.so & SI20.so lifecycle on real av-cam.bin + libmpr.so:
     - guard tamper refusal (0 writes) on both av-cam.bin and libmpr.so
     - SI19 apply -> DONE (38 sites changed, 0 collateral bytes touched)
     - SI19 re-apply -> NOTHING TO DO (0 writes)
     - SI20 putback -> DONE (100% bit-for-bit stock restore)
     - Co-existence: L19 + SI19 both DONE, then SI20 + L20 -> 100% stock restore
  2. Real av-cam.bin code execution in Unicorn:
     - LEVEL_GET (0x2324b4..0x2324b8) reads [x8, #0xa7] -> 0x33 stock, 0x3c patched (all 6 profiles)
     - start_block AVC level store (0x22e818..0x22e820) -> 0x33 stock, 0x3c patched
  3. Real libmpr.so VPRF UUID check snippet (0x1fe6c8..0x1fe714) in Unicorn:
     - stock (#0xf790): (3840<<16)|2160 branches to 0x1fe734 (4K UUID); (3840<<16)|2560 falls through
     - patched (#0xf600): (3840<<16)|2560 branches to 0x1fe734 (4K UUID)

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc
from unicorn import arm64_const as A

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CT6 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
S3 = CT6 / "helper_zve10m2"
DESIGNS = REPO / "windows" / "tools" / "modding" / "designs"

AVCAM_SHA256 = "e5c82df3a5f4e43fd6f60b958589967bfada9fc7ab57e6a46f7fa9763cb6c766"
LIBMPR_SHA256 = "8adab656b6ee3e2cf308c9fa95c8a4509fc23dd23f5474912e9258a48efb8d8b"
AVCAM_PHYS = 0x401000000
LM_AT = 0x7F82D15000
SI_PROF_BASE = 0x3C4858
SI_PROF_STRIDE = 0x100


def _apply_design(blob: bytes, design: dict, binary: str) -> bytes:
    b = bytearray(blob)
    for p in design["patches"]:
        if p["binary"] == binary:
            off = int(p["file_off"], 16)
            new_b = bytes.fromhex(p["new"])
            b[off:off + len(new_b)] = new_b
    return bytes(b)


def _emu_mp(so_bytes: bytes, av_mem: bytes, lm_mem: bytes) -> tuple[str, int, int, bytes, bytes]:
    ELF_BASE = 0x28000000
    STACK_TOP = 0x290F0000
    STOP_ADDR = 0x2A000000
    AV_MAP_BASE = 0x30000000
    lspan = len(lm_mem)

    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    mu.mem_map(ELF_BASE, 0x40000)
    mu.mem_map(0x29000000, 0x100000)
    mu.mem_map(STOP_ADDR, 0x1000)
    mu.mem_write(STOP_ADDR, b"\xc0\x03\x5f\xd6")
    # Map libmpr.so PT_LOAD[0] at LM_AT
    mu.mem_map(LM_AT, lspan)
    mu.mem_write(LM_AT, lm_mem)

    # Load .so via temporary BytesIO-free path using elftools
    import io
    ef = ELFFile(io.BytesIO(so_bytes))
    for seg in ef.iter_segments():
        if seg["p_type"] == "PT_LOAD":
            mu.mem_write(ELF_BASE + seg["p_vaddr"], so_bytes[seg["p_offset"]:seg["p_offset"] + seg["p_filesz"]])
    rela = ef.get_section_by_name(".rela.dyn")
    if rela:
        for r in rela.iter_relocations():
            if r["r_info_type"] == 1027:
                mu.mem_write(ELF_BASE + r["r_offset"], struct.pack("<Q", ELF_BASE + r["r_addend"]))
    ia_sec = ef.get_section_by_name(".init_array")
    ia = mu.mem_read(ELF_BASE + ia_sec["sh_addr"], ia_sec["sh_size"])
    inits = [struct.unpack_from("<Q", ia, i)[0] for i in range(0, len(ia), 8) if struct.unpack_from("<Q", ia, i)[0]]

    maps_bytes = (
        b"00400000-00409000 r-xp 00000000 fc:8f 81970                              /usr/bin/im.elf\n"
        + b"%x-%x r-xp 00000000 fc:8f 55354                          /usr/lib/libmpr.so\n" % (LM_AT, LM_AT + lspan)
        + b"%x-%x ---p %08x fc:8f 55354                          /usr/lib/libmpr.so\n" % (LM_AT + lspan, LM_AT + lspan + 0x10000, lspan)
    )
    av_state = bytearray(av_mem)
    active_av_maps: list[tuple[int, int, int]] = []  # (va, av_off, length)
    fds: dict[int, tuple[str, int]] = {}
    nxt_fd = [10]
    out = bytearray()
    av_writes = [0]
    lm_pwrites = [0]

    def cstr(ptr: int) -> str:
        buf = bytearray()
        for i in range(256):
            b = bytes(mu.mem_read(ptr + i, 1))
            if b == b"\x00":
                break
            buf.extend(b)
        return buf.decode("utf-8", "replace")

    def sync_av_from_maps() -> None:
        for va, av_off, length in active_av_maps:
            cur = bytes(mu.mem_read(va, length))
            if cur != av_state[av_off:av_off + length]:
                av_writes[0] += 1
                av_state[av_off:av_off + length] = cur

    def on_intr(uc, intno, _):
        if intno != 2:
            uc.emu_stop()
            return
        nr = uc.reg_read(A.UC_ARM64_REG_X8)
        a0 = uc.reg_read(A.UC_ARM64_REG_X0)
        a1 = uc.reg_read(A.UC_ARM64_REG_X1)
        a2 = uc.reg_read(A.UC_ARM64_REG_X2)
        a3 = uc.reg_read(A.UC_ARM64_REG_X3)
        a4 = uc.reg_read(A.UC_ARM64_REG_X4)
        a5 = uc.reg_read(A.UC_ARM64_REG_X5)
        if nr == 56:  # openat
            fd = nxt_fd[0]
            nxt_fd[0] += 1
            fds[fd] = (cstr(a1), 0)
            uc.reg_write(A.UC_ARM64_REG_X0, fd)
        elif nr == 57:  # close
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr == 63:  # read
            path, pos = fds.get(a0, ("", 0))
            if path.endswith("/proc/self/maps"):
                chunk = maps_bytes[pos:pos + a2]
                fds[a0] = (path, pos + len(chunk))
                uc.mem_write(a1, chunk)
                uc.reg_write(A.UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr == 64:  # write
            out.extend(bytes(uc.mem_read(a1, a2)))
            uc.reg_write(A.UC_ARM64_REG_X0, a2)
        elif nr == 67:  # pread64 (/dev/mem kernel view)
            sync_av_from_maps()
            off = a3 - AVCAM_PHYS
            uc.mem_write(a1, bytes(av_state[off:off + a2]))
            uc.reg_write(A.UC_ARM64_REG_X0, a2)
        elif nr == 68:  # pwrite64 (/proc/self/mem -> libmpr.so)
            lm_pwrites[0] += 1
            data = bytes(uc.mem_read(a1, a2))
            uc.mem_write(a3, data)
            uc.reg_write(A.UC_ARM64_REG_X0, a2)
        elif nr == 222:  # mmap
            path, _ = fds.get(a4, ("", 0))
            if path.endswith("/dev/mem"):
                av_off = a5 - AVCAM_PHYS
                map_len = (a1 + 0xFFF) & ~0xFFF
                mu.mem_map(AV_MAP_BASE, map_len)
                mu.mem_write(AV_MAP_BASE, bytes(av_state[av_off:av_off + map_len]))
                active_av_maps.append((AV_MAP_BASE, av_off, map_len))
                uc.reg_write(A.UC_ARM64_REG_X0, AV_MAP_BASE)
            else:
                uc.reg_write(A.UC_ARM64_REG_X0, (-12) & 0xFFFFFFFFFFFFFFFF)
        elif nr == 215:  # munmap
            sync_av_from_maps()
            active_av_maps.clear()
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr in (82, 83, 135, 175):  # fsync, fdatasync, rt_sigprocmask, etc.
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        else:
            uc.reg_write(A.UC_ARM64_REG_X0, (-38) & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, on_intr)
    for init_va in inits:
        mu.reg_write(A.UC_ARM64_REG_SP, STACK_TOP)
        mu.reg_write(A.UC_ARM64_REG_X30, STOP_ADDR)
        mu.emu_start(init_va, STOP_ADDR, count=10_000_000)
    sync_av_from_maps()
    return out.decode("utf-8", "replace"), av_writes[0], lm_pwrites[0], bytes(av_state), bytes(mu.mem_read(LM_AT, lspan))


def _check_avcam_code(av_stock: bytes, av_patched: bytes) -> None:
    for label, av_img, want in (("stock", av_stock, 0x33), ("SI19", av_patched, 0x3C)):
        for i in range(6):
            prof_off = SI_PROF_BASE + i * SI_PROF_STRIDE
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x232000, 0x1000)
            mu.mem_write(0x232000, av_img[0x232000:0x233000])
            mu.mem_map(0x70000000, 0x1000)
            mu.mem_write(0x70000000, av_img[prof_off:prof_off + 0x100])
            mu.reg_write(A.UC_ARM64_REG_X8, 0x70000000)
            mu.emu_start(0x2324B4, 0x2324B8, count=4)
            got = mu.reg_read(A.UC_ARM64_REG_W8)
            assert got == want, f"LEVEL_GET {label} prof[{i}]: {got:#x} != {want:#x}"

            mu2 = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu2.mem_map(0x22E000, 0x1000)
            mu2.mem_write(0x22E000, av_img[0x22E000:0x22F000])
            mu2.mem_map(0x70000000, 0x2000)
            mu2.mem_write(0x70000000, av_img[prof_off:prof_off + 0x100])
            mu2.reg_write(A.UC_ARM64_REG_X10, 0x70000000)
            mu2.reg_write(A.UC_ARM64_REG_X22, 0x70001000)
            mu2.emu_start(0x22E818, 0x22E820, count=4)
            got2 = mu2.mem_read(0x70001024, 1)[0]
            assert got2 == want, f"start_block {label} prof[{i}]: {got2:#x} != {want:#x}"
    print("PASS  av-cam.bin LEVEL_GET (0x2324b4) and start_block (0x22e818): 0x33 stock -> 0x3c patched across all 6 profiles")


def _check_libmpr_vprf(lm_stock: bytes, lm_patched: bytes) -> None:
    def run_vprf(lm_img: bytes, dim_word: int) -> int:
        mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        mu.mem_map(0x1FE000, 0x1000)
        mu.mem_write(0x1FE000, lm_img[0x1FE000:0x1FF000])
        mu.mem_map(0x70000000, 0x2000)
        mu.mem_write(0x70000028, struct.pack("<I", dim_word))
        mu.reg_write(A.UC_ARM64_REG_X29, 0x70001000)
        mu.reg_write(A.UC_ARM64_REG_X3, 0x70000000)
        stopped_at = [0]

        def on_code(uc, addr, size, _):
            if addr in (0x1FE714, 0x1FE734):
                stopped_at[0] = addr
                uc.emu_stop()

        mu.hook_add(UC_HOOK_CODE, on_code)
        mu.emu_start(0x1FE6C8, 0x1FE740, count=64)
        return stopped_at[0]

    dim_2160 = (3840 << 16) | 2160
    dim_2560 = (3840 << 16) | 2560
    assert run_vprf(lm_stock, dim_2160) == 0x1FE734
    assert run_vprf(lm_stock, dim_2560) == 0x1FE714
    assert run_vprf(lm_patched, dim_2560) == 0x1FE734
    print("PASS  libmpr.so VPRF check (0x1fe6c8): stock accepts 3840x2160, patched accepts 3840x2560")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--avcam", type=Path, required=True)
    ap.add_argument("--libmpr", type=Path, required=True)
    args = ap.parse_args()

    av_raw = args.avcam.read_bytes()
    lm_raw = args.libmpr.read_bytes()
    assert hashlib.sha256(av_raw).hexdigest() == AVCAM_SHA256
    assert hashlib.sha256(lm_raw).hexdigest() == LIBMPR_SHA256

    av0 = bytes([0x5A]) * 0x1000 + av_raw[0x1000:]
    phoff, phentsize, phnum = struct.unpack_from("<Q", lm_raw, 0x20)[0], *struct.unpack_from("<HH", lm_raw, 0x36)
    span = next(
        struct.unpack_from("<IIQQQQQQ", lm_raw, phoff + k * phentsize)
        for k in range(phnum)
        if struct.unpack_from("<I", lm_raw, phoff + k * phentsize)[0] == 1
    )[5]
    lspan = (span + 0xFFF) & ~0xFFF
    lm0 = lm_raw[:span].ljust(lspan, b"\0")

    si_des = json.loads((DESIGNS / "ogfilesi2560_zve10m2_v1.json").read_text(encoding="utf8"))
    l19_des = json.loads((DESIGNS / "ogfile2560_hs_s_zve10m2_v2.json").read_text(encoding="utf8"))
    si19_so = (S3 / "libJit_zve10m2_SI19.so").read_bytes()
    si20_so = (S3 / "libJit_zve10m2_SI20.so").read_bytes()
    l19_so = (S3 / "libJit_zve10m2_L19.so").read_bytes()
    l20_so = (S3 / "libJit_zve10m2_L20.so").read_bytes()

    av_si = _apply_design(av0, si_des, "av-cam.bin")
    lm_si = _apply_design(lm0, si_des, "libmpr.so")

    # 1. Guard tamper refusals (0 writes)
    bad_av = bytearray(av0)
    bad_av[0x3ABF48] ^= 1
    t, avw, lmw, a, m = _emu_mp(si19_so, bytes(bad_av), lm0)
    assert avw == 0 and lmw == 0 and "nothing is written" in t and a == bytes(bad_av) and m == lm0

    bad_lm = bytearray(lm0)
    bad_lm[0x1FE6B8] ^= 1
    t, avw, lmw, a, m = _emu_mp(si19_so, av0, bytes(bad_lm))
    assert avw == 0 and lmw == 0 and "nothing is written" in t and a == av0 and m == bytes(bad_lm)
    print("PASS  SI19 guard tamper refusals (av-cam.bin and libmpr.so): 0 writes")

    # 2. SI19 apply -> DONE
    t, avw, lmw, a, m = _emu_mp(si19_so, av0, lm0)
    assert "DONE:" in t and avw > 0 and lmw == 2 and a == av_si and m == lm_si, (avw, lmw, t)
    print("PASS  SI19 apply: 38 sites written, 0 collateral bytes touched")

    # 3. SI19 idempotent -> NOTHING TO DO
    t, avw, lmw, a, m = _emu_mp(si19_so, a, m)
    assert "NOTHING TO DO" in t and avw == 0 and lmw == 0 and a == av_si and m == lm_si
    print("PASS  SI19 re-apply: NOTHING TO DO (0 writes)")

    # 4. SI20 putback -> DONE (bit-for-bit stock restore)
    t, avw, lmw, a, m = _emu_mp(si20_so, a, m)
    assert "DONE:" in t and avw > 0 and lmw == 2 and a == av0 and m == lm0
    print("PASS  SI20 putback: bit-for-bit stock restore")

    # 5. Co-existence with L19/L20
    av_l19 = _apply_design(av0, l19_des, "av-cam.bin")
    lm_l19 = _apply_design(lm0, l19_des, "libmpr.so")
    av_both = _apply_design(av_l19, si_des, "av-cam.bin")
    lm_both = _apply_design(lm_l19, si_des, "libmpr.so")
    t, _, _, a, m = _emu_mp(l19_so, av0, lm0)
    assert "DONE:" in t and a == av_l19 and m == lm_l19
    t, _, _, a, m = _emu_mp(si19_so, a, m)
    assert "DONE:" in t and a == av_both and m == lm_both
    t, _, _, a, m = _emu_mp(si20_so, a, m)
    assert "DONE:" in t and a == av_l19 and m == lm_l19
    t, _, _, a, m = _emu_mp(l20_so, a, m)
    assert "DONE:" in t and a == av0 and m == lm0
    print("PASS  Co-existence L19 -> SI19 -> SI20 -> L20: both apply cleanly and restore 100% stock")

    # 6. Real av-cam.bin and libmpr.so code verification
    _check_avcam_code(av_raw, _apply_design(av_raw, si_des, "av-cam.bin"))
    _check_libmpr_vprf(lm_raw, _apply_design(lm_raw, si_des, "libmpr.so"))
    print("ALL PASS ogfilesi2560_zve10m2_v1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
