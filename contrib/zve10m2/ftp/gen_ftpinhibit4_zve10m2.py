"""Design ftpinhibit4_zve10m2_v1 (ZV-E10 II 1.02; apply only with Wi-Fi Connect ON;
part of the hardened FTP v2 stack): clear the camera class-5 start-up inhibit (+1)
from the 38 Wi-Fi FTP / transfer / server / FTPES / SFTP counters in appFw.so .bss.

  APPFW=<appFw.so> python gen_ftpinhibit4_zve10m2.py APPFW AV_CAM_BIN OUT_DIR

Verified on ZV-E10 II 1.02 via Unicorn execution of ctor 0x01631dac and
class_list_function(mc=19):
  - 38 Wi-Fi FTP/server/FTPES/SFTP IDs carry class-5 startup hold == 1:
    * 10 FTP PRMs: 2046, 2047, 2048, 2051, 2052, 2053, 2054, 2055, 2058, 2059
    * 27 FTP VALs: 19036, 19038..19046, 19048, 19049, 19057, 19058,
                   19060, 19061, 19063..19065, 19067, 19068, 19070, 19071,
                   19080, 19081, 19083, 19084
    * 1 secure protocol VAL: 21192 (VAL_setting_set_server_secure_protocol_SET_SERVER_SECURE_PROTOCOL_ON)
      (Unlike ZV-E1, 21193 ON_FTPES and 21194 ON_SFTP are already cnt=0 on mc=19.)
  - Excludes 19033 (WIRED_LAN), 19034 (USB_ETHER), and 19035 (USB_TETHERING) so only Wi-Fi (19036)
    is un-inhibited on ZV-E10 II (where PRM_launch_usb_lan_connect is NOT_EXIST and opening USB-LAN
    crashes/restarts the camera app; #14).
  - Excludes 22802 (VAL_save_load_settings_operation_destination_SAVE_LOAD_SETTINGS_OPERATION_DESTINATION_MEDIA),
    which has cnt=0 in class_list_function and is held solely by PRM_media_mount_state_slot1 (635).
  - 19036 (FTP_CONNECT_METHOD_WIFI) receives +1 from PRM 2117 (PRM_wifi_hw_status) when Wi-Fi
    Connect is Off (cnt=2), so O19 refuses cleanly unless Wi-Fi Connect is On.
"""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

ZVE10M2_SHA = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"
AVCAM_SHA = "e5c82df3a5f4e43fd6f60b958589967bfada9fc7ab57e6a46f7fa9763cb6c766"
RELRO_LO = 0x046484B8
FOFF = 0x10000

COUNTERS = 0x09F33C00
COUNTER_NAMES = 0x04BB9C68
N_COUNTERS = 26606

CLASS5_FTP_IDS = (
    2046, 2047, 2048, 2051, 2052, 2053, 2054, 2055, 2058, 2059,
    19036, 19038, 19039, 19040, 19041, 19042, 19043,
    19044, 19045, 19046, 19048, 19049, 19057, 19058, 19060, 19061, 19063,
    19064, 19065, 19067, 19068, 19070, 19071, 19080, 19081, 19083, 19084,
    21192,
)
EXCLUDED_IDS = {
    19033: "VAL_setting_ftp_connect_method_FTP_CONNECT_METHOD_WIRED_LAN: Wi-Fi-only on ZV-E10 II (#14).",
    19034: "VAL_setting_ftp_connect_method_FTP_CONNECT_METHOD_USB_ETHER: PRM_launch_usb_lan_connect is NOT_EXIST; crashes app on ZV-E10 II (#14).",
    19035: "VAL_setting_ftp_connect_method_FTP_CONNECT_METHOD_USB_TETHERING: PRM_launch_usb_tethering_connect is NOT_EXIST; Wi-Fi-only on ZV-E10 II (#14).",
    22802: "VAL_save_load_settings_operation_destination_SAVE_LOAD_SETTINGS_OPERATION_DESTINATION_MEDIA: cnt=0 in class_list_function; held only by kind-5 PRM_media_mount_state_slot1 (635).",
}

# Verified non-overlapping RX code guards in appFw.so and stock RO guards in av-cam.bin
CODE_GUARDS = [
    (0x00000000, 16),
    (0x01631DAC, 16),  # class_list ctor
    (0x0229A6EC, 16),  # class_list_head helper
    (0x0229DB7C, 16),  # class_list_function
    (0x02398794, 16),  # AppData publish helper
]
AV_GUARDS = [
    (0x3A648C, 16),
    (0x3A84B8, 16),
]
AV_FIRST = 0x3A6000
AV_BYTES = 0x3000


def fo(va):
    return va - FOFF if va >= RELRO_LO else va


def hx(b):
    return ", ".join("0x%02x" % x for x in b.ljust(16, b"\0"))


