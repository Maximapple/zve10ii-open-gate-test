# ZV-E10 II Full 16-Option Movie Aspect Markers (`aspect16_zve10ii_v1` + `aspect_bkclamp_zve10ii_v1`)

**OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

100% volatile RAM-only `appFw.so` step modules (zero flash, NAND, `Backup.bin`, or `sdboot-loader` writes; battery pull for 10 seconds restores 100% stock).

## Stock Parity Audit (ZV-E10 II / ZV-E10M2 firmware 1.02)

- **Variable Shutter (`HIGH_RES_SS`, Var. Shutter):** **ALREADY 100% ENABLED IN STOCK ZV-E10 II 1.02** (`cpapp-b.bin` `cp_hrs=True`, `set_high_reso_shut_mode_i=True`, `HIGH_RES_SS` / `HIGH_RES_SS_SET` menu leaves active). No Variable Shutter modification is needed or applied.
- **Movie Aspect Markers (`sid = 0x5FA`, `BKID_APP_MR_SETTING_CENTER = 0x02CF0328`, `BKID_APP_SETTING_CENTER = 0x02CF0329`):** ZV-E10 II 1.02 natively defines all **16 options (`val = 0..15`: `Off + 15 ratios`)**, with 15/16 enabled stock and only **`val=8` (`16:9`)** disabled via menu row `col 3` (`+0x22`, `0x04F5E2DA`), `row[8]`'s exclusive `cond` thunk (`0x01B51804 -> 0x01AF0170`, checking setting `0x20D3 == 1` which is always `0` on ZV-E10 II), `HAITA[0x5FA][8]=0`, and guard branch `0x025216B8`. OSD renderer `0x02B7A244` (`tbl[7]=15`) and OSD switch `0x02B7BFA8` (`tbl[5]=28 -> 0x02B7C03C`) already render `val=8` natively.

## Root-Cause Fix (after `#14` no-surface report on `83b41dd`)

The earlier `83b41dd` build applied cleanly on hardware without surfacing `16:9` because of two bugs:
1. It patched `+0x32` (`0x04F5E2EA`, column 11) instead of ZV-E10 II column 3 (`+0x22`, `0x04F5E2DA`, `file_off=0x04F4E2DA`).
2. `row[8]` (`0x04F5E2B8`) has `+0x50` (`0x04F5E308`) pointing to `0x01B51804` (`b #0x1af0170`), the sole `.data.rel.ro` reference to that thunk; `row[0..7]` and `row[9..15]` point to `0x01B52178` (`mov w0, #1; ret`). Redirecting `0x01B51804` to `0x01B52178` removes the hidden `0x20D3 == 1` gate.

## Steps

| Step | Design | Sites | Notes |
|---|---|---|---|
| `AB36` / `AB37` / `AB38` | `aspect_bkclamp_zve10ii_v1` | Cave `0x01603008..0x016030E0` (dead `.rela.dyn` ABS64) + `0x016109B8` (`Backup_write@PLT + 8`), RW `.bss` slots `0x0B7B9E20` / `0x0B7B9E28` | Applied FIRST (`AB37`), put back LAST (`AB38`). Clamps `0x02CF0328`/`0x02CF0329` values `== 8` (`16:9`) and `>= 16` to `0` (`Off`) before reaching `Backup.bin`. |
| `AS36` / `AS37` / `AS38` | `aspect16_zve10ii_v1` | `0x025216B8` (`41030054 -> 1a000014`), `0x01B51804` (`5b7afe17 -> 5d020014`), `0x040D52B0` (`00010101 -> 01010101`), `0x04F5E2DA` (`0000 -> 0100`) | Enables `val=8` (`16:9`), completing all 16/16 Aspect Marker options in RAM (10 guards). |
