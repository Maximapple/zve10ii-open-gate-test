# lensaf_zve10m2_v1 — Third-Party E-Mount Lens Filter Bypass (ZV-E10M2 1.02)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

Optional, strictly RAM-only coprocessor patch (`readcheck.c` LEVEL 16 apply / LEVEL 17 put back) that makes `cp_Mount_IsModelIdFiltered` always return `0` in volatile DMA RAM. Zero flash writes; cleared on battery pull / cold boot.

Reference: `xcsilent/a7iv-video-extensions` commit `ad4f4d63` (`feature=lens-af`).
Background: `Erlla/sony-a7m4-custom-firmware` (`methods/05-third-party-lens-af/`).

## Verified site (`cpapp-b.bin`, load base `0x108000`)

| Field | Value |
|---|---|
| Firmware | `ZV-E10M2` `1.02` |
| `cpapp-b.bin` SHA-256 | `99a1d5ac2f1c873cb560cdb8983c9f001fcdf3efbc1f0b68a323fbfb86f7331c` |
| Classifier VA (`UpdateModelIdFilter`) | `0xa3365c` (2 callers) |
| Getter VA (`IsModelIdFiltered`) | `0xa3369e` (13 callers) |
| Filter flag VA | `0x16bfa18` |
| Config byte VA | `0x1164c07` |
| Aligned 4-byte DMA site | `0xa336a4` (file offset `0x92b6a4`, mode `ldrb_at_plus6`) |
| Stock / Patched hex | `6b100078` -> `6b100020` |

Note: this newer BIONZ XR firmware has **13** call sites to `cp_Mount_IsModelIdFiltered` (vs 12 on earlier gen-2 bodies). The 13th caller is an E-mount (`mount_type == 4`) capability gate that returns `0` when `IsModelIdFiltered() == 1 && state >= 1 && !(rec[0x51] & 0x80)` and `1` otherwise; returning `0` matches first-party Sony lens behavior at all 13 call sites.

## Built helpers

| Level | File | Size | SHA-256 |
|---|---|---:|---|
| 16 (apply) | `windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2/libJit_zve10m2_level16_lensaf_zve10m2_v1.so` | 16400 | `e8f1d71ae54fb26293ff169f2b33bd2abeb2b2992926462acc114d47c69ca1d0` |
| 17 (put back) | `windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2/libJit_zve10m2_level17_lensaf_zve10m2_v1.so` | 16400 | `da28fd8389203886daa80f79a310ac3dd5053bbdb3464e36fc4d021587fed77a` |

## Scope and safety

- Single atomic 4-byte aligned DMA write, strictly within one 64-byte cache line.
- Non-overlapping bracketing guards verify exact firmware bytes before any write.
- Classifier (`UpdateModelIdFilter`) is untouched and continues recording the raw `model_id >= 0xC000 && (model_id & 0xFFF) != 0xFFF` classification in RAM.
- This bypasses Mechanism 1 (the numeric lens-ID compatibility filter) only. It does not remove separate category/capability/profile-based AF range gates.
- No physical AF speed, tracking, or burst claims are made until tested on real hardware.
