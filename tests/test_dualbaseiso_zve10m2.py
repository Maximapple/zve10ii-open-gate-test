"""Offline tests for ZV-E10M2 1.02 dualbaseiso_zve10m2_v1 (800 <-> 2500 toggle).

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DESIGN_PATH = ROOT / "windows/tools/modding/designs/dualbaseiso_zve10m2_v1.json"
HELPER = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2"
CONTRIB = ROOT / "contrib/zve10m2/dualbaseiso"

EXPECTED_SHA = {
    "libJit_zve10m2_q36.so": (
        17160,
        "58d2f851d7a9a8718ab8b1d41999ce26cbe09a72a6b70d5a18943f2c47262231"
    ),
    "libJit_zve10m2_q37.so": (
        18712,
        "8c221582b7ff87f364953a226b8b50858933fecfcbed265f58c869304dbd7b31"
    ),
    "libJit_zve10m2_q38.so": (
        18744,
        "0d761b9c85e9914a06819ec442fab8625d5c27da0dfa516a6e56358643ce990a"
    )
}


def test_design_metadata():
    d = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
    assert d["design"] == "dualbaseiso_zve10m2_v1"
    assert d["build"] == "zve10m2_102"
    assert d["artifact_sha256"]["appFw.so"] == "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
    assert d["base_iso"]["low"]["iso"] == 800
    assert d["base_iso"]["high"]["iso"] == 2500
    assert len(d["patches"]) > 0


def test_pinned_helper_libs():
    for name, (sz, sha) in EXPECTED_SHA.items():
        p = HELPER / name
        assert p.is_file(), f"missing {p}"
        raw = p.read_bytes()
        assert len(raw) == sz, f"{name} size mismatch"
        assert hashlib.sha256(raw).hexdigest() == sha, f"{name} sha mismatch"


def test_zero_leaks():
    forbidden = (b"/" + b"Users/", b"." + b"paradev", b"D08D" + b"601F53D9")
    for p in (
        DESIGN_PATH,
        CONTRIB / "README.md",
        CONTRIB / "build_dualbaseiso.py",
        CONTRIB / "expected_pb_dualbaseiso_zve10m2_v1.h",
        CONTRIB / "dualbaseiso_zve10m2_v1.json",
        *(HELPER / n for n in EXPECTED_SHA),
    ):
        raw = p.read_bytes()
        for tok in forbidden:
            assert tok not in raw, f"leak {tok!r} in {p}"


def test_unicorn_roundtrip():
    appfw = os.environ.get("ZVE10II_APPFW")
    if not appfw or not Path(appfw).is_file():
        pytest.skip("set ZVE10II_APPFW to run live Unicorn emulation against appFw.so")
    sys.path.insert(0, str(CONTRIB))
    import build_dualbaseiso as B  # noqa: E402

    z = Path(appfw).read_bytes()
    cave_new, _, hook_specs, _, _, _ = B.build_artifacts(z)
    built = {
        f"q{lv}": (
            HELPER / f"libJit_zve10m2_q{lv}.so",
            EXPECTED_SHA[f"libJit_zve10m2_q{lv}.so"][1],
            EXPECTED_SHA[f"libJit_zve10m2_q{lv}.so"][0],
        )
        for lv in (36, 37, 38)
    }
    log = []
    B.emu_logic(z, cave_new, hook_specs, log)
    B.emu_elf(z, built, cave_new, hook_specs, log)
    assert len(log) == 2 and all(x.startswith("PASS ") for x in log)
