# ZV-E10M2 1.02 One-Button Dual Base ISO Toggle (`dualbaseiso_zve10m2_v1`)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware. ZV-E10M2 `1.02` only.**

Volatile RAM-only patch for Sony ZV-E10M2 firmware `1.02` (`appFw.so`, SHA-256 `bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92`). No flash, NAND, `Backup.bin`, or bootloader files are modified; a 10-second battery pull (cold boot) or putback (`q38`) restores stock behavior bit-for-bit.

## Behavior

- **Active mode**: Movie mode (`*appfw_system_mode() == 3`) when Cine EI is **not** active (`*get_log_shooting() not in (2, 3)`).
- **Triggers**:
  - Physical **Trash / Delete** button (`0x02030000` ON / OFF / REPEAT), or
  - Any Custom Key remapped to **Switch Base ISO** (`EVENT_FUNC_CUSTOM_BASE_ISO_SELECT_ON` `0x021A0054` / `_OFF` `0x021A0055`).
- **Toggle rule**: Reads current Movie/shared ISO property (`get_is_separate_movie_iso() ? *get_movie_iso_prop() : *get_iso_prop()`). If at Low Base ISO (`800`, enum `0x0E`), switches to High Base ISO (`2500`, enum `0x13`); otherwise switches to `800` (`0x0E`). Swallows trigger events with `KEY_NONE` (`0x20000001`).
  - **Base ISO provenance**: S-Log3 dual base ISO 800/2500 (0x0E/0x13). Verified by appFw.so play_string_list.cpp (ISO 12800/2500/800), IMX671 parity with FX30/A6700, and cineei2_e10m2 cave (0x0E/0x13).
- **Pass-through**: Stills (`mode == 2`), Playback (`mode == 4`), and active Cine EI (`log_shooting in (2, 3)`) pass straight through untouched.
- **Zero-NVRAM guarantee**:
  - Skips `write_backup_shadow` (`0x01B5DEB4` at `0x02487B50` and `0x02487B90`) while `state.in_toggle == 1`.
  - Chains into `Backup_write@PLT` at `0x016109B4` (`ldr x17, [x16, #0xcc0]` -> `PLT+8`) to return `0` without writing `BKID_ISO` (`0x02CF0336`) or `BKID_MOVIE_ISO` (`0x02CF10A0`) once toggled (`state.active == 1`).
- **Disjoint cave / RW state / PLT chain**:
  - RX cave: `0x01606008..0x01606808` (dead `.rela.dyn` `R_AARCH64_RELATIVE` `0x101` 0-addend records).
  - RW state: `0x0B7B9400..0x0B7B9440` (64 B inside `PT_LOAD[1]` zero-BSS).
  - Sibling chain: PLT+4 (0x016109b4), disjoint between cine-ei (PLT+0) and aspect-markers (PLT+8); cave disjoint from ftp-bkclamp (0x015f8010), cine-ei (0x01602030), aspect-markers (0x01603008).
- **Pinned steps**: `libJit_zve10m2_q36.so` (check), `libJit_zve10m2_q37.so` (apply), `libJit_zve10m2_q38.so` (putback).

## Verify

```sh
ZVE10II_APPFW=/path/to/appFw.so pytest tests/test_dualbaseiso_zve10m2.py -q
ZVE10II_APPFW=/path/to/appFw.so python3 contrib/zve10m2/dualbaseiso/build_dualbaseiso.py
```
