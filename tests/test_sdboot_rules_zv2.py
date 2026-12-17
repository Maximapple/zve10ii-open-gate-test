"""Static, safety-rule, and offline Unicorn verification suite for zv2boot_v1 (ZV-E10 II 1.01)."""
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
KIT = REPO / "windows/tools/camera_tests/CT6_memory_read_check"
SDB = KIT / "helper_zve10m2/sdboot"
EMU = SDB / "emu"
RUN_PY = KIT / "zve10m2_run.py"

_dev_env = os.environ.get("ZVE10II_DEV") or os.environ.get("ZVE10M2_DEV")
DEV = Path(_dev_env) if _dev_env else REPO / "work/extracted/zve10ii_101/0700_part_image/dev"
HAS_FW = DEV.is_dir() and (DEV / "nflasha8_unpacked/cpapp-b.bin").is_file()

SECTION2_FORBIDDEN = (
    b"mkdosfs",
    b"uc_mkfs.elf",
    b"pformat.elf",
    b"edisx.elf",
    b"ud_fsys_format.elf",
    b"ud_lerase.elf",
    b"ud_wbi_drop.elf",
    b"ud_nor_pformat.elf",
    b"loader_writer.sh",
    b"nor_loader_writer.sh",
    b"ud_send_lsi.elf",
    b"Backup_write",
    b"NsBkSet.elf",
    b"bk.elf",
    b"kemco.txt",
    b"/setting/",
    b"/cert/",
    b"/lens/",
    b"/var/",
    b"change_mode.sh",
    b"insmod",
    b"rmmod",
    b"reboot",
    b"poweroff",
    b"sshd",
    b"dhcpd",
)


def _elf_phdrs_and_dyn(data: bytes):
    assert data[:4] == b"\x7fELF"
    e_machine, = struct.unpack_from("<H", data, 18)
    e_phoff, = struct.unpack_from("<Q", data, 32)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 54)
    phdrs = [struct.unpack_from("<IIQQQQQQ", data, e_phoff + i * e_phentsize) for i in range(e_phnum)]
    dyn_tags = []
    for p_type, _pf, p_off, _pva, _ppa, p_fsz, _pmsz, _pa in phdrs:
        if p_type == 2:
            for k in range(0, p_fsz, 16):
                tag, val = struct.unpack_from("<qQ", data, p_off + k)
                if tag == 0:
                    break
                dyn_tags.append((tag, val))
    return e_machine, phdrs, dyn_tags


