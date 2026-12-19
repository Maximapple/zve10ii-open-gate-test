#!/bin/bash
# ZV-E10 II (firmware 1.02): READ-ONLY check for True Shutter Angle 3.0 (C36, shutterangle3_zve10m2_v1).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply shutterangle3-check "$@"
