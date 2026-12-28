#!/bin/bash
# ZV-E10 II (firmware 1.02): apply optional Cine EI live-view Base ISO readout (H36 -> H37: cineei_hud_zve10m2_v1).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
# Writes 4 TEMPORARY bytes into appFw.so in main-processor memory. 100% volatile RAM only; cold boot (battery out 10s) returns to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply cineei-hud "$@"
