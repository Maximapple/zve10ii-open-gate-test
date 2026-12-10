# ZV-E10 II (`ZV-E10M2`, firmware `1.02`) Clean 3:2 HDMI & Cinema OSD (`hdmi32` / `hdmi32_pro`)

**Status: Pre-ordering `M44`/`Q47` build hardware-tested on NTSC ZV-E10 II (`1.02`) in `#14`; the updated two-phase ordered `M44`/`M45` build and updated `Q47`/`Q48` (`WORDS_ORDERED` chained support) are OFFLINE-EMULATED ONLY until re-tested on camera. Volatile coprocessor RAM only (a cold boot with battery out returns the camera to stock).**

## Hardware Notes & Gotchas (`#14`, NTSC ZV-E10 II `1.02`)

- **`--hdmi32` (`M44`) + `--hdmi32-pro` (`Q47`)**: confirmed working on physical NTSC ZV-E10 II `1.02` (clean auto-signalled 3:2 pillarboxed HDMI with Cinema OSD preserved).
- **Important HDMI connection order**: connect the external HDMI monitor **after** `--hdmi32` is applied. If the monitor is already connected before `M44` runs, the HDMI handshake stays locked to 16:9 and the 3:2 active frame will not switch cleanly.
- **`Movie <-> Still/S&Q` stabilization clue**: `@giovaaaaar` observed that applying `--hdmi32 --hdmi32-pro` **with an external HDMI monitor connected** (clean video output) prevents the `Movie -> Still -> Movie` LCD bottom-band corruption and `CAM_VD_SEQUENCE` (`0x00481c16`, `FW: S-Ele Refresh ng force exception`) crash across drive-mode switches, AF, and REC. (Whereas `novdpanic` / `P16` only suppresses the trap at `0x00481c16` without fixing the stalled refresh, causing a hard freeze.)
- **Live-state ordering safety (updated in this branch)**: `M44`/`M45` now uses a two-phase chained write at `0x1e07b0` (`acf80410 -> 080c20e0 -> 21e00320`, verified across all 24 apply + 24 putback intermediate states in Thumb-2 CFG + Unicorn) and reorders `1.8x` alt-path denominator `0x1e0c88` before numerator `0x1e0c84` so no intermediate state ever emits out-of-bounds rectangles (`(1080, 0, 1920, 1080)` or `10/16` height overshoot).

## What is included
1. **`hdmi32_zve10m2_v1`** (`M43` check, `M44` apply, `M45` putback; `--hdmi32`):
   - `picture_ratio` (`0x1e0738`, sites `0x1e07ac..0x1e07c4`, 6 aligned 4B words): pillarboxes 3:2 open-gate output (`1620x1080` / `3240x2160`) cleanly inside a 16:9 HDMI panel (`panel_type == 2`) without touching `dsqmenu_zve10m2_v1` (`0x1e076c..0x1e0774`) or `lcdfill_zve10m2_v1` (`0x1e044c`).
   - `hdmi_desqueeze_ratio` (`0x1e0b38`, all four ZV-E10 II ratios `1.3x`, `1.5x`, `1.8x`, `2.0x`): adjusts 16:9 HDMI de-squeeze fractions to uncropped 3:2 geometry (`20/39`, `4/9` including a 20-byte `XN=0` cave stub at `0x00bc3410..0x00bc3424` for `aspect == 2`, `10/27`, and `1/3`), noting ZV-E10 II uses `r5` as numerator and `r4` as denominator.
   - `2.0x` 4:3 centre crop bypass (`0x68e0d8`): bypasses the 4:3 centre crop on the HDMI path (`r6 == 1`) when `2.0x` (`r0 == 4`) is active.
2. **`hdmi32_pro_zve10m2_v1`** (`Q46` check, `Q47` apply, `Q48` putback; `--hdmi32-pro`):
   - `XN=0` executable `.text` tail cave at `0x00bc3480..0x00bc3544` (`< 0x00bc4000` `.rodata`, disjoint from `hdmi32`, `desqueeze_af`, and `ddxbase`): implements `pillarbox_rect_3x2`, `should_apply_3x2` (`*(u8*)0x1e07b2 == 0x03` or open-gate drive modes `0x830, 0x880, 0x890, 0x8c0, 0x8d0` at `DRV_GLOBAL = 0x0145a3d0`), `h1_vdf_osd` (Hook 1 at `0x1e0954`, `fp = this`), and `h2_chunk17_osd` (Hook 2 at `0x68c1d8`, `r4 = this`).

## Files & Generation
- Generator: `windows/tools/modding/zve10m2/gen_zve10m2_hdmi32.py`
- Designs:
  - `windows/tools/modding/designs/hdmi32_zve10m2_v1.json`
  - `windows/tools/modding/designs/hdmi32_pro_zve10m2_v1.json`
- Headers:
  - `windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_hdmi32_zve10m2_v1.h`
  - `windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_hdmi32_pro_zve10m2_v1.h`
- Tests: `tests/test_hdmi32_zve10ii.py`
