#!/bin/bash
# Build the three card-speed helper libraries (F36 check, F37 apply, F38 put back) for ZV-E10 II 1.02 (design cardspeed_off_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02); volatile RAM only.
# usage: build.sh [PYTHON_WITH_ZIGLANG]
# Run build_cardspeed_zve10ii.py first to generate expected_cardspeed_zve10m2_v1.h.
set -e
PY="${1:-python3}"
H="$(cd "$(dirname "$0")" && pwd)"
OUT="$H/../../../windows/tools/camera_tests/CT6_memory_read_check/helper_zve10m2"
build_one() {
  local L="$1" NAME="$2"
  LC_ALL=C SOURCE_DATE_EPOCH=0 "$PY" -m ziglang cc -target aarch64-linux-gnu -std=gnu11 -O1 -Wall -Wextra -Werror -fPIC -shared -nostdlib -ffreestanding -fno-stack-protector -fno-builtin \
    -fno-asynchronous-unwind-tables -Wl,-soname,libJit.so -Wl,--no-undefined -Wl,-z,now -g0 -s -Wl,-z,max-page-size=4096 -DLEVEL=$L -I"$H" "$H/zve10iicardspeed.c" -o "$OUT/$NAME"
  echo "$(shasum -a 256 "$OUT/$NAME" | cut -c1-64) $(wc -c < "$OUT/$NAME" | tr -d ' ') $NAME"
}
build_one 36 "libJit_zve10m2_csoff36.so"
build_one 37 "libJit_zve10m2_csoff37.so"
build_one 38 "libJit_zve10m2_csoff38.so"
