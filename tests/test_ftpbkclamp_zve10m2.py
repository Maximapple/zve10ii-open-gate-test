"""Offline verification of ftpbkclamp_zve10m2_v1 (f36/f37/f38).

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "windows/tools/modding/designs/ftpbkclamp_zve10m2_v1.json"
EMU_RES = ROOT / "contrib/zve10ii/ftp/emulation_result_ftpbkclamp.txt"
HELPER = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2"

PINS = {
    "libJit_zve10m2_f36.so": (16024, "b96bb285f7d29821"),
    "libJit_zve10m2_f37.so": (17608, "29d3b69549a84f12"),
    "libJit_zve10m2_f38.so": (17688, "628da5dedb0d0893"),
}


def test_design_invariants() -> None:
    d = json.loads(DESIGN.read_text(encoding="utf8"))
    assert d["design"] == "ftpbkclamp_zve10m2_v1"
    assert d["build"] == "zve10m2_102"
    assert d["ram"] == []
    assert d["bkids"] == ["0x2cf03e0", "0x2cf03e8"]
    lo, hi = (int(x, 16) for x in d["window"])
    assert 0x15E7690 <= lo < hi <= 0x1609E48
    assert len(d["patches"]) == 11
    assert sum(1 for p in d["patches"] if p["kind"] == "S-hook") == 5


def test_so_pins_and_sizes() -> None:
    for name, (sz, sha16) in PINS.items():
        p = HELPER / name
        assert p.is_file()
        data = p.read_bytes()
        assert data[:4] == b"\x7fELF" and data[4] == 2 and data[18] == 0xB7
        assert len(data) == sz
        assert hashlib.sha256(data).hexdigest()[:16] == sha16


def test_emulation_result_clean() -> None:
    txt = EMU_RES.read_text(encoding="utf8")
    assert "16 passed, 0 failed" in txt
    assert "FAIL " not in txt
