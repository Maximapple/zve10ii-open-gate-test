# ZV-E10 II / ZV-E10M2 (1.02) Suppress Popups (`hs10bit_zve10ii_v1` + `ntscpal_zve10ii_v1`)

**OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

100% volatile RAM-only `appFw.so` patches implementing Erlla Method 13 (`suppress_popups`).
Zero flash, NAND, `Backup.bin`, or `sdboot-loader` writes; a cold boot (battery out for 10 seconds) returns the camera to stock.

## Step Sets

| Step Set | Levels / Steps | Sites | Behavior & Timing |
|---|---|---|---|
| `hs10bit_zve10ii_v1` | `HS36` (check), `HS37` (apply), `HS38` (putback) | 26 (13 `seg0` + 13 `.data.rel.ro`, 104 B) | Suppresses XAVC HS 4:2:2 10bit caution (`0x415 -> 0x46d` `NO_CAUTION_DISPLAY`) across File Format/Rec Setting branch (`0xbc..0xd2`), 12 caution getters, and 13 static option rows. **`hs10bit` takes effect immediately in RAM.** |
| `ntscpal_zve10ii_v1` | `NP36` (check), `NP37` (apply), `NP38` (putback) | 2 (`seg0`, 8 B) | Skips `"Running on NTSC."` (`0x344`) and `"Running on PAL."` (`0x34c`) modal checks in `rep_boot_controller::init`. **`ntsc-pal` applies to warm standby/resume cycles only (not cold boot).** |

## Regenerating Libraries

```bash
python contrib/zve10ii/suppress_popups/build_suppress_popups_zve10ii.py --appfw /path/to/appFw.so --compile
```
