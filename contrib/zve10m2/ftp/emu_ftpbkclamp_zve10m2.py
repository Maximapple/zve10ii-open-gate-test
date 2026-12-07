"""Unicorn verification harness for ftpbkclamp_zve10m2_v1 (T36/T37/T38) and bkclamp3 (I37) stacking."""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import *

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftp_emu_common as C  # noqa: E402

HEADER = HERE / "expected_pb_ftpbkclamp_zve10m2_v1.h"
WRAPPER = 0x031B49F8
PLT_STUB = 0x016109B0
WRAPPER_CALLERS = (0x02CD0A50, 0x02CD1598, 0x02CE1F94)
CALLER4_BRANCH = 0x02CE2374
THREAD_STP = 0x031B4974
BKID_FTP_FUNC = 0x02CF0C27
BKID_AUTO_FTP = 0x02CF0C05


def parse_header():
    txt = HEADER.read_text(encoding="ascii")
    m = re.search(r"static const struct pb_site pb_s0\[\d+\] = \{(.*?)\};", txt, re.S)
    sites = []
    for line in m.group(1).splitlines():
        mm = re.match(r"\s*\{\s*0x([0-9a-f]+),\s*(\d+),\s*(\d+),\s*\{([^}]+)\},\s*\{([^}]+)\}", line)
        if not mm:
            continue
        off, ln, kind = int(mm.group(1), 16), int(mm.group(2)), int(mm.group(3))
        stock = bytes(int(x, 16) for x in mm.group(4).split(","))[:ln]
        chg = bytes(int(x, 16) for x in mm.group(5).split(","))[:ln]
        sites.append((off, ln, kind, stock, chg))
    return sites


