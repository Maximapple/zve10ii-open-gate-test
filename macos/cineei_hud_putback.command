#!/bin/bash
# ZV-E10 II (firmware 1.02): put back optional Cine EI live-view Base ISO readout (H38: cineei_hud_zve10m2_v1).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply cineei-hud-putback "$@"
