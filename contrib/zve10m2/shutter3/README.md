# Shutter Angle (`shutterangle3_zve10m2_v1`, steps `C36` / `C37` / `C38`)

100% volatile RAM-only Shutter Angle mode for the Sony ZV-E10 II (`ZV-E10M2`, firmware `1.02`), displaying centered degree labels (`180°`, `270°`, `300°`, `90°`, etc.) cleanly on screen with zero ghosting underneath.

## Features
- **Top C1 toggle** in Movie mode (Manual / S / Flexible Exposure Manual-Tv) toggles Shutter Angle ON/OFF (Still mode C1 passes through untouched).
- **19 cinema angles** (`360°`, `300°`, `270°`, `240°`, `216°`, `210°`, `180°`, `172.8°`, `150°`, `144°`, `120°`, `90°`, `86.4°`, `72°`, `45°`, `30°`, `22.5°`, `11.25°`, `5.6°`), stepped smoothly with the rear/top shutter dial.
- **Automatic FPS sync** across Movie frame rates, file formats (`5..11`, attribute fallback `+8`, sentinel `0xC`), and S&Q frame rates (`0..15`, sentinel `16`) using real `ADDR_BUILD_VALID_LIST` (`0x02AE2498`, `w3=0, w4=0`) + shutter table (`0x0411C460`).
- **Clean centered dual-plane OSD (`0x0200A0C2`):** hides Sony's RTOS shutter plane only while Shutter Angle is active in Movie manual-Tv mode, and draws the degree string centered (`0x02066026` CENTER + 94 px clip width when `rect.y < 480`). FooterTouch single-value formatter uses `OSD_FOOTER_PAT` (`0x0200A0B3`).
- **Disjoint footprint:**
  - `LEVELS`: `C36` = `5036`, `C37` = `5037`, `C38` = `5038`.
  - RX cave: `0x01600008..0x01602000` (`.rela.dyn` pure type `0x101` `R_AARCH64_ABS64` records).
  - RW state block: `0x0B7B9E00..0x0B7BA000` (512 B strictly inside `appFw.so` `PT_LOAD[1]`'s mapped trailing `.bss` page `0x0B7B9BA0..0x0B7BA000`, clear of `cineei2` `0x0B7B9C00..0x0B7B9D00` and `bkclamp3` `0x0B7B9D20..0x0B7B9D30`).

## Usage
```bash
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py shutterangle3-check
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py shutterangle3
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py shutterangle3-putback
```

## Verification Status

**OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

- Built from ZV-E10 II `1.02` `appFw.so` (`sha256 bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92`) and verified in AArch64 Unicorn (`contrib/zve10m2/shutter3/build_shutter3_zve10m2.py`):
  - `A1..A5`: state/FPS sync, pre-remap C1 toggle (`0x01D95BB0` suppressing `[x20, #0]` & `[x21, #0]` to `KEY_NONE` in Movie Manual Tv, passing Stills straight through `0x01751C14`), dial stepping with `w2=0/1` + 3 LR bypasses, lock-free dual-plane `${v1}` OSD (`0x0200A0C2` / `0x0200A0B3`) + LV1-3 + ViewMP + FooterTouch, 19-angle quantization sweep across `25p/50p/23.98p/59.94p` against real `0x02AE2498` / `0x0411C460`.
  - `B1..B3`: `libJit_zve10m2_sa36.so` / `sa37.so` / `sa38.so` (`DT_NEEDED=[]`, `<= 65520` B) check/apply/re-apply/putback lifecycle (173 write sites, 14 hooks last), 4 corrupted guard/cave/hook refusals (0 writes), and rollback on write faults.
