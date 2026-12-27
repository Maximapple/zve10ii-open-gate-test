"""Unicorn verification harness for ftpbytes_zve10m2_v1 (X19/X20)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftp_emu_common as C  # noqa: E402

DES = C.REPO / "windows/tools/modding/designs"


def seed_bytes(uc, vas, val=1):
    for va in vas:
        uc.mem_write(C.BASE + va, bytes([val]))


def run_all(fw_dir: str | None = None):
    d = Path(fw_dir) if fw_dir else C.default_fw_dir()
    appfw_raw = (d / "nflasha15_unpacked/lib/appFw.so").read_bytes()
    avcam_raw = (d / "nflasha3_unpacked/av-cam.bin").read_bytes()
    so19 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpbytes_19.so"
    so20 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpbytes_20.so"

    des = json.loads((DES / "ftpbytes_zve10m2_v1.json").read_text(encoding="utf8"))
    rows = des["rows"]
    assert len(rows) == 36
    vas = [int(r["byte"], 16) for r in rows]
    assert 0x09F87B7C in vas
    assert 0x09F87BC4 not in vas

    # 1. X19 apply (36 bytes 1 -> 0) -> DONE
    uc = C.make_camera_uc(appfw_raw, avcam_raw)
    seed_bytes(uc, vas, 1)
    out, wr = C.run_elf_ctor(uc, so19, appfw_raw, avcam_raw)
    assert "DONE: every site holds the target bytes (apply)" in out and len(wr) == 36, out
    for va in vas:
        assert uc.mem_read(C.BASE + va, 1)[0] == 0

    # 2. Idempotent
    assert "NOTHING TO DO:" in C.run_elf_ctor(uc, so19, appfw_raw, avcam_raw)[0]

    # 3. X20 putback restores all 36 bytes to 1
    out_pb, wr_pb = C.run_elf_ctor(uc, so20, appfw_raw, avcam_raw)
    assert "DONE: every site holds the target bytes (put back)" in out_pb and len(wr_pb) == 36, out_pb
    for va in vas:
        assert uc.mem_read(C.BASE + va, 1)[0] == 1

    # 4. Unexpected byte value (2) refuses cleanly with 0 writes
    refusals = 0
    for va in vas:
        uc_m = C.make_camera_uc(appfw_raw, avcam_raw)
        seed_bytes(uc_m, vas, 1)
        uc_m.mem_write(C.BASE + va, b"\x02")
        om, wm = C.run_elf_ctor(uc_m, so19, appfw_raw, avcam_raw)
        assert "holds neither set of bytes" in om and not wm
        refusals += 1

    # 5. Fault-injected rollback on every write index
    rollbacks = 0
    for idx in range(1, len(vas) + 1):
        uc_f = C.make_camera_uc(appfw_raw, avcam_raw)
        seed_bytes(uc_f, vas, 1)
        of, _ = C.run_elf_ctor(uc_f, so19, appfw_raw, avcam_raw, fail_writes={idx})
        assert "NOT DONE:" in of
        for va in vas:
            assert uc_f.mem_read(C.BASE + va, 1)[0] == 1
        rollbacks += 1

    print(f"ftpbytes emu OK: bytes={len(vas)} refusals={refusals} rollbacks={rollbacks}")
    return len(vas), refusals, rollbacks


if __name__ == "__main__":
    run_all(sys.argv[1] if len(sys.argv) > 1 else None)
