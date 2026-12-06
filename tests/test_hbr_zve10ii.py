"""Tests for ZV-E10 II 1.02 hbr_zve10m2_v1 (B19 / B20): 200/300 Mbps for 40 4K Long-GOP profiles.

OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (ZV-E10 II, 1.02), volatile RAM only.
"""
import json
import os
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
sys.path.insert(0, str(CT6))
import ct1_common as c  # noqa: E402
import zve10m2_apply  # noqa: E402
import zve10m2_run  # noqa: E402

DESIGN = ROOT / "windows/tools/modding/designs/og_highbitrate_zve10m2_v1.json"
HEADER = CT6 / "helper/expected_mp_hbr_zve10m2_v1.h"
LOAD0 = 0x2BCF54
AVCAM_PHYS = 0x401000000


def _resolve_fw_paths():
    lm_p = os.environ.get("ZVE10II_LIBMPR") or os.environ.get("ZVE10M2_LIBMPR")
    av_p = os.environ.get("ZVE10II_AVCAM") or os.environ.get("ZVE10M2_AVCAM")
    fw_dir = os.environ.get("ZVE10II_FW_DIR") or os.environ.get("ZVE10M2_FW_DIR") or os.environ.get("ZVE10M2_FW_DEV")
    if not lm_p and fw_dir:
        for rel in ("nflasha15_unpacked/lib/libmpr.so", "nflasha15/lib/libmpr.so", "libmpr.so"):
            cand = Path(fw_dir) / rel
            if cand.is_file():
                lm_p = str(cand)
                break
    if not av_p and fw_dir:
        for rel in ("nflasha3_unpacked/av-cam.bin", "nflasha3/av-cam.bin", "av-cam.bin"):
            cand = Path(fw_dir) / rel
            if cand.is_file():
                av_p = str(cand)
                break
    return lm_p, av_p


def parse_mp_header(path: Path):
    txt = path.read_text(encoding="utf8")
    first = int(re.search(r"#define\s+MP_AV_FIRST\s+0x([0-9a-fA-F]+)UL", txt).group(1), 16)
    span = int(re.search(r"#define\s+MP_AV_BYTES\s+0x([0-9a-fA-F]+)UL", txt).group(1), 16)
    tables = {}
    for name in ("mp_av", "mp_lm"):
        m = re.search(rf"static const struct mp_site {name}\[\]\s*=\s*\{{(.*?)\}};", txt, re.S)
        rows = []
        for off_s, ln_s, kd_s, st_s, ch_s in re.findall(
            r"\{\s*0x([0-9a-fA-F]+),\s*(\d+),\s*(\d+),\s*\{\s*([^}]+)\},\s*\{\s*([^}]+)\}\s*\}", m.group(1)
        ):
            ln = int(ln_s)
            st = bytes(int(x.strip(), 16) for x in st_s.split(","))[:ln]
            ch = bytes(int(x.strip(), 16) for x in ch_s.split(","))[:ln]
            rows.append((int(off_s, 16), ln, int(kd_s), st, ch))
        tables[name] = rows
    return first, span, tables


