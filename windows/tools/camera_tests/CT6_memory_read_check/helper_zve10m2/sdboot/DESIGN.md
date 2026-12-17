# `zv2boot_v1`: ZV-E10 II (1.01, `33002_03.2025101101`) Start-Up Loader Design

> **OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**
> Nothing in this folder has been installed on or run on a physical ZV-E10 II camera.

## 1. Architecture Overview

`zv2boot_v1` applies a chosen open-gate configuration at camera start-up under the owner's rules in `AGENTS.md` §§ 1–6:

1. **Hook (`zv2boot_hook.so`, loaded via `/etc/ld.so.preload`)**:
   - Freestanding, `-nostdlib`, no libc dependency.
   - Reads `/sys/kernel/debug/suspend_stats` (`0` on cold boot or unreadable, `>= 1` on resume).
   - Atomically claims `/tmp_wbshd/zv2boot.g<n>` via `O_CREAT | O_EXCL` (Rule D). Every other process exits the constructor in ~4 syscalls.
   - The single winner double-forks, closes inherited descriptors, calls `setsid()`, verifies every file in `/etc/zv2boot` against the compiled-in SHA-256 manifest (`zv2boot_manifest.h`), and execs `/etc/zv2boot/zv2boot_helper`.
   - Applies no Rules A–C or plan logic inside the hook (Rule E).

2. **Helper (`zv2boot_helper`, static AArch64 ELF)**:
   - Linked `-static` with zero `PT_INTERP` and zero `PT_DYNAMIC`.
   - Enforces Rule D lock `/tmp_wbshd/zv2boot.lock.<n>` (`O_CREAT | O_EXCL`); duplicate helper invocation triggers immediate self-removal.
   - Verifies counter directory health upfront (`O_RDWR | O_NOFOLLOW` on empty counter files, zero unexpected names) and runs Rules A, B, and C before touching any step or SD card (Rule E).
   - Reads the SD card block device (`/dev/mmcb1`, `/dev/mmcba`, `/dev/mmcb`) read-only via `pread64` without mounting (`ZV2BOOT/SETTINGS.TXT` or `ZV2BOOT.TXT`, FAT16 / FAT32 / exFAT, MBR-wrapped or superfloppy, max 256 bytes, allowlisted plan names only).
   - Runs coprocessor steps (`L13`, `L5`/`W5`, `L16`/`K16`, `S16`) and main-processor encoder steps (`SD60`..`SD67`) with `zv2boot_cp.so` (soname `libsencore.so`, matching ZV-E10 II `libsencore.so` queues `0x0061003c` and `0x928a0770` + `/dev/pcidma` `0x40185001`).
   - Holds the `try1` / `try2` attempt counter until `im.elf` stays alive with the same PID for 60 seconds after the last step (Rule B).
   - If the card is absent on a warm boot after a write plan, restores the encoder side using put-back steps (`SD63` or `SD65`).

3. **Kit Steps (`SD1`..`SD59` in `zve10m2_run.py`, prefix base `7100`)**:
   - `SD1`..`SD17`: stage payload into `/tmp_wbshd/zv2boot/` (each `.so` `<= 65,520 B`).
   - `SD50`..`SD57`: select RAM plan (`check`, `og2560`, `og2560nometa`, `og2560noscreen`, `og2560a`, `og2560anometa`, `og57`, `og57nometa`).
   - `SD30`: run `zv2boot_helper` once from `/tmp_wbshd/zv2boot/` (RAM-only).
   - `SD42`: read-only status report.
   - `SD40` (`--writes-flash --writes-memory`): install to `/etc/zv2boot/` (unlinking `/etc/ld.so.preload` + `fsync(/etc)` BEFORE copying files, clearing stale counters, verifying SHA-256 read-backs, writing `/etc/ld.so.preload` + `fsync(/etc)` LAST).
   - `SD41` (`--writes-flash --writes-memory`): uninstall (unlinking `/etc/ld.so.preload` + `fsync(/etc)` FIRST, then removing `/etc/zv2boot/` and RAM marks).
   - `SD58` / `SD59` (`--writes-flash --writes-memory`): toggle `/etc/zv2boot/off`.

## 2. Firmware Facts (`33002_03.2025101101`)

- `/version.txt`: `33002_03.2025101101`.
- Writable flash partition: `/dev/nflasha10` (`vfat`, mounted at `/etc`, `/var`, `/tmp`).
- RAM disk: `tmpfs` at `/tmp_wbshd`.
- SD block nodes: `/dev/mmcb1`, `/dev/mmcba`, `/dev/mmcb`.
- Boot service checked in storm test (`emu_zv2boot.py` § 5.2): `/usr/bin/startBTCore.sh` -> `/usr/bin/bsa_server`.
- `/dev/mem` for `av-cam.bin` (`SD62`..`SD67`, `AVCAM_PHYS = 0x401000000`) is opened cached (`O_RDWR`, NO `O_SYNC`) and verified via `NR_pread64`.

## 3. Self-Removal (AGENTS.md § 3)

- **Rule A**: two cold boots (`suspend_stats = 0`) in a row with no SD card -> immediate removal (`nosd` counter). Any boot with a card clears `nosd`; a card with no/unrecognized/oversized file leaves the loader installed and runs stock.
- **Rule B**: two crashes/PID-changes within 60 s in a row -> removal (`try1`, `try2`).
- **Rule C**: any unreadable/readonly/non-empty/symlink/unexpected counter (`try1`, `try2`, `nosd`, `try3`, etc.) or unwritable counter directory triggers immediate removal before any step runs.
