#!/bin/bash
# ZV-E10 II (firmware 1.02): put back ntsc30_hevc_zve10m2_v1 (NH38: restore XAVC S 4K 29.97p AVC).
# Hardware-Verified on NTSC 1.02 (#14).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply ntsc30hevc-putback "$@"