def live_test(appfw_raw: bytes, so37: Path, so_bkw3: Path | None) -> int:
    checks = 0
    modes = ("solo",) if so_bkw3 is None else ("solo", "ftpbkclamp+bkclamp3", "bkclamp3+ftpbkclamp")
    for mode in modes:
        uc = C.make_camera_uc(appfw_raw)
        if mode == "solo":
            out, _ = C.run_elf_ctor(uc, so37, appfw_raw)
            assert "DONE: every site holds the target bytes (apply)" in out
        elif mode == "ftpbkclamp+bkclamp3":
            assert "DONE:" in C.run_elf_ctor(uc, so37, appfw_raw)[0]
            assert "DONE:" in C.run_elf_ctor(uc, so_bkw3, appfw_raw)[0]
        else:
            assert "DONE:" in C.run_elf_ctor(uc, so_bkw3, appfw_raw)[0]
            assert "DONE:" in C.run_elf_ctor(uc, so37, appfw_raw)[0]

        plt0 = struct.unpack("<I", bytes(uc.mem_read(C.BASE + PLT_STUB, 4)))[0]
        if mode == "solo":
            assert plt0 == struct.unpack_from("<I", appfw_raw, PLT_STUB)[0]
        else:
            assert plt0 != struct.unpack_from("<I", appfw_raw, PLT_STUB)[0]

        FAKE_BK_WRITE = C.STOP_LR + 0x100
        uc.mem_write(FAKE_BK_WRITE, b"\xc0\x03\x5f\xd6")
        uc.mem_write(C.BASE + 0x050FBCC0, struct.pack("<Q", FAKE_BK_WRITE))

        buf_va = C.STACK_TOP - 0x20000
        frame_va = C.STACK_TOP - 0x18000

        cases = [
            (BKID_FTP_FUNC, 0x00, 0x01),
            (BKID_FTP_FUNC, 0x01, 0x01),
            (BKID_FTP_FUNC, 0x02, 0x02),
            (BKID_AUTO_FTP, 0x00, 0x01),
            (BKID_AUTO_FTP, 0x01, 0x01),
            (0x02CF0001, 0x00, 0x00),
            (0x02CF0C26, 0x00, 0x00),
            (0x02CF0C2F, 0x00, 0x00),
            (0x02CF0C0D, 0x00, 0x00),
        ]

        for caller in WRAPPER_CALLERS:
            call_va = C.BASE + caller
            for bkid, orig_val, exp_val in cases:
                uc.mem_write(buf_va, struct.pack("<Q", orig_val))
                uc.reg_write(UC_ARM64_REG_SP, C.STACK_TOP)
                uc.reg_write(UC_ARM64_REG_X0, bkid)
                uc.reg_write(UC_ARM64_REG_X1, buf_va)
                uc.reg_write(UC_ARM64_REG_X2, 1)
                uc.emu_start(call_va, FAKE_BK_WRITE, count=256)
                assert uc.reg_read(UC_ARM64_REG_PC) == FAKE_BK_WRITE
                ha = uc.reg_read(UC_ARM64_REG_X0) & 0xFFFF
                it = uc.reg_read(UC_ARM64_REG_X1) & 0xFFFF
                bp = uc.reg_read(UC_ARM64_REG_X2)
                got = struct.unpack("<Q", bytes(uc.mem_read(bp, 8)))[0]
                assert (ha, it, got & 0xFF) == (bkid >> 16, bkid & 0xFFFF, exp_val)
                assert struct.unpack("<Q", bytes(uc.mem_read(buf_va, 8)))[0] == orig_val
                if bkid in (BKID_FTP_FUNC, BKID_AUTO_FTP) and orig_val == 0:
                    assert bp != buf_va
                else:
                    assert bp == buf_va
                checks += 1

            uc.reg_write(UC_ARM64_REG_SP, C.STACK_TOP)
            uc.reg_write(UC_ARM64_REG_X0, BKID_FTP_FUNC)
            uc.reg_write(UC_ARM64_REG_X1, 0)
            uc.reg_write(UC_ARM64_REG_X2, 1)
            uc.emu_start(call_va, FAKE_BK_WRITE, count=256)
            assert uc.reg_read(UC_ARM64_REG_PC) == FAKE_BK_WRITE
            ha = uc.reg_read(UC_ARM64_REG_X0) & 0xFFFF
            it = uc.reg_read(UC_ARM64_REG_X1) & 0xFFFF
            bp = uc.reg_read(UC_ARM64_REG_X2)
            assert (ha, it, bp) == (BKID_FTP_FUNC >> 16, BKID_FTP_FUNC & 0xFFFF, 0)
            checks += 1

        # Also test caller4 (0x02ce2374 mov x1, x22) with x22=buf_va and x23 pointing to bkid
        x23_va = frame_va + 0x100
        call4_va = C.BASE + CALLER4_BRANCH
        for bkid, orig_val, exp_val in cases + [(0x02CF1022, 0x02, 0x01 if mode != "solo" else 0x02)]:
            uc.mem_write(x23_va, struct.pack("<II", 0, bkid))
            uc.mem_write(buf_va, struct.pack("<Q", orig_val))
            uc.reg_write(UC_ARM64_REG_SP, C.STACK_TOP)
            uc.reg_write(UC_ARM64_REG_X22, buf_va)
            uc.reg_write(UC_ARM64_REG_X23, x23_va)
            uc.emu_start(call4_va, FAKE_BK_WRITE, count=256)
            assert uc.reg_read(UC_ARM64_REG_PC) == FAKE_BK_WRITE
            ha = uc.reg_read(UC_ARM64_REG_X0) & 0xFFFF
            it = uc.reg_read(UC_ARM64_REG_X1) & 0xFFFF
            bp = uc.reg_read(UC_ARM64_REG_X2)
            got = struct.unpack("<Q", bytes(uc.mem_read(bp, 8)))[0]
            assert (ha, it, got & 0xFF) == (bkid >> 16, bkid & 0xFFFF, exp_val)
            assert struct.unpack("<Q", bytes(uc.mem_read(buf_va, 8)))[0] == orig_val
            checks += 1

        th_va = C.BASE + THREAD_STP
        for bkid, orig_val, exp_val in cases:
            uc.mem_write(frame_va, b"\x00" * 0x80)
            uc.reg_write(UC_ARM64_REG_SP, C.STACK_TOP)
            uc.reg_write(UC_ARM64_REG_X29, frame_va)
            uc.reg_write(UC_ARM64_REG_X4, bkid | (0x1234 << 32))
            uc.reg_write(UC_ARM64_REG_X5, 0xCAFE0000 | orig_val)
            uc.emu_start(th_va, C.BASE + THREAD_STP + 4, count=64)
            st_x4, st_x5 = struct.unpack("<QQ", bytes(uc.mem_read(frame_va + 0x30, 16)))
            assert st_x4 == (bkid | (0x1234 << 32))
            assert st_x5 == (0xCAFE0000 | exp_val), f"{bkid:#x} orig={orig_val} got={st_x5:#x}"
            checks += 1
    return checks


