# ZV-E10 II (ZV-E10M2) 1.02 — 6K-Oversampled 1080p 59.94p / 50p (`fhd60_oversample_zve10m2_v1`, `FHD41` / `FHD42`)

**Status:** **OFFLINE-EMULATED ONLY — not yet tested on physical hardware.** Verified offline in Capstone Thumb-2 round-trip disassembly and Unicorn ARM32/ARM64 emulation on ZV-E10 II 1.02 `cpapp-b.bin`.

Port of `a6700#21` / `fx30#33` 1080p 59.94p/50p 6K-oversampling helper (`fhd60_oversample.c`, steps `FHD41`/`FHD42` = levels `6541`/`6542`, `libJit_zve10m2_fhd41.so` / `libJit_zve10m2_fhd42.so`).

## What It Changes (`cpapp-b.bin`, load base `0x108000`)

On ZV-E10 II 1.02, `DriveModeArr` (`0x00d5bb48`) swaps `0x0820` and `0x0830`:
- `0x0820` (Col 2) is the 1.06× cropped `5612x3156` 4K60 readout (`HMAX=360`, `VMAX=3332` NTSC / `4000` PAL).
- `0x0830` (Col 1) is the uncropped 6K 1:1 `5952x3348` readout (`HMAX=340`, `VMAX=3528` NTSC / `4230` PAL, active readout `15.81 ms`).

Four Thumb-2 `MOV.W` instructions in `LiveGetMode` (`0x00abc27a`) and `RecGetMode` (`0x00482c60`) redirect 1080p 59.94p (NTSC) / 50p (PAL) from `0x0B20` (Col 4, `1984x1116` 3×3 line-skipping) to `0x0830` (Col 1, `5952x3348` 6K 1:1 readout). The camera continues to encode `1920x1080`. Volatile coprocessor RAM only; a cold boot (battery pull ~10 s) or `FHD42` restores stock.

| ID | Function | RAM Address | Page | Stock (`0x0B20`) | Target (`0x0830`) |
|---|---|---:|---:|---|---|
| A1 | `LiveGetMode` | `0x00abc3a8` | `0x00abc000` | `4ff43266` (`mov.w r6, #0xb20`) | `4ff40366` (`mov.w r6, #0x830`) |
| A2 | `LiveGetMode` | `0x00abc3ac` | `0x00abc000` | `4ff43261` (`mov.w r1, #0xb20`) | `4ff40361` (`mov.w r1, #0x830`) |
| A3 | `RecGetMode` | `0x00482df2` | `0x00482000` | `4ff43266` (`mov.w r6, #0xb20`) | `4ff40366` (`mov.w r6, #0x830`) |
| A4 | `RecGetMode` | `0x00482df6` | `0x00482000` | `4ff43261` (`mov.w r1, #0xb20`) | `4ff40361` (`mov.w r1, #0x830`) |

> Note: `RecGetMode` sites `0x00482df2`/`0x00482df6` are Thumb-2 halfword aligned (`addr & 3 == 2`).

## Safety Guards & Incompatibility with Open Gate `L5` / `W5`

Open Gate `L5` (`3968` rows, `~18.74 ms`) and `W5` (`3876` rows, `~18.30 ms`) widen `0x0830` beyond the `16.68 ms` 59.94p frame budget. Therefore:
- `zve10m2_apply.py --fhd60-oversample` refuses to combine with Open Gate `apply`/`apply57`/`putback`/`putback57`/`test1`/`test2`.
- `FHD41` verifies 3 Thumb-2 code anchors on both code pages and 4 read-only stock sensor-window guards (`0x00d5bbf2`, `0x00e54bf4`, `0x00e554e6`, `0x0105c0a1`) before any CP write, refusing with `NOT DONE` and zero writes if Open Gate sensor changes are active.

## Usage

- Launchers: `windows/fhd60_oversample_apply.cmd`, `windows/fhd60_oversample_putback.cmd`, `macos/fhd60_oversample_apply.command`, `macos/fhd60_oversample_putback.command`, `linux/fhd60_oversample_apply.sh`, `linux/fhd60_oversample_putback.sh`
- CLI: `python zve10m2_apply.py fhd60-oversample` / `fhd60-oversample-putback`

## Rebuild & Offline Verification

```sh
python -B windows/tools/modding/zve10m2/gen_zve10m2_fhd60_oversample.py
ONLY_STEPS="FHD41 FHD42" bash windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2/build_zve10m2_write.sh
ZVE10II_FW_DIR=/path/to/dev pytest tests/ -v
```
