# XAVC S-I 4K All-Intra 3840x2560 (`ogfilesi2560_zve10m2_v1`, steps `SI19` / `SI20`)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

100% volatile RAM-only port of `contrib/fx30_xavc_si` onto Sony ZV-E10 II (`ZV-E10M2`, firmware `1.02`), enabling native AVC **XAVC S-I 4K (All-Intra 3840x2560)** on top of `ogfile2560_hs_s_zve10m2_v2` (`L19`) with **zero byte overlap** across `av-cam.bin` and `libmpr.so`.

## Patch Summary (38 Sites)

- **`av-cam.bin` (`e5c82df3...`, 36 sites, 8 guards, `MP_AV_FIRST=0x3a6000`, `MP_AV_BYTES=0x1f000`):**
  - 6 Intra descriptors (`109..114`, profile keys `105204..105209`, height `+0x78` at `0x3abf98..0x3ac240`): `2160 -> 2560` (`7008 -> 000a`).
  - 6 AVC profiles (`base = 0x3c4858 + i*0x100`, `i=0..5`, 5 sites each = 30 sites):
    - `+0x06` (`2 B`): `2160 -> 2560`
    - `+0x38` (`4 B`): `2160 -> 2560`
    - `+0x56` (`2 B`): core-1 MB rows `1072 -> 1280` (`3004 -> 0005`)
    - `+0x90` (`2 B`): `2160 -> 2560`
    - `+0xa7` (`1 B`): AVC Level `5.1 (0x33) -> 6.0 (0x3c)` (`MaxFS=139,264` MBs, required for `38,400` MBs at `3840x2560`; read by `LEVEL_GET` at `0x2324b4` and `start_block` at `0x22e818`)
- **`libmpr.so` (`8adab656...`, 2 sites, 4 guards, `PT_LOAD[0]`):**
  - `0x2a805e` (`2 B`): `g_videoParamComb[9]` height `2160 -> 2560` (`7008 -> 000a`)
  - `0x1fe6c8` (`4 B`): VPRF UUID check `mov w1, #0xf790 -> mov w1, #0xf600` (`01f29e52 -> 01c09e52`, `-(0x0f000a00)`)

### VPRF UUID Caveat

Because `0x1fe6c8` subtracts a single constant, shifting `2160 -> 2560` causes stock `3840x2160` / DCI `4096x2160` XAVC S-I requests to fall back to the HD VPRF UUID while `SI19` is active. Cold boot (battery out 10 s) or running `xavcsi-putback` (`SI20`) restores stock.

## Usage

Either bundled in one USB session with 4K Open Gate (note: pairs with `L19` MP4 headers, not `--no-meta` or `apply57`):

```bash
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py apply --a6700-window --xavc-si
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py putback --a6700-window --xavc-si
```

Or standalone on top of an already-applied Open Gate session:

```bash
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py xavcsi
python windows/tools/camera_tests/CT6_memory_read_check/zve10m2_apply.py xavcsi-putback
```

Launchers: `windows/xavcsi_{apply,putback}.cmd` / `macos/xavcsi_{apply,putback}.command`.
