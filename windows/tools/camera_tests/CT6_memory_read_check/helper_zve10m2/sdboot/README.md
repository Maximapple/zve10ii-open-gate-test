# `zv2boot_v1` — ZV-E10 II (`1.01`) Start-Up Loader

> **OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**
> All tests so far ran exclusively inside offline Unicorn AArch64 emulation (`emu_zv2boot.py`, `emu_zv2cp_diff.py`, `emu_zv2read_out.py`, `prepare_emu.py`). Do NOT flash to hardware without completing RAM-only camera testing (§ 5.6) and explicit owner approval (§ 5.7).

## Quick Layout

- `zv2boot_sys.h`, `zv2boot_out.h` — freestanding AArch64 syscall wrappers and result writer.
- `zv2boot_cp.c` — `zv2boot_cp.so` (`libsencore.so` replacement for outside `im.elf`).
- `zv2boot_hook.c` — `zv2boot_hook.so` (`ld.so.preload` atomic claim + manifest verification).
- `zv2boot_helper.c` — static `zv2boot_helper` (Rules A–E, read-only FAT16/FAT32/exFAT reader, plan runner, 60 s watchdog).
- `zv2boot_put.c`, `zv2boot_ctl.c` — kit step wrappers (`SD1`..`SD17`, `SD30`, `SD40`..`SD42`, `SD50`..`SD59`).
- `build_zv2boot.py` — reproducible Zig AArch64 builder; enforces `<= 65,520 B` per `.so` and writes `zv2boot_pins.json`.
- `update_runner.py`, `pins_for_runner.py` — syncs `LOADER_STEPS` into `../../zve10m2_run.py` under prefix `SD` (`7100`).
- `emu/` — offline Unicorn AArch64 verification suite (`prepare_emu.py`, `emu_zv2cp_diff.py`, `emu_zv2read_out.py`, `emu_zv2boot.py`).

## Offline Verification Commands

```sh
ZVE10II_DEV=/path/to/0700_part_image/dev python3 -B build_zv2boot.py
python3 -B pins_for_runner.py --check
ZVE10II_DEV=/path/to/0700_part_image/dev python3 -B emu/prepare_emu.py
ZVE10II_DEV=/path/to/0700_part_image/dev python3 -B emu/emu_zv2cp_diff.py
ZVE10II_DEV=/path/to/0700_part_image/dev python3 -B emu/emu_zv2read_out.py
ZVE10II_DEV=/path/to/0700_part_image/dev python3 -B emu/emu_zv2boot.py --save-result
ZVE10II_DEV=/path/to/0700_part_image/dev pytest -v tests/test_sdboot_rules_zv2.py
```

## Recovery (If Ever Installed)

1. Remove battery and SD card, re-insert battery, power on (`nosd` set).
2. Remove battery again, keep SD card out, power on (`Rule A` removes `/etc/ld.so.preload` and `/etc/zv2boot/`).
3. Or place an empty / unrecognized `ZV2BOOT.TXT` or remove `ZV2BOOT/SETTINGS.TXT` to run stock without uninstalling.
