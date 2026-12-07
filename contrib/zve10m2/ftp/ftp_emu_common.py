"""Shared AArch64 Unicorn ELF loader and kernel/proc emulator for ZV-E10 II 1.02 FTP v2 tests.

Supports readcheck.c levels 19/20 (MP_LD + MP_LD_BSS + /dev/mem av-cam.bin mapping)
and levels 36/37/38 (pb_s0 / /proc/self/mem).
"""
from __future__ import annotations

import os
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc
from unicorn.arm64_const import *

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
AVCAM_SHA = "e5c82df3a5f4e43fd6f60b958589967bfada9fc7ab57e6a46f7fa9763cb6c766"
AVCAM_PHYS = 0x401000000

BASE = 0x7F60000000
LIB_BASE = 0x7F90000000
DEVMEM_BASE = 0x7F80000000
STACK_TOP = 0x7FA0000000
STOP_LR = 0x7F9FF0000

RELRO_LO = 0x046484B8
DATA_END = 0x059581D0
BSS_VA = 0x05959000
BSS_END = 0x0B7BA000
FOFF = 0x10000

NR_UNLINKAT = 35
NR_OPENAT = 56
NR_CLOSE = 57
NR_READ = 63
NR_WRITE = 64
NR_PREAD64 = 67
NR_PWRITE64 = 68
NR_PRCTL = 167
NR_GETEUID = 175
NR_MUNMAP = 215
NR_MMAP = 222

O_RDONLY = 0
O_CREAT = 0x40
O_EXCL = 0x80
RESULT_PATH = "/tmp_wbshd/readcheck_result.txt"
MAPS_PATH = "/proc/self/maps"
MEM_PATH = "/proc/self/mem"
DEVMEM_PATH = "/dev/mem"

REPO = Path(__file__).resolve().parents[3]
HELPER_ZVE10M2 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check" / "helper_zve10m2"


def default_fw_dir() -> Path:
    d = os.environ.get("ZVE10II_FW_DIR")
    if not d:
        raise RuntimeError("ZVE10II_FW_DIR env var must point to extracted ZV-E10 II 1.02 dev dir")
    return Path(d)


def default_maps(base: int = BASE) -> str:
    return (
        f"{base:x}-{base + 0x04638000:x} r-xp 00000000 00:00 0 /lib/appFw.so\n"
        f"{base + 0x04648000:x}-{base + BSS_VA:x} rw-p 04638000 00:00 0 /lib/appFw.so\n"
        f"{base + BSS_VA:x}-{base + BSS_END:x} rw-p 00000000 00:00 0\n"
    )


_RELOC_CACHE: dict[tuple[int, int], bytes] = {}


def _relocated_pt1(appfw_raw: bytes, base: int) -> bytes:
    key = (id(appfw_raw), base)
    if key in _RELOC_CACHE:
        return _RELOC_CACHE[key]
    pt1 = bytearray(appfw_raw[0x046384B8:0x046384B8 + 0x0130FD18])
    for off in range(0x0000ED18, 0x0160A358, 24):
        r_off, r_info, r_add = struct.unpack_from("<QQq", appfw_raw, off)
        if (r_info & 0xFFFFFFFF) == 1027 and RELRO_LO <= r_off < DATA_END:
            struct.pack_into("<Q", pt1, r_off - RELRO_LO, base + r_add)
    res = bytes(pt1)
    _RELOC_CACHE[key] = res
    return res


def make_camera_uc(appfw_raw: bytes, avcam_raw: bytes | None = None, *, base: int = BASE, relocate: bool = False) -> Uc:
    """Create a Unicorn instance with ZV-E10 II 1.02 appFw.so and optional av-cam.bin."""
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.mem_map(base, 0x0B7C0000)
    uc.mem_map(LIB_BASE, 0x100000)
    uc.mem_map(DEVMEM_BASE, 0x80000)
    uc.mem_map(STACK_TOP - 0x40000, 0x40000)
    uc.mem_map(STOP_LR, 0x1000)
    uc.mem_write(STOP_LR, b"\x00\x00\x20\xd4")

    # PT_LOAD[0] and PT_LOAD[1]
    uc.mem_write(base, appfw_raw[0:0x046374C8])
    pt1 = _relocated_pt1(appfw_raw, base) if relocate else appfw_raw[0x046384B8:0x046384B8 + 0x0130FD18]
    uc.mem_write(base + RELRO_LO, pt1)

    if avcam_raw is not None:
        uc.mem_write(DEVMEM_BASE, avcam_raw[0x3A6000:0x3A9000])
    return uc


