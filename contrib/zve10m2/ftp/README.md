# Wi-Fi FTP Transfer Settings UI v2 on the ZV-E10 II (`ZV-E10M2`, FW `1.02`)

**Status:** Hardware-Verified on NTSC `1.02` (`#14`, Wi-Fi-only USB-LAN hide build `38eee21`: 7/7 steps DONE, "Connect USB-LAN / Connect to Computer" removed, Wi-Fi FTP unaffected).

The ZV-E10 II `1.02` firmware (`appFw.so`) contains the FTP Transfer menu pages, exclusion table entries, and controller logic, but on ZV-E10 II (`mc = 19`, menu column `3`) both the FTP Transfer menu page and its Save/Load sub-page are hidden by per-model column flags (`0`) and inhibited at startup by class-5 holds and AppData inhibit bytes.

This directory builds the memory-only `ftp-v2` stack for ZV-E10 II `1.02`:

1. **`ftpbkclamp` (`T36` check / `T37` apply / `T38` putback) — runs FIRST on apply, LAST on putback.**
   - Clamps flash `Backup_write` calls for `BKID_FTP_FUNCTION` (`0x02cf0c27`, `ha_id = 0x80a`) and `BKID_AUTO_FTP_TRANSFER` (`0x02cf0c05`, `ha_id = 0x800`) when low byte `0x00` (ON) is written, substituting `0x01` (OFF) without modifying caller buffers or live RAM state.
   - Hooks all 4 `bl 0x031b49f8` wrapper callers (`0x02cd0a50`, `0x02cd1598`, `0x02ce1f94`, `0x02ce237c`) and `0x031b4974` (`stp x4, x5, [x29, #0x30]` inside Backup thread `0x031b4920`) into a 144-byte cave (`0x01602210..0x016022a0`) in `.rela.dyn`.
   - Uses 0 bytes of `.bss` and does not touch `0x016109b0` (`Backup_write@PLT[0]`), composing cleanly with `bkclamp3` (`I36..I38`) in either order.
2. **`ftpinhibit4` (`O19` apply / `O20` putback).**
   - Clears the class-5 startup hold (`1 -> 0`) on the **38** verified Wi-Fi FTP/server/FTPES/SFTP exclusion counters in `appFw.so` `.bss` (`0x09f33c00 + 4*id`): 10 FTP `PRM_`s (`2046..2048, 2051..2055, 2058..2059`), 27 `VAL_`s (`19036, 19038..19084`), and `21192` (`VAL_setting_set_server_secure_protocol_SET_SERVER_SECURE_PROTOCOL_ON`).
   - Excludes `19033` (`WIRED_LAN`), `19034` (`USB_ETHER`), and `19035` (`USB_TETHERING`) so only Wi-Fi is enabled on ZV-E10 II (where `PRM_launch_usb_lan_connect` is `NOT_EXIST` and opening USB-LAN crashes the app; `#14`).
   - Excludes `22802` (`VAL_save_load_settings_operation_destination_SAVE_LOAD_SETTINGS_OPERATION_DESTINATION_MEDIA`), which has `cnt = 0` in startup `class_list_function` and is held only by `PRM_media_mount_state_slot1` (`635`), preventing a `0 -> -1` underflow on SD mount completion.
   - `19036` (`FTP_CONNECT_METHOD_WIFI`) stays held by `+1` when `PRM_wifi_hw_status` (`2117`) is `WIFI_HARDWARE_ERROR` (Wi-Fi Connect Off), so `O19` refuses cleanly unless Wi-Fi Connect is On.
3. **`ftpbytes` (`X19` apply / `X20` putback).**
   - Clears the **36** per-item and per-choice AppData inhibit bytes (`1 -> 0`) in `.bss` (`0x09f87b7c..0x09f87d0e`) across the FTP Transfer page (`0x04fa3688`), skipping `0x25f` (*Connection Method*, held by real rules), `0x260`/`0x261` (`launch_ftp_tethering_connection`, *"Connect USB-LAN / Connect to Computer"*, shared byte `0x09f87bc4`, `#14`), `+0xb0` bytes (`0x266`, `0x26c` at `0x0a356d5a`/`d5f`), `0x265` `+0x98` choice bytes (`0x0a356dd2`/`dd5`/`dd8`), and non-class-5 items (`0x265`, `0x26e`).
4. **`ftpsub` (`T19` apply / `T20` putback).**
   - Enables column `3` (`GL`) from column `15` (`0 -> 1`) on `SAVELOAD_PAGE` (`0x04fae830`, `pid = 0x6c8`), 8 items, and 16 choice records (`25` words total) in `.data.rel.ro`.
5. **`ftp2`: `ftpcols2` (`O21` / `O22`) + `ftprecs2` (`X21` / `X22`).**
   - Enables column `3` from column `15` (`0 -> 1`) on `FTP_PAGE` (`0x04fa3688`, `pid = 0x6ba`) and its 12 Wi-Fi items (`13` words total in `ftpcols2`, excluding `0x260` `0x500f1a8` `launch_ftp_tethering_connection` and its `[0x9f7da98]==0` twin `0x262` `0x5003cd8`, which render *"Connect USB-LAN / Connect to Computer"*, `#14`) plus its 27 Wi-Fi choice records (`ftprecs2`, skipping `0x4fecc30` `USB_ETHER`/`USB_TETHERING` records `#14`).

## Apply / Putback Order

- `zve10m2_apply.py ftp`: `T36 -> T37 -> O19 -> X19 -> T19 -> O21 -> X21` (`ftpbkclamp` always first).
- `zve10m2_apply.py ftp-putback`: `X22 -> O22 -> T20 -> X20 -> O20 -> T38` (`ftpbkclamp` always last).
