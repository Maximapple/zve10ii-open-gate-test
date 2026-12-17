"""Offline test of libJit_zve10m2_SD61.so vs libJit_zve10m2_check.so in Unicorn.

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
import re
import struct
import sys
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR
from unicorn import arm64_const as R
from unicorn.arm64_const import *  # noqa: F403

HERE = Path(__file__).resolve().parent
SDB = HERE.parent
KIT = SDB.parent
CODE, STACK, HEAP = 0x400000, 0x70000000, 0x80000000
APP = {"/libmpr.so": 0x7F5CF00000, "/libsencore.so": 0x7F60000000, "/libJiritsu.so": 0x7F61000000}
LIBSIZE = 0x336000
RESULT = "/tmp_wbshd/readcheck_result.txt"


def _int_list(s):
    return [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", s)]


def tables():
    txt = (KIT / "zve10m2_expected.h").read_text(encoding="utf8")
    arrays = {}
    for name, body in re.findall(r"static const unsigned char (\w+)\[\]\s*=\s*\{([^}]+)\};", txt):
        arrays[name] = bytes(_int_list(body))

    id_files = []
    mid = re.search(r"id_files\[\]\s*=\s*\{(.*?)\};", txt, re.S)
    assert mid
    for nm, body in re.findall(r'\{\s*"([^"]+)"\s*,\s*\{([^}]+)\}\s*\}', mid.group(1)):
        id_files.append((nm, bytes(_int_list(body))))

    mp_alts = int(re.search(r"#define MP_ALTS (\d+)", txt).group(1))
    lm_count = int(re.search(r"#define LM_SPANS (\d+)", txt).group(1))
    raw = arrays["lm_spans"]
    lm_spans, pos = [], 0
    for _ in range(lm_count):
        off = struct.unpack_from("<I", raw, pos)[0]
        ln = raw[pos + 4]
        has = raw[pos + 5]
        pos += 6
        stock = raw[pos : pos + ln]
        pos += ln
        alts = {}
        for k in range(mp_alts):
            if has & (1 << k):
                alts[k] = raw[pos : pos + ln]
                pos += ln
        lm_spans.append({"offset": off, "length": ln, "has": has, "stock": stock, "alts": alts})

    mcp = re.search(r"cp_sites\[\]\s*=\s*\{(.*?)\};", txt, re.S)
    assert mcp
    cp_sites = re.findall(r'\{\s*"([^"]+)"', mcp.group(1))
    return {"id_files": id_files, "lm_spans": lm_spans, "cp_sites": cp_sites}


class Camera:
    def __init__(self, t, applied_design=None, apps=(543,)):
        self.apps = list(apps)
        self.libs = {n: b"\x5a" + bytes(4095) for n, _ in t["id_files"]}
        lm = bytearray(LIBSIZE)
        for e in t["lm_spans"]:
            val = e["alts"].get(applied_design, e["stock"]) if applied_design is not None else e["stock"]
            lm[e["offset"] : e["offset"] + e["length"]] = val
        self.app_lm = bytes(lm)
        self.written = {}

    def maps(self, who):
        libs = APP if who == "app" else {}
        return b"".join(b"%x-%x r-xp 00000000 b3:0f 100 /usr/lib%s\n" % (b, b + LIBSIZE, n.encode()) for n, b in libs.items())

    def app_read(self, addr, n):
        for name, b in APP.items():
            if b <= addr < b + (LIBSIZE if name == "/libmpr.so" else 0x1000):
                data = self.app_lm if name == "/libmpr.so" else self.libs[name]
                off = addr - b
                return data[off : off + n]
        return None


class Run:
    def __init__(self, lib, cam, self_has_lm=False, self_is_app=False):
        self.lib, self.cam, self.self_has_lm, self.self_is_app = lib, cam, self_has_lm, self_is_app
        self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        self.uc.mem_map(0, 0x400000)
        self.uc.mem_map(0x400000, 0x200000)
        self.uc.mem_map(STACK, 0x100000)
        self.uc.mem_map(HEAP, 0x4000000)
        self.uc.mem_map(APP["/libmpr.so"], (LIBSIZE + 0xFFF) & ~0xFFF)
        self.uc.mem_write(APP["/libmpr.so"], cam.app_lm[: (LIBSIZE + 0xFFF) & ~0xFFF])
        for nm in ("/libsencore.so", "/libJiritsu.so"):
            self.uc.mem_map(APP[nm], 0x1000)
            self.uc.mem_write(APP[nm], cam.libs[nm])
        self.load(lib)
        self.fds, self.next_fd, self.out, self.wrote, self.maps_made = {}, 3, bytearray(), [], []
        self.uc.hook_add(UC_HOOK_INTR, self.syscall)

        def on_import(uc, address, size, _):
            if address == self.alloc:
                a = HEAP + len(self.maps_made) * 0x1000
                self.maps_made.append(a)
                uc.mem_write(uc.reg_read(UC_ARM64_REG_X1), struct.pack("<I", len(self.maps_made)))
                uc.reg_write(UC_ARM64_REG_X0, a)
                uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
            elif address in (self.free, self.xfer):
                uc.reg_write(UC_ARM64_REG_X0, 0)
                uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))

        self.uc.hook_add(UC_HOOK_CODE, on_import, begin=0x100, end=0x130)

    def load(self, lib):
        e_phoff, = struct.unpack_from("<Q", lib, 32)
        e_phentsize, e_phnum = struct.unpack_from("<HH", lib, 54)
        loads, dyn = [], None
        for i in range(e_phnum):
            t, fl, off, va, _, fsz, msz, _ = struct.unpack_from("<IIQQQQQQ", lib, e_phoff + i * e_phentsize)
            if t == 1:
                loads.append((va, off, fsz))
                self.uc.mem_write(CODE + va, lib[off : off + fsz])
            elif t == 2:
                dyn = (off, fsz)
        v2o = lambda va: next(va - v + o for v, o, n in loads if v <= va < v + n)
        d = {}
        for k in range(0, dyn[1], 16):
            tag, val = struct.unpack_from("<qQ", lib, dyn[0] + k)
            if tag == 0:
                break
            d.setdefault(tag, val)
        st = v2o(d[5])
        s = lambda o: lib[st + o : lib.find(b"\0", st + o)].decode()
        so = v2o(d[6])
        self.alloc, self.free, self.xfer = 0x100, 0x110, 0x120
        for a in (self.alloc, self.free, self.xfer):
            self.uc.mem_write(a, struct.pack("<I", 0xD65F03C0))
        imps = {"_Z9dmm_allocjPj": self.alloc, "_Z8dmm_freej": self.free, "sen_dma_transfer": self.xfer}
        for tag, sz in ((7, 8), (23, 2)):
            if tag in d:
                o = v2o(d[tag])
                for j in range(0, d[sz], 24):
                    ro, ri, ra = struct.unpack_from("<QQq", lib, o + j)
                    tp, sym = ri & 0xFFFFFFFF, ri >> 32
                    if tp == 1027:
                        v = CODE + ra
                    elif tp in (1025, 1026):
                        name_off = struct.unpack_from("<I", lib, so + sym * 24)[0]
                        v = imps[s(name_off)]
                    else:
                        raise SystemExit("reloc %d" % tp)
                    self.uc.mem_write(CODE + ro, struct.pack("<Q", v))
        self.init_array = CODE + d[25]

    def rstr(self, va):
        b = bytes(self.uc.mem_read(va, 256))
        return b[: b.index(0)].decode("utf8", "replace")

    def syscall(self, uc, _intno, _):
        nr = uc.reg_read(UC_ARM64_REG_X8)
        x = [uc.reg_read(getattr(R, "UC_ARM64_REG_X%d" % i)) for i in range(6)]
        if nr == 56:
            ret = self.do_open(self.rstr(x[1]), x[2])
        elif nr == 57:
            self.fds.pop(x[0], None)
            ret = 0
        elif nr == 63:
            f = self.fds[x[0]]
            chunk = f[1][f[2] : f[2] + x[2]]
            f[2] += len(chunk)
            uc.mem_write(x[1], chunk)
            ret = len(chunk)
        elif nr == 64:
            f = self.fds[x[0]]
            d = bytes(uc.mem_read(x[1], x[2]))
            if f[0] == RESULT:
                self.out.extend(d)
            self.wrote.append(f[0])
            ret = len(d)
        elif nr == 67:
            f = self.fds[x[0]]
            if f[0] == "mem":
                b = self.cam.app_read(x[3], x[2])
                if b is None or len(b) != x[2]:
                    ret = -14
                else:
                    uc.mem_write(x[1], b)
                    ret = len(b)
            else:
                ret = 0
        elif nr == 61:
            f = self.fds[x[0]]
            if f[2] >= len(f[1]):
                ret = 0
            else:
                buf = bytearray()
                while f[2] < len(f[1]):
                    nm = f[1][f[2]].encode() + b"\0"
                    rl = (19 + len(nm) + 7) & ~7
                    if len(buf) + rl > x[2]:
                        break
                    rec = struct.pack("<QqHB", f[2] + 1, f[2] + 1, rl, 4) + nm
                    buf.extend(rec.ljust(rl, b"\0"))
                    f[2] += 1
                uc.mem_write(x[1], bytes(buf))
                ret = len(buf)
        elif nr == 222:
            ret = HEAP + 0x100000
            uc.mem_write(ret, bytes(x[1]))
        elif nr == 215:
            ret = 0
        else:
            raise SystemExit("syscall %d" % nr)
        uc.reg_write(UC_ARM64_REG_X0, ret & 0xFFFFFFFFFFFFFFFF)

    def do_open(self, path, flags):
        fd = self.next_fd
        self.next_fd += 1
        if path == RESULT:
            self.fds[fd] = [RESULT, bytearray(), 0]
            return fd
        if path == "/proc":
            self.fds[fd] = ["dir", [str(p) for p in self.cam.apps] + ["1000", "1"], 0]
            return fd
        parts = path.split("/")
        pid = 999 if len(parts) >= 4 and parts[2] == "self" else (int(parts[2]) if len(parts) >= 3 and parts[1] == "proc" and parts[2].isdigit() else -1)
        if len(parts) >= 4 and parts[1] == "proc" and path.endswith("/comm"):
            nm = b"im.elf\n" if pid in self.cam.apps else (b"busybox\n" if pid == 1000 else b"init\n")
            self.fds[fd] = ["file", nm, 0]
            return fd
        if len(parts) >= 4 and parts[1] == "proc" and path.endswith("/maps"):
            who = "app" if (pid in self.cam.apps or (pid == 999 and self.self_is_app)) else "self"
            maps = self.cam.maps(who)
            if who == "self" and self.self_has_lm:
                maps += b"%x-%x r-xp 00000000 b3:0f 100 /usr/lib/libmpr.so\n" % (0x9000000000, 0x9000000000 + LIBSIZE)
            self.fds[fd] = ["file", maps, 0]
            return fd
        if len(parts) >= 4 and parts[1] == "proc" and path.endswith("/mem"):
            self.fds[fd] = ["mem", pid, 0]
            return fd
        if path == "/dev/mem":
            self.fds[fd] = ["file", bytes(1 << 20), 0]
            return fd
        if path in ("/proc/version", "/proc/cmdline", "/proc/iomem", "/proc/mounts", "/proc/modules", "/proc/meminfo", "/proc/self/status"):
            self.fds[fd] = ["file", b"\n", 0]
            return fd
        for n, b in self.cam.libs.items():
            if path.endswith(n):
                self.fds[fd] = ["file", b, 0]
                return fd
        return -2

    def go(self):
        ctor = struct.unpack_from("<Q", self.uc.mem_read(self.init_array, 8))[0]
        self.uc.reg_write(UC_ARM64_REG_SP, STACK + 0xF0000)
        self.uc.reg_write(UC_ARM64_REG_LR, 0)
        return self.uc.emu_start(ctor, 0, count=40_000_000)


def run(lib, cam, self_has_lm=False, self_is_app=False):
    r = Run(lib, cam, self_has_lm, self_is_app)
    r.go()
    return bytes(r.out).decode("utf8", "replace"), r


def lm_lines(text):
    return [ln for ln in text.splitlines() if ln.startswith("lm ")]


def main():
    t = tables()
    sd61 = (SDB / "libJit_zve10m2_SD61.so").read_bytes()
    check_path = KIT / "libJit_zve10m2_check.so"
    print("SD61 %d bytes; %d lm_spans, %d coprocessor sites\n" % (len(sd61), len(t["lm_spans"]), len(t["cp_sites"])))
    ok = True

    def assert_only_result(r):
        wrote = set(r.wrote) - {RESULT}
        return not wrote

    if check_path.is_file():
        check = check_path.read_bytes()
        text, r = run(check, Camera(t), self_is_app=True)
        lm = lm_lines(text)
        c1 = len(lm) == len(t["lm_spans"]) and all(x.endswith("STOCK") for x in lm) and assert_only_result(r)
        print("%-16s %s (%d spans)" % ("kit-check-app", "PASS" if c1 else "FAIL", len(lm)))
        ok &= c1

        text, r = run(check, Camera(t), self_has_lm=False)
        lm = lm_lines(text)
        c2 = bool(lm) and all("NOT MAPPED" in x for x in lm) and assert_only_result(r)
        print("%-16s %s" % ("kit-check-self", "PASS" if c2 else "FAIL"))
        ok &= c2

    text, r = run(sd61, Camera(t))
    lm = lm_lines(text)
    c3 = len(lm) == len(t["lm_spans"]) and all(x.endswith("STOCK") for x in lm) and "process 543" in text and assert_only_result(r)
    print("%-16s %s (%d spans)" % ("sd61-app", "PASS" if c3 else "FAIL", len(lm)))
    ok &= c3

    text, r = run(sd61, Camera(t, applied_design=1))
    lm = lm_lines(text)
    c4 = len(lm) == len(t["lm_spans"]) and all("  DESIGNS " in x for x in lm) and assert_only_result(r)
    print("%-16s %s (%d spans)" % ("sd61-applied", "PASS" if c4 else "FAIL", len(lm)))
    ok &= c4

    text, r = run(sd61, Camera(t, apps=()))
    lm = lm_lines(text)
    c5 = any("im.elf" in x for x in text.splitlines()) and not any(x.endswith("STOCK") for x in lm) and assert_only_result(r)
    print("%-16s %s" % ("sd61-noapp", "PASS" if c5 else "FAIL"))
    ok &= c5

    text, r = run(sd61, Camera(t, apps=(543, 544)))
    lm = lm_lines(text)
    c6 = any("more than one process" in x for x in text.splitlines()) and not any("  STOCK" in x or "  DESIGNS " in x for x in lm) and assert_only_result(r)
    print("%-16s %s" % ("sd61-two", "PASS" if c6 else "FAIL"))
    ok &= c6

    print("\n%s" % ("ALL PASS" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
