"""Offline Unicorn ARM32 Thumb-2, AArch64 ELF, and lifecycle tests for ZV-E10 II 1.02 hdmi32 + hdmi32_pro (M43..M45, Q46..Q48).

OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10 II (1.02); volatile RAM only.
"""
import json
import os
import stat
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from unicorn import (
    UC_ARCH_ARM,
    UC_ARCH_ARM64,
    UC_ERR_WRITE_PROT,
    UC_HOOK_CODE,
    UC_HOOK_INTR,
    UC_MODE_ARM,
    UC_MODE_THUMB,
    UC_PROT_ALL,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
    UcError,
)
from unicorn.arm64_const import (
    UC_ARM64_REG_CPACR_EL1,
    UC_ARM64_REG_LR,
    UC_ARM64_REG_SP,
    UC_ARM64_REG_X0,
    UC_ARM64_REG_X1,
    UC_ARM64_REG_X2,
    UC_ARM64_REG_X3,
    UC_ARM64_REG_X4,
    UC_ARM64_REG_X5,
    UC_ARM64_REG_X8,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R4,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R11,
    UC_ARM_REG_SP,
)

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
sys.path.insert(0, str(CT6))
import ct1_common as c  # noqa: E402
import zve10m2_apply  # noqa: E402
import zve10m2_run  # noqa: E402

DESIGNS = ROOT / "windows/tools/modding/designs"
HELPER = CT6 / "helper"
CP_BASE = 0x108000
CP_RAM_BASE = 0x00100000
CP_RAM_SIZE = 0x01800000
DRIVE_MODE_ADDR = 0x0145A3D0
HDMI_FLAG_ADDR = 0x010536FC + 0x57
FN_IS_DSQ = 0x6A1488


def find_cpapp():
    for var in ("ZVE10II_CPAPP_B", "ZVE10II_CPAPP", "ZVE10M2_CPAPP_B", "ZVE10M2_CPAPP"):
        env = os.environ.get(var)
        if env and Path(env).is_file():
            return Path(env)
    for var in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR"):
        fw_dir = os.environ.get(var)
        if fw_dir:
            for rel in ("nflasha8_unpacked/cpapp-b.bin", "nflasha8/cpapp-b.bin", "cpapp-b.bin"):
                cand = Path(fw_dir) / rel
                if cand.is_file():
                    return cand
    for rel in (
        "windows/work/extracted/zve10m2_102/0700_part_image/dev/nflasha8/cpapp-b.bin",
        "windows/work/extracted/zve10m2_102/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin",
    ):
        cand = ROOT / rel
        if cand.is_file():
            return cand
    return None


