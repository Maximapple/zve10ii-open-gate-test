# ZV-E10 II (`ZV-E10M2`, firmware `1.02`) Cine EI Bundle (`cineei2 + ceiiso + bkclamp3`)

> **Status:** Base ISO / Exposure Index menu (`cineei2 + ceiiso + bkclamp3`) **Hardware-Verified on NTSC `1.02` (`#14`)**. Optional live-view Base ISO readout (`cineei_hud_zve10m2_v1`, `H36`/`H37`/`H38`) is **OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE**.
>
> 100% volatile RAM-only port of ZV-E1 PR #50 (`cineei2` + `ceiiso` + `bkclamp3`) / A6700 `cineei`
> onto Sony ZV-E10 II (`ZV-E10M2`, firmware `1.02`) `appFw.so` (`bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92`).
> Cold boot (battery out 10 seconds) returns the camera completely to stock; zero flash, NVRAM, or `Backup.bin` writes.

## Components

1. **`cineei2_zve10m2_v1`** (`contrib/zve10m2/cineei/cineei2/`)
   - 192-byte RX cave in dead `.rela.dyn` `ABS64` tail at `0x01602030..0x016020f0` (clear of `shutterangle3` at `0x01600008..0x01602000` and `bkclamp3` at `0x01602120..0x016021b0`).
   - 256-byte selective `CIE2` v2 undo record in trailing kernel-mapped `.bss` page at `0x0b7b9c00..0x0b7b9d00` (`UNDO_MAGIC = 0x43494532`, `UNDO_VERSION = 2`, checksum + counter/cell bitmasks + saved Base ISO High).
   - 4 hooks in `.text`:
     - `0x03270ed0` (`bk4_clamp_1`), `0x03270f70` (`bk4_clamp_2`): clamp `0x561` (Log Shooting) backup payload `> 1 -> 1` in `0x03270e80` when `w23 == 0x561`, leaving `[x25]` live mirror intact.
     - `0x02dde604` (`step8_seq_1` in `sequence_set_iso_speed_rate`), `0x02ddde54` (`step8_seq_2` in `sequence_set_manual_exposure_setting_continue`): force ISO speed rate index `0xe` (`800`) or `0x13` (`2500`) from `RAM_BASE_ISO_VA` (`0x09f863b8`) when `RAM_LOG_VA` (`0x09f84a90`) is `2` (`Cine EI Quick`) or `3` (`Cine EI`).
   - Support table predicate (`CI_NPRED = 1`): `SUP_TABLE[0x561]` (`0x04aafba0`) function pointer `0x026dcf28` (`[1, 1, 0, 0]`) -> `0x026dcfb4` (`ALWAYS_YES`: `mov w0, #1; ret`); `{0x562, 0x563, 0x612..0x616, 0x7ac}` already allow Cine EI / Base ISO values.
   - 60 column-3 (`GL`) UI visibility bytes in `.data.rel.ro` (`PT_GNU_RELRO`), copied from column `15` (`LAX`, FX30 dual base ISO `800 / 2500`): `Log Shooting` (`0x561` Cine EI Quick / Cine EI rows), `Base ISO` (`0x612` `800 / 2500 / Auto`), `EI Auto/Low/High` (`0x614..0x616`). (`Log Shooting Setting` submenu `0x04fd1798`, `Select LUT` `0x562`, `Embed LUT File` `0x563`, and `Apply LUT` `0x7ac` already have column `3 == 1` in stock `1.02`.)
   - Live `Base ISO High` (`0x09ffac90`, `pid 0x1b63`) updated from `0x1a` (`12800`) to `0x13` (`2500`) so `0x01ac9c4c` resolves string `0x65e` (`"2500"`); original value is saved in `UNDO` and restored on putback.
   - 75 HAITA inhibit counters (`0x09f33c00 + 4*id`) and 6 cell flag spans (`117` bytes across `{0x561, 0x612..0x616}` from `CELL_TABLE 0x049689f8 + 16*pid + 8`).

2. **`ceiiso_zve10m2_v1`** (`contrib/zve10m2/cineei/ceiiso/`)
   - Single 8-byte data pointer write at `0x054e4b38` (`GL` `[3]` class-map slot in writable `.data`, rule object `0x04704cd8`), populated live from `0x054e4b28` (`LAX` `[1]`, dual base ISO `800 / 2500`, `lo + 0x04750718`), verified against 8 guards.