def run_all(fw_dir: str | None = None):
    d = Path(fw_dir) if fw_dir else C.default_fw_dir()
    appfw_raw = (d / "nflasha15_unpacked/lib/appFw.so").read_bytes()
    so36 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpbkclamp_36.so"
    so37 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpbkclamp_37.so"
    so38 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpbkclamp_38.so"
    so_bkw3 = C.HELPER_ZVE10M2 / "libJit_zve10m2_bkclamp3_37.so"
    sites = parse_header()

    # 1. T36 READY
    uc = C.make_camera_uc(appfw_raw)
    out, wr = C.run_elf_ctor(uc, so36, appfw_raw)
    assert "level 36 verdict: READY" in out and not wr, out

    # 2. T37 DONE (cave chunks written before hooks)
    out, wr = C.run_elf_ctor(uc, so37, appfw_raw)
    assert "DONE: every site holds the target bytes (apply)" in out, out
    wr_vas = [a - C.BASE for a, _, _ in wr]
    cave_idx = [i for i, a in enumerate(wr_vas) if 0x01602210 <= a < 0x016022A0]
    hook_idx = [i for i, a in enumerate(wr_vas) if a >= 0x02CD0000]
    assert cave_idx and hook_idx and max(cave_idx) < min(hook_idx)
    for off, ln, kind, _, chg in sites:
        if kind == 1:
            assert bytes(uc.mem_read(C.BASE + off, ln)) == chg

    # 3. T37 idempotent + T36 APPLIED
    assert "NOTHING TO DO:" in C.run_elf_ctor(uc, so37, appfw_raw)[0]
    assert "level 36 verdict: APPLIED" in C.run_elf_ctor(uc, so36, appfw_raw)[0]

    # 4. Every 1-bit flip across guards and sites triggers clean refusal (0 writes)
    refusals = 0
    for off, ln, kind, _, _ in sites:
        uc_s = C.make_camera_uc(appfw_raw)
        orig = uc_s.mem_read(C.BASE + off, 1)[0]
        uc_s.mem_write(C.BASE + off, bytes([orig ^ 1]))
        out_r, wr_r = C.run_elf_ctor(uc_s, so37, appfw_raw)
        assert "!! refused:" in out_r and not wr_r, f"apply flip @ {off:#x}: {out_r}"
        refusals += 1

        uc_a = C.make_camera_uc(appfw_raw)
        assert "DONE:" in C.run_elf_ctor(uc_a, so37, appfw_raw)[0]
        orig_a = uc_a.mem_read(C.BASE + off, 1)[0]
        uc_a.mem_write(C.BASE + off, bytes([orig_a ^ 1]))
        out_ra, wr_ra = C.run_elf_ctor(uc_a, so38, appfw_raw)
        assert "!! refused:" in out_ra and not wr_ra, f"putback flip @ {off:#x}: {out_ra}"
        refusals += 1

    # 5. Fault-injected rollback on every write index for apply & putback
    rollbacks = 0
    n_wr = len([s for s in sites if s[2] == 1])
    for w_idx in range(1, n_wr + 1):
        uc_f = C.make_camera_uc(appfw_raw)
        snap = bytes(uc_f.mem_read(C.BASE + 0x01602210, 144))
        out_f, _ = C.run_elf_ctor(uc_f, so37, appfw_raw, fail_writes={w_idx})
        assert "NOT DONE:" in out_f, f"apply fail idx={w_idx}: {out_f}"
        assert bytes(uc_f.mem_read(C.BASE + 0x01602210, 144)) == snap
        for off, ln, kind, stock, _ in sites:
            if kind == 1:
                assert bytes(uc_f.mem_read(C.BASE + off, ln)) == stock
        rollbacks += 1

    # 6. T38 putback returns bit-exact stock -> T36 READY
    out_pb, wr_pb = C.run_elf_ctor(uc, so38, appfw_raw)
    assert "DONE: every site holds the target bytes (put back)" in out_pb, out_pb
    pb_vas = [a - C.BASE for a, _, _ in wr_pb]
    pb_hook_idx = [i for i, a in enumerate(pb_vas) if a >= 0x02CD0000]
    pb_cave_idx = [i for i, a in enumerate(pb_vas) if a < 0x01602300]
    assert pb_hook_idx and pb_cave_idx and max(pb_hook_idx) < min(pb_cave_idx)
    for off, ln, _, stock, _ in sites:
        assert bytes(uc.mem_read(C.BASE + off, ln)) == stock
    assert "level 36 verdict: READY" in C.run_elf_ctor(uc, so36, appfw_raw)[0]

    # 7. Live Backup_write clamp + bkclamp3 stacking
    live_n = live_test(appfw_raw, so37, so_bkw3 if so_bkw3.exists() else None)
    print(f"ftpbkclamp emu OK: sites={len(sites)} refusals={refusals} rollbacks={rollbacks} live_checks={live_n}")
    return len(sites), refusals, rollbacks, live_n


if __name__ == "__main__":
    run_all(sys.argv[1] if len(sys.argv) > 1 else None)
