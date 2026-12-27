"""Offline tests for Wi-Fi FTP Transfer UI v2 stack on Sony ZV-E10 II 1.02.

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
HELPER = CT6 / "helper"
DESIGNS = REPO / "windows" / "tools" / "modding" / "designs"
FTP_DIR = REPO / "contrib" / "zve10m2" / "ftp"

EXPECTED_SO = {
    "T36": ("libJit_zve10m2_ftpbkclamp_36.so", "2a267050f8cd925a4742df69fa7305eb3ef82fdc1b12aaed84cf76982494e305"),
    "T37": ("libJit_zve10m2_ftpbkclamp_37.so", "a2f5e5bc49b518f90c91523564db4389544e3669d8a048f22a32fdba28551974"),
    "T38": ("libJit_zve10m2_ftpbkclamp_38.so", "8f8e535df45040fca2b12c910d42ede0f5c7d3ee2e028b1b7cb77712c7afc21c"),
    "O19": ("libJit_zve10m2_ftpinhibit4_19.so", "d03926859b03ba2842a847fb0cc59140746cd8c09a63717be0e258aca326daf0"),
    "O20": ("libJit_zve10m2_ftpinhibit4_20.so", "08b05f3f329deadba4f7dbafa0ed8841508c4fd290bf2317691846a99e7f8083"),
    "X19": ("libJit_zve10m2_ftpbytes_19.so", "f989e1da8021a2f3c61f2d8e09cc3af9fde97366e1047f2911b99b3ce26e2689"),
    "X20": ("libJit_zve10m2_ftpbytes_20.so", "83e358c28208b15b699098b0ed747661bed560c4d8f3ffc55462edb9d413744c"),
    "T19": ("libJit_zve10m2_ftpsub_19.so", "6a5a76e63c1446e1048bb23742495e5b895a93fd30ab2201ca0b3ed136733018"),
    "T20": ("libJit_zve10m2_ftpsub_20.so", "6a2ff358efe42d5eb660a0ad80699da790ed2a2d2e2391d08522c790191a6cfb"),
    "O21": ("libJit_zve10m2_ftpcols2_21.so", "bd5206634be815f0ec5f9a6c7fa91e2006192e2de65a6eca764611b383896d4e"),
    "O22": ("libJit_zve10m2_ftpcols2_22.so", "c9eb7ae7fa793f8b5c091b582f0455a185dffe4dce36499b9f762a98e3141c95"),
    "X21": ("libJit_zve10m2_ftprecs2_21.so", "18a10e3daa8eb30f73f2f5e1a7ad7475388bb6620a50df6ee9d64cf6cca0e869"),
    "X22": ("libJit_zve10m2_ftprecs2_22.so", "2f5a9cee5718abf7388c04eda8843c025660d8f1c479f8d2de183a069136ba64"),
}

DESIGN_NAMES = (
    "ftpbkclamp_zve10m2_v1",
    "ftpinhibit4_zve10m2_v1",
    "ftpbytes_zve10m2_v1",
    "ftpsub_zve10m2_v1",
    "ftpcols2_zve10m2_v1",
    "ftprecs2_zve10m2_v1",
)

HEADER_NAMES = (
    "expected_pb_ftpbkclamp_zve10m2_v1.h",
    "expected_mp_ftpinhibit4_zve10m2_v1.h",
    "expected_mp_ftpbytes_zve10m2_v1.h",
    "expected_mp_ftpsub_zve10m2_v1.h",
    "expected_mp_ftpcols2_zve10m2_v1.h",
    "expected_mp_ftprecs2_zve10m2_v1.h",
)


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _extract_addrs(doc: dict) -> set:
    addrs = set()
    for p in doc.get("patches", []):
        if isinstance(p, dict):
            val = p.get("va")
            if isinstance(val, str) and val.startswith("0x"):
                addrs.add(int(val, 16))
            elif isinstance(val, int):
                addrs.add(val)
    for r in doc.get("rows", []):
        if isinstance(r, dict) and isinstance(r.get("byte"), str):
            addrs.add(int(r["byte"], 16))
    return addrs


def test_pinned_libraries_and_artifacts():
    sys.path.insert(0, str(CT6))
    import zve10m2_run as zr  # noqa: E402

    assert set(EXPECTED_SO) <= set(zr.WRITE_STEPS)
    assert "T36" in zr.READ_ONLY_STEPS
    for step, (fname, sha) in EXPECTED_SO.items():
        so = HELPER_ZVE10M2 / fname
        assert so.is_file(), f"missing {so}"
        assert len(so.read_bytes()) <= 65520
        assert _sha256(so) == sha
        assert zr.PINS[step] == (fname, sha)

    assert len(set(zr.LEVELS.values())) == len(zr.LEVELS)
    assert zr.LEVELS["T36"] == 5436 and zr.LEVELS["O19"] == 5519 and zr.LEVELS["X19"] == 5619
    assert len({v[0].lower() for v in zr.WRITE_STEPS.values()}) == len(zr.WRITE_STEPS)

    for d in DESIGN_NAMES:
        jc = json.loads((FTP_DIR / f"{d}.json").read_text(encoding="utf8"))
        jd = json.loads((DESIGNS / f"{d}.json").read_text(encoding="utf8"))
        assert jc == jd and jd["design"] == d

    for h in HEADER_NAMES:
        assert (FTP_DIR / h).read_text(encoding="ascii") == (HELPER / h).read_text(encoding="ascii")

    inh = json.loads((DESIGNS / "ftpinhibit4_zve10m2_v1.json").read_text(encoding="utf8"))
    assert len(inh["patches"]) == 38
    inh_ids = {p["id"] for p in inh["patches"]}
    assert 22802 not in inh_ids and 19036 in inh_ids
    assert not ({19033, 19034, 19035} & inh_ids)
    recs = json.loads((DESIGNS / "ftprecs2_zve10m2_v1.json").read_text(encoding="utf8"))
    assert len(recs["patches"]) == 27
    rec_vas = {int(p["va"], 16) for p in recs["patches"]}
    assert 0x4FF8CA2 not in rec_vas and 0x4FF8D52 not in rec_vas

    cols = json.loads((DESIGNS / "ftpcols2_zve10m2_v1.json").read_text(encoding="utf8"))
    assert len(cols["patches"]) == 13
    col_vas = {int(p["va"], 16) for p in cols["patches"]}
    assert 0x500F1DA not in col_vas and 0x5003D0A not in col_vas

    fb = json.loads((DESIGNS / "ftpbytes_zve10m2_v1.json").read_text(encoding="utf8"))
    assert len(fb["rows"]) == 36
    assert "0x9f87b7c" in [r["byte"] for r in fb["rows"]]
    assert "0x9f87bc4" not in [r["byte"] for r in fb["rows"]]


def test_disjoint_from_existing_zve10m2_designs():
    ftp_sets = {d: _extract_addrs(json.loads((DESIGNS / f"{d}.json").read_text(encoding="utf8"))) for d in DESIGN_NAMES}
    all_ftp = set().union(*ftp_sets.values())
    assert len(all_ftp) == sum(len(s) for s in ftp_sets.values()), "internal ftp address overlap"

    for p in DESIGNS.glob("*zve10m2*.json"):
        if p.stem in ftp_sets:
            continue
        other = json.loads(p.read_text(encoding="utf8"))
        if isinstance(other, dict):
            assert not (all_ftp & _extract_addrs(other)), f"address overlap with {p.name}"


def test_apply_order_launchers_and_kit_options():
    sys.path.insert(0, str(CT6))
    import zve10m2_apply as za  # noqa: E402

    assert za.STEPS["ftp"] == ("T36", "T37", "O19", "X19", "T19", "O21", "X21")
    assert za.STEPS["ftp-putback"] == ("X22", "O22", "T20", "X20", "O20", "T38")
    assert za.STEPS["ftp-check"] == ("T36",)
    assert za.one_session_plan(za.STEPS["ftp"], "ftp" in za.APPLYING) == za.STEPS["ftp"]

    for name in ("ftp2_stack_check.command", "ftp2_stack_apply.command", "ftp2_stack_putback.command"):
        p = REPO / "macos" / name
        assert p.is_file()
        assert os.access(p, os.X_OK), f"{p} must be executable"
        assert b"\r\n" not in p.read_bytes(), f"{p} must use LF"
    for name in ("ftp2_stack_check.cmd", "ftp2_stack_apply.cmd", "ftp2_stack_putback.cmd"):
        p = REPO / "windows" / name
        assert p.is_file()
        assert b"\r\n" in p.read_bytes(), f"{p} must use CRLF"

    kit = json.loads((REPO / "desktop" / "kit_options.json").read_text(encoding="utf8"))
    action_args = [tuple(act.get("args", [])) for act in kit["actions"]]
    for expected in (("ftp-check",), ("ftp",), ("ftp-putback",)):
        assert expected in action_args


@pytest.mark.parametrize("step", list(EXPECTED_SO))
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


@pytest.mark.parametrize("args", [["ftp-check"], ["ftp"], ["ftp-putback"], ["ftp2"], ["ftp2-putback"]])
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
    fw_dir = os.environ.get("ZVE10II_FW_DIR", "")
    if not fw_dir or not (Path(fw_dir) / "nflasha15_unpacked/lib/appFw.so").is_file():
        pytest.fail("Set ZVE10II_FW_DIR to local ZV-E10 II 1.02 unpacked dev directory")
    for script in ("emu_ftpbkclamp_zve10m2.py", "emu_ftpinhibit4_zve10m2.py", "emu_ftpbytes_zve10m2.py", "emu_ftpui_zve10m2.py"):
        r = subprocess.run(
            [sys.executable, "-B", str(FTP_DIR / script), fw_dir],
            capture_output=True,
            text=True,
            encoding="utf8",
            check=False,
        )
        assert r.returncode == 0, f"Unicorn verification failed ({script}):\n{r.stdout}\n{r.stderr}"
        assert "emu OK:" in r.stdout
