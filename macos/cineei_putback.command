#!/bin/bash
# ZV-E10 II (firmware 1.02): put back Cine EI bundle (I38 -> D38 -> E38: bkclamp3 -> ceiiso -> cineei2).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply cineei-putback "$@"
