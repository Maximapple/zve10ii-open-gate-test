#!/bin/bash
# ZV-E10 II (firmware 1.02): apply ogfilesi2560_zve10m2_v1 (SI19: XAVC S-I 4K All-Intra 3840x2560).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
# 100% volatile RAM only; cold boot (battery out 10s) returns to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply xavcsi "$@"
