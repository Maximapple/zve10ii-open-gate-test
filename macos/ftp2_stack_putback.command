#!/bin/bash
# ZV-E10 II (firmware 1.02): put back Wi-Fi FTP Transfer UI v2 stack (X22 -> O22 -> T20 -> X20 -> O20 -> T38).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply ftp-putback "$@"