def emu_mp_so(so_path: Path, lm_mem: bytes, av_mem: bytes, av_read_override=None):
    from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_INTR
    from unicorn import arm64_const as A

    X = lambda n: getattr(A, f"UC_ARM64_REG_X{n}")
    elf = so_path.read_bytes()
    assert elf[:4] == b"\x7fELF" and struct.unpack_from("<H", elf, 0x12)[0] == 183 and len(elf) <= 65520
    off, es, num = struct.unpack_from("<Q", elf, 0x20)[0], *struct.unpack_from("<HH", elf, 0x36)
    ph = [struct.unpack_from("<IIQQQQQQ", elf, off + k * es) for k in range(num)]
    SO, LIB, AVVA, STACK, STOP = 0x10000000, 0x7F00000000, 0x60000000, 0x40000000, 0x50000000
    lib_map_sz = (LOAD0 + 0xFFF) & ~0xFFF
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, size in ((SO, 0x100000), (LIB, lib_map_sz), (AVVA, 0x100000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(base, size)
    for p in ph:
        if p[0] == 1:
            mu.mem_write(SO + p[3], elf[p[2]:p[2] + p[5]])
    mu.mem_write(LIB, lm_mem[:LOAD0].ljust(lib_map_sz, b"\0"))
    av_buf = bytearray(av_mem)

    dyn = next(p for p in ph if p[0] == 2)
    tags = {}
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", elf, o)
        if t == 0:
            break
        assert t != 1
        tags[t] = v
    va2off = lambda va: next(p[2] + va - p[3] for p in ph if p[0] == 1 and p[3] <= va < p[3] + p[5])
    for t, s in ((7, 8), (23, 2)):
        for o in range(va2off(tags[t]), va2off(tags[t]) + tags[s], 24) if t in tags else ():
            where, info, add = struct.unpack_from("<QQq", elf, o)
            assert info & 0xFFFFFFFF == 1027
            mu.mem_write(SO + where, struct.pack("<Q", SO + add))
    ctor = struct.unpack("<Q", mu.mem_read(SO + tags[25], 8))[0]

    st = {"out": bytearray(), "lm_writes": [], "files": {}, "next": 10, "av": None, "pread_hits": 0}
    maps = f"7f00000000-{LIB + lib_map_sz:x} r-xp 00000000 fd:00 42 /usr/lib/libmpr.so\n".encode()

    def cstr(va):
        out = bytearray()
        while (ch := mu.mem_read(va + len(out), 1)[0]):
            out.append(ch)
        return out.decode()

    def svc(uc, *_):
        nr, a = uc.reg_read(X(8)), [uc.reg_read(X(i)) for i in range(6)]
        ret = 0
        if nr == 56:
            ret = st["next"]
            st["next"] += 1
            st["files"][ret] = [cstr(a[1]), 0]
        elif nr == 57:
            st["files"].pop(a[0])
        elif nr == 63:
            name, pos = st["files"][a[0]]
            chunk = maps[pos:pos + a[2]] if name == "/proc/self/maps" else b""
            if chunk:
                uc.mem_write(a[1], chunk)
            st["files"][a[0]][1] += len(chunk)
            ret = len(chunk)
        elif nr == 64:
            st["out"] += uc.mem_read(a[1], a[2])
            ret = a[2]
        elif nr == 67:
            o = a[3] - AVCAM_PHYS
            if st["av"] is not None:
                mo, mn = st["av"]
                av_buf[mo:mo + mn] = bytes(uc.mem_read(AVVA, mn))
            data = bytes(av_buf[o:o + a[2]])
            if av_read_override is not None and o == av_read_override[0]:
                st["pread_hits"] += 1
                if st["pread_hits"] == av_read_override[1]:
                    data = bytes(b ^ 0xFF for b in data)
            uc.mem_write(a[1], data)
            ret = a[2]
        elif nr == 68:
            st["lm_writes"].append(a[3] - LIB)
            uc.mem_write(a[3], bytes(uc.mem_read(a[1], a[2])))
            ret = a[2]
        elif nr == 222:
            mo = a[5] - AVCAM_PHYS
            st["av"] = (mo, a[1])
            uc.mem_write(AVVA, bytes(av_buf[mo:mo + a[1]]))
            ret = AVVA
        elif nr == 215:
            mo, mn = st["av"]
            av_buf[mo:mo + mn] = bytes(uc.mem_read(AVVA, mn))
            st["av"] = None
        elif nr in (61, 175):
            ret = 0
        else:
            raise AssertionError(f"unhandled syscall {nr}")
        uc.reg_write(X(0), ret & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, svc)
    mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0xF0000)
    mu.reg_write(A.UC_ARM64_REG_LR, STOP)
    mu.emu_start(ctor, STOP, count=200_000_000)
    assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP and not st["files"] and st["av"] is None
    lm_after = bytes(mu.mem_read(LIB, LOAD0)) + lm_mem[LOAD0:]
    return st["out"].decode(), lm_after, bytes(av_buf), st["lm_writes"]


class TestHbrZve10ii(unittest.TestCase):
    def test_pins_and_levels(self):
        self.assertIn("B19", zve10m2_run.WRITE_STEPS)
        self.assertIn("B20", zve10m2_run.WRITE_STEPS)
        self.assertEqual(zve10m2_run.LEVELS["B19"], 4519)
        self.assertEqual(zve10m2_run.LEVELS["B20"], 4520)
        for step in ("B19", "B20"):
            name, sha = zve10m2_run.PINS[step]
            p = zve10m2_run.S3 / name
            self.assertTrue(p.is_file(), name)
            raw = p.read_bytes()
            self.assertLessEqual(len(raw), 65520)
            self.assertEqual(c.sha256(raw), sha)

    def test_zve10m2_run_selftest(self):
        for step in ("B19", "B20"):
            r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "zve10m2_run.py"), step, "--selftest"],
                               capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_zve10m2_apply_dry_run_and_selftest(self):
        for args in (
            ["hbr", "--selftest"],
            ["hbr-putback", "--selftest"],
            ["apply", "--hbr", "--dry-run"],
            ["putback", "--hbr", "--dry-run"],
        ):
            r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py")] + args,
                               capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "zve10m2_apply.py"), "apply57", "--hbr", "--dry-run"],
                           capture_output=True, text=True, check=False)
        self.assertNotEqual(r.returncode, 0)

    def test_design_non_overlap_and_k19_crosscheck(self):
        d = json.loads(DESIGN.read_text(encoding="utf8"))
        patches = d["patches"]
        self.assertEqual(len(patches), 160)
        self.assertEqual(d["crosscheck_k19"], {"identical": 60, "different": 0})
        spans = [(int(p["file_off"], 16), len(p["old"]) // 2) for p in patches]
        designs_dir = ROOT / "windows/tools/modding/designs"
        for fname in ("ogfile2560_hs_s_zve10m2_v1.json", "ogfile2560_hs_s_zve10m2_v2.json"):
            for p in json.loads((designs_dir / fname).read_text(encoding="utf8")).get("patches", []):
                if p.get("binary") == "av-cam.bin":
                    a, n = int(p["file_off"], 16), len(p["old"]) // 2
                    self.assertFalse(any(a < s + m and s < a + n for s, m in spans), f"{fname} overlaps at {a:#x}")
        k19 = json.loads((designs_dir / "ogfile57r300m1_zve10m2_v4.json").read_text(encoding="utf8"))
        k19_map = {int(p["file_off"], 16): p["new"] for p in k19["patches"] if p.get("binary") == "av-cam.bin"}
        same = sum(1 for p in patches if int(p["file_off"], 16) in k19_map and k19_map[int(p["file_off"], 16)] == p["new"])
        diff = sum(1 for p in patches if int(p["file_off"], 16) in k19_map and k19_map[int(p["file_off"], 16)] != p["new"])
        self.assertEqual((same, diff), (60, 0))

    def test_launchers_and_contrib_present(self):
        for name in ("hbr_apply", "hbr_putback"):
            self.assertTrue((ROOT / "macos" / (name + ".command")).is_file(), name)
            self.assertTrue(os.access(ROOT / "macos" / (name + ".command"), os.X_OK), name)
            self.assertTrue((ROOT / "windows" / (name + ".cmd")).is_file(), name)
            self.assertTrue((ROOT / "linux" / (name + ".sh")).is_file(), name)
            self.assertTrue(os.access(ROOT / "linux" / (name + ".sh"), os.X_OK), name)
            self.assertIn(b"\r\n", (ROOT / "windows" / (name + ".cmd")).read_bytes(), name)
        base = ROOT / "contrib/zve10ii/hbr"
        for name in ("build_hbr.py", "og_highbitrate_zve10m2_v1.json", "expected_mp_hbr_zve10m2_v1.h", "emulation_result_hbr.txt", "README.md"):
            self.assertTrue((base / name).is_file(), name)

    def test_compiled_elf_unicorn_emulation(self):
        first, span, tables = parse_mp_header(HEADER)
        lm = bytearray(LOAD0)
        av = bytearray(first + span)
        for off, ln, _, st, _ in tables["mp_lm"]:
            lm[off:off + ln] = st
        for off, ln, _, st, _ in tables["mp_av"]:
            av[off:off + ln] = st
        lm_stock, av_stock = bytes(lm), bytes(av)
        av_exp = bytearray(av_stock)
        for off, ln, kd, _, ch in tables["mp_av"]:
            if kd == 1:
                av_exp[off:off + ln] = ch
        av_exp = bytes(av_exp)

        b19 = zve10m2_run.S3 / "libJit_zve10m2_hbr19.so"
        b20 = zve10m2_run.S3 / "libJit_zve10m2_hbr20.so"

        rep, lm1, av1, w = emu_mp_so(b19, lm_stock, av_stock)
        self.assertIn("DONE: every site holds the target bytes (apply)", rep)
        self.assertEqual((lm1, av1, len(w)), (lm_stock, av_exp, 0))

        rep, lm2, av2, w = emu_mp_so(b19, lm1, av1)
        self.assertIn("NOTHING TO DO", rep)
        self.assertEqual((lm2, av2, len(w)), (lm_stock, av1, 0))

        rep, lm3, av3, w = emu_mp_so(b20, lm1, av1)
        self.assertIn("DONE: every site holds the target bytes (put back)", rep)
        self.assertEqual((lm3, av3, len(w)), (lm_stock, av_stock, 0))

        rep, lm4, av4, w = emu_mp_so(b20, lm3, av3)
        self.assertIn("NOTHING TO DO", rep)
        self.assertEqual((lm4, av4, len(w)), (lm_stock, av_stock, 0))

        first_site = next(off for off, _, kd, _, _ in tables["mp_av"] if kd == 1)
        last_site = next(off for off, _, kd, _, _ in reversed(tables["mp_av"]) if kd == 1)
        for is_av, at in ((False, 0x04), (True, 0x3A643C + 0x50), (True, 0x3BDD58 + 0x04), (True, first_site), (True, last_site)):
            blm, bav = bytearray(lm_stock), bytearray(av_stock)
            (bav if is_av else blm)[at] ^= 1
            rep, lma, ava, w = emu_mp_so(b19, bytes(blm), bytes(bav))
            self.assertIn("nothing is written", rep)
            self.assertEqual((lma, ava, len(w)), (bytes(blm), bytes(bav), 0))

        for so, bav in ((b19, av_stock), (b20, av_exp)):
            rep, lma, ava, w = emu_mp_so(so, lm_stock, bav, av_read_override=(last_site, 2))
            self.assertIn("NOT DONE: a step failed", rep)
            self.assertEqual((lma, ava, len(w)), (lm_stock, bav, 0))

    def test_real_firmware_verify_only(self):
        lm_p, av_p = _resolve_fw_paths()
        if not (lm_p and av_p and Path(lm_p).is_file() and Path(av_p).is_file()):
            self.skipTest("ZVE10II_FW_DIR / ZVE10II_LIBMPR / ZVE10II_AVCAM not set")
        env = os.environ.copy()
        env["ZVE10II_LIBMPR"] = lm_p
        env["ZVE10II_AVCAM"] = av_p
        r = subprocess.run([sys.executable, "-B", str(ROOT / "contrib/zve10ii/hbr/build_hbr.py"), "--verify-only"],
                           capture_output=True, text=True, check=False, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ALL PASS", r.stdout)


if __name__ == "__main__":
    unittest.main()
