"""Unicorn verification harness for ftpinhibit4_zve10m2_v1 (O19/O20)."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ftp_emu_common as C  # noqa: E402

DES = C.REPO / "windows/tools/modding/designs"
COUNTERS = 0x09F33C00
ID_WIFI_METHOD = 19036
ID_SD_MOUNT_DEST = 22802


def seed_counters(uc, vas, val=1):
    for va in vas:
        uc.mem_write(C.BASE + va, struct.pack("<I", val))


def run_all(fw_dir: str | None = None):
    d = Path(fw_dir) if fw_dir else C.default_fw_dir()
    appfw_raw = (d / "nflasha15_unpacked/lib/appFw.so").read_bytes()
    avcam_raw = (d / "nflasha3_unpacked/av-cam.bin").read_bytes()
    so19 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpinhibit4_19.so"
    so20 = C.HELPER_ZVE10M2 / "libJit_zve10m2_ftpinhibit4_20.so"

    des = json.loads((DES / "ftpinhibit4_zve10m2_v1.json").read_text(encoding="utf8"))
    patches = des["patches"]
    assert len(patches) == 41
    ids = {p["id"] for p in patches}
    assert ID_SD_MOUNT_DEST not in ids
    assert ID_WIFI_METHOD in ids
    vas = [int(p["va"], 16) for p in patches]

    # 1. O19 apply with Wi-Fi ON (all 41 counters == 1) -> DONE -> all 0
    uc = C.make_camera_uc(appfw_raw, avcam_raw)
    seed_counters(uc, vas, 1)
    out, wr = C.run_elf_ctor(uc, so19, appfw_raw, avcam_raw)
    assert "DONE: every site holds the target bytes (apply)" in out, out
    assert len(wr) == 41
    for va in vas:
        assert struct.unpack("<I", uc.mem_read(C.BASE + va, 4))[0] == 0

    # 2. O19 idempotent second run -> NOTHING TO DO
    out2, wr2 = C.run_elf_ctor(uc, so19, appfw_raw, avcam_raw)
    assert "NOTHING TO DO:" in out2 and not wr2, out2

    # 3. O20 putback restores all 41 counters to 1
    out_pb, wr_pb = C.run_elf_ctor(uc, so20, appfw_raw, avcam_raw)
    assert "DONE: every site holds the target bytes (put back)" in out_pb and len(wr_pb) == 41, out_pb
    for va in vas:
        assert struct.unpack("<I", uc.mem_read(C.BASE + va, 4))[0] == 1

    # 4. Wi-Fi Connect OFF refusal: cnt[19036] == 2 (from PRM 2117) -> refuses cleanly, 0 writes
    uc_off = C.make_camera_uc(appfw_raw, avcam_raw)
    seed_counters(uc_off, vas, 1)
    uc_off.mem_write(C.BASE + COUNTERS + 4 * ID_WIFI_METHOD, struct.pack("<I", 2))
    out_off, wr_off = C.run_elf_ctor(uc_off, so19, appfw_raw, avcam_raw)
    assert "holds neither set of bytes" in out_off and not wr_off, out_off
    for va in vas:
        expected = 2 if va == COUNTERS + 4 * ID_WIFI_METHOD else 1
        assert struct.unpack("<I", uc_off.mem_read(C.BASE + va, 4))[0] == expected

    # 5. Missing anonymous .bss line in /proc/self/maps -> refuses cleanly
    bad_maps = "\n".join(C.default_maps().splitlines()[:2]) + "\n"
    uc_bm = C.make_camera_uc(appfw_raw, avcam_raw)
    seed_counters(uc_bm, vas, 1)
    out_bm, wr_bm = C.run_elf_ctor(uc_bm, so19, appfw_raw, avcam_raw, override_maps=bad_maps)
    assert "is not in the anonymous read-write mapping" in out_bm and not wr_bm, out_bm

    # 6. Guard / site 1-bit flip refusals
    refusals = 0
    for va in vas:
        uc_m = C.make_camera_uc(appfw_raw, avcam_raw)
        seed_counters(uc_m, vas, 1)
        uc_m.mem_write(C.BASE + va, struct.pack("<I", 2))
        om, wm = C.run_elf_ctor(uc_m, so19, appfw_raw, avcam_raw)
        assert "holds neither set of bytes" in om and not wm
        refusals += 1

    for guard_va in (0x01631DAC, 0x0229A6EC, 0x0229DB7C, 0x02398794):
        uc_g = C.make_camera_uc(appfw_raw, avcam_raw)
        seed_counters(uc_g, vas, 1)
        b0 = uc_g.mem_read(C.BASE + guard_va, 1)[0]
        uc_g.mem_write(C.BASE + guard_va, bytes([b0 ^ 1]))
        og, wg = C.run_elf_ctor(uc_g, so19, appfw_raw, avcam_raw)
        assert "is not as in the file" in og and not wg
        refusals += 1

    # 7. Fault-injected rollback on every write index
    rollbacks = 0
    for idx in range(1, len(vas) + 1):
        uc_f = C.make_camera_uc(appfw_raw, avcam_raw)
        seed_counters(uc_f, vas, 1)
        of, _ = C.run_elf_ctor(uc_f, so19, appfw_raw, avcam_raw, fail_writes={idx})
        assert "NOT DONE:" in of
        for va in vas:
            assert struct.unpack("<I", uc_f.mem_read(C.BASE + va, 4))[0] == 1
        rollbacks += 1

    print(f"ftpinhibit4 emu OK: counters={len(vas)} refusals={refusals} rollbacks={rollbacks}")
    return len(vas), refusals, rollbacks


if __name__ == "__main__":
    run_all(sys.argv[1] if len(sys.argv) > 1 else None)
