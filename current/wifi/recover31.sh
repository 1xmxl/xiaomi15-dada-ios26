#!/bin/bash
set -euo pipefail

stage=$(cd "$(dirname "$0")" && pwd)
base=$(dirname "$stage")
root=$(dirname "$base")
clang="$root/llvm-build/bin/clang-24"
resource=$("$clang" -print-resource-dir)
ld64="$base/ath12k-ld64"
export LD_LIBRARY_PATH="$base/ath12k-linker-libs"

wifi_build="$base/wifi-sta-ps"
wifi="$wifi_build/ath12kwifi"
compile_wifi() {
    "$clang" -target arm64e-apple-ios16.5 -mkernel -mgeneral-regs-only -fno-builtin -fno-common \
    -ffreestanding -fno-strict-aliasing -nostdinc -isystem "$wifi/shim/libc" -isystem "$resource/include" \
    -std=gnu11 -O2 -g0 -w -DCONFIG_ATH12K_DEBUG -include lx_pci.h \
    -I"$wifi/shim/include" -I"$wifi/include" -I"$wifi_build/gen/pinned" -I"$wifi/src" \
    -I"$wifi_build/gen/ath12k-src" -I"$wifi_build/gen/ath12k-src/wifi7" \
        -c "$1" -o "$2"
}
compile_wifi "$stage/nw_sta.c" "$stage/nw_sta.o"
compile_wifi "$stage/wmi.c" "$stage/ath12k_wmi.o"
compile_wifi "$stage/pci.c" "$stage/ath12k_pci.o"
compile_wifi "$stage/lx_rt.c" "$stage/lx_rt.o"
wifi_objects=()
for object in "$wifi_build"/obj/*.o; do
    case "${object##*/}" in
        nw_sta.o|ath12k_wmi.o|ath12k_pci.o|lx_rt.o) wifi_objects+=("$stage/${object##*/}") ;;
        *) wifi_objects+=("$object") ;;
    esac
done
"$ld64" -r -arch arm64e "${wifi_objects[@]}" -o "$stage/wifi-unexported.o"
"$ld64" -r -arch arm64e -exported_symbols_list "$wifi_build/exported.txt" \
    "$stage/wifi-unexported.o" -o "$stage/ios26-ath12k-sta-ps.o"