def test_pins_and_runner_sync():
    r = subprocess.run([sys.executable, "-B", str(SDB / "pins_for_runner.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

    run_src = RUN_PY.read_text(encoding="utf8")
    assert '"SD": 7100' in run_src
    assert 'LOADER_FLASH = ("SD40", "SD41", "SD58", "SD59")' in run_src

    pins = json.loads((SDB / "zv2boot_pins.json").read_text(encoding="utf8"))
    assert pins["build"] == "zv2boot_v1"
    for name, info in pins["files"].items():
        assert (SDB / name).is_file() and len((SDB / name).read_bytes()) == info["size"]

    st = subprocess.run([sys.executable, "-B", str(RUN_PY), "SD42", "--selftest"], capture_output=True, text=True)
    assert st.returncode == 0, st.stdout + st.stderr
    assert "all checks passed" in st.stdout


@pytest.mark.parametrize("step", ["SD40", "SD41", "SD58", "SD59"])
def test_writes_flash_refusal(step):
    r = subprocess.run(
        [sys.executable, "-B", str(RUN_PY), step, "--go", "--writes-memory"],
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0
    assert "--writes-flash" in (r.stdout + r.stderr)


def test_elf_sizes_static_and_freestanding():
    pins = json.loads((SDB / "zv2boot_pins.json").read_text(encoding="utf8"))
    for p in sorted(SDB.glob("*.so")):
        assert len(p.read_bytes()) <= 65520, f"{p.name} exceeds 65520 B limit ({len(p.read_bytes())} B)"
    for name in pins["files"]:
        if name.endswith(".so"):
            assert len((SDB / name).read_bytes()) <= 65520

    helper_b = (SDB / "zv2boot_helper").read_bytes()
    mach, phdrs, dyn = _elf_phdrs_and_dyn(helper_b)
    assert mach == 0xB7
    assert not any(pt == 3 for pt, *_ in phdrs), "zv2boot_helper must be static (no PT_INTERP)"
    assert not any(pt == 2 for pt, *_ in phdrs), "zv2boot_helper must be static (no PT_DYNAMIC)"
    assert not dyn

    hook_b = (SDB / "zv2boot_hook.so").read_bytes()
    mach_h, phdrs_h, dyn_h = _elf_phdrs_and_dyn(hook_b)
    assert mach_h == 0xB7
    assert not any(pt == 3 for pt, *_ in phdrs_h), "zv2boot_hook.so must be freestanding (no PT_INTERP)"
    assert not any(tag == 1 for tag, _ in dyn_h), "zv2boot_hook.so must have zero DT_NEEDED"


def test_zero_section2_strings_in_sources_and_elfs():
    pins = json.loads((SDB / "zv2boot_pins.json").read_text(encoding="utf8"))
    targets = [SDB / n for n in pins["files"]] + sorted(SDB.glob("libJit_zve10m2_SD*.so"))
    targets += [SDB / f for f in ("zv2boot_sys.h", "zv2boot_out.h", "zv2boot_cp.c", "zv2boot_hook.c", "zv2boot_ctl.c", "zv2boot_helper.c", "zv2boot_put.c")]
    for p in targets:
        raw = p.read_bytes()
        for pat in SECTION2_FORBIDDEN:
            assert pat not in raw, f"forbidden Section 2 string {pat!r} found in {p.name}"


def test_no_path_or_serial_leaks():
    check_files = [
        p for p in SDB.rglob("*")
        if p.is_file()
        and ".zig-cache" not in p.parts
        and "out" not in p.parts
        and p.suffix in (".py", ".c", ".h", ".md", ".json", ".txt")
    ] + [Path(__file__), RUN_PY]
    bad_path = re.compile("/Use" + "rs/|\\.para" + "dev")
    for p in check_files:
        txt = p.read_text(encoding="utf8", errors="replace")
        assert not bad_path.search(txt), f"local filesystem path leak in {p}"


def test_docs_offline_emulated_banner():
    for doc in (SDB / "DESIGN.md", SDB / "README.md"):
        assert "OFFLINE-EMULATED ONLY" in doc.read_text(encoding="utf8"), f"missing banner in {doc.name}"


def test_startbtcore_sh_syntax():
    if not HAS_FW:
        pytest.skip("ZVE10II_DEV firmware directory not present")
    sh_path = DEV / "nflasha15_unpacked/bin/startBTCore.sh"
    assert sh_path.is_file()
    r = subprocess.run(["/bin/sh", "-n", str(sh_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_emu_read_out():
    r = subprocess.run([sys.executable, "-B", str(EMU / "emu_zv2read_out.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ALL PASS" in r.stdout


def test_emu_cp_diff():
    if not HAS_FW:
        pytest.skip("ZVE10II_DEV firmware directory not present")
    r = subprocess.run([sys.executable, "-B", str(EMU / "emu_zv2cp_diff.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ALL PASS" in r.stdout


def test_full_unicorn_gates_5_1_to_5_5():
    if not HAS_FW:
        pytest.skip("ZVE10II_DEV firmware directory not present")
    p = subprocess.run([sys.executable, "-B", str(EMU / "prepare_emu.py")], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    r = subprocess.run([sys.executable, "-B", str(EMU / "emu_zv2boot.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ALL PASS (" in r.stdout
    assert "FAIL  " not in r.stdout
