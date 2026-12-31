#!/bin/sh
set -eu
cd "$(dirname "$0")"
temp=$(mktemp -d)
trap 'rm -f "$temp/sys/ioccom.h" "$temp/frame"; rmdir "$temp/sys" "$temp"' EXIT
mkdir "$temp/sys"
touch "$temp/sys/ioccom.h"
for opt in -DBEFORE -DAFTER; do
  gcc -fsanitize=address,undefined -I"$temp" "$opt" test_frame.c -o "$temp/frame"
  "$temp/frame"
done
