#!/bin/bash
# ZV-E10 II (firmware 1.02): apply ntsc30_hevc_zve10m2_v1 (NH37: XAVC S 4K 29.97p HEVC 4:2:0/4:2:2 10-bit).
# Hardware-Verified on NTSC 1.02 (#14: 3840x2160 29.97p HEVC 4:2:2 10-bit ~140 Mbps, V60 OK).
# 100% volatile RAM only; cold boot (battery out 10s) returns to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply ntsc30hevc "$@"
