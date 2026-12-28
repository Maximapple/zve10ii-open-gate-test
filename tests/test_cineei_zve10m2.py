"""Offline tests for Cine EI bundle (cineei2 + ceiiso + bkclamp3) on Sony ZV-E10 II 1.02.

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
CINEEI_DIR = REPO / "contrib" / "zve10m2" / "cineei"

EXPECTED_SO = {
    "E36": ("libJit_zve10m2_cineei2_36.so", "2337dd62e27a6b6389d5d0655f0dba14360120d715e23ec27d96cb71beab8e68"),
    "E37": ("libJit_zve10m2_cineei2_37.so", "35d9110415643a3d5d05c43ae30b3562689b25512e8f7ce384039415eb54e196"),
    "E38": ("libJit_zve10m2_cineei2_38.so", "91a38e15b103b06939e403fc8f0b6b212052bc312ed0c6d60cd2ca6a916b765e"),
    "D36": ("libJit_zve10m2_ceiiso_36.so", "5b044893e490603d97c084c5d43000b9b4e246c76978ebbc6a0502c241bf5a23"),
    "D37": ("libJit_zve10m2_ceiiso_37.so", "5c45d0ce2def8a504241c51f5aec2772e80054ddcfa30af4697ad6c4e82011bc"),
    "D38": ("libJit_zve10m2_ceiiso_38.so", "9bf06276f88ab5e3cc8de9c0f0ff1d6090229c88f0213894e062d6701aa1a451"),
    "I36": ("libJit_zve10m2_bkclamp3_36.so", "6449a190ff985268a5e265adcf4ea1795a94431f97c7dcb09121f96f3b968766"),
    "I37": ("libJit_zve10m2_bkclamp3_37.so", "315663fe666a01cefa9beddc4003d992f5d2d5a46b3f36e268dac829b3d8bd47"),
    "I38": ("libJit_zve10m2_bkclamp3_38.so", "d12c49c42382e0dce65f9ef4c2a72886b721ac11cb50aeff01c1455ed4a20e38"),
    "H36": ("libJit_zve10m2_cineei_hud_36.so", "8f3e93fe0be11c934d803d6e90b98a085e2b80fb62a647c98f2c7b706350769e"),
    "H37": ("libJit_zve10m2_cineei_hud_37.so", "810162ac215dc49e1d16925fb8194b40ff9956125d94c5067327ca75d2b99eb5"),
    "H38": ("libJit_zve10m2_cineei_hud_38.so", "e413a2e27a377b62a24ac496b02b38745ddc8e6db0839d221b186e2d0d93148f"),
}


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _extract_addrs(doc: dict) -> set:
    addrs = set()
    for p in doc.get("patches", []):
        if not isinstance(p, dict):
            continue
        val = p.get("va")
        if isinstance(val, str) and val.startswith("0x"):
            addrs.add(int(val, 16))
        elif isinstance(val, int):
            addrs.add(val)
    return addrs


def test_pinned_libraries_and_artifacts():
    sys.path.insert(0, str(CT6))
    import zve10m2_run as zr  # noqa: E402

    assert set(EXPECTED_SO) <= set(zr.WRITE_STEPS)
    for ro in ("E36", "D36", "I36", "H36"):
        assert ro in zr.READ_ONLY_STEPS
    for step, (fname, sha) in EXPECTED_SO.items():
        so = HELPER_ZVE10M2 / fname
        assert so.is_file(), f"missing {so}"
        assert _sha256(so) == sha
        assert zr.PINS[step] == (fname, sha)

    assert len(set(zr.LEVELS.values())) == len(zr.LEVELS)
    assert zr.LEVELS["E36"] == 5136 and zr.LEVELS["D36"] == 5236 and zr.LEVELS["I36"] == 5336 and zr.LEVELS["H36"] == 5736

    for sub, name in [
        ("cineei2", "cineei2_zve10m2_v1"),
        ("ceiiso", "ceiiso_zve10m2_v1"),
        ("bkclamp3", "bkclamp3_zve10m2_v1"),
        ("hud", "cineei_hud_zve10m2_v1"),
    ]:
        j_contrib = json.loads((CINEEI_DIR / sub / f"{name}.json").read_text(encoding="utf8"))
        j_design = json.loads((DESIGNS / f"{name}.json").read_text(encoding="utf8"))
        assert j_contrib == j_design
        assert j_design["design"] == name

    h_bk_c = (CINEEI_DIR / "bkclamp3" / "expected_pb_bkclamp3_zve10m2_v1.h").read_text(encoding="utf8")
    h_bk_h = (CT6 / "helper" / "expected_pb_bkclamp3_zve10m2_v1.h").read_text(encoding="utf8")
    assert h_bk_c == h_bk_h
    h_hud_c = (CINEEI_DIR / "hud" / "expected_pb_cineei_hud_zve10m2_v1.h").read_text(encoding="utf8")
    h_hud_h = (CT6 / "helper" / "expected_pb_cineei_hud_zve10m2_v1.h").read_text(encoding="utf8")
    assert h_hud_c == h_hud_h

    readme = (CINEEI_DIR / "README.md").read_text(encoding="utf8")
    assert "OFFLINE-EMULATED ONLY" in readme
    assert "cineei_hud_zve10m2_v1" in readme


def test_write_result_verdict_parser():
    sys.path.insert(0, str(CT6))
    import zve10m2_run as zr  # noqa: E402

    prev = zr.WHICH
    try:
        zr.WHICH = "H37"
        for msg, want_out, want_ok in (
            ("VERDICT READY (written and read back)", "DONE", True),
            ("VERDICT NOTHING TO DO (already in target state)", "NOTHING TO DO", True),
            ("VERDICT NOT READY (guard mismatch)", "NOT DONE (verdict not ready)", False),
        ):
            res = zr.write_result(f"readcheck 1 level 37\n{msg}\n== done\n".encode())
            assert res["s3"]["outcome"] == want_out
            assert res["s3"]["ok"] is want_ok
            assert res["s3"]["outcome_line"] == msg
    finally:
        zr.WHICH = prev


def test_disjoint_from_existing_zve10m2_designs():
    cineei_sets = {}
    for name in ("cineei2_zve10m2_v1", "ceiiso_zve10m2_v1", "bkclamp3_zve10m2_v1", "cineei_hud_zve10m2_v1"):
        cineei_sets[name] = _extract_addrs(json.loads((DESIGNS / f"{name}.json").read_text(encoding="utf8")))

    all_cineei = set().union(*cineei_sets.values())
    assert len(all_cineei) == sum(len(s) for s in cineei_sets.values()), "internal cineei overlap"

    for p in DESIGNS.glob("*zve10m2*.json"):
        base = p.stem
        if base in cineei_sets:
            continue
        other = json.loads(p.read_text(encoding="utf8"))
        if not isinstance(other, dict):
            continue
        assert not (all_cineei & _extract_addrs(other)), f"address overlap with {p.name}"


def test_launchers_and_kit_options():
    for name in (
        "cineei_check.command", "cineei_apply.command", "cineei_putback.command",
        "cineei_hud_check.command", "cineei_hud_apply.command", "cineei_hud_putback.command",
    ):
        p = REPO / "macos" / name
        assert p.is_file()
        assert os.access(p, os.X_OK), f"{p} must be executable"
        assert b"\r\n" not in p.read_bytes(), f"{p} must use LF"
    for name in (
        "cineei_check.cmd", "cineei_apply.cmd", "cineei_putback.cmd",
        "cineei_hud_check.cmd", "cineei_hud_apply.cmd", "cineei_hud_putback.cmd",
    ):
        p = REPO / "windows" / name
        assert p.is_file()
        assert b"\r\n" in p.read_bytes(), f"{p} must use CRLF"

    kit = json.loads((REPO / "desktop" / "kit_options.json").read_text(encoding="utf8"))
    action_args = [tuple(act.get("args", [])) for act in kit["actions"]]
    for expected in (
        ("cineei-check",), ("cineei",), ("cineei-putback",),
        ("cineei-hud-check",), ("cineei-hud",), ("cineei-hud-putback",),
    ):
        assert expected in action_args


@pytest.mark.parametrize("step", ["E36", "E37", "E38", "D36", "D37", "D38", "I36", "I37", "I38", "H36", "H37", "H38"])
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


@pytest.mark.parametrize(
    "args",
    [
        ["cineei-check"],
        ["cineei"],
        ["cineei-putback"],
        ["--cineei-only"],
        ["--cineei-only", "--putback"],
        ["cineei-hud-check"],
        ["cineei-hud"],
        ["cineei-hud-putback"],
    ],
)
def test_offline_apply_dry_run_and_selftest(args):
    script = CT6 / "zve10m2_apply.py"
    for flags in (["--dry-run"], ["--selftest"], ["--replug", "--selftest"]):
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(script), *args, *flags],
            capture_output=True,
            text=True,
            encoding="utf8",
            check=False,
        )
        assert r.returncode == 0, f"failed {args} {flags}:\n{r.stdout}\n{r.stderr}"


def test_real_binary_unicorn():
    app = os.environ.get("ZVE10M2_APPFW", "")
    if not app:
        fw_dir = os.environ.get("ZVE10II_FW_DIR", "")
        if fw_dir:
            app = str(Path(fw_dir) / "nflasha15_unpacked" / "lib" / "appFw.so")
    if not app or not Path(app).is_file():
        pytest.fail("Set ZVE10II_FW_DIR or ZVE10M2_APPFW to local ZV-E10 II 1.02 firmware")
    for rel in (
        "ceiiso/emu_ceiiso_zve10m2.py",
        "bkclamp3/emu_bkw3_zve10m2.py",
        "cineei2/emu_cineei2_zve10m2.py",
        "hud/emu_cineei_hud_zve10m2.py",
    ):
        r = subprocess.run(
            [sys.executable, str(CINEEI_DIR / rel), app],
            capture_output=True,
            text=True,
            encoding="utf8",
            check=False,
        )
        assert r.returncode == 0, f"Unicorn verification failed ({rel}):\n{r.stdout}\n{r.stderr}"
        assert "ALL PASS" in r.stdout
