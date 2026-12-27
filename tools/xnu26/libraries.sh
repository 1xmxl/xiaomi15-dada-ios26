#!/usr/bin/env bash
set -euo pipefail
work=$PWD
source="$work/xnu-src"
hdr="$source/BUILD/obj/EXPORT_HDRS"
: "${LIBDISPATCH:?}" "${LIBPTHREAD:?}"
test -d "$hdr/osfmk"
mkdir -p stage2 sdk/usr/local/lib/kernel
set -- -I"$hdr/osfmk" -I"$hdr/bsd" -I"$hdr/libkern" -I"$hdr/pexpert" -I"$hdr/iokit" -I"$hdr/security" -I"$source/EXTERNAL_HEADERS"
bin/xnu-clang -c -Os -mkernel -nostdinc -fno-builtin -DKERNEL=1 -DKERNEL_PRIVATE=1 -DXNU_KERNEL_PRIVATE=1 -DPRIVATE=1 -D__DARWIN_64_BIT_INO_T=1 -DDISPATCH_USE_DTRACE=0 -DOS_ATOMIC_CONFIG_MEMORY_ORDER_DEPENDENCY=1 -DOS_ATOMIC_CONFIG_STARVATION_FREE_ONLY=0 -DOS_FIREHOSE_SPI=1 -DARM64_BOARD_CONFIG_BCM2837 -I"$LIBDISPATCH" -I"$LIBDISPATCH/src" -I"$LIBDISPATCH/src/firehose" "$@" -I"$source/libkern/firehose" -I"$hdr/libkern/os" -I"$work/sdk/usr/local/include/kernel" -o stage2/firehose_buffer.o "$LIBDISPATCH/src/firehose/firehose_buffer.c"
"${LLVM_AR:-llvm-ar}" rcs sdk/usr/local/lib/kernel/libfirehose_kernel.a stage2/firehose_buffer.o
pthread="$LIBPTHREAD"
for file in kern_init; do
    bin/xnu-clang -c -Os -mkernel -nostdinc -fno-builtin -fno-common -Wno-int-conversion -DKERNEL=1 -DKERNEL_PRIVATE=1 -DXNU_KERNEL_PRIVATE=1 -DPRIVATE=1 -D__PTHREAD_EXPOSE_INTERNALS__=1 -Dpthread_kern=pthread_kext_kern -Dcurrent_uthread=pthread_kext_current_uthread -D__DARWIN_64_BIT_INO_T=1 -DARM64_BOARD_CONFIG_BCM2837 -DBSD_KERNEL_PRIVATE=1 -DBSD_BUILD=1 -D_KERNEL_BUILD=1 -DKERNEL_BUILD=1 -DMACH_KERNEL=1 -I"$pthread" -I"$pthread/kern" "$@" -I"$pthread/include" -I"$pthread/private" -I"$work/sdk/usr/local/include/kernel" -I"$work/sdk/usr/include" -o "stage2/pthread_$file.o" "$pthread/kern/$file.c"
done
"${LLVM_AR:-llvm-ar}" rcs sdk/usr/local/lib/kernel/libpthread_kext.a stage2/pthread_kern_init.o
file stage2/*.o
