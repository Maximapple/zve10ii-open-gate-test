"""Offline Unicorn & structural tests for nrmenu_zve10m2_v1 (v2 async, ZV-E10 II 1.02)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import struct
import sys
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A64
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

import test_awb_fx2_zve10m2 as A

REPO = Path(__file__).resolve().parents[1]
HDIR = REPO / "windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2"
DES = REPO / "windows/tools/modding/designs/nrmenu_zve10m2_v1.json"

RW_DELTA = 0x10000
APPFW_BASE = 0x7F10000000
LIBOBJ_BASE = 0x7F04000000
HELPER_BASE = 0x7F00000000
STUB_PAGE = 0x7000000000
ALLOC_VA = 0x7000000100
FREE_VA = 0x7000000200
XFER_VA = 0x7000000300
DLSYM_VA = 0x7000000400
RET_VA = 0x7000000F00
STACK_VA = 0x7004000000
HEAP_BASE = 0x7010000000
BLOCK_CODE = 0x7F08000000
BLOCK_DATA = 0x7F08100000
SYSMODE_VA = 0x7000008000
DMM_PHYS = 0x401200000
DMM_HDL = 0x55
CP_BASE = 0x108000

LEAK_PATTERNS = [
    re.compile(p)
    for p in ("/U" + "sers/", r"\." + "para" + "dev", "camera" + "_private", "D08D60" + "1F53D9", "/t" + "mp/(?!jiritsu|jbusy)")
]


def _appfw_path() -> Path:
    for k in ("ZVE10M2_APPFW", "ZVE10II_APPFW"):
        env = os.environ.get(k)
        if env and Path(env).is_file():
            return Path(env)
    for k in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR", "ZVE10II_FW_DEV", "ZVE10II_FW"):
        v = os.environ.get(k)
        if v:
            for rel in ("nflasha15_unpacked/lib/appFw.so", "nflasha15/lib/appFw.so"):
                p = Path(v) / rel
                if p.is_file():
                    return p
    raise AssertionError("Set ZVE10M2_APPFW or ZVE10II_FW_DIR")


def _libobj_path() -> Path:
    for k in ("ZVE10M2_LIBOBJ", "ZVE10II_LIBOBJ"):
        env = os.environ.get(k)
        if env and Path(env).is_file():
            return Path(env)
    return _appfw_path().parent / "libObj.so"


def test_design_v2_async_and_binaries_clean():
    des = json.loads(DES.read_text(encoding="utf8"))
    assert des["design"] == "nrmenu_zve10m2_v1"
    assert des["build"] == "zve10m2_102"
    assert des["architecture"] == "v2_async"
    assert des["persistent_writes"] is False
    assert "OFFLINE-EMULATED ONLY" in des["status"]
    assert des["custom_key_slot"] == {
        "tab": "Shooting",
        "group_va": "0x3798ef4",
        "gid": 3,
        "slot": 5,
        "leaf": 1007,
        "model_idx": 3,
    }

    for step in ("nrmenu36", "nrmenu37", "nrmenu38"):
        p = HDIR / f"libJit_zve10m2_{step}.so"
        raw = p.read_bytes()
        assert len(raw) <= 65520, (step, len(raw))
        txt = raw.decode("latin1")
        for pat in LEAK_PATTERNS:
            assert not pat.search(txt), f"Leak {pat.pattern} in {p.name}"


def test_nr_avail_and_nr_get_have_zero_dma_in_block():
    """Statically verify nr_avail and nr_get never call nr_lines or contain /dev/mem / sen_dma_transfer."""
    sys.path.insert(0, str(REPO / "windows/tools/modding/zve10m2"))
    import build_nrmenu_zve10m2 as B

    blob, syms = B.compile_block()
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    for fn_name, end_name in (("nr_avail", "nr_cond"), ("nr_get", "nr_set")):
        start, end = syms[fn_name], syms[end_name]
        for insn in md.disasm(blob[start:end], start):
            assert insn.mnemonic != "svc", f"Unexpected svc inside {fn_name}"
            if insn.mnemonic in ("bl", "b"):
                tgt = insn.operands[0].imm
                assert (start <= tgt < end) or tgt > syms["nr_commit"], f"Unexpected branch {tgt:#x} from {fn_name}"


class _FullAppFwRig:
    """Full Unicorn model of ZV-E10 II appFw.so + libObj.so + cpapp-b.bin + helper .so."""

    def __init__(self, appfw_bytes: bytes, libobj_bytes: bytes, cp_bytes: bytes):
        self.appfw = appfw_bytes
        self.libobj = libobj_bytes
        self.cp = bytearray(cp_bytes)
        self.mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.des = json.loads(DES.read_text(encoding="utf8"))

        # Map full appFw.so (PT_LOAD[0] + PT_LOAD[1] + .bss) so real MenuUtility & init[102] execute directly
        ef = ELFFile(io.BytesIO(self.appfw))
        self.mu.mem_map(APPFW_BASE, 0xB800000)
        for seg in ef.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                self.mu.mem_write(
                    APPFW_BASE + seg["p_vaddr"],
                    self.appfw[seg["p_offset"] : seg["p_offset"] + seg["p_filesz"]],
                )

        self.mu.mem_map(STUB_PAGE, 0x20000)
        self.mu.mem_write(ALLOC_VA, struct.pack("<I", 0xD65F03C0) * 4)
        self.mu.mem_write(FREE_VA, struct.pack("<I", 0xD65F03C0) * 4)
        self.mu.mem_write(XFER_VA, struct.pack("<I", 0xD65F03C0) * 4)
        self.mu.mem_write(DLSYM_VA, struct.pack("<I", 0xD65F03C0) * 4)

        dynsym = ef.get_section_by_name(".dynsym")
        self.plt_syms: dict[int, str] = {}
        sym_va: dict[str, int] = {}
        stub_idx = 0
        for sname in (".rela.dyn", ".rela.plt"):
            sec = ef.get_section_by_name(sname)
            if not sec:
                continue
            for r in sec.iter_relocations():
                rt = r["r_info_type"]
                off = r["r_offset"]
                if rt == 1027:  # R_AARCH64_RELATIVE
                    self.mu.mem_write(APPFW_BASE + off, struct.pack("<Q", APPFW_BASE + r["r_addend"]))
                elif rt in (1025, 1026):
                    nm = dynsym.get_symbol(r["r_info_sym"]).name
                    if nm not in sym_va:
                        va = STUB_PAGE + 0x2000 + stub_idx * 16
                        stub_idx += 1
                        self.mu.mem_write(va, struct.pack("<I", 0xD65F03C0) * 4)
                        self.plt_syms[va] = nm
                        sym_va[nm] = va
                    self.mu.mem_write(APPFW_BASE + off, struct.pack("<Q", sym_va[nm]))

        # Hook dlsym PLT (0x16106c0) and system_mode (0x268c6dc) for nr_menu_zve10m2.c
        self.mu.mem_write(APPFW_BASE + 0x16106C0, struct.pack("<IIQ", 0x58000050, 0xD61F0200, DLSYM_VA))
        self.mu.mem_write(APPFW_BASE + 0x268C6DC, struct.pack("<IIQ", 0x58000040, 0xD65F03C0, SYSMODE_VA))
        self.mu.mem_write(SYSMODE_VA, struct.pack("<I", 2))  # Shooting mode

        # Model code -> model_idx = 3 on ZV-E10 II
        self.mu.mem_write(APPFW_BASE + 0x50FD3B8, struct.pack("<I", 3))

        # Map libObj.so pages for G_INST (0x1752c0), G_MKTEXT (0x1248f0), LIBOBJ_IMPL (0x2ec9c0)
        for p in (0x124000, 0x175000):
            self.mu.mem_map(LIBOBJ_BASE + p, 0x2000)
            self.mu.mem_write(LIBOBJ_BASE + p, self.libobj[p : p + 0x2000])
        self.mu.mem_map(LIBOBJ_BASE + 0x2EC000, 0x1000)
        self.libobj_impl = LIBOBJ_BASE + 0x2EC800
        self.libobj_table = LIBOBJ_BASE + 0x2EC900
        self.mu.mem_write(LIBOBJ_BASE + 0x2EC9C0, struct.pack("<Q", self.libobj_impl))
        self.mu.mem_write(self.libobj_impl + 0x20, struct.pack("<Q", self.libobj_table))

        self.mu.mem_map(STACK_VA - 0x40000, 0x50000)
        self.mu.mem_map(HEAP_BASE, 0x4000000)
        self.heap_ptr = HEAP_BASE
        self.mu.mem_map(DMM_PHYS, 0x4000)

        self.block_code_at = 0
        self.block_data_at = 0
        self.next_text_id = 0x01001000
        self.texts_created: dict[int, str] = {}
        self.dma_reads = 0
        self.dma_writes = 0
        self._helper_span = 0
        self.files_out: dict[int, bytearray] = {}
        self.maps_pos = 0

        self.mu.hook_add(U.UC_HOOK_INTR, self._on_intr)
        self.mu.hook_add(U.UC_HOOK_CODE, self._on_libobj_mktext, begin=LIBOBJ_BASE + 0x1248F0, end=LIBOBJ_BASE + 0x1248F4)
        self.mu.hook_add(U.UC_HOOK_CODE, self._on_stub, begin=STUB_PAGE, end=STUB_PAGE + 0x20000)

        # Run real appFw.so menu table initializer init[102] (0x162726c) to populate .bss RB-trees (0x938b860, 0x938b890, etc.)
        self.call(APPFW_BASE + 0x162726C)
        self.menu_obj = HEAP_BASE + 0x3F00000
        self.mu.mem_write(self.menu_obj, struct.pack("<Q", APPFW_BASE + 0x4EEC698))

    def _maps_bytes(self) -> bytes:
        lines = [f"{APPFW_BASE:x}-{APPFW_BASE + 0x46374c8:x} r-xp 00000000 00:01 10 /usr/lib/appFw.so\n"]
        for va in (0x4FF2000, 0x4FF5000):
            fo = va - RW_DELTA
            lines.append(f"{APPFW_BASE + va:x}-{APPFW_BASE + va + 0x1000:x} r--p {fo:08x} 00:01 10 /usr/lib/appFw.so\n")
        lines.append(f"{APPFW_BASE:x}-{APPFW_BASE + 0xB800000:x} rw-p 00000000 00:00 0 [appFw.so_anon]\n")
        return "".join(lines).encode()

    def _on_stub(self, uc, addr, size, user_data):
        if addr == DLSYM_VA:
            name = uc.mem_read(uc.reg_read(A64.UC_ARM64_REG_X1), 96).split(b"\x00", 1)[0].decode("ascii", "replace")
            table = {
                "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv": LIBOBJ_BASE + 0x1752C0,
                "_Z9dmm_allocjPj": ALLOC_VA,
                "_Z8dmm_freej": FREE_VA,
                "sen_dma_transfer": XFER_VA,
            }
            uc.reg_write(A64.UC_ARM64_REG_X0, table.get(name, 0))
        elif addr == ALLOC_VA:
            uc.mem_write(uc.reg_read(A64.UC_ARM64_REG_X1), struct.pack("<I", DMM_HDL))
            uc.reg_write(A64.UC_ARM64_REG_X0, DMM_PHYS)
        elif addr == FREE_VA:
            uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif addr == XFER_VA:
            d = uc.reg_read(A64.UC_ARM64_REG_X0) & 0xFFFFFFFF
            src = uc.reg_read(A64.UC_ARM64_REG_X1)
            dst = uc.reg_read(A64.UC_ARM64_REG_X2)
            sz = uc.reg_read(A64.UC_ARM64_REG_X3) & 0xFFFFFFFF
            assert sz == 64
            if d == 0:
                self.dma_reads += 1
                uc.mem_write(DMM_PHYS, bytes(self.cp[src - CP_BASE : src - CP_BASE + 64]))
            elif d == 1:
                self.dma_writes += 1
                self.cp[dst - CP_BASE : dst - CP_BASE + 64] = bytes(uc.mem_read(DMM_PHYS, 64))
            else:
                raise AssertionError(f"bad dma dir {d}")
            uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif addr in self.plt_syms:
            nm = self.plt_syms[addr]
            if nm == "_Znwm":
                sz = uc.reg_read(A64.UC_ARM64_REG_X0)
                p = self.heap_ptr
                self.heap_ptr += max((sz + 15) & ~15, 16)
                uc.reg_write(A64.UC_ARM64_REG_X0, p)
            elif nm == "memset":
                d = uc.reg_read(A64.UC_ARM64_REG_X0)
                c = uc.reg_read(A64.UC_ARM64_REG_X1) & 0xFF
                n = uc.reg_read(A64.UC_ARM64_REG_X2)
                if n:
                    uc.mem_write(d, bytes([c]) * n)
                uc.reg_write(A64.UC_ARM64_REG_X0, d)
            elif nm in ("memcpy", "memmove"):
                d = uc.reg_read(A64.UC_ARM64_REG_X0)
                s = uc.reg_read(A64.UC_ARM64_REG_X1)
                n = uc.reg_read(A64.UC_ARM64_REG_X2)
                if n:
                    uc.mem_write(d, bytes(uc.mem_read(s, n)))
                uc.reg_write(A64.UC_ARM64_REG_X0, d)
            elif nm == "_ZSt29_Rb_tree_insert_and_rebalancebPSt18_Rb_tree_node_baseS0_RS_":
                il = uc.reg_read(A64.UC_ARM64_REG_X0) & 0xFF
                x = uc.reg_read(A64.UC_ARM64_REG_X1)
                p = uc.reg_read(A64.UC_ARM64_REG_X2)
                hdr = uc.reg_read(A64.UC_ARM64_REG_X3)

                def _ru32(a):
                    return struct.unpack("<I", uc.mem_read(a, 4))[0]

                def _ru64(a):
                    return struct.unpack("<Q", uc.mem_read(a, 8))[0]

                def _wu32(a, v):
                    uc.mem_write(a, struct.pack("<I", v))

                def _wu64(a, v):
                    uc.mem_write(a, struct.pack("<Q", v))

                def _rot_left(node):
                    y = _ru64(node + 24)
                    _wu64(node + 24, _ru64(y + 16))
                    if _ru64(y + 16):
                        _wu64(_ru64(y + 16) + 8, node)
                    _wu64(y + 8, _ru64(node + 8))
                    if node == _ru64(hdr + 8):
                        _wu64(hdr + 8, y)
                    elif node == _ru64(_ru64(node + 8) + 16):
                        _wu64(_ru64(node + 8) + 16, y)
                    else:
                        _wu64(_ru64(node + 8) + 24, y)
                    _wu64(y + 16, node)
                    _wu64(node + 8, y)

                def _rot_right(node):
                    y = _ru64(node + 16)
                    _wu64(node + 16, _ru64(y + 24))
                    if _ru64(y + 24):
                        _wu64(_ru64(y + 24) + 8, node)
                    _wu64(y + 8, _ru64(node + 8))
                    if node == _ru64(hdr + 8):
                        _wu64(hdr + 8, y)
                    elif node == _ru64(_ru64(node + 8) + 24):
                        _wu64(_ru64(node + 8) + 24, y)
                    else:
                        _wu64(_ru64(node + 8) + 16, y)
                    _wu64(y + 24, node)
                    _wu64(node + 8, y)

                # _M_color=0 (red), 1 (black)
                uc.mem_write(x, struct.pack("<I4xQQQ", 0, p, 0, 0))
                if il:
                    _wu64(p + 16, x)
                    if p == hdr:
                        _wu64(hdr + 8, x)
                        _wu64(hdr + 24, x)
                    elif p == _ru64(hdr + 16):
                        _wu64(hdr + 16, x)
                else:
                    _wu64(p + 24, x)
                    if p == _ru64(hdr + 24):
                        _wu64(hdr + 24, x)
                while x != _ru64(hdr + 8) and _ru32(_ru64(x + 8)) == 0:
                    xp = _ru64(x + 8)
                    xpp = _ru64(xp + 8)
                    if xp == _ru64(xpp + 16):
                        y = _ru64(xpp + 24)
                        if y and _ru32(y) == 0:
                            _wu32(xp, 1)
                            _wu32(y, 1)
                            _wu32(xpp, 0)
                            x = xpp
                        else:
                            if x == _ru64(xp + 24):
                                x = xp
                                _rot_left(x)
                                xp = _ru64(x + 8)
                                xpp = _ru64(xp + 8)
                            _wu32(xp, 1)
                            _wu32(xpp, 0)
                            _rot_right(xpp)
                    else:
                        y = _ru64(xpp + 16)
                        if y and _ru32(y) == 0:
                            _wu32(xp, 1)
                            _wu32(y, 1)
                            _wu32(xpp, 0)
                            x = xpp
                        else:
                            if x == _ru64(xp + 16):
                                x = xp
                                _rot_right(x)
                                xp = _ru64(x + 8)
                                xpp = _ru64(xp + 8)
                            _wu32(xp, 1)
                            _wu32(xpp, 0)
                            _rot_left(xpp)
                _wu32(_ru64(hdr + 8), 1)
            elif nm == "_ZNKSt8__detail20_Prime_rehash_policy14_M_need_rehashEmmm":
                uc.reg_write(A64.UC_ARM64_REG_X0, 0)
                uc.reg_write(A64.UC_ARM64_REG_X1, 0)
            else:
                uc.reg_write(A64.UC_ARM64_REG_X0, 0)

    def _on_libobj_mktext(self, uc, addr, size, user_data):
        s = uc.mem_read(uc.reg_read(A64.UC_ARM64_REG_X1), 32).split(b"\x00", 1)[0].decode("ascii", "replace")
        tid = self.next_text_id
        self.next_text_id += 1
        self.texts_created[tid] = s
        uc.reg_write(A64.UC_ARM64_REG_X0, tid)
        uc.reg_write(A64.UC_ARM64_REG_PC, uc.reg_read(A64.UC_ARM64_REG_X30))

    def _on_intr(self, uc, intno, user_data):
        x8 = uc.reg_read(A64.UC_ARM64_REG_X8)
        x0 = uc.reg_read(A64.UC_ARM64_REG_X0)
        x1 = uc.reg_read(A64.UC_ARM64_REG_X1)
        x2 = uc.reg_read(A64.UC_ARM64_REG_X2)
        if x8 == 56:  # openat
            p = uc.mem_read(x1, 128).split(b"\x00", 1)[0].decode("ascii", "replace")
            if p == "/tmp_wbshd/readcheck_result.txt":
                if 10 in files_out_ref(self) and (x2 & 0xC0):
                    uc.reg_write(A64.UC_ARM64_REG_X0, (-17) & 0xFFFFFFFFFFFFFFFF)
                    return
                self.files_out[10] = bytearray()
                uc.reg_write(A64.UC_ARM64_REG_X0, 10)
            elif p == "/proc/self/maps":
                self.maps_pos = 0
                uc.reg_write(A64.UC_ARM64_REG_X0, 8)
            elif p in ("/proc/self/mem", "/dev/mem"):
                uc.reg_write(A64.UC_ARM64_REG_X0, 9)
            else:
                uc.reg_write(A64.UC_ARM64_REG_X0, (-2) & 0xFFFFFFFFFFFFFFFF)
        elif x8 == 63:  # read
            if x0 == 8:
                mb = self._maps_bytes()
                chunk = mb[self.maps_pos : self.maps_pos + x2]
                self.maps_pos += len(chunk)
                uc.mem_write(x1, chunk)
                uc.reg_write(A64.UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(A64.UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
        elif x8 == 64:
            if x0 in self.files_out:
                self.files_out[x0].extend(uc.mem_read(x1, x2))
                uc.reg_write(A64.UC_ARM64_REG_X0, x2)
            else:
                uc.reg_write(A64.UC_ARM64_REG_X0, (-9) & 0xFFFFFFFFFFFFFFFF)
        elif x8 == 57:
            uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif x8 == 67:  # pread64
            x3 = uc.reg_read(A64.UC_ARM64_REG_X3)
            uc.mem_write(x1, bytes(uc.mem_read(x3, x2)))
            uc.reg_write(A64.UC_ARM64_REG_X0, x2)
        elif x8 == 68:  # pwrite64
            x3 = uc.reg_read(A64.UC_ARM64_REG_X3)
            uc.mem_write(x3, bytes(uc.mem_read(x1, x2)))
            uc.reg_write(A64.UC_ARM64_REG_X0, x2)
        elif x8 == 222:  # mmap
            prot = x2
            flags = uc.reg_read(A64.UC_ARM64_REG_X3)
            off = uc.reg_read(A64.UC_ARM64_REG_X5)
            if flags & 0x20:  # MAP_ANONYMOUS
                if (prot & 4) and not self.block_code_at:
                    self.block_code_at = BLOCK_CODE
                    uc.mem_map(BLOCK_CODE, max((x1 + 0xFFF) & ~0xFFF, 0x2000))
                    uc.reg_write(A64.UC_ARM64_REG_X0, BLOCK_CODE)
                else:
                    self.block_data_at = BLOCK_DATA
                    uc.mem_map(BLOCK_DATA, 0x1000)
                    uc.reg_write(A64.UC_ARM64_REG_X0, BLOCK_DATA)
            else:
                assert off == DMM_PHYS
                uc.reg_write(A64.UC_ARM64_REG_X0, DMM_PHYS)
        elif x8 in (215, 175):
            uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        else:
            uc.reg_write(A64.UC_ARM64_REG_X0, (-38) & 0xFFFFFFFFFFFFFFFF)

    def run_helper(self, so_bytes: bytes, at_va: int) -> str:
        ef = ELFFile(io.BytesIO(so_bytes))
        span = max((max(s["p_vaddr"] + s["p_memsz"] for s in ef.iter_segments() if s["p_type"] == "PT_LOAD") + 0xFFF) & ~0xFFF, 0x20000)
        if self._helper_span:
            self.mu.mem_unmap(at_va, self._helper_span)
        self.mu.mem_map(at_va, span)
        self._helper_span = span
        for seg in ef.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                self.mu.mem_write(at_va + seg["p_vaddr"], so_bytes[seg["p_offset"] : seg["p_offset"] + seg["p_filesz"]])
        for sname in (".rela.dyn", ".rela.plt"):
            sec = ef.get_section_by_name(sname)
            if sec:
                for r in sec.iter_relocations():
                    if r["r_info_type"] == 1027:
                        self.mu.mem_write(at_va + r["r_offset"], struct.pack("<Q", at_va + r["r_addend"]))

        self.files_out.clear()
        init_arr = ef.get_section_by_name(".init_array")
        ctors = struct.unpack("<" + "Q" * (init_arr["sh_size"] // 8), self.mu.mem_read(at_va + init_arr["sh_addr"], init_arr["sh_size"]))
        for caddr in ctors:
            if caddr:
                self.mu.reg_write(A64.UC_ARM64_REG_SP, STACK_VA)
                self.mu.reg_write(A64.UC_ARM64_REG_X30, RET_VA)
                self.mu.emu_start(caddr, RET_VA)
        return bytes(self.files_out.get(10, b"")).decode("utf8", "replace")

    def call(self, addr: int, *args: int) -> int:
        regs = (A64.UC_ARM64_REG_X0, A64.UC_ARM64_REG_X1, A64.UC_ARM64_REG_X2, A64.UC_ARM64_REG_X3)
        for reg, val in zip(regs, args):
            self.mu.reg_write(reg, val)
        self.mu.reg_write(A64.UC_ARM64_REG_SP, STACK_VA)
        self.mu.reg_write(A64.UC_ARM64_REG_X30, RET_VA)
        self.mu.emu_start(addr, RET_VA)
        return self.mu.reg_read(A64.UC_ARM64_REG_X0)


def files_out_ref(rig: _FullAppFwRig) -> dict[int, bytearray]:
    return rig.files_out


def test_unicorn_nrmenu_lifecycle_v2_async_and_appfw_integration():
    appfw = _appfw_path().read_bytes()
    libobj = _libobj_path().read_bytes()
    cp = A._cpapp_path().read_bytes()
    assert hashlib.sha256(appfw).hexdigest() == "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"

    rig = _FullAppFwRig(appfw, libobj, cp)
    so36 = (HDIR / "libJit_zve10m2_nrmenu36.so").read_bytes()
    so37 = (HDIR / "libJit_zve10m2_nrmenu37.so").read_bytes()
    so38 = (HDIR / "libJit_zve10m2_nrmenu38.so").read_bytes()

    # 1. Stock READY
    out36 = rig.run_helper(so36, HELPER_BASE)
    assert "verdict: READY:" in out36 and "label slots: 0 runtime text, 6 the file's" in out36
    assert (rig.call(APPFW_BASE + 0x1AD5C10, rig.menu_obj, 1007) & 0xFFFFFFFF) == 313

    # 2. Apply NR37 -> APPLIED (0 runtime text, 6 file labels; runtime labels created lazily on first UI callback)
    out37 = rig.run_helper(so37, HELPER_BASE)
    assert "DONE:" in out37
    out36_part = rig.run_helper(so36, HELPER_BASE)
    assert "verdict: APPLIED:" in out36_part and "label slots: 0 runtime text, 6 the file's" in out36_part

    # 3. Verify real MenuUtility::vt(151), vt(136), vt(55), vt(77), vt(96), vt(231) (model-col stride slot+4+model_idx*14), and 2560p classifiers!
    assert (rig.call(APPFW_BASE + 0x1AC8438, rig.menu_obj) & 0xFFFFFFFF) == 3  # vt(151) -> model_idx 3
    assert (rig.call(APPFW_BASE + 0x1AC4658, rig.menu_obj, 1007) & 0xFFFFFFFF) == 1007  # vt(136)
    assert (rig.call(APPFW_BASE + 0x1AC2638, rig.menu_obj, 1) & 0xFFFFFFFF) == 1  # vt(55)
    assert (rig.call(APPFW_BASE + 0x1AC177C, rig.menu_obj, 1007, APPFW_BASE + 0x37728D0) & 0xFFFFFFFF) == 0  # vt(77)
    assert (rig.call(APPFW_BASE + 0x1AD5C10, rig.menu_obj, 1007) & 0xFFFFFFFF) == 3  # vt(96) ckey_grp -> Shooting grp 3
    assert struct.unpack("<I", rig.mu.mem_read(APPFW_BASE + 0x3799400, 4))[0] == 1007
    assert struct.unpack("<I", rig.mu.mem_read(APPFW_BASE + 0x3798EFC, 4))[0] == 6
    # Verify Custom Key model-column stride (slot + 4 + 3*14) through real MenuUtility::vt(231) across keys 8..21
    ktypes = [rig.call(APPFW_BASE + 0x1ACB420, rig.menu_obj, k, APPFW_BASE + 0x3799400) & 0xFF for k in range(8, 22)]
    assert ktypes == [1, 1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 0, 0]
    # 2560p playback classifiers
    assert (rig.call(APPFW_BASE + 0x2316268, 2560) & 0xFFFFFFFF) == 1
    assert (rig.call(APPFW_BASE + 0x2316268, 2160) & 0xFFFFFFFF) == 1
    assert (rig.call(APPFW_BASE + 0x2ADD908, 0, 3840, 2560) & 0xFFFFFFFF) == 2

    # 4. Invoke nr_avail & nr_get via leaf 1007 PTRs -> creates all 6 runtime labels AND performs ZERO DMA!
    leaf_base = APPFW_BASE + 0x4FF2C50
    ptr_get = struct.unpack("<Q", rig.mu.mem_read(leaf_base + 0x78, 8))[0]
    ptr_set = struct.unpack("<Q", rig.mu.mem_read(leaf_base + 0x80, 8))[0]
    ptr_com = struct.unpack("<Q", rig.mu.mem_read(leaf_base + 0x88, 8))[0]
    ptr_avl = struct.unpack("<Q", rig.mu.mem_read(leaf_base + 0xA8, 8))[0]

    dma_before = (rig.dma_reads, rig.dma_writes)
    assert (rig.call(ptr_avl) & 0xFFFFFFFF) == 0  # Shooting mode -> available (0)
    assert (rig.call(ptr_get) & 0xFFFFFFFF) == 0  # Cached d->active = 0
    assert (rig.dma_reads, rig.dma_writes) == dma_before, "nr_avail / nr_get MUST NOT perform any DMA!"
    assert list(rig.texts_created.values()) == ["Video NR", "Stock NR", "NR Off", "NR+LIM Off", "3DNR Off", "Spatial Off"]

    # Playback mode (sysmode=4): nr_avail inhibits (1), nr_commit refuses (0)
    rig.mu.mem_write(SYSMODE_VA, struct.pack("<I", 4))
    assert (rig.call(ptr_avl) & 0xFFFFFFFF) == 1
    assert (rig.call(ptr_com, 3133) & 0xFFFFFFFF) == 0
    rig.mu.mem_write(SYSMODE_VA, struct.pack("<I", 2))

    # 5. Re-check NR36 -> now APPLIED (0 file, 6 runtime)
    out36_app = rig.run_helper(so36, HELPER_BASE)
    assert "verdict: APPLIED:" in out36_app and "label slots: 6 runtime text, 0 the file's" in out36_app

    # 6. Test all 5 presets via nr_set + nr_commit and verify cpapp-b.bin words + cached nr_get
    nrv_off = 0x480EA4 - CP_BASE
    nrs_off = 0x342E34 - CP_BASE
    lim_off = 0x34DB0C - CP_BASE
    s_nrv, b_nrv = bytes.fromhex("032a07d0"), bytes.fromhex("05e000bf")
    s_nrs, b_nrs = bytes.fromhex("41b10229"), bytes.fromhex("f6e70229")
    s_lim, b_lim = bytes.fromhex("012802d1"), bytes.fromhex("012800bf")

    expected_presets = [
        (1, 3133, b_nrv, b_nrs, s_lim),
        (2, 3134, b_nrv, b_nrs, b_lim),
        (3, 3135, b_nrv, s_nrs, s_lim),
        (4, 3136, s_nrv, b_nrs, s_lim),
        (0, 3132, s_nrv, s_nrs, s_lim),
    ]
    for raw_idx, alias, w_nrv, w_nrs, w_lim in expected_presets:
        rig.call(ptr_set, raw_idx)
        assert (rig.call(ptr_get) & 0xFFFFFFFF) == raw_idx  # staged preview
        assert (rig.call(ptr_com, alias) & 0xFFFFFFFF) == 1
        assert bytes(rig.cp[nrv_off : nrv_off + 4]) == w_nrv
        assert bytes(rig.cp[nrs_off : nrs_off + 4]) == w_nrs
        assert bytes(rig.cp[lim_off : lim_off + 4]) == w_lim
        r_before = (rig.dma_reads, rig.dma_writes)
        assert (rig.call(ptr_get) & 0xFFFFFFFF) == raw_idx
        assert (rig.dma_reads, rig.dma_writes) == r_before

    # 7. Putback NR38 -> READY (restores stock pointers, label IDs, slot, 2560p classifiers, tree)
    out38 = rig.run_helper(so38, HELPER_BASE)
    assert "DONE:" in out38
    out36_back = rig.run_helper(so36, HELPER_BASE)
    assert "verdict: READY:" in out36_back and "label slots: 0 runtime text, 6 the file's" in out36_back
    assert (rig.call(APPFW_BASE + 0x1AD5C10, rig.menu_obj, 1007) & 0xFFFFFFFF) == 313