3. **`bkclamp3_zve10m2_v1`** (`contrib/zve10m2/cineei/bkclamp3/`)
   - Built from `windows/tools/camera_tests/CT6_memory_read_check/helper/readcheck.c` (levels 36/37/38, `PB_H="expected_pb_bkclamp3_zve10m2_v1.h"`).
   - 144-byte RX cave in dead `.rela.dyn` tail at `0x01602120..0x016021b0` hooking `Backup_write@PLT[0]` (`0x016109b0`).
   - Private `.bss` slots `0x0b7b9d20` (request worker `0x02ce2380` via wrapper `0x031b49f8`) and `0x0b7b9d28` (Backup thread `0x031b49b8` -> `0x031b49bc`).
   - Clamps saved Log Shooting backup payload `2/3 -> 1` for BKID `0x02cf1022` (`pid 0x561`, offset 0, size 1) from the two known callers only; original caller buffer and live state are never modified.

4. **`cineei_hud_zve10m2_v1`** (`contrib/zve10m2/cineei/hud/`, **optional**, **OFFLINE-EMULATED ONLY**)
   - Built from `windows/tools/camera_tests/CT6_memory_read_check/helper/readcheck.c` (levels 36/37/38, `PB_H="expected_pb_cineei_hud_zve10m2_v1.h"`).
   - 4-byte `.text` patch in `translator_mp_iso_sensitivity::translate` (`0x02298848`): `0x0229888c` `e1179f1a` (`cset w1, eq`) -> `01008052` (`mov w1, #0`), keeping `hide_flag_50` (`[x20, #0x50]`) = `0` so the live-view Base ISO readout stays visible under Cine EI / Cine EI Quick in Movie mode.
   - 3 guards: ELF64 header (`0x0`, 16 B), pre-guard (`0x0229887c`, 16 B), post-guard (`0x02298890`, 16 B).

## Apply & Putback Order

- Apply (`cineei` / `--cineei-only`): `E37` (`cineei2_zve10m2_v1`) -> `D37` (`ceiiso_zve10m2_v1`) -> `I37` (`bkclamp3_zve10m2_v1`).
- Check (`cineei-check`): `E36` -> `D36` -> `I36` (read-only).
- Put back (`cineei-putback` / `--cineei-only --putback`): `I38` -> `D38` -> `E38` (clamps live `RAM_LOG_VA` / mirror / init `<= 1` first, restores hooks first, restores Base ISO High, predicate, and undo masks).
- Optional HUD (`cineei-hud-check` / `cineei-hud` / `cineei-hud-putback`): `H36` (read-only), `H36 -> H37` (apply), `H38` (put back).

## Pinned `helper_zve10m2` Libraries (SHA-256)

| Step | Level | Design | SHA-256 |
|---|---|---|---|
| `E36` | `5136` | `cineei2_zve10m2_v1` | `2337dd62e27a6b6389d5d0655f0dba14360120d715e23ec27d96cb71beab8e68` |
| `E37` | `5137` | `cineei2_zve10m2_v1` | `35d9110415643a3d5d05c43ae30b3562689b25512e8f7ce384039415eb54e196` |
| `E38` | `5138` | `cineei2_zve10m2_v1` | `91a38e15b103b06939e403fc8f0b6b212052bc312ed0c6d60cd2ca6a916b765e` |
| `D36` | `5236` | `ceiiso_zve10m2_v1` | `5b044893e490603d97c084c5d43000b9b4e246c76978ebbc6a0502c241bf5a23` |
| `D37` | `5237` | `ceiiso_zve10m2_v1` | `5c45d0ce2def8a504241c51f5aec2772e80054ddcfa30af4697ad6c4e82011bc` |
| `D38` | `5238` | `ceiiso_zve10m2_v1` | `9bf06276f88ab5e3cc8de9c0f0ff1d6090229c88f0213894e062d6701aa1a451` |
| `I36` | `5336` | `bkclamp3_zve10m2_v1` | `6449a190ff985268a5e265adcf4ea1795a94431f97c7dcb09121f96f3b968766` |
| `I37` | `5337` | `bkclamp3_zve10m2_v1` | `315663fe666a01cefa9beddc4003d992f5d2d5a46b3f36e268dac829b3d8bd47` |
| `I38` | `5338` | `bkclamp3_zve10m2_v1` | `d12c49c42382e0dce65f9ef4c2a72886b721ac11cb50aeff01c1455ed4a20e38` |
| `H36` | `5736` | `cineei_hud_zve10m2_v1` | `8f3e93fe0be11c934d803d6e90b98a085e2b80fb62a647c98f2c7b706350769e` |
| `H37` | `5737` | `cineei_hud_zve10m2_v1` | `810162ac215dc49e1d16925fb8194b40ff9956125d94c5067327ca75d2b99eb5` |
| `H38` | `5738` | `cineei_hud_zve10m2_v1` | `e413a2e27a377b62a24ac496b02b38745ddc8e6db0839d221b186e2d0d93148f` |
