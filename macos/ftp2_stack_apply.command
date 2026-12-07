#!/bin/bash
# ZV-E10 II (firmware 1.02): apply hardened Wi-Fi-only FTP Transfer UI v2 in one USB session (T36 -> T37 -> O19 -> X19 -> T19 -> O21 -> X21).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
# Writes TEMPORARY bytes into appFw.so in main-processor memory. 100% volatile RAM only; cold boot (battery out 10s) returns to stock.
# Turn Wi-Fi Connect ON in the Network menu BEFORE running (O19 refuses while Wi-Fi Connect is Off). Do NOT choose USB LAN / tethering.
cd "$(dirname "$0")" || exit 1
echo "This applies the Wi-Fi FTP Transfer UI v2 stack (Backup-clamped, RAM-only) on ZV-E10 II 1.02."
echo "Camera: cold booted (battery out 10s), Still mode, USB connected (Mass Storage)."
echo "Turn Wi-Fi Connect ON in the Network menu NOW (O19 refuses while Wi-Fi Connect is Off)."
read -r -p "Type WIFI-ON once Wi-Fi Connect is on: " W
[ "$W" = "WIFI-ON" ] || { echo "Not confirmed: nothing was sent."; exit 1; }
exec "$PWD/run.sh" apply ftp "$@"
