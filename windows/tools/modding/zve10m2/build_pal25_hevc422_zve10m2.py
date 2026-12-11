#!/usr/bin/env python3
"""Generate pal25_hevc_422_zve10m2_v1 design JSON and MP_H C header for Sony ZV-E10 II (ZV-E10M2) 1.02.

OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.

Changes XAVC S 4K 4:2:2 10-bit (25p 140M) video_param_codec (VPC) from
2 (AVC High 4:2:2 10-bit) to 7 (HEVC 4:2:2 10-bit) in appFw.so PT_LOAD[0]
(volatile RAM only via COW mprotect + I/D-cache sync).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DESIGN_OUT = ROOT / "windows/tools/modding/designs/pal25_hevc_422_zve10m2_v1.json"
HEADER_OUT = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper/expected_mp_pal25_hevc_422_zve10m2_v1.h"

APPFW_SHA256 = "bf000e13f33109cfd09152777480de196bc6dd7a25c8d2e9d5c3e6829dc23d92"

PATCHES = [
    (
        "CONV-VPC",
        0x0317C350,
        "40008052",
        "e0008052",
        "infra_wrapper_mpr::detail::convert2MovieMainParams",
        "XAVC S 4K 4:2:2 10-bit VPC: mov w0, #2 -> mov w0, #7",
    ),
    (
        "MPR-VPC",
        0x03180A04,
        "40008052",
        "e0008052",
        "infra_wrapper_mpr::detail::mpr_SetMovieRecParam",
        "XAVC S 4K chroma==1 VPC: mov w0, #2 -> mov w0, #7 (stored at [x29, #0x474])",
    ),
]

GUARDS = [
    (0x0000000, 16, "7f454c46020101030000000000000000", "ELF64 header magic"),
    (0x317C340, 16, "a0008052fdffff1760008052fbffff17", "convert2MovieMainParams aligned pre-guard"),
    (0x317C360, 16, "f55b42a9f76343a9f96b44a9fb7345a9", "convert2MovieMainParams aligned post-guard"),
    (0x31809F0, 16, "2cbb0394c2c48452aaffff17bf7704b9", "mpr_SetMovieRecParam aligned pre-guard"),
    (0x3180A10, 16, "200400341f04007120030054778300d0", "mpr_SetMovieRecParam aligned post-guard"),
]


def verify_against_appfw(appfw_path: Path) -> None:
    raw = appfw_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != APPFW_SHA256:
        raise SystemExit(f"appFw.so SHA-256 mismatch: got {sha}, expected {APPFW_SHA256}")
    for goff, glen, ghex, note in GUARDS:
        if goff % 16 != 0 or glen > 16:
            raise SystemExit(f"Guard 0x{goff:x} must be 16-byte aligned and <= 16 bytes")
        gexp = bytes.fromhex(ghex)
        for pid, poff, old_hex, _, _, _ in PATCHES:
            plen = len(bytes.fromhex(old_hex))
            if goff < poff + plen and poff < goff + glen:
                raise SystemExit(f"Guard 0x{goff:x} ({note}) overlaps patch {pid} 0x{poff:x}")
        actual = raw[goff : goff + glen]
        if actual != gexp:
            raise SystemExit(f"Guard mismatch at 0x{goff:x} ({note}): got {actual.hex()}, expected {ghex}")
    for pid, poff, old_hex, _, _, note in PATCHES:
        oexp = bytes.fromhex(old_hex)
        actual_site = raw[poff : poff + len(oexp)]
        if actual_site != oexp:
            raise SystemExit(f"Site mismatch for {pid} at 0x{poff:x} ({note}): got {actual_site.hex()}, expected {old_hex}")


def fmt_c_bytes(data: bytes) -> str:
    padded = list(data) + [0] * (16 - len(data))
    return "{ " + ", ".join(f"0x{b:02x}" for b in padded) + " }"


def write_outputs() -> None:
    design = {
        "schema_version": 1,
        "design": "pal25_hevc_422_zve10m2_v1",
        "build": "zve10m2_102",
        "camera": "ZV-E10M2 (ZV-E10 II), firmware 1.02",
        "title": "PAL 25p HEVC 4:2:2 10-bit via XAVC S 4K 4:2:2 10-bit 140M (volatile RAM COW mprotect)",
        "status": "OFFLINE-EMULATED ONLY — not yet tested on physical hardware",
        "target_library": "appFw.so",
        "persistent_writes": False,
        "artifact_sha256": {
            "appFw.so": APPFW_SHA256,
        },
        "patches": [
            {
                "id": pid,
                "binary": "appFw.so",
                "kind": "code",
                "function": fn,
                "file_off": f"0x{off:x}",
                "va": f"0x{off:x}",
                "length": len(bytes.fromhex(old_hex)),
                "old": old_hex,
                "new": new_hex,
                "note": note,
            }
            for pid, off, old_hex, new_hex, fn, note in PATCHES
        ],
        "guards": [
            {
                "binary": "appFw.so",
                "file_off": f"0x{off:x}",
                "va": f"0x{off:x}",
                "length": length,
                "bytes": ghex,
                "note": note,
            }
            for off, length, ghex, note in GUARDS
        ],
    }
    DESIGN_OUT.parent.mkdir(parents=True, exist_ok=True)
    DESIGN_OUT.write_text(json.dumps(design, indent=1) + "\n", encoding="utf8")

    entries = [
        f'    {{ 0x{off:x}U, {length}U, 0U, {fmt_c_bytes(bytes.fromhex(ghex))}, {fmt_c_bytes(b"")} }}, /* {note} */'
        for off, length, ghex, note in GUARDS
    ] + [
        f'    {{ 0x{off:x}U, {len(bytes.fromhex(old_hex))}U, 1U, {fmt_c_bytes(bytes.fromhex(old_hex))}, {fmt_c_bytes(bytes.fromhex(new_hex))} }}, /* {pid} */'
        for pid, off, old_hex, new_hex, _, _ in PATCHES
    ]

    header = "\n".join([
        "/* Generated by windows/tools/modding/zve10m2/build_pal25_hevc422_zve10m2.py. Do not edit. */",
        f"/* appFw.so {APPFW_SHA256[:16]}... (ZV-E10M2 1.02). */",
        '#define MP_DESIGN "pal25_hevc_422_zve10m2_v1"',
        "#define MP_MAX 32",
        f"static const struct mp_site mp_fw[{len(entries)}] = {{",
        *entries,
        "};",
        "",
    ])
    HEADER_OUT.write_text(header, encoding="utf8")


def main() -> None:
    ap = argparse.ArgumentParser()
    cands = []
    for k in ("ZVE10M2_APPFW", "ZVE10II_APPFW"):
        if k in os.environ:
            cands.append(Path(os.environ[k]))
    for env in ("ZVE10II_FW_DIR", "ZVE10M2_FW_DIR", "ZVE10II_FW_DEV", "ZVE10II_FW"):
        if env in os.environ:
            cands.append(Path(os.environ[env]) / "nflasha15_unpacked/lib/appFw.so")
            cands.append(Path(os.environ[env]) / "nflasha15/lib/appFw.so")
    default_appfw = next((p for p in cands if p.is_file()), None)
    ap.add_argument("--appfw", type=Path, default=default_appfw)
    args = ap.parse_args()
    if args.appfw is not None:
        verify_against_appfw(args.appfw)
    write_outputs()
    print(f"Wrote {DESIGN_OUT} and {HEADER_OUT} ({len(PATCHES)} patches, {len(GUARDS)} guards)")


if __name__ == "__main__":
    main()
