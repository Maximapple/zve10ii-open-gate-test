"""Offline tests for True Shutter Angle 3.0 (shutterangle3_zve10m2_v1) on Sony ZV-E10 II 1.02.

OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CT6 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
HELPER_ZVE10M2 = CT6 / "helper_zve10m2"
DESIGNS = REPO / "windows" / "tools" / "modding" / "designs"
SHUTTER_DIR = REPO / "contrib" / "zve10m2" / "shutter3"

EXPECTED_SO = {
    "C36": ("libJit_zve10m2_sa36.so", "826fe0c3c4455e61ee8bcd782c0bd0773a488c813bd05e7a48fe6c1b949f3be2"),
    "C37": ("libJit_zve10m2_sa37.so", "75c59955ba27d4764de1bfb5b18448be2b1b9e0f069df460d79bcb94ccbc8f0a"),
    "C38": ("libJit_zve10m2_sa38.so", "e1128cc47bfdbfe92ae52b7b25f839357742e4bc4a953e938ae49d2247082003"),
}


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _extract_addrs(doc: dict) -> set:
    addrs = set()
    for list_key in ("patches", "sites", "entries"):
        items = doc.get(list_key, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            for addr_key in ("va", "addr", "vaddr"):
                val = item.get(addr_key)
                if isinstance(val, str) and val.startswith("0x"):
                    addrs.add(int(val, 16))
                elif isinstance(val, int):
                    addrs.add(val)
    return addrs


def test_pinned_libraries_and_artifacts():
    sys.path.insert(0, str(CT6))
    import zve10m2_run as zr  # noqa: E402

    assert set(EXPECTED_SO) <= set(zr.WRITE_STEPS)
    assert "C36" in zr.READ_ONLY_STEPS
    for step, (fname, sha) in EXPECTED_SO.items():
        so = HELPER_ZVE10M2 / fname
        assert so.is_file(), f"missing {so}"
        assert _sha256(so) == sha
        assert zr.PINS[step] == (fname, sha)

    assert len(set(zr.LEVELS.values())) == len(zr.LEVELS)
    assert zr.LEVELS["C36"] == 5036
    assert zr.LEVELS["C37"] == 5037
    assert zr.LEVELS["C38"] == 5038

    j_contrib = json.loads((SHUTTER_DIR / "shutterangle3_zve10m2_v1.json").read_text(encoding="utf8"))
    j_design = json.loads((DESIGNS / "shutterangle3_zve10m2_v1.json").read_text(encoding="utf8"))
    assert j_contrib == j_design
    assert j_design["design"] == "shutterangle3_zve10m2_v1"
    assert len(j_design["patches"]) == 173
    assert j_design["hooks"] == 14

    h_contrib = (SHUTTER_DIR / "expected_pb_shutterangle3_zve10m2_v1.h").read_text(encoding="utf8")
    h_helper = (CT6 / "helper" / "expected_pb_shutterangle3_zve10m2_v1.h").read_text(encoding="utf8")
    assert h_contrib == h_helper

    readme = (SHUTTER_DIR / "README.md").read_text(encoding="utf8")
    assert "OFFLINE-EMULATED ONLY" in readme


def test_disjoint_from_existing_zve10m2_designs():
    j_sh = json.loads((DESIGNS / "shutterangle3_zve10m2_v1.json").read_text(encoding="utf8"))
    sh_addrs = _extract_addrs(j_sh)
    assert len(sh_addrs) == 173

    cave_addrs = [a for a in sh_addrs if 0x015F0000 <= a < 0x01610000]
    assert cave_addrs and all(0x01600008 <= a < 0x01602000 for a in cave_addrs)

    for p in DESIGNS.glob("*zve10m2*.json"):
        if p.name == "shutterangle3_zve10m2_v1.json":
            continue
        other = json.loads(p.read_text(encoding="utf8"))
        if not isinstance(other, dict):
            continue
        other_addrs = _extract_addrs(other)
        assert not (sh_addrs & other_addrs), f"address overlap with {p.name}"


def test_launchers_and_kit_options():
    for name in ("shutterangle3_check.command", "shutterangle3_apply.command", "shutterangle3_putback.command"):
        p = REPO / "macos" / name
        assert p.is_file()
        assert os.access(p, os.X_OK), f"{p} must be executable"
        assert b"\r\n" not in p.read_bytes(), f"{p} must use LF"
    for name in ("shutterangle3_check.cmd", "shutterangle3_apply.cmd", "shutterangle3_putback.cmd"):
        p = REPO / "windows" / name
        assert p.is_file()
        assert b"\r\n" in p.read_bytes(), f"{p} must use CRLF"

    kit = json.loads((REPO / "desktop" / "kit_options.json").read_text(encoding="utf8"))
    action_args = [tuple(act.get("args", [])) for act in kit["actions"]]
    for expected in (("shutterangle3-check",), ("shutterangle3",), ("shutterangle3-putback",)):
        assert expected in action_args


@pytest.mark.parametrize("step", ["C36", "C37", "C38"])
def test_offline_runner_dry_run_and_selftest(step):
    script = CT6 / "zve10m2_run.py"
    for mode in ("--dry-run", "--selftest"):
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(script), step, mode],
            capture_output=True,
            text=True,
            encoding="utf8",
            check=False,
        )
        assert r.returncode == 0, f"failed {step} {mode}:\n{r.stdout}\n{r.stderr}"


@pytest.mark.parametrize("what", ["shutterangle3-check", "shutterangle3", "shutterangle3-putback"])
def test_offline_apply_dry_run_and_selftest(what):
    script = CT6 / "zve10m2_apply.py"
    for flags in (["--dry-run"], ["--selftest"], ["--replug", "--selftest"]):
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(script), what, *flags],
            capture_output=True,
            text=True,
            encoding="utf8",
            check=False,
        )
        assert r.returncode == 0, f"failed {what} {flags}:\n{r.stdout}\n{r.stderr}"


def test_real_binary_unicorn():
    app = os.environ.get("ZVE10M2_APPFW", "")
    if not app:
        fw_dir = os.environ.get("ZVE10II_FW_DIR", "")
        if fw_dir:
            app = str(Path(fw_dir) / "nflasha15_unpacked" / "lib" / "appFw.so")
    if not app or not Path(app).is_file():
        pytest.skip("Set ZVE10II_FW_DIR or ZVE10M2_APPFW to local ZV-E10 II 1.02 firmware")
    r = subprocess.run(
        [sys.executable, str(SHUTTER_DIR / "build_shutter3_zve10m2.py"), "--verify-only"],
        capture_output=True,
        text=True,
        encoding="utf8",
        check=False,
    )
    assert r.returncode == 0, f"Unicorn verification failed:\n{r.stdout}\n{r.stderr}"
    assert "ALL PASS" in r.stdout