def run_elf_ctor(
    uc: Uc,
    so_path: Path,
    appfw_raw: bytes,
    avcam_raw: bytes | None = None,
    *,
    base: int = BASE,
    override_maps: str | None = None,
    fail_writes: set[int] = (),
    unseen_writes: set[int] = (),
    mem_open_fail: bool = False,
    devmem_open_fail: bool = False,
    preexisting_result: bytes | None = None,
):
    """Load `so_path` into LIB_BASE and execute its DT_INIT_ARRAY against `uc`."""
    raw = so_path.read_bytes()
    uc.ctl_remove_cache(LIB_BASE, LIB_BASE + 0x100000)
    uc.mem_write(LIB_BASE, b"\x00" * 0x100000)
    with so_path.open("rb") as f:
        elf = ELFFile(f)
        for seg in elf.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                va = LIB_BASE + seg["p_vaddr"]
                fo = seg["p_offset"]
                fs = seg["p_filesz"]
                if fs:
                    uc.mem_write(va, raw[fo:fo + fs])
        rela = elf.get_section_by_name(".rela.dyn")
        if rela is not None:
            for r in rela.iter_relocations():
                if r["r_info_type"] == 1027:
                    uc.mem_write(LIB_BASE + r["r_offset"], struct.pack("<Q", LIB_BASE + r["r_addend"]))
        init_arr = elf.get_section_by_name(".init_array")
        ctors = []
        for off in range(0, init_arr.header["sh_size"], 8):
            ptr = struct.unpack("<Q", uc.mem_read(LIB_BASE + init_arr.header["sh_addr"] + off, 8))[0]
            if ptr:
                ctors.append(ptr)

    maps_bytes = (override_maps if override_maps is not None else default_maps(base)).encode()
    files: dict[int, dict] = {}
    next_fd = 10
    result_buf = bytearray(preexisting_result) if preexisting_result is not None else None
    writes: list[tuple[int, int, bytes]] = []
    write_call_idx = 0
    devmem_mapped_base = DEVMEM_BASE
    av_first = 0x3A6000

    def read_cstr(addr: int) -> str:
        out = bytearray()
        for k in range(512):
            b = uc.mem_read(addr + k, 1)[0]
            if b == 0:
                break
            out.append(b)
        return out.decode("utf8", "replace")

    def hook_svc(uc_obj, intno, _user_data):
        nonlocal next_fd, result_buf, write_call_idx, av_first
        if intno != 2:
            uc_obj.emu_stop()
            return
        nr = uc_obj.reg_read(UC_ARM64_REG_X8)
        a0 = uc_obj.reg_read(UC_ARM64_REG_X0)
        a1 = uc_obj.reg_read(UC_ARM64_REG_X1)
        a2 = uc_obj.reg_read(UC_ARM64_REG_X2)
        a3 = uc_obj.reg_read(UC_ARM64_REG_X3)
        a5 = uc_obj.reg_read(UC_ARM64_REG_X5)

        if nr in (NR_GETEUID, NR_PRCTL, NR_UNLINKAT, NR_MUNMAP):
            uc_obj.reg_write(UC_ARM64_REG_X0, 0)
            return
        if nr == NR_OPENAT:
            path = read_cstr(a1)
            flags = a2
            if path == RESULT_PATH:
                if (flags & O_CREAT) and (flags & O_EXCL) and result_buf is not None:
                    uc_obj.reg_write(UC_ARM64_REG_X0, (-17) & 0xFFFFFFFFFFFFFFFF)
                    return
                result_buf = bytearray()
                fd = next_fd
                next_fd += 1
                files[fd] = {"kind": "result", "flags": flags}
                uc_obj.reg_write(UC_ARM64_REG_X0, fd)
                return
            if path == MAPS_PATH:
                fd = next_fd
                next_fd += 1
                files[fd] = {"kind": "maps", "pos": 0, "data": maps_bytes}
                uc_obj.reg_write(UC_ARM64_REG_X0, fd)
                return
            if path == MEM_PATH:
                if mem_open_fail:
                    uc_obj.reg_write(UC_ARM64_REG_X0, (-13) & 0xFFFFFFFFFFFFFFFF)
                    return
                fd = next_fd
                next_fd += 1
                files[fd] = {"kind": "mem", "flags": flags}
                uc_obj.reg_write(UC_ARM64_REG_X0, fd)
                return
            if path == DEVMEM_PATH:
                if devmem_open_fail or avcam_raw is None:
                    uc_obj.reg_write(UC_ARM64_REG_X0, (-13) & 0xFFFFFFFFFFFFFFFF)
                    return
                fd = next_fd
                next_fd += 1
                files[fd] = {"kind": "devmem", "flags": flags}
                uc_obj.reg_write(UC_ARM64_REG_X0, fd)
                return
            uc_obj.reg_write(UC_ARM64_REG_X0, (-2) & 0xFFFFFFFFFFFFFFFF)
            return
        if nr == NR_CLOSE:
            files.pop(a0, None)
            uc_obj.reg_write(UC_ARM64_REG_X0, 0)
            return
        if nr == NR_READ:
            st = files.get(a0)
            if not st or st["kind"] != "maps":
                uc_obj.reg_write(UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
                return
            pos = st["pos"]
            chunk = st["data"][pos:pos + a2]
            if chunk:
                uc_obj.mem_write(a1, chunk)
                st["pos"] += len(chunk)
            uc_obj.reg_write(UC_ARM64_REG_X0, len(chunk))
            return
        if nr == NR_WRITE:
            st = files.get(a0)
            if not st or st["kind"] != "result":
                uc_obj.reg_write(UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
                return
            chunk = bytes(uc_obj.mem_read(a1, a2))
            result_buf.extend(chunk)
            uc_obj.reg_write(UC_ARM64_REG_X0, len(chunk))
            return
        if nr == NR_MMAP:
            # mmap(addr, len, prot, flags, fd, off)
            a4_fd = uc_obj.reg_read(UC_ARM64_REG_X4)
            st = files.get(a4_fd)
            if st and st["kind"] == "devmem" and avcam_raw is not None:
                av_off = a5 - AVCAM_PHYS
                av_first = av_off
                uc_obj.mem_write(devmem_mapped_base, avcam_raw[av_off:av_off + a1])
                uc_obj.reg_write(UC_ARM64_REG_X0, devmem_mapped_base)
                return
            uc_obj.reg_write(UC_ARM64_REG_X0, (-1) & 0xFFFFFFFFFFFFFFFF)
            return
        if nr == NR_PREAD64:
            st = files.get(a0)
            if st and st["kind"] == "mem":
                got = bytes(uc_obj.mem_read(a3, a2))
                uc_obj.mem_write(a1, got)
                uc_obj.reg_write(UC_ARM64_REG_X0, len(got))
                return
            if st and st["kind"] == "devmem" and avcam_raw is not None:
                av_off = a3 - AVCAM_PHYS
                got = bytes(uc_obj.mem_read(devmem_mapped_base + (av_off - av_first), a2))
                uc_obj.mem_write(a1, got)
                uc_obj.reg_write(UC_ARM64_REG_X0, len(got))
                return
            uc_obj.reg_write(UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
            return
        if nr == NR_PWRITE64:
            st = files.get(a0)
            if not st or st["kind"] != "mem" or st["flags"] == O_RDONLY:
                uc_obj.reg_write(UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
                return
            write_call_idx += 1
            payload = bytes(uc_obj.mem_read(a1, a2))
            if write_call_idx in fail_writes:
                uc_obj.reg_write(UC_ARM64_REG_X0, (-5) & 0xFFFFFFFFFFFFFFFF)
                return
            writes.append((a3, a2, payload))
            if write_call_idx not in unseen_writes:
                uc_obj.mem_write(a3, payload)
            uc_obj.reg_write(UC_ARM64_REG_X0, a2)
            return
        raise AssertionError(f"unexpected syscall {nr}")

    hk = uc.hook_add(UC_HOOK_INTR, hook_svc)
    try:
        for fn in ctors:
            uc.reg_write(UC_ARM64_REG_SP, STACK_TOP)
            uc.reg_write(UC_ARM64_REG_X30, STOP_LR)
            uc.emu_start(fn, STOP_LR, count=2_000_000)
    finally:
        uc.hook_del(hk)

    return (result_buf or b"").decode("utf8", "replace"), writes
