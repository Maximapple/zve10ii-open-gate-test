"""Offline tests for XAVC S-I 4K All-Intra 3840x2560 (ogfilesi2560_zve10m2_v1, SI19/SI20) on Sony ZV-E10 II 1.02.

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from elftools.elf.elffile import ELFFile

REPO = Path(__file__).resolve().parents[1]
CT6 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
HELPER_ZVE10M2 = CT6 / "helper_zve10m2"
HELPER = CT6 / "helper"
DESIGNS = REPO / "windows" / "tools" / "modding" / "designs"
SI_DIR = REPO / "contrib" / "zve10m2" / "xavc_si"

EXPECTED_SO = {
    "SI19": ("libJit_zve10m2_SI19.so", "f32552b6f45610a24acdb4b9635844be3677b02c69bc7c360afbed848a543610"),
    "SI20": ("libJit_zve10m2_SI20.so", "bbf96c2e3892aa5038944e2383e6c27ce633c947791eef877aba848fa7cc93a8"),
}


def _byte_set(design: dict, binary: str) -> set[int]:
    out = set()
    for p in design.get("patches", []):
        if p.get("binary") == binary:
            off = int(p["file_off"], 16)
            out.update(range(off, off + len(bytes.fromhex(p["old"]))))
    return out


def test_pins_elf_parity_and_disjoint():
    sys.path.insert(0, str(CT6))
    import zve10m2_run as zr

    for step, (fname, sha) in EXPECTED_SO.items():
        p = HELPER_ZVE10M2 / fname
        assert p.is_file()
        raw = p.read_bytes()
        assert len(raw) <= 65520
        assert hashlib.sha256(raw).hexdigest() == sha
        assert zr.PINS[step] == (fname, sha)
        with p.open("rb") as f:
            ef = ELFFile(f)
            dyn = ef.get_section_by_name(".dynamic")
            needed = [t.needed for t in dyn.iter_tags() if t.entry.d_tag == "DT_NEEDED"] if dyn else []
            assert needed == []

    assert zr.LEVELS["SI19"] == 3119 and zr.LEVELS["SI20"] == 3120
    assert len(set(zr.LEVELS.values())) == len(zr.LEVELS)

    jc = json.loads((SI_DIR / "ogfilesi2560_zve10m2_v1.json").read_text(encoding="utf8"))
    jd = json.loads((DESIGNS / "ogfilesi2560_zve10m2_v1.json").read_text(encoding="utf8"))
    assert jc == jd and len(jd["patches"]) == 38 and jd["persistent_writes"] is False

    hc = (SI_DIR / "expected_mp_ogfilesi2560_zve10m2_v1.h").read_text(encoding="utf8")
    hh = (HELPER / "expected_mp_ogfilesi2560_zve10m2_v1.h").read_text(encoding="utf8")
    assert hc == hh

    for other_name in ("ogfile2560_hs_s_zve10m2_v2.json", "ogfile2560_hs_s_zve10m2_v1.json"):
        other = json.loads((DESIGNS / other_name).read_text(encoding="utf8"))
        for binary in ("av-cam.bin", "libmpr.so"):
            assert not (_byte_set(jd, binary) & _byte_set(other, binary)), (other_name, binary)


def test_verdict_parser_launchers_and_apply_cli():
    sys.path.insert(0, str(CT6))
    import zve10m2_run as zr

    prev = zr.WHICH
    try:
        zr.WHICH = "SI19"
        for msg, want_out, want_ok in (
            ("VERDICT READY (written and read back)", "DONE", True),
            ("VERDICT NOTHING TO DO (already in target state)", "NOTHING TO DO", True),
            ("VERDICT NOT READY (see above)", "NOT DONE (verdict not ready)", False),
        ):
            res = zr.write_result(f"readcheck 1 level 19\n{msg}\n== done\n".encode())
            assert res["header_ok"] is True
            assert res["s3"]["outcome"] == want_out
            assert res["s3"]["ok"] is want_ok
            assert res["s3"]["outcome_line"] == msg
    finally:
        zr.WHICH = prev

    for name in ("xavcsi_apply.command", "xavcsi_putback.command"):
        p = REPO / "macos" / name
        assert p.is_file() and os.access(p, os.X_OK) and b"\r\n" not in p.read_bytes()
    for name in ("xavcsi_apply.cmd", "xavcsi_putback.cmd"):
        p = REPO / "windows" / name
        assert p.is_file() and b"\r\n" in p.read_bytes()

    for cmd in (
        [str(CT6 / "zve10m2_run.py"), "SI19", "--dry-run"],
        [str(CT6 / "zve10m2_run.py"), "SI19", "--selftest"],
        [str(CT6 / "zve10m2_run.py"), "SI20", "--dry-run"],
        [str(CT6 / "zve10m2_run.py"), "SI20", "--selftest"],
        [str(CT6 / "zve10m2_apply.py"), "xavcsi", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "xavcsi", "--selftest"],
        [str(CT6 / "zve10m2_apply.py"), "xavcsi-putback", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "xavcsi-putback", "--selftest"],
        [str(CT6 / "zve10m2_apply.py"), "apply", "--a6700-window", "--xavc-si", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "apply", "--a6700-window", "--xavc-si", "--selftest"],
        [str(CT6 / "zve10m2_apply.py"), "putback", "--a6700-window", "--xavc-si", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "putback", "--a6700-window", "--xavc-si", "--selftest"],
        [str(CT6 / "zve10m2_apply.py"), "apply", "--a6700-window", "--xavc-si", "--cardspeed", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "apply", "--a6700-window", "--xavc-si", "--cardspeed", "--selftest"],
        [str(CT6 / "zve10m2_apply.py"), "putback", "--a6700-window", "--xavc-si", "--cardspeed", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "putback", "--a6700-window", "--xavc-si", "--cardspeed", "--selftest"],
    ):
        r = subprocess.run([sys.executable, "-I", "-B", *cmd], capture_output=True, text=True, check=False)
        assert r.returncode == 0, f"{cmd}: {r.stdout}\n{r.stderr}"

    # Verify exact apply / putback ordering for --xavc-si --cardspeed
    import argparse
    import zve10m2_apply as za

    mk = lambda what, **kw: argparse.Namespace(
        what=what, no_screen=False, no_meta=False, a6700_window=True, keep_records=False,
        no_vdseq_panic=False, dsq_menu=False, xavc_si=kw.get("xavc_si", False), cardspeed=kw.get("cardspeed", False),
    )
    assert za.plan(mk("apply", xavc_si=True, cardspeed=True)) == ("L13", "W5", "L16", "L19", "SI19", "S16", "F37")
    assert za.plan(mk("putback", xavc_si=True, cardspeed=True)) == ("F38", "S17", "SI20", "L20", "L17", "W6", "L14")

    # Verify --xavc-si and --cardspeed conflict refusals
    for bad in (
        [str(CT6 / "zve10m2_apply.py"), "apply", "--no-meta", "--xavc-si", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "apply", "--no-meta", "--xavc-si", "--cardspeed", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "apply57", "--xavc-si", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "apply57", "--xavc-si", "--cardspeed", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "screen", "--cardspeed", "--dry-run"],
        [str(CT6 / "zve10m2_apply.py"), "xavcsi", "--cardspeed", "--dry-run"],
    ):
        r = subprocess.run([sys.executable, "-I", "-B", *bad], capture_output=True, text=True, check=False)
        assert r.returncode != 0, f"expected refusal for {bad}"


def test_real_binary_unicorn():
    fw_root = os.environ.get("ALPK_FW_ROOT", "")
    if not fw_root:
        pytest.skip("ALPK_FW_ROOT not set")
    avcam = Path(fw_root) / "zve10m2_102/0700_part_image/dev/nflasha7_unpacked/av-cam.bin"
    libmpr = Path(fw_root) / "zve10m2_102/0700_part_image/dev/nflasha15/lib/libmpr.so"
    if not avcam.is_file() or not libmpr.is_file():
        pytest.skip("zve10m2_102 av-cam.bin / libmpr.so not present")
    r = subprocess.run(
        [sys.executable, str(SI_DIR / "emu_xavcsi_zve10m2.py"), "--avcam", str(avcam), "--libmpr", str(libmpr)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, f"{r.stdout}\n{r.stderr}"
    assert "ALL PASS" in r.stdout
