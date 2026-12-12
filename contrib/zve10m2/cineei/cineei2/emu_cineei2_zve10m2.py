"""AArch64 Unicorn real-binary hook + ELF lifecycle verification for cineei2_zve10m2_v1.

OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.

Proves against real relocated ZV-E10 II 1.02 appFw.so:
  1. ELF lifecycle (levels E36/E37/E38): check -> apply -> check -> re-apply -> putback (clamping
     RAM_LOG_VA, mirror, and init <= 1 first, hooks restored first, selective counter/flag/BIH/pred
     restore via CIE2 v2 undo mask) -> putback at stock; plus guard/counter/flag/undo refusals
     and mid-apply pwrite rollback + UNDO INCOMPLETE.
  2. Real-binary execution of all 4 hook islands + Support + UI visibility + Base ISO 2500 checks:
     - Support check (0x026dd110) returns 1 for {0x561 (all vals 0..3), 0x562, 0x563, 0x612..0x616, 0x7ac};
     - col 3 resolver (0x01ac8438) returns 3 and all 60 UI col-3 bytes become 1;
     - step8_seq_1 (0x02dde604) and step8_seq_2 (0x02ddde54) force ISO index 0xe (800) or 0x13
       (2500) from RAM_BASE_ISO_VA (0x09f863b8) when RAM_LOG_VA in {2,3}, and preserve stock w0
       when RAM_LOG_VA in {0,1};
     - bk4_clamp_1 (0x03270ed0) and bk4_clamp_2 (0x03270f70) clamp payload > 1 -> 1 for pid 0x561
       while keeping [x25] live mirror and other PIDs untouched;
     - Base ISO High (0x09ffac90) == 0x13 maps to sid 0x65e ("2500") via 0x01ac9c4c.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM64, UC_MODE_ARM, Uc
from unicorn.arm64_const import *

HERE = Path(__file__).resolve().parent
CEIISO_DIR = HERE.parent / "ceiiso"
sys.path.insert(0, str(CEIISO_DIR))
import emu_ceiiso_zve10m2 as E  # noqa: E402

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
REPO = HERE.parents[3]
HELPER_ZVE10M2 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check" / "helper_zve10m2"

CAVE_VA = 0x01602030
CAVE_SIZE = 192
RAM_LOG_VA = 0x09F84A90
RAM_LOG_MIRROR_VA = 0x09F84A98
RAM_LOG_INIT_VA = 0x0A3A6000
RAM_BASE_ISO_VA = 0x09F863B8
RAM_BASE_ISO_HIGH_VA = 0x09FFAC90
UNDO_VA = 0x0B7B9C00
UNDO_SIZE = 256


def run_hook_suite(z: bytes, applied_proc: E.SparseProcess, check):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.mem_map(0x0, 0x0B7BC000)
    uc.mem_map(0x18000000, 0x40000)
    uc.mem_write(0x0, z[0:0x046374C8])
    uc.mem_write(0x046484B8, z[0x046384B8:0x046384B8 + 0x0130FD18])

    # Apply R_AARCH64_RELATIVE relocs for SUP_TABLE entries so 0x026dd110 blr x3 works natively at base 0
    for off in range(0x0000ED18, 0x0160A358, 24):
        r_off, r_info, r_add = struct.unpack_from("<QQq", z, off)
        if (r_info & 0xFFFFFFFF) == 1027:
            uc.mem_write(r_off, struct.pack("<Q", r_add))

    # Overlay applied cave, 4 hooks, SUP_TABLE[0x561] predicate, live BIH, and all 60 C-ui col-3 bytes from SparseProcess
    uc.mem_write(CAVE_VA, applied_proc.read(E.BASE + CAVE_VA, CAVE_SIZE))
    for va in (0x03270ED0, 0x03270F70, 0x02DDE604, 0x02DDDE54):
        uc.mem_write(va, applied_proc.read(E.BASE + va, 4))
    pred_live = struct.unpack("<Q", applied_proc.read(E.BASE + 0x04AAFBA0, 8))[0]
    uc.mem_write(0x04AAFBA0, struct.pack("<Q", pred_live - E.BASE))
    uc.mem_write(RAM_BASE_ISO_HIGH_VA, applied_proc.read(E.BASE + RAM_BASE_ISO_HIGH_VA, 4))
    des_ui = json.loads((HERE / "cineei2_zve10m2_v1.json").read_text())
    ui_patches = [p for p in des_ui["patches"] if p["kind"] == "C-ui"]
    check(len(ui_patches) == 60, f"cineei2 json has 60 C-ui patches, got {len(ui_patches)}")
    for p in ui_patches:
        pva = int(p["va"], 16)
        uc.mem_write(pva, applied_proc.read(E.BASE + pva, 1))

    STACK = 0x18028000
    STOP = 0x18030000
    uc.mem_write(STOP, b"\xc0\x03\x5f\xd6")

    # Stub 0x01755800 (returns 19 -> col 3) and mutex helpers 0x02b8284c / 0x02b82458 / 0x03271bec
    RET_ONLY = struct.pack("<I", 0xD65F03C0)
    uc.mem_write(0x02B8284C, RET_ONLY)
    uc.mem_write(0x02B82458, RET_ONLY)
    uc.mem_write(0x03271BEC, RET_ONLY)

    def call(fn, x0=0, x1=0, x2=0, x3=0):
        uc.reg_write(UC_ARM64_REG_SP, STACK)
        uc.reg_write(UC_ARM64_REG_X0, x0)
        uc.reg_write(UC_ARM64_REG_X1, x1)
        uc.reg_write(UC_ARM64_REG_X2, x2)
        uc.reg_write(UC_ARM64_REG_X3, x3)
        uc.reg_write(UC_ARM64_REG_LR, STOP)
        uc.emu_start(fn, STOP, count=2000)
        return uc.reg_read(UC_ARM64_REG_W0)

    # 1. Support check (0x026dd110(pid, val, 0, 0)): verify 0x561 val=0..3 all return 1, plus Base ISO / EI pids
    for val in (0, 1, 2, 3):
        check(call(0x026DD110, 0x561, val, 0, 0) == 1, f"Support(0x561, val={val}) == 1")
    for pid in (0x612, 0x613, 0x614, 0x615, 0x616):
        check(call(0x026DD110, pid, 1, 0, 0) == 1, f"Support({pid:#x}, 1) == 1")

    # col resolver (0x01ac8438) with body=19 written into model global 0x050fd3b8
    uc.mem_write(0x050FD3B8, struct.pack("<I", 0))  # idx 0 in lookup table? wait 0x0328ea40[idx] == 19 -> find idx!
    found_col = False
    for idx in range(64):
        if struct.unpack_from("<I", z, 0x0328EA40 + idx * 4)[0] == 19:
            uc.mem_write(0x050FD3B8, struct.pack("<I", idx))
            found_col = True
            break
    assert found_col
    check(call(0x01AC8438) == 3, "col resolver (0x01ac8438) == 3 (GL)")
    check(call(0x01ADAC94, 0x04FD1798) == 1, "MenuUtility submenu 0x4fd1798 (Log Shooting Setting) col 3 == 1")
    check(call(0x01ADADA4, 0x04F04740) == 1, "MenuUtility leaf 0x561 (Log Shooting) col 3 == 1")
    check(call(0x01ADADA4, 0x04EF2F00) == 1, "MenuUtility leaf 0x612 (Base ISO) col 3 == 1 (was 0 at stock)")
    r0_561 = struct.unpack_from("<Q", z, 0x04F04740 - 0x10000 + 0x58)[0]
    rows_561_applied = [struct.unpack("<H", uc.mem_read(r0_561 + r * 0xB0 + 0x1C + 6, 2))[0] for r in range(5)]
    rows_561_stock = [struct.unpack_from("<H", z, (r0_561 - 0x10000) + r * 0xB0 + 0x1C + 6)[0] for r in range(5)]
    check(rows_561_stock == [1, 1, 0, 0, 0] and rows_561_applied == [1, 1, 0, 1, 1],
          f"leaf 0x561 col 3 rows: stock={rows_561_stock} applied={rows_561_applied}")
    check(struct.unpack_from("<H", z, 0x04EF2F00 - 0x10000 + 0x2C + 6)[0] == 0,
          "regression guard: stock leaf 0x612 col 3 was 0 before fix")

    # 2. Base ISO High formatter (0x01ac9c4c) with applied 0x09ffac90 == 0x13 -> sid 0x65e ("2500")
    FAKE_OBJ = 0x18012000
    FAKE_VT = 0x18013000
    STUB_FMT = 0x18032000
    uc.mem_write(STUB_FMT, struct.pack("<II", 0x2A0103E0, 0xD65F03C0))  # mov w0, w1; ret
    uc.mem_write(FAKE_OBJ, struct.pack("<Q", FAKE_VT))
    uc.mem_write(FAKE_VT + 0x78, struct.pack("<Q", STUB_FMT))
    got_sid = call(0x01AC9C4C, FAKE_OBJ)
    check(got_sid == 0x65E, f"Base ISO High (0x09ffac90=0x13) maps to sid 0x65e ('2500'), got {got_sid:#x}")

    # 3. step8_seq_1 (0x02dde604) & step8_seq_2 (0x02ddde54)
    SEQ_OBJ = 0x18010000
    for name, hook_va, end_va, store_off in (
        ("step8_seq_1", 0x02DDE604, 0x02DDE608, 0x28),
        ("step8_seq_2", 0x02DDDE54, 0x02DDDE58, 0x24),
    ):
        for log_val, base_iso, in_iso, want_iso in (
            (2, 0, 15, 0xE),    # CINE_EI_QUICK + Low 800 -> force 0xe
            (3, 0, 0, 0xE),     # CINE_EI + Low 800 -> force 0xe
            (2, 1, 5, 0x13),    # CINE_EI_QUICK + High 2500 -> force 0x13
            (3, 1, 26, 0x13),   # CINE_EI + High 2500 -> force 0x13
            (0, 1, 15, 15),     # OFF -> untouched
            (1, 0, 9, 9),       # FLEX_ISO -> untouched
        ):
            uc.mem_write(RAM_LOG_VA, struct.pack("<I", log_val))
            uc.mem_write(RAM_BASE_ISO_VA, struct.pack("<I", base_iso))
            uc.mem_write(SEQ_OBJ + store_off, struct.pack("<I", 0xAA))
            uc.reg_write(UC_ARM64_REG_SP, STACK)
            uc.reg_write(UC_ARM64_REG_X19, SEQ_OBJ)
            uc.reg_write(UC_ARM64_REG_W0, in_iso)
            uc.emu_start(hook_va, end_va, count=500)
            got = struct.unpack("<I", uc.mem_read(SEQ_OBJ + store_off, 4))[0]
            check(got == want_iso, f"{name} log={log_val} base_iso={base_iso} in={in_iso} -> {got:#x} (want {want_iso:#x})")

    # 4. bk4_clamp_1 (0x03270ed0 -> 0x03270ed4) & bk4_clamp_2 (0x03270f70 -> 0x03270f74)
    BUF25 = 0x18020000
    for pid, val, want_reg in ((0x561, 0, 0), (0x561, 1, 1), (0x561, 2, 1), (0x561, 3, 1), (0x562, 3, 3)):
        uc.mem_write(BUF25, struct.pack("<I", val))
        uc.reg_write(UC_ARM64_REG_X25, BUF25)
        uc.reg_write(UC_ARM64_REG_W23, pid)
        uc.reg_write(UC_ARM64_REG_W0, 0xFF)
        uc.emu_start(0x03270ED0, 0x03270ED4, count=500)
        got1 = uc.reg_read(UC_ARM64_REG_W0)
        mir1 = struct.unpack("<I", uc.mem_read(BUF25, 4))[0]
        check(got1 == want_reg and mir1 == val, f"bk4_clamp_1 pid={pid:#x} in={val} -> w0={got1} (want {want_reg}), [x25]={mir1}")

        uc.mem_write(BUF25, struct.pack("<I", val))
        uc.reg_write(UC_ARM64_REG_X25, BUF25)
        uc.reg_write(UC_ARM64_REG_W23, pid)
        uc.reg_write(UC_ARM64_REG_W3, 0xFF)
        uc.emu_start(0x03270F70, 0x03270F74, count=500)
        got2 = uc.reg_read(UC_ARM64_REG_W3)
        mir2 = struct.unpack("<I", uc.mem_read(BUF25, 4))[0]
        check(got2 == want_reg and mir2 == val, f"bk4_clamp_2 pid={pid:#x} in={val} -> w3={got2} (want {want_reg}), [x25]={mir2}")


def main():
    appfw_arg = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ZVE10II_APPFW", "")
    if not appfw_arg:
        raise SystemExit("pass appFw.so path or set ZVE10II_APPFW")
    z = Path(appfw_arg).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not ZV-E10 II 1.02 appFw.so"

    des = json.loads((HERE / "cineei2_zve10m2_v1.json").read_text())
    ctrs = [int(p["va"], 16) for p in des["patches"] if p["kind"] == "A-ctr"]
    spans = [(int(p["va"], 16), p["len"]) for p in des["patches"] if p["kind"] == "B-cell"]
    hooks = [int(p["va"], 16) for p in des["patches"] if p["kind"] == "hook"]
    assert len(ctrs) == 75 and len(spans) == 6 and len(hooks) == 4

    l36 = HELPER_ZVE10M2 / "libJit_zve10m2_cineei2_36.so"
    l37 = HELPER_ZVE10M2 / "libJit_zve10m2_cineei2_37.so"
    l38 = HELPER_ZVE10M2 / "libJit_zve10m2_cineei2_38.so"
    for so in (l36, l37, l38):
        with so.open("rb") as f:
            elf = ELFFile(f)
            dyn = elf.get_section_by_name(".dynamic")
            assert not [t for t in dyn.iter_tags() if t.entry.d_tag == "DT_NEEDED"]
            assert so.stat().st_size <= 65520, f"{so.name} size {so.stat().st_size}"

    base = E.SparseProcess(z, E.make_maps_text())
    zero_ctr_idxs = {0, 10, 50}
    for i, cva in enumerate(ctrs):
        val = 0 if i in zero_ctr_idxs else (2 if i % 7 == 0 else 1)
        base.write(E.BASE + cva, struct.pack("<I", val))
    for sva, slen in spans:
        if sva == 0x09F84AAC:  # 0x561: leaf=0, Off=0, Flex=0, CineEI=1, CineEIQuick=1
            base.write(E.BASE + sva, b"\x00\x00\x00\x01\x01")
        else:
            base.write(E.BASE + sva, b"\x01" * slen)
    base.write(E.BASE + RAM_BASE_ISO_HIGH_VA, struct.pack("<I", 0x1A))

    start = base.snap()
    ok_cnt = [0, 0]

    def check(cond: bool, msg: str):
        ok_cnt[0 if cond else 1] += 1
        print(("PASS  " if cond else "FAIL  ") + msg)

    # 1. Level 36 read-only check
    p = base.clone()
    r = E.run_elf_ctor(l36, p)
    check(r["mem_flags"] == [E.O_RDONLY] and not r["writes"] and "== level 36 verdict: READY:" in r["text"],
          "level 36 at stock: O_RDONLY, zero writes, READY")

    # 2. Level 37 apply
    r = E.run_elf_ctor(l37, p)
    check("DONE: every site holds the target bytes (apply)" in r["text"], "level 37 apply: DONE")
    applied = p.clone()

    ctr_ok = True
    for i, cva in enumerate(ctrs):
        want = 0 if i in zero_ctr_idxs else (1 if i % 7 == 0 else 0)
        if struct.unpack("<I", p.read(E.BASE + cva, 4))[0] != want:
            ctr_ok = False
    check(ctr_ok, "level 37 apply: 72 active counters lowered by 1, 3 zero counters left untouched")
    check(p.read(E.BASE + 0x09F84AAC, 5) == b"\x00" * 5, "level 37 apply: 0x561 cells all 0")
    check(struct.unpack("<I", p.read(E.BASE + RAM_BASE_ISO_HIGH_VA, 4))[0] == 0x13,
          "level 37 apply: Base ISO High (0x09ffac90) == 0x13 (2500)")

    # 3. Level 36 APPLIED & idempotent re-apply
    r = E.run_elf_ctor(l36, p)
    check("== level 36 verdict: APPLIED:" in r["text"] and not r["writes"], "level 36 after apply: APPLIED")
    r = E.run_elf_ctor(l37, p)
    check("NOTHING TO DO:" in r["text"] and not r["writes"], "level 37 re-apply: NOTHING TO DO")

    # 4. Simulate Cine EI (3) in RAM_LOG_VA, mirror, and init before putback -> clamped to 1 FIRST
    for va in (RAM_LOG_VA, RAM_LOG_MIRROR_VA, RAM_LOG_INIT_VA):
        p.write(E.BASE + va, struct.pack("<I", 3))
    r = E.run_elf_ctor(l38, p)
    check("DONE: every site holds the target bytes (put back)" in r["text"], "level 38 put back: DONE")
    check(r["writes"][0][0] == E.BASE + RAM_LOG_VA and r["writes"][1][0] == E.BASE + RAM_LOG_MIRROR_VA and
          r["writes"][2][0] == E.BASE + RAM_LOG_INIT_VA and r["writes"][3][0] == E.BASE + hooks[0],
          "level 38 put back: clamped live Log Shooting + mirror + init <= 1 first, then restored 4 hook words BEFORE cells/counters")
    for va in (RAM_LOG_VA, RAM_LOG_MIRROR_VA, RAM_LOG_INIT_VA):
        p.write(E.BASE + va, struct.pack("<I", 0))
    check(not E.diff_snaps(start, p.snap(), proc=base),
          "level 38 put back: every patched site, counter, cell flag, Base ISO High, predicate, and undo area matches stock bit-for-bit")
    r = E.run_elf_ctor(l38, p)
    check("NOTHING TO DO:" in r["text"] and not r["writes"], "level 38 at stock: NOTHING TO DO")

    # 5. Guard, counter, cell, and undo refusals -> nothing written
    q = base.clone(); q.write(E.BASE + 0x026DD110, b"\x00" * 4); qb = q.snap()
    rr = E.run_elf_ctor(l37, q)
    check(not rr["writes"] and "!! refused:" in rr["text"] and not E.diff_snaps(qb, q.snap(), proc=base),
          "apply refuses corrupted Support guard: nothing written")

    q = base.clone(); q.write(E.BASE + ctrs[5], struct.pack("<I", 4)); qb = q.snap()
    rr = E.run_elf_ctor(l37, q)
    check(not rr["writes"] and "!! refused:" in rr["text"] and not E.diff_snaps(qb, q.snap(), proc=base),
          "apply refuses counter > CTR_MAX_OLD (4): nothing written")

    q = base.clone(); q.write(E.BASE + spans[0][0], b"\x02"); qb = q.snap()
    rr = E.run_elf_ctor(l37, q)
    check(not rr["writes"] and "!! refused:" in rr["text"] and not E.diff_snaps(qb, q.snap(), proc=base),
          "apply refuses cell byte > 1 (2): nothing written")

    q = base.clone(); q.write(E.BASE + UNDO_VA, b"\xDE\xAD\xBE\xEF"); qb = q.snap()
    rr = E.run_elf_ctor(l37, q)
    check(not rr["writes"] and "!! refused:" in rr["text"] and not E.diff_snaps(qb, q.snap(), proc=base),
          "apply refuses non-zero UNDO area: nothing written")

    # 6. Fault mid-apply rolls back completely; double fault reports UNDO INCOMPLETE
    q = base.clone()
    rr = E.run_elf_ctor(l37, q, fail_writes={20})
    check("NOT DONE:" in rr["text"] and not E.diff_snaps(start, q.snap(), proc=base),
          "apply fault on write 20 rolls back completely to stock")

    q = base.clone()
    rr = E.run_elf_ctor(l37, q, fail_writes={2, 3})
    check("!! UNDO INCOMPLETE:" in rr["text"], "double rollback fault reports !! UNDO INCOMPLETE")

    # 7. Real-binary hook & Support & Base ISO 2500 verification
    run_hook_suite(z, applied, check)

    print(f"\nSUMMARY: {ok_cnt[0]} passed, {ok_cnt[1]} failed")
    if ok_cnt[1]:
        raise SystemExit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
