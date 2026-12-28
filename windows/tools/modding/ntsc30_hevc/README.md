# ntsc30_hevc_zve10m2_v1 — Full-Frame H.265 (HEVC) 4K 29.97p (RAM-Only)

> **Status: Hardware-Verified on NTSC `1.02` (`#14`).** Confirmed recording XAVC S 4K 29.97p as `hevc (hvc1), yuv422p10le(bt709), 3840x2160, ~140 Mbps, 29.97 fps` with PCM audio and `rtmd` intact, no card-speed error on a V60 card.

RAM-only apply/putback step libraries for **ZV-E10M2 (1.02)** that switch the XAVC S 4K `VideoParamComb` (VPC) selectors inside `appFw.so` `PT_LOAD[0]`:

- **4:2:0 path:** `VPC 0` (AVC 4:2:0 8-bit) → `VPC 5` (HEVC 4:2:0 10-bit)
- **4:2:2 path:** `VPC 2` (AVC 4:2:2 10-bit) → `VPC 7` (HEVC 4:2:2 10-bit)

Both `mpr_SetMovieRecParam` (record path) and `convert2MovieMainParams` (status / remaining-time path) are updated together, preserving `w23 = w27` at the join label with zero code caves (6 words).

## Artifacts

- Apply: `windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2/libJit_zve10m2_ntsc30hevc_apply.so` (step `NH37`)
- Putback: `windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2/libJit_zve10m2_ntsc30hevc_putback.so` (step `NH38`)
- Design: `windows/tools/modding/designs/ntsc30_hevc_zve10m2_v1.json`

## Usage

```bash
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py ntsc30hevc
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py ntsc30hevc-putback
```

Or use the launchers: `windows/ntsc30hevc_{apply,putback}.cmd` / `macos/ntsc30hevc_{apply,putback}.command`.

## `libmpr.so` Rate-Check Note (`RateCheck::Normal_HEVC_Long_4K`)

`libmpr.so`'s `getMediaTransferRateCheckType_Normal_HEVC_Long_4K` (`0xed8e0`) contains rows only for `fps_cls` `0` (50/60p), `3` (24p), and `4` (100/120p). NTSC 29.97p (`fps_code=4` / `6` → `fps_cls=1`) returns `rate_class=0`, which did **not** block recording on hardware with a V60 card (`#14`, no `cardspeed` patch needed).

## Safety

- Strictly **RAM-only** (COW `mprotect` on `appFw.so` code pages + `dc cvau`/`ic ivau`).
- Zero flash writes, zero `/setting` edits, zero mounts.
- Full SHA-256 guards on both functions + exact old-value guard on all 6 words + rollback on partial write failure.
- Cold boot (battery out 10 s) or running `libJit_zve10m2_ntsc30hevc_putback.so` restores stock firmware.
