"""Unicorn verification harness for ftpsub (T19/T20), ftpcols2 (O21/O22), and ftprecs2 (X21/X22)."""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftp_emu_common as C  # noqa: E402

DES = C.REPO / "windows/tools/modding/designs"
HDR = C.REPO / "windows/tools/camera_tests/CT6_memory_read_check/helper"

DESIGNS = (
    ("ftpsub", "libJit_zve10m2_ftpsub_19.so", "libJit_zve10m2_ftpsub_20.so", 25),
    ("ftpcols2", "libJit_zve10m2_ftpcols2_21.so", "libJit_zve10m2_ftpcols2_22.so", 15),
    ("ftprecs2", "libJit_zve10m2_ftprecs2_21.so", "libJit_zve10m2_ftprecs2_22.so", 29),
)


def parse_ld_guards(hdr_path: Path):
    txt = hdr_path.read_text(encoding="ascii")
    m = re.search(r"static const struct mp_site mp_ld\[\]\s*=\s*\{(.*?)\};", txt, re.S)
    guards = []
    for line in m.group(1).splitlines():
        mm = re.match(r"\s*\{\s*0x([0-9a-f]+),\s*(\d+),\s*(\d+),", line)
        if mm and int(mm.group(3)) == 0:
            guards.append((int(mm.group(1), 16), int(mm.group(2))))
    return guards


def verify_one(name: str, apply_so: str, putback_so: str, expected_patches: int, appfw_raw: bytes, avcam_raw: bytes):
    des = json.loads((DES / f"{name}_zve10m2_v1.json").read_text(encoding="utf8"))
    patches = des["patches"]
    assert len(patches) == expected_patches, f"{name}: got {len(patches)} != {expected_patches}"
    vas = [int(p["va"], 16) for p in patches]
    guards = parse_ld_guards(HDR / f"expected_mp_{name}_zve10m2_v1.h")
    so19 = C.HELPER_ZVE10M2 / apply_so
    so20 = C.HELPER_ZVE10M2 / putback_so

    # 1. Apply -> DONE, all sites 0 -> 1
    uc = C.make_camera_uc(appfw_raw, avcam_raw)
    for va in vas:
        assert struct.unpack("<H", uc.mem_read(C.BASE + va, 2))[0] == 0
    out, wr = C.run_elf_ctor(uc, so19, appfw_raw, avcam_raw)
    assert "DONE: every site holds the target bytes (apply)" in out, f"{name}: {out}"
    assert len(wr) == expected_patches
    for va in vas:
        assert struct.unpack("<H", uc.mem_read(C.BASE + va, 2))[0] == 1

    # 2. Idempotent
    out2, wr2 = C.run_elf_ctor(uc, so19, appfw_raw, avcam_raw)
    assert "NOTHING TO DO:" in out2 and not wr2, out2

    # 3. Putback -> bit-exact 0
    out_pb, wr_pb = C.run_elf_ctor(uc, so20, appfw_raw, avcam_raw)
    assert "DONE: every site holds the target bytes (put back)" in out_pb and len(wr_pb) == expected_patches
    for va in vas:
        assert struct.unpack("<H", uc.mem_read(C.BASE + va, 2))[0] == 0

    # 4. 1-bit flip refusals across all sites and guards
    refusals = 0
    for va in vas:
        uc_m = C.make_camera_uc(appfw_raw, avcam_raw)
        uc_m.mem_write(C.BASE + va, b"\x02\x00")
        om, wm = C.run_elf_ctor(uc_m, so19, appfw_raw, avcam_raw)
        assert "holds neither set of bytes" in om and not wm
        refusals += 1
    for gva, _ in guards:
        uc_g = C.make_camera_uc(appfw_raw, avcam_raw)
        b0 = uc_g.mem_read(C.BASE + gva, 1)[0]
        uc_g.mem_write(C.BASE + gva, bytes([b0 ^ 1]))
        og, wg = C.run_elf_ctor(uc_g, so19, appfw_raw, avcam_raw)
        assert "is not as in the file" in og and not wg
        refusals += 1

    # 5. Fault-injected rollback on every write index
    rollbacks = 0
    for idx in range(1, len(vas) + 1):
        uc_f = C.make_camera_uc(appfw_raw, avcam_raw)
        of, _ = C.run_elf_ctor(uc_f, so19, appfw_raw, avcam_raw, fail_writes={idx})
        assert "NOT DONE:" in of
        for va in vas:
            assert struct.unpack("<H", uc_f.mem_read(C.BASE + va, 2))[0] == 0
        rollbacks += 1

    return len(vas), refusals, rollbacks


def run_all(fw_dir: str | None = None):
    d = Path(fw_dir) if fw_dir else C.default_fw_dir()
    appfw_raw = (d / "nflasha15_unpacked/lib/appFw.so").read_bytes()
    avcam_raw = (d / "nflasha3_unpacked/av-cam.bin").read_bytes()
    totals = {}
    for name, s19, s20, cnt in DESIGNS:
        res = verify_one(name, s19, s20, cnt, appfw_raw, avcam_raw)
        totals[name] = res
        print(f"{name} emu OK: patches={res[0]} refusals={res[1]} rollbacks={res[2]}")
    return totals


if __name__ == "__main__":
    run_all(sys.argv[1] if len(sys.argv) > 1 else None)
