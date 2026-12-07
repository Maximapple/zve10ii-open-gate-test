#!/bin/bash
# ZV-E10 II (firmware 1.02): apply Cine EI bundle (E37 + D37 + I37: cineei2 + ceiiso + bkclamp3).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
# Writes TEMPORARY bytes into appFw.so in main-processor memory. 100% volatile RAM only; cold boot (battery out 10s) returns to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply cineei "$@"
