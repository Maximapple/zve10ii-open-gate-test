# ZV-E10 II 1.02 Higher Bitrates (`hbr_zve10m2_v1` / `og_highbitrate_zve10m2_v1`, steps `B19` / `B20`)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (ZV-E10 II, firmware 1.02), volatile RAM only.**

Ported from hardware-proven ZV-E1 `og_highbitrate_zv_v1` (PR #38) to **ZV-E10 II (`ZV-E10M2`) firmware `1.02`** (`av-cam.bin`, `libmpr.so`).

## What it changes

All writes are volatile RAM only (`av-cam.bin` at physical `0x401000000`, 160 data sites, 0 code sites, 43 `av-cam.bin` guards + `libmpr.so` ELF header guard):

- **16 high-tier 4K Long-GOP profiles** (`qc` 21, 24, 26 -> stock 97M / 140M / 200M): raised to **300.0 Mbps** (`339.97M` max / `340.0M` stream buffer), Level **6.1** (`0x3d` AVC, `0xb7` HEVC). Byte-identical to `K19` (`ogfile57r300m1_zve10m2_v4`) on all 60 overlapping sites.
- **24 mid/low-tier 4K Long-GOP profiles** (`qc` 32, 33, 34, 36, 39, 41 -> stock 33M..70M): raised to **200.0 Mbps** (AVC: `200M / 200M max / 200M buf`, Level 6.0 `0x3c`; HEVC: `200M / 204M max / 204M buf`, Level 6.0 `0xb4`).
- **Covers 23.98p, 25p, and 29.97p** across XAVC HS 4K and XAVC S 4K (both stock 3840x2160 and 3840x2560 `og2560` `L19` / `N19`).
- **Safety guards**: guards `width == 3840` on profile key 3 (`0x3bdd58`) so 5.76K (`K19` / `J19`, `5760x3840`) is cleanly refused with 0 writes.

## Usage

```bash
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py hbr --selftest
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py apply --hbr --dry-run
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py hbr-putback --dry-run
```

A 10-second battery pull returns all camera memory to stock.
