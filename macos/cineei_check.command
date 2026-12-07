#!/bin/bash
# ZV-E10 II (firmware 1.02): READ-ONLY check for Cine EI bundle (E36 + D36 + I36: cineei2 + ceiiso + bkclamp3).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply cineei-check "$@"