def relocs(z):
    shoff = struct.unpack_from("<Q", z, 0x28)[0]
    es, n, si = struct.unpack_from("<HHH", z, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", z, shoff + i * es) for i in range(n)]
    nm = lambda s: z[secs[si][4] + s:z.index(b"\0", secs[si][4] + s)].decode()
    rela = [s for s in secs if nm(s[0]) == ".rela.dyn"][0]
    out = {}
    for o in range(rela[4], rela[4] + rela[5], 24):
        off, info, add = struct.unpack_from("<QQq", z, o)
        out[off] = (info & 0xFFFFFFFF, add)
    return out


def main(zve_path, av_path, out_dir):
    z = Path(zve_path).read_bytes()
    av = Path(av_path).read_bytes()
    assert hashlib.sha256(z).hexdigest() == ZVE10M2_SHA, "not the ZV-E10 II 1.02 appFw.so"
    assert hashlib.sha256(av).hexdigest() == AVCAM_SHA, "not the ZV-E10 II 1.02 av-cam.bin"

    rel = relocs(z)
    names = {}
    for i in range(N_COUNTERS):
        ptr_va = COUNTER_NAMES + 8 * i
        if ptr_va in rel:
            _, add = rel[ptr_va]
            if 0 < add < 0x046374C8:
                end = z.find(b"\x00", add, add + 200)
                if end >= 0:
                    names[i] = z[add:end].decode("ascii", "replace")

    assert 22802 in names and "SAVE_LOAD_SETTINGS_OPERATION_DESTINATION_MEDIA" in names[22802]
    assert len(CLASS5_FTP_IDS) == 38 and len(set(CLASS5_FTP_IDS)) == 38
    assert not (set(CLASS5_FTP_IDS) & set(EXCLUDED_IDS))

    patches, ld_entries = [], []
    for i in sorted(CLASS5_FTP_IDS):
        nm = names[i]
        assert (
            (nm.startswith("PRM_setting_") or nm.startswith("VAL_setting_"))
            and any(k in nm.lower() for k in ("ftp", "transfer", "set_server"))
        ), f"unexpected counter id {i}: {nm}"
        va = COUNTERS + 4 * i
        old, new = b"\x01\x00\x00\x00", b"\x00\x00\x00\x00"
        patches.append(dict(binary="appFw.so", kind="bss", va=hex(va), id=i, name=nm,
                            old=old.hex(), new=new.hex(), code=False))
        ld_entries.append((va, 4, 4, old, new, "id %d %s" % (i, nm)))

    lm = [(va, ln, 0, z[fo(va):fo(va) + ln], b"") for va, ln in sorted(CODE_GUARDS)]
    av_e = [(off, ln, 0, av[off:off + ln], b"") for off, ln in sorted(AV_GUARDS)]

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    h = [
        "/* Generated by gen_ftpinhibit4_zve10m2.py from ftpinhibit4_zve10m2_v1.json (ZV-E10 II 1.02). Do not edit. */",
        "/* appFw.so %s... (1.02). kind 4: 38 Wi-Fi FTP/server/secure-protocol 32-bit counters in .bss (stock=1 -> 0); kind 0: guard. */" % ZVE10M2_SHA[:16],
        '#define MP_DESIGN "ftpinhibit4_zve10m2_v1"',
        '#define MP_LIB "appFw.so"',
        "#define MP_LD 1",
        "#define MP_MAX 256",
        "#define MP_AV_FIRST 0x%xUL" % AV_FIRST,
        "#define MP_AV_BYTES 0x%xUL" % AV_BYTES,
        "struct mp_site { u32 off; u8 len; u8 kind; u8 stock[16]; u8 changed[16]; };",
        "static const struct mp_site mp_av[] = {",
    ]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (o, ln, k, hx(s), hx(c)) for o, ln, k, s, c in av_e]
    h += ["};", "static const struct mp_site mp_lm[] = {"]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } }," % (va, ln, k, hx(s), hx(c)) for va, ln, k, s, c in lm]
    h += ["};", "static const struct mp_site mp_ld[] = {"]
    h += ["    { 0x%x, %d, %d, { %s }, { %s } },   /* %s */" % (va, ln, k, hx(s), hx(c), note)
          for va, ln, k, s, c, note in ld_entries]
    h += ["};", "static const u32 mp_ld_foff[%d] = {" % len(ld_entries)]
    h += ["    0," for _ in ld_entries]
    h += ["};"]
    (out / "expected_mp_ftpinhibit4_zve10m2_v1.h").write_text("\n".join(h) + "\n", encoding="ascii")

    design = dict(
        design="ftpinhibit4_zve10m2_v1",
        build="zve10m2_102",
        camera="ZV-E10 II, firmware 1.02",
        title="FTP class-5 inhibit clear (38 Wi-Fi FTP / server / secure-protocol counters in appFw.so .bss; Wi-Fi Connect must be On; excludes USB-LAN/tethering #14)",
        library="appFw.so",
        mechanism="readcheck.c levels 19 / 20 with MP_LD",
        artifact_sha256={"appFw.so": ZVE10M2_SHA, "av-cam.bin": AVCAM_SHA},
        counters_base=hex(COUNTERS),
        excluded={str(k): v for k, v in EXCLUDED_IDS.items()},
        patches=patches,
        not_checked=["on a camera"],
    )
    (out / "ftpinhibit4_zve10m2_v1.json").write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")
    print("wrote", out / "ftpinhibit4_zve10m2_v1.json", "and", out / "expected_mp_ftpinhibit4_zve10m2_v1.h",
          "(%d counters, %d code guards)" % (len(ld_entries), len(lm)))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
