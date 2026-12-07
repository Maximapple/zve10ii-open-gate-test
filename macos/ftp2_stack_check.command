#!/bin/bash
# ZV-E10 II (firmware 1.02): read-only check for FTP v2 Backup clamp (T36: ftpbkclamp_zve10m2_v1).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply ftp-check "$@"
