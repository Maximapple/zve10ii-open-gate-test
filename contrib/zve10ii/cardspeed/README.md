# Full Card-Speed Check Off (`cardspeed_off_zve10m2_v1`, steps `F36` / `F37` / `F38`)

Status: **OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (ZV-E10 II, firmware 1.02).** Volatile RAM only.

## What It Does
Patches two inhibit-store instructions (`str w0, [x19]` -> `nop`) inside `libmpr.so` `RateCheck::GetMediaTransferRateInh` (`0xedfd4..0xee230`):
- **`0xee114`**: low-tier inhibit bits (`0x800` / `0x1000`: Class 10, V30, VPG200).
- **`0xee1b4`**: high-tier inhibit bits (`0x2000` / `0x4000` / `0x8000`: V60, V90, VPG400).
- Unknown / unsupported `capture_type` still writes `0x400` (`0xee010`, `0xee058`, `0xee228`).

## Disjointness & Mutual Exclusion with Wave 1 `cardspeed400`
- Strictly disjoint in patch sites from Wave 1 `cardspeed400_zve10m2_v1` (`0xee194`, `0xee1a4`).
- Guards the entire `0xedfb4..0xee230` (636 B) window, so `F37` cleanly refuses with 0 writes if `cardspeed400` is already applied.

## Usage
```bash
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py cardspeed-check
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py cardspeed
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py cardspeed-putback
# Or stacked with open gate:
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py apply --cardspeed
```
A cold boot (10-second battery pull) returns all memory to stock.