def parse_elf64(path: Path) -> dict:
    elf = path.read_bytes()
    assert len(elf) <= 65520, f"{path.name}: {len(elf)} > 65520"
    assert elf[:4] == b"\x7fELF" and elf[4] == 2 and elf[5] == 1
    e_type, e_machine = struct.unpack_from("<HH", elf, 0x10)
    assert e_type == 3 and e_machine == 183
    e_phoff = struct.unpack_from("<Q", elf, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", elf, 0x36)
    loads, dyn_ph = [], None
    for k in range(e_phnum):
        pt, pf, poff, pva, _, pfsz, pmsz, _ = struct.unpack_from("<IIQQQQQQ", elf, e_phoff + k * e_phentsize)
        if pt == 1:
            loads.append((pva, pfsz, pmsz, poff, pf))
        elif pt == 2:
            dyn_ph = (pva, pfsz, poff)
    assert dyn_ph is not None
    va2off = lambda va: next(poff + va - pva for pva, pfsz, _, poff, _ in loads if pva <= va < pva + pfsz)
    cstr = lambda off: elf[off : elf.index(b"\0", off)].decode("ascii")
    dyns = []
    off = dyn_ph[2]
    while off < dyn_ph[2] + dyn_ph[1]:
        t, v = struct.unpack_from("<qQ", elf, off)
        off += 16
        if t == 0:
            break
        dyns.append((t, v))
    dmap = {t: v for t, v in dyns}
    strtab = va2off(dmap[5])
    symtab = va2off(dmap[6])
    assert [cstr(strtab + v) for t, v in dyns if t == 1] == ["libsencore.so"]
    assert cstr(strtab + dmap[14]) == "libJit.so"
    assert dmap.get(27, 0) == 8
    _, nchain = struct.unpack_from("<II", elf, va2off(dmap[4]))
    syms, undef = {}, set()
    for si in range(nchain):
        st_name, _, _, st_shndx, _, _ = struct.unpack_from("<IBBHQQ", elf, symtab + si * 24)
        nm = cstr(strtab + st_name) if st_name else ""
        syms[si] = nm
        if si > 0 and st_shndx == 0:
            undef.add(nm)
    assert undef == {"_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer"}, undef
    relas = []
    for bt, st in ((7, 8), (23, 2)):
        if bt in dmap:
            ro = va2off(dmap[bt])
            for j in range(0, dmap[st], 24):
                r_off, r_info, r_add = struct.unpack_from("<QQq", elf, ro + j)
                relas.append((r_off, r_info & 0xFFFFFFFF, r_info >> 32, r_add))
    return {"bytes": elf, "loads": loads, "init_array_va": dmap[25], "syms": syms, "relas": relas}


def run_elf_on_ram(elf_info: dict, ram: bytearray, fail_on_write_num=None, corrupt_readback_after=None):
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(UC_ARM64_REG_CPACR_EL1, mu.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    SO_BASE, STUB_BASE, DMA_BUF, DMA_PHYS = 0x10000000, 0x20000000, 0x30000000, 0x410000000
    STACK, STOP = 0x40000000, 0x50000000
    for b, sz in ((SO_BASE, 0x100000), (STUB_BASE, 0x1000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(b, sz)
    mu.mem_map(DMA_BUF, 0x2000, UC_PROT_READ)
    elf = elf_info["bytes"]
    for pva, pfsz, _, poff, _ in elf_info["loads"]:
        mu.mem_write(SO_BASE + pva, elf[poff : poff + pfsz])
    stubs = {"_Z9dmm_allocjPj": STUB_BASE, "_Z8dmm_freej": STUB_BASE + 16, "sen_dma_transfer": STUB_BASE + 32}
    for a in stubs.values():
        mu.mem_write(a, struct.pack("<I", 0xD65F03C0))
    for r_off, r_type, r_sym, r_add in elf_info["relas"]:
        if r_type == 1027:
            val = SO_BASE + r_add
        elif r_type in (1025, 1026):
            val = stubs[elf_info["syms"][r_sym]] + r_add
        else:
            raise AssertionError(f"unsupported reloc {r_type}")
        mu.mem_write(SO_BASE + r_off, struct.pack("<Q", val))

    st = {"alloc": 0, "handle": 100, "files": {}, "next_fd": 10, "dma_writes": [], "mmap_ro": 0, "mmap_rw": 0, "dma_prot": 0, "corrupted_once": False}

    def read_cstr(va):
        out = bytearray()
        while (b := mu.mem_read(va + len(out), 1)[0]):
            out.append(b)
        return out.decode()

    def on_svc(uc, *_):
        nr = uc.reg_read(UC_ARM64_REG_X8)
        args = [uc.reg_read(reg) for reg in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X4, UC_ARM64_REG_X5)]
        r = 0
        if nr == 56:
            p = read_cstr(args[1])
            fd = st["next_fd"]
            st["next_fd"] += 1
            st["files"][fd] = bytearray() if "readcheck_result.txt" in p else p
            r = fd
        elif nr == 64:
            buf = bytes(mu.mem_read(args[1], args[2]))
            st["files"][args[0]].extend(buf)
            r = args[2]
        elif nr == 222:
            if args[2] & 2:
                st["mmap_rw"] += 1
                st["dma_prot"] = UC_PROT_READ | UC_PROT_WRITE
            else:
                st["mmap_ro"] += 1
                st["dma_prot"] = UC_PROT_READ
            mu.mem_protect(DMA_BUF, 0x2000, st["dma_prot"])
            r = DMA_BUF
        elif nr == 63:
            r = 0
        elif nr not in (57, 61, 175, 215):
            raise AssertionError(f"unexpected syscall {nr}")
        uc.reg_write(UC_ARM64_REG_X0, r)

    def on_stub(uc, addr, *_):
        if addr == stubs["_Z9dmm_allocjPj"]:
            sz, h_ptr = uc.reg_read(UC_ARM64_REG_X0), uc.reg_read(UC_ARM64_REG_X1)
            assert sz == 4096 and st["alloc"] == 0
            st["alloc"] = 1
            st["handle"] += 1
            mu.mem_write(h_ptr, struct.pack("<I", st["handle"]))
            uc.reg_write(UC_ARM64_REG_X0, DMA_PHYS)
        elif addr == stubs["_Z8dmm_freej"]:
            st["alloc"] = 0
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif addr == stubs["sen_dma_transfer"]:
            d, src, dst, sz = [uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3)]
            if d == 0:
                assert dst == DMA_PHYS
                chunk = bytes(ram[src - CP_RAM_BASE : src - CP_RAM_BASE + sz])
                if corrupt_readback_after is not None and not st["corrupted_once"] and len(st["dma_writes"]) == corrupt_readback_after:
                    st["corrupted_once"] = True
                    chunk = bytes(b ^ 0xFF for b in chunk)
                mu.mem_write(DMA_BUF, chunk)
                uc.reg_write(UC_ARM64_REG_X0, 0)
            else:
                assert d == 1 and src == DMA_PHYS and sz == 64 and dst % 64 == 0
                st["dma_writes"].append(dst)
                if fail_on_write_num is not None and len(st["dma_writes"]) == fail_on_write_num:
                    uc.reg_write(UC_ARM64_REG_X0, 1)
                else:
                    ram[dst - CP_RAM_BASE : dst - CP_RAM_BASE + sz] = bytes(mu.mem_read(DMA_BUF, sz))
                    uc.reg_write(UC_ARM64_REG_X0, 0)

    mu.hook_add(UC_HOOK_INTR, on_svc)
    mu.hook_add(UC_HOOK_CODE, on_stub, begin=STUB_BASE, end=STUB_BASE + 64)
    mu.reg_write(UC_ARM64_REG_SP, STACK + 0xF0000)
    mu.reg_write(UC_ARM64_REG_LR, STOP)
    ctor = struct.unpack("<Q", mu.mem_read(SO_BASE + elf_info["init_array_va"], 8))[0]
    mu.emu_start(ctor, STOP, count=50_000_000)
    assert st["alloc"] == 0, "DMA buffer leaked"
    return st["files"][10].decode("utf8"), st


def make_ram_from_designs(cpapp=None) -> bytearray:
    ram = bytearray(CP_RAM_SIZE)
    if cpapp is not None:
        img = cpapp.read_bytes()
        ram[CP_BASE - CP_RAM_BASE : CP_BASE - CP_RAM_BASE + len(img)] = img
    else:
        for fname in ("hdmi32_zve10m2_v1.json", "hdmi32_pro_zve10m2_v1.json"):
            d = json.loads((DESIGNS / fname).read_text(encoding="utf8"))
            for s in d["sites"]:
                a = int(s["ram_address"], 16)
                ram[a - CP_RAM_BASE : a - CP_RAM_BASE + 4] = bytes.fromhex(s["old"])
            for g in d["guards"]:
                a = int(g["ram_address"], 16)
                b = bytes.fromhex(g["bytes"])
                ram[a - CP_RAM_BASE : a - CP_RAM_BASE + len(b)] = b
    return ram


def apply_design_to_ram(ram: bytearray, design_name: str):
    d = json.loads((DESIGNS / f"{design_name}.json").read_text(encoding="utf8"))
    for s in d["sites"]:
        a = int(s["ram_address"], 16)
        ram[a - CP_RAM_BASE : a - CP_RAM_BASE + 4] = bytes.fromhex(s["new"])


def make_thumb_uc(ram: bytearray):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    # Enforce XN on .rodata (0x00bc4000..0x01050000) so any code placement outside .text faults.
    mu.mem_map(0x100000, 0xBC4000 - 0x100000, UC_PROT_ALL)
    mu.mem_map(0xBC4000, 0x1050000 - 0xBC4000, UC_PROT_READ)
    mu.mem_map(0x1050000, 0x1800000 - 0x1050000, UC_PROT_ALL)
    mu.mem_write(0x100000, bytes(ram[:0x1700000]))
    STACK, STUB, STOP = 0x20000000, 0x21000000, 0x22000000
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(STUB, 0x1000)
    mu.mem_map(STOP, 0x1000)
    mu.reg_write(UC_ARM_REG_SP, STACK + 0x10000)
    mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    return mu, STACK, STUB, STOP


def setup_fake_obj(mu, stub_base: int, dsq_code=0, dsq_on=False, aspect=2, aspect_alt=2, interlace=0, chunk_ret=None):
    vtable = stub_base + 0x200
    obj = stub_base + 0xA00
    dsq_buf = stub_base + 0xA40
    mu.mem_write(obj, struct.pack("<I", vtable))
    mu.mem_write(dsq_buf, bytes([dsq_code, 1 if dsq_on else 0, 0, 0]))
    handlers = {}
    for idx, (off, val) in enumerate((
        (0x798, dsq_buf),
        (0x490, aspect),
        (0x450, aspect_alt),
        (0x6C8, interlace),
        (0x48C, 0),
        (0x680, 0),
    )):
        fn_addr = stub_base + 0x80 + idx * 8
        mu.mem_write(fn_addr, bytes.fromhex("704700bf"))
        mu.mem_write(vtable + off, struct.pack("<I", fn_addr | 1))
        handlers[fn_addr] = val

    # Stub fn_is_dsq (0x6a1488) so vdf_osd & chunk17 read clean dsq_on boolean
    mu.mem_write(FN_IS_DSQ, bytes.fromhex("704700bf"))

    def on_stub(uc, addr, size, _):
        if addr == FN_IS_DSQ:
            uc.reg_write(UC_ARM_REG_R0, 1 if dsq_on else 0)
        elif addr in handlers:
            if chunk_ret is not None and addr == stub_base + 0x80 + 4 * 8:
                chunk_ret["r0"] = uc.reg_read(UC_ARM_REG_R0)
                chunk_ret["r1"] = uc.reg_read(UC_ARM_REG_R1)
                chunk_ret["rect"] = struct.unpack("<4H", uc.mem_read(chunk_ret["r1"], 8))
            uc.reg_write(UC_ARM_REG_R0, handlers[addr])
            if addr == stub_base + 0x80 + 5 * 8:
                uc.reg_write(UC_ARM_REG_R1, 0)

    mu.hook_add(UC_HOOK_CODE, on_stub, begin=stub_base + 0x80, end=stub_base + 0x100)
    mu.hook_add(UC_HOOK_CODE, on_stub, begin=FN_IS_DSQ, end=FN_IS_DSQ + 2)
    return obj


class Hdmi32Zve10iiTests(unittest.TestCase):
    def test_libraries_present_pinned_case_safe_and_audited(self):
        for step, expected_name in (
            ("M43", "libJit_zve10m2_hdmi32_43.so"),
            ("M44", "libJit_zve10m2_hdmi32_44.so"),
            ("M45", "libJit_zve10m2_hdmi32_45.so"),
            ("Q46", "libJit_zve10m2_hdmi32pro_46.so"),
            ("Q47", "libJit_zve10m2_hdmi32pro_47.so"),
            ("Q48", "libJit_zve10m2_hdmi32pro_48.so"),
        ):
            name, sha, _ = zve10m2_run.WRITE_STEPS[step]
            self.assertEqual(name, expected_name)
            p = zve10m2_run.S3 / name
            self.assertTrue(p.is_file(), name)
            self.assertEqual(c.sha256(p.read_bytes()), sha, step)
            parse_elf64(p)
        names_ci = [nm.lower() for nm, _ in zve10m2_run.PINS.values()]
        self.assertEqual(len(names_ci), len(set(names_ci)))

    def test_levels_unique_and_zero_design_overlap(self):
        lvls = [zve10m2_run.LEVELS[k] for k in zve10m2_run.WRITE_STEPS]
        self.assertEqual(len(lvls), len(set(lvls)))
        for k in ("M43", "M44", "M45"):
            self.assertEqual(zve10m2_run.LEVELS[k], 4700 + int(k[1:]))
        for k in ("Q46", "Q47", "Q48"):
            self.assertEqual(zve10m2_run.LEVELS[k], 4800 + int(k[1:]))

        ours = []
        for fname in ("hdmi32_zve10m2_v1.json", "hdmi32_pro_zve10m2_v1.json"):
            d = json.loads((DESIGNS / fname).read_text(encoding="utf8"))
            self.assertIn("OFFLINE-EMULATED ONLY", d["status"])
            self.assertFalse(d["persistent_writes"])
            hdr = (HELPER / f"expected_words_{d['design']}.h").read_text(encoding="utf8")
            self.assertIn(f'#define WORDS_DESIGN "{d["design"]}"', hdr)
            self.assertIn("#define WORDS_ORDERED 1", hdr)
            seen = set()
            for s in d["sites"]:
                a = int(s["ram_address"], 16)
                self.assertEqual(a % 4, 0, s)
                seen.add(a)
                ours.append((d["design"], a, a + 4))
            for g in d["guards"]:
                a = int(g["ram_address"], 16)
                n = len(bytes.fromhex(g["bytes"]))
                for sa in seen:
                    self.assertFalse(a < sa + 4 and sa < a + n, f"{fname} guard {a:#x} overlaps site {sa:#x}")
                ours.append((d["design"] + "_guard", a, a + n))

        for idx, (da, ma, mb) in enumerate(ours):
            for db, oa, ob in ours[idx + 1 :]:
                if da.endswith("_guard") and db.endswith("_guard"):
                    continue
                if da.endswith("_guard") != db.endswith("_guard") and da.split("_guard")[0] == db.split("_guard")[0]:
                    continue
                self.assertFalse(ma < ob and oa < mb, f"{da} [{ma:#x},{mb:#x}) overlaps {db} [{oa:#x},{ob:#x})")

        # Zero overlap with ALL sibling cpapp-b.bin designs (including lcdfill_zve10m2_v1, dsqmenu, keeprec, novdpanic)
        for path in sorted(DESIGNS.glob("*.json")):
            if path.name in ("hdmi32_zve10m2_v1.json", "hdmi32_pro_zve10m2_v1.json"):
                continue
            other = json.loads(path.read_text(encoding="utf8"))
            other_ranges = []
            p_list = other.get("patches") if isinstance(other.get("patches"), list) else []
            s_list = other.get("sites") if isinstance(other.get("sites"), list) else []
            for p in p_list + s_list:
                if p.get("binary") not in (None, "cp_image", "cpapp-b.bin"):
                    continue
                addr_s = p.get("ram_address") or p.get("address")
                if not addr_s or not str(addr_s).startswith("0x"):
                    continue
                a = int(addr_s, 16)
                l = p.get("length", len(bytes.fromhex(p["old"])) if "old" in p else 4)
                other_ranges.append((a, a + l))
            for my_name, ma, mb in ours:
                if my_name.endswith("_guard"):
                    continue
                for oa, ob in other_ranges:
                    self.assertFalse(ma < ob and oa < mb, f"{my_name} [{ma:#x},{mb:#x}) overlaps {path.name} [{oa:#x},{ob:#x})")

        # Ensure caves stay strictly < 0x00bc3f30 (Wave 1 ddxbase cave) and < 0x00bc4000 (.rodata XN=1)
        h32 = json.loads((DESIGNS / "hdmi32_zve10m2_v1.json").read_text(encoding="utf8"))
        pro = json.loads((DESIGNS / "hdmi32_pro_zve10m2_v1.json").read_text(encoding="utf8"))
        self.assertLessEqual(int(h32["summary"]["cave_range"][1], 16), 0x00BC3460)
        self.assertLessEqual(int(pro["summary"]["cave_range"][1], 16), 0x00BC35C0)
        self.assertLess(int(pro["summary"]["cave_range"][1], 16), 0x00BC3F30)

    def test_aarch64_elf_emulation_roundtrip_and_refusals(self):
        cpapp = find_cpapp()
        ram0 = make_ram_from_designs(cpapp)
        elves = {k: parse_elf64(zve10m2_run.S3 / zve10m2_run.WRITE_STEPS[k][0]) for k in ("M43", "M44", "M45", "Q46", "Q47", "Q48")}

        for check_k, apply_k, put_k, design_file in (
            ("M43", "M44", "M45", "hdmi32_zve10m2_v1.json"),
            ("Q46", "Q47", "Q48", "hdmi32_pro_zve10m2_v1.json"),
        ):
            d = json.loads((DESIGNS / design_file).read_text(encoding="utf8"))
            ram = bytearray(ram0)
            txt, st = run_elf_on_ram(elves[check_k], ram)
            self.assertEqual(st["mmap_rw"], 0)
            self.assertGreaterEqual(st["mmap_ro"], 1)
            self.assertEqual(len(st["dma_writes"]), 0)
            self.assertIn("verdict: READY:", txt)

            txt, st = run_elf_on_ram(elves[apply_k], ram)
            self.assertIn("DONE:", txt)
            if check_k == "Q46":
                self.assertEqual(st["dma_writes"][-1], int(d["sites"][-1]["ram_address"], 16) & ~63)

            txt, st = run_elf_on_ram(elves[check_k], ram)
            self.assertEqual(len(st["dma_writes"]), 0)
            self.assertIn("verdict: APPLIED:", txt)

            txt, _ = run_elf_on_ram(elves[apply_k], ram)
            self.assertIn("NOTHING TO DO", txt)

            txt, st = run_elf_on_ram(elves[put_k], ram)
            self.assertIn("DONE:", txt)
            if check_k == "Q46":
                self.assertEqual(st["dma_writes"][0], int(d["sites"][-1]["ram_address"], 16) & ~63)
            self.assertEqual(ram, ram0)

            txt, _ = run_elf_on_ram(elves[check_k], ram)
            self.assertIn("verdict: READY:", txt)

            ga = int(d["guards"][0]["ram_address"], 16)
            bad = bytearray(ram0)
            bad[ga - CP_RAM_BASE] ^= 0xFF
            txt, _ = run_elf_on_ram(elves[check_k], bad)
            self.assertIn("verdict: NOT READY:", txt)
            txt, st = run_elf_on_ram(elves[apply_k], bad)
            self.assertIn("nothing is written", txt)
            self.assertEqual(len(st["dma_writes"]), 0)

            fail_ram = bytearray(ram0)
            txt, _ = run_elf_on_ram(elves[apply_k], fail_ram, fail_on_write_num=3)
            self.assertIn("NOT DONE:", txt)
            self.assertEqual(fail_ram, ram0)

            rb_ram = bytearray(ram0)
            txt, _ = run_elf_on_ram(elves[apply_k], rb_ram, corrupt_readback_after=2)
            self.assertIn("NOT DONE:", txt)
            self.assertEqual(rb_ram, ram0)

        probe = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        probe.mem_map(0x10000000, 0x1000)
        probe.mem_map(0x30000000, 0x1000, UC_PROT_READ)
        probe.mem_write(0x10000000, struct.pack("<II", 0x39000020, 0xD65F03C0))
        probe.reg_write(UC_ARM64_REG_X0, 0xEE)
        probe.reg_write(UC_ARM64_REG_X1, 0x30000000)
        with self.assertRaises(UcError) as ctx:
            probe.emu_start(0x10000000, 0x10000008)
        self.assertEqual(ctx.exception.errno, UC_ERR_WRITE_PROT)

    def test_arm32_picture_ratio_hdmi_desqueeze_and_crop_via_elf_ram(self):
        cpapp = find_cpapp()
        self.assertIsNotNone(cpapp, "Set ZVE10II_FW_DIR (or ZVE10II_CPAPP_B) for Thumb-2 emulation")
        ram0 = make_ram_from_designs(cpapp)
        ram = bytearray(ram0)
        elves = {k: parse_elf64(zve10m2_run.S3 / zve10m2_run.WRITE_STEPS[k][0]) for k in ("M44", "M45")}
        txt, _ = run_elf_on_ram(elves["M44"], ram)
        self.assertIn("DONE:", txt)

        mu, STACK, STUB, STOP = make_thumb_uc(ram)
        rect_buf = STUB + 0x900

        def call_picture_ratio(panel_w, panel_h, panel_type, aspect_idx, fit):
            sp = STACK + 0x10000
            mu.mem_write(rect_buf, b"\x00" * 8)
            mu.mem_write(sp, struct.pack("<III", fit, 0, rect_buf))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R1, (panel_h << 16) | panel_w)
            mu.reg_write(UC_ARM_REG_R2, panel_type)
            mu.reg_write(UC_ARM_REG_R3, aspect_idx)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x1E0738 | 1, STOP, count=5000)
            return struct.unpack("<4H", mu.mem_read(rect_buf, 8))

        self.assertEqual(call_picture_ratio(1920, 1080, 2, 0, 0), (150, 0, 1620, 1080))
        self.assertEqual(call_picture_ratio(3840, 2160, 2, 0, 0), (300, 0, 3240, 2160))
        self.assertEqual(call_picture_ratio(1920, 1080, 2, 0, 3), (0, 0, 1920, 1080))
        self.assertEqual(call_picture_ratio(1920, 1080, 2, 2, 3), (0, 0, 1920, 1080))
        self.assertEqual(call_picture_ratio(720, 480, 1, 2, 0), (0, 0, 720, 480))

        # hdmi_desqueeze_ratio (0x1e0b38): ZV-E10 II 1.3x (1), 1.5x (2), 1.8x (3), 2.0x (4)
        # Test both output_type=8 / aspect_alt=2 (16:9 HDMI) and output_type=1 (tbb direct case 1)
        cases = (
            (1, 8, 1920, 1920, 1080, 48, 984),
            (2, 8, 1920, 1920, 1080, 114, 852),
            (3, 8, 1920, 1920, 1080, 184, 712),
            (4, 8, 1920, 1920, 1080, 220, 640),
            (1, 1, 1920, 1920, 1080, 48, 984),
            (2, 1, 1920, 1920, 1080, 114, 852),
            (3, 1, 1920, 1920, 1080, 184, 712),
            (4, 1, 1920, 1920, 1080, 220, 640),
            (1, 8, 1620, 1920, 1080, 124, 832),
            (2, 8, 1620, 1920, 1080, 180, 720),
            (3, 8, 1620, 1920, 1080, 240, 600),
            (4, 8, 1620, 1920, 1080, 270, 540),
            (1, 8, 3840, 3840, 2160, 96, 1968),
            (2, 8, 3840, 3840, 2160, 226, 1708),
            (4, 8, 3840, 3840, 2160, 440, 1280),
        )
        for code, aspect, out_w, panel_w, panel_h, exp_y, exp_h in cases:
            mu, STACK, STUB, STOP = make_thumb_uc(ram)
            obj = setup_fake_obj(mu, STUB, dsq_code=code, dsq_on=True, aspect=aspect, aspect_alt=2, interlace=0)
            out_r = STUB + 0x900
            mu.mem_write(out_r, struct.pack("<4H", (panel_w - out_w) // 2, 0, out_w, panel_h))
            sp = STACK + 0x10000
            mu.mem_write(sp, struct.pack("<I", obj))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R2, (panel_h << 16) | panel_w)
            mu.reg_write(UC_ARM_REG_R3, out_r)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x1E0B38 | 1, STOP, count=10000)
            _, y, _, h = struct.unpack("<4H", mu.mem_read(out_r, 8))
            self.assertEqual((y, h), (exp_y, exp_h), f"code={code} aspect={aspect} out_w={out_w}")

        # Verify 2.0x 4:3 centre crop at 0x68e0a2 is disabled on HDMI (r6==1) even with S16 applied
        for also_s16 in (False, True):
            r_crop = bytearray(ram)
            if also_s16:
                apply_design_to_ram(r_crop, "lcdfill_zve10m2_v1")
            mu, STACK, STUB, STOP = make_thumb_uc(r_crop)
            mu.mem_write(HDMI_FLAG_ADDR, bytes([1]))
            obj = setup_fake_obj(mu, STUB, dsq_code=4, dsq_on=True)
            rect_a = STUB + 0xB00
            rect_b = STUB + 0xB80
            mu.mem_write(rect_a, b"\x00" * 8 + struct.pack("<HHHHHH", 1920, 1080, 0, 0, 1920, 1080))
            mu.mem_write(rect_b, b"\x00" * 0x20)
            mu.reg_write(UC_ARM_REG_SP, STACK + 0x10000)
            mu.reg_write(UC_ARM_REG_R0, rect_a)
            mu.reg_write(UC_ARM_REG_R1, rect_b)
            mu.reg_write(UC_ARM_REG_R2, obj)
            mu.reg_write(UC_ARM_REG_R3, 2)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x68E0A2 | 1, STOP, count=5000)
            crop_w = struct.unpack_from("<H", mu.mem_read(rect_a, 0x14), 0x10)[0]
            self.assertEqual(crop_w, 1920)

        txt, _ = run_elf_on_ram(elves["M45"], ram)
        self.assertIn("DONE:", txt)
        self.assertEqual(ram, ram0)

    def test_arm32_hdmi32_pro_cave_and_hooks_via_elf_ram(self):
        cpapp = find_cpapp()
        self.assertIsNotNone(cpapp, "Set ZVE10II_FW_DIR (or ZVE10II_CPAPP_B) for Thumb-2 emulation")
        d = json.loads((DESIGNS / "hdmi32_pro_zve10m2_v1.json").read_text(encoding="utf8"))
        cave_addr = int(d["summary"]["cave_range"][0], 16)

        ram0 = make_ram_from_designs(cpapp)
        ram = bytearray(ram0)
        elves = {k: parse_elf64(zve10m2_run.S3 / zve10m2_run.WRITE_STEPS[k][0]) for k in ("Q47", "Q48")}
        txt, _ = run_elf_on_ram(elves["Q47"], ram)
        self.assertIn("DONE:", txt)
        mu, STACK, STUB, STOP = make_thumb_uc(ram)

        # Test pillarbox_rect_3x2 @ cave_addr
        rect_p = STUB + 0x900
        for (x, y, w, h), exp in (
            ((0, 0, 1920, 1080), (150, 0, 1620, 1080)),
            ((0, 0, 3840, 2160), (300, 0, 3240, 2160)),
            ((150, 0, 1620, 1080), (150, 0, 1620, 1080)),
            ((0, 0, 1440, 1080), (0, 60, 1440, 960)),
        ):
            mu.mem_write(rect_p, struct.pack("<4H", x, y, w, h))
            mu.reg_write(UC_ARM_REG_SP, STACK + 0x10000)
            mu.reg_write(UC_ARM_REG_R0, rect_p)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(cave_addr | 1, STOP, count=2000)
            self.assertEqual(struct.unpack("<4H", mu.mem_read(rect_p, 8)), exp)

        # Test Hook 1 @ 0x1e0954 (r0 = *(u16*)(orig_sp + 0x40), r11/fp = this)
        for drv, applied_h32, osd_flag, dsq_on, exp_rect, exp_stop in (
            (0x0830, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x2830, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x0880, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x0890, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x08C0, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x08D0, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x28C0, False, 0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x0810, True,  0, False, (150, 0, 1620, 1080), 0x1E0A18),
            (0x0810, False, 0, False, (0, 0, 1920, 1080),   0x1E0A18),
            (0x0820, False, 0, False, (0, 0, 1920, 1080),   0x1E0A18),
            (0x08C0, False, 0, True,  (0, 0, 1920, 1080),   0x1E09F2),
            (0x08C0, False, 1, False, (0, 0, 1920, 1080),   0x1E0A18),
        ):
            r2 = bytearray(ram)
            if applied_h32:
                apply_design_to_ram(r2, "hdmi32_zve10m2_v1")
            mu2, STACK2, STUB2, STOP2 = make_thumb_uc(r2)
            mu2.mem_write(DRIVE_MODE_ADDR, struct.pack("<H", drv))
            obj = setup_fake_obj(mu2, STUB2, dsq_code=(1 if dsq_on else 0), dsq_on=dsq_on)
            sp = STACK2 + 0x10000
            mu2.mem_write(sp + 0x48, struct.pack("<4H", 0, 0, 1920, 1080))
            mu2.reg_write(UC_ARM_REG_SP, sp)
            mu2.reg_write(UC_ARM_REG_R0, osd_flag)
            mu2.reg_write(UC_ARM_REG_R11, obj)
            mu2.emu_start(0x1E0954 | 1, exp_stop, count=5000)
            self.assertEqual(mu2.reg_read(UC_ARM_REG_PC), exp_stop)
            self.assertEqual(struct.unpack("<4H", mu2.mem_read(sp + 0x48, 8)), exp_rect)

        # Test Hook 2 @ 0x68c1d6..0x68c1dc: [sp, #0x20] holds panel_aspect, [sp, #0x40] holds OSD rect
        for panel_aspect, drv, dsq_on, exp_rect in (
            (2, 0x08C0, False, (150, 0, 1620, 1080)),
            (2, 0x0830, False, (150, 0, 1620, 1080)),
            (0, 0x08C0, False, (0, 0, 1440, 1080)),
            (2, 0x0810, False, (0, 0, 1920, 1080)),
            (2, 0x08C0, True,  (0, 0, 1920, 1080)),
        ):
            w_init = 1440 if panel_aspect == 0 else 1920
            mu2, STACK2, STUB2, STOP2 = make_thumb_uc(ram)
            mu2.mem_write(DRIVE_MODE_ADDR, struct.pack("<H", drv))
            seen_call = {}
            obj = setup_fake_obj(mu2, STUB2, dsq_code=(1 if dsq_on else 0), dsq_on=dsq_on, chunk_ret=seen_call)
            sp = STACK2 + 0x10000
            mu2.mem_write(sp + 0x20, struct.pack("<I", panel_aspect))
            mu2.mem_write(sp + 0x40, struct.pack("<4H", 0, 0, w_init, 1080))
            vtable = struct.unpack("<I", mu2.mem_read(obj, 4))[0]
            fn48c = struct.unpack("<I", mu2.mem_read(vtable + 0x48C, 4))[0]
            mu2.reg_write(UC_ARM_REG_SP, sp)
            mu2.reg_write(UC_ARM_REG_R4, obj)
            mu2.reg_write(UC_ARM_REG_R2, fn48c)
            mu2.emu_start(0x68C1D6 | 1, 0x68C1DC, count=5000)
            self.assertEqual(seen_call["r0"], obj)
            self.assertEqual(seen_call["r1"], sp + 0x40)
            self.assertEqual(seen_call["rect"], exp_rect)

        txt, _ = run_elf_on_ram(elves["Q48"], ram)
        self.assertIn("DONE:", txt)
        self.assertEqual(ram, ram0)

    def test_launchers_and_cli_selftest(self):
        for sh in (
            ROOT / "macos/hdmi32_apply.command",
            ROOT / "macos/hdmi32_putback.command",
            ROOT / "macos/hdmi32_pro_apply.command",
            ROOT / "macos/hdmi32_pro_putback.command",
            ROOT / "linux/hdmi32_apply.sh",
            ROOT / "linux/hdmi32_putback.sh",
            ROOT / "linux/hdmi32_pro_apply.sh",
            ROOT / "linux/hdmi32_pro_putback.sh",
        ):
            self.assertTrue(sh.is_file(), sh)
            self.assertTrue(sh.stat().st_mode & stat.S_IXUSR, f"{sh.name} not executable")
        for cmdf in (
            ROOT / "windows/hdmi32_apply.cmd",
            ROOT / "windows/hdmi32_putback.cmd",
            ROOT / "windows/hdmi32_pro_apply.cmd",
            ROOT / "windows/hdmi32_pro_putback.cmd",
        ):
            raw = cmdf.read_bytes()
            self.assertIn(b"\r\n", raw, f"{cmdf.name} missing CRLF")
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"{cmdf.name} has bare LF")

        for args in (
            ["hdmi32-check", "--dry-run"],
            ["hdmi32", "--dry-run"],
            ["hdmi32-putback", "--dry-run"],
            ["hdmi32-pro-check", "--dry-run"],
            ["hdmi32-pro", "--dry-run"],
            ["hdmi32-pro-putback", "--dry-run"],
            ["hdmi32-check", "--selftest"],
            ["hdmi32", "--selftest"],
            ["hdmi32-putback", "--selftest"],
            ["hdmi32-pro-check", "--selftest"],
            ["hdmi32-pro", "--selftest"],
            ["hdmi32-pro-putback", "--selftest"],
            ["apply", "--hdmi32", "--hdmi32-pro", "--selftest"],
            ["putback", "--hdmi32", "--hdmi32-pro", "--selftest"],
            ["screen", "--hdmi32", "--hdmi32-pro", "--selftest"],
        ):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), *args],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r.returncode, 0, f"{args} failed:\n{r.stdout}\n{r.stderr}")


if __name__ == "__main__":
    unittest.main()
