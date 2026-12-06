# ZV-E10 II (`ZV-E10M2`, firmware `1.02`) De-Squeeze AF & Tracking Box Fix (`desqueeze_af_zve10m2_v1`)

**Status: OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10 II (`1.02`). Volatile coprocessor RAM only (a cold boot with battery out returns the camera to stock).**

## What is included
- **`desqueeze_af_zve10m2_v1`** (`A49` check, `A50` apply, `A51` putback; `--desqueeze-af`):
  - Shared `d_check_bounds` routine placed in the `XN=0` executable `.text` tail cave `0x00bc3600..0x00bc36a4` (disjoint from `hdmi32` `0x00bc3410..`, `hdmi32_pro` `0x00bc3480..`, `ddxbase` `0x00bc3f30..`, and `< 0x00bc4000` `.rodata`).
  - `cpActAfWindow` (`0x128530`): entry word `0x128644` + inline check `0x128648..0x1286a0` (returning to `0x128702`) against the 5-column `0xe37618` table (40-byte row stride).
  - `cpActTrackingFrame` (`0x129468`): entry word `0x1295c8` + inline check `0x1295cc..0x129638` (returning to `0x12968a`, reading `this = r8 - 0x4d8` `[this, #0x1e]`) against the 5-column `0xe37690` table (40-byte row stride).
  - No `RemoteSend` function exists in ZV-E10 II `1.02` `cpapp-b.bin`.

## Why `anamorphic_17_18x` is NOT applicable on ZV-E10 II (`1.02`)
- `appFw.so` contains no `PRM_setting_de_squeeze_disp` parameter and no `SetDeSqueeze` setting (the `EXTERN_VAL_DE_SQUEEZE_DISP_{OFF_1_0X,1_3X,2_0X}` strings have no setting entry).
- On-camera preview de-squeeze ratios are already provided by **`dsqmenu_zve10m2_v1`** (`U37`/`U38`) on `main`, which adds the De-Squeeze Display menu item directly for ZV-E10 II.

## Files & Tests
- Generator: `windows/tools/modding/zve10m2/gen_zve10m2_desqueeze_osd.py`
- Design: `windows/tools/modding/designs/desqueeze_af_zve10m2_v1.json`
- Header: `windows/tools/camera_tests/CT6_memory_read_check/helper/expected_words_desqueeze_af_zve10m2_v1.h`
- Tests: `tests/test_desqueeze_osd_zve10ii.py` (includes negative proof of `SetDeSqueeze` / `PRM_setting_de_squeeze_disp` absence in `appFw.so`)
