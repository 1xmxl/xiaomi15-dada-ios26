#!/usr/bin/env bash
# Run in the prepared /mnt/ios26-build/dada-port92 workspace with the paired source files.
set -euo pipefail
export DADA_XNU_CLANG=/usr/bin/clang-21 TMPDIR="$PWD"
function build_efi(){ clang-21 -DDADA_RAM_RUN=$2 -Werror --target=aarch64-unknown-windows -ffreestanding -fno-builtin -fno-stack-protector -fshort-wchar -mgeneral-regs-only -O1 -Wall -Wextra -Wno-unused-parameter -DPAYLOAD_BASE=0xA8000000ULL -DPAYLOAD_MAX_SIZE=0x10000000ULL -c "$1.c" -o "$1.obj" && lld-link-21 /subsystem:efi_application /entry:efi_main /nodefaultlib /base:0xA1000000 /timestamp:0 /out:"$1.efi" "$1.obj"; }; 
cp dada92.c ram92.c
build_efi dada92 0
build_efi ram92 1
python3 build92.py >build92.log
python3 testpower.py >power92.log
cp ../dada-port90/{tests90.py,test_fb_retained_layers_w33_host.py,test_sysopt_w34_fb_yuv_xpc_host.py,transition91.py,wait90.py,swapwait.inc} .
cp dada92.c loader.c
python3 ../dada-port90/check91.py >abi92.log 2>&1 || { head -c 360 abi92.log; exit 1; }
python3 transition91.py >transition92.log
python3 wait90.py;for cc in clang++ g++;do "$cc" -std=c++17 -fsanitize=address,undefined -no-pie wait90.cpp -o wait92;./wait92;done >wait92.log
python3 -u tests90.py >tests92.log 2>&1 || { tail -c 380 tests92.log; exit 1; }; tail -1 tests92.log
python3 testrows.py
for cc in clang++ g++;do "$cc" -std=c++17 -O1 -fsanitize=address,undefined -no-pie rows92.cpp -o rows92;./rows92;done >rows92.log
cat rows92.log
sha256sum dada92.efi ram92.efi joined92-kernel

