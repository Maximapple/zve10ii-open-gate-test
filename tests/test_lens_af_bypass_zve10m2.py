"""Offline Unicorn tests for lens_af_bypass_zve10m2_v1 (ZV-E10 II 1.02)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import unicorn as U
import unicorn.arm_const as A32

import test_awb_fx2_zve10m2 as A

REPO = Path(__file__).resolve().parents[1]
HDIR = REPO / "windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2"
DES = REPO / "windows/tools/modding/designs/lens_af_bypass_zve10m2_v1.json"

CP_BASE = 0x108000
LEAK_PATTERNS = [
    re.compile(p)
    for p in ("/U" + "sers/", r"\." + "para" + "dev", "camera" + "_private", "D08D60" + "1F53D9", "/t" + "mp/(?!jiritsu|jbusy)")
]


def test_design_and_binaries_clean():
    des = json.loads(DES.read_text(encoding="utf8"))
    assert des["design"] == "lens_af_bypass_zve10m2_v1"
    assert des["build"] == "zve10m2_102"
    assert des["persistent_writes"] is False
    assert "OFFLINE-EMULATED ONLY" in des["status"]
    for step in ("laf15", "laf16", "laf17"):
        p = HDIR / f"libJit_zve10m2_{step}.so"
        raw = p.read_bytes()
        assert len(raw) <= 65520, (step, len(raw))
        txt = raw.decode("latin1")
        for pat in LEAK_PATTERNS:
            assert not pat.search(txt), f"Leak {pat.pattern} in {p.name}"


def test_arm32_thumb2_erlla_method05_setter_and_getter():
    cp_orig = A._cpapp_path().read_bytes()
    des = json.loads(DES.read_text(encoding="utf8"))
    assert hashlib.sha256(cp_orig).hexdigest() == des["emulated_image_sha256"]

    def run_setter_and_getter(cp_img: bytes, lens_id: int) -> tuple[int, int]:
        mu = U.Uc(U.UC_ARCH_ARM, U.UC_MODE_THUMB)
        mu.mem_map(0xA33000, 0x2000)
        mu.mem_write(0xA33000, cp_img[0xA33000 - CP_BASE : 0xA35000 - CP_BASE])
        mu.mem_map(0x1164000, 0x2000)
        mu.mem_map(0x16BF000, 0x2000)
        ret = 0xA33F00

        # Setter 0xa3365c(lens_id)
        mu.reg_write(A32.UC_ARM_REG_R0, lens_id)
        mu.reg_write(A32.UC_ARM_REG_LR, ret)
        mu.emu_start(0xA3365C | 1, ret)
        flag_val = mu.mem_read(0x16BFA18, 1)[0]

        # Getter 0xa3369e()
        mu.reg_write(A32.UC_ARM_REG_R0, 0x99)
        mu.reg_write(A32.UC_ARM_REG_LR, ret)
        mu.emu_start(0xA3369E | 1, ret)
        get_val = mu.reg_read(A32.UC_ARM_REG_R0)
        return flag_val, get_val

    # Stock: filtered lens_id ((3 << 14) | 0x100) sets flag=1 and getter returns 1
    assert run_setter_and_getter(cp_orig, (3 << 14) | 0x100) == (1, 1)
    assert run_setter_and_getter(cp_orig, (1 << 14) | 0x100) == (0, 0)

    # Patched getter: flag in RAM is 1, getter returns 0!
    cp_new = bytearray(cp_orig)
    s = des["sites"][0]
    fo = int(s["file_off"], 16)
    cp_new[fo : fo + 4] = bytes.fromhex(s["new"])
    assert run_setter_and_getter(bytes(cp_new), (3 << 14) | 0x100) == (1, 0)


def test_unicorn_laf15_laf16_laf17_lifecycle_and_refusals():
    cp_stock = A._cpapp_path().read_bytes()
    cp_mem = bytearray(cp_stock)
    so15 = (HDIR / "libJit_zve10m2_laf15.so").read_bytes()
    so16 = (HDIR / "libJit_zve10m2_laf16.so").read_bytes()
    so17 = (HDIR / "libJit_zve10m2_laf17.so").read_bytes()

    out15, w15 = A._run_so_in_unicorn(so15, cp_mem, allow_writes=False)
    assert w15 == [] and "verdict: READY:" in out15

    out16, w16 = A._run_so_in_unicorn(so16, cp_mem)
    assert "DONE:" in out16 and len(w16) == 1

    out15_a, _ = A._run_so_in_unicorn(so15, cp_mem, allow_writes=False)
    assert "verdict: APPLIED:" in out15_a

    out16_2, w16_2 = A._run_so_in_unicorn(so16, cp_mem)
    assert "NOTHING TO DO" in out16_2 and w16_2 == []

    out17, w17 = A._run_so_in_unicorn(so17, cp_mem)
    assert "DONE:" in out17 and len(w17) == 1
    assert bytes(cp_mem) == cp_stock

    bad_mem = bytearray(cp_stock)
    bad_mem[0xA336A8 - CP_BASE] ^= 0xFF
    out_bad, w_bad = A._run_so_in_unicorn(so16, bad_mem)
    assert w_bad == [] and ("nothing is written" in out_bad or "!!" in out_bad)
