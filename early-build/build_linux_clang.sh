#!/usr/bin/env bash
set -euo pipefail

host=/mnt/ios26-host
work=/mnt/ios26-build
mountpoint -q "$work"
mkdir -p "$work/sources/llvm-58c46ba" "$work/toolchain/llvm-xnu"
source="$work/sources/llvm-58c46ba"
archive="$host/sources/llvm-58c46ba-proxy.tar.gz"
patch="$work/sources/llvm-xnu-builtin-type.patch"
tr -d '\r' < "$host/sources/llvm-xnu-builtin-type.patch" > "$patch"
if [[ ! -f "$source/.dada-applied" ]]; then
    tar -xzf "$archive" --strip-components=1 -C "$source" --wildcards \
        '*/llvm' '*/clang' '*/cmake' '*/third-party' '*/libcxx/utils' '*/libc'
    git -C "$source" apply --check "$patch"
    git -C "$source" apply "$patch"
    touch "$source/.dada-applied"
fi
ninja="$work/toolchain/usr/bin/ninja"
cmake -S "$source/llvm" -B "$work/clang-build" -G Ninja \
    -DCMAKE_MAKE_PROGRAM="$ninja" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=/usr/bin/clang-21 -DCMAKE_CXX_COMPILER=/usr/bin/clang++-21 \
    -DCMAKE_INSTALL_PREFIX="$work/toolchain/llvm-xnu" \
    -DLLVM_ENABLE_PROJECTS=clang -DLLVM_TARGETS_TO_BUILD=AArch64 \
    -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF \
    -DLLVM_INCLUDE_EXAMPLES=OFF -DCLANG_INCLUDE_TESTS=OFF \
    -DLLVM_ENABLE_TERMINFO=OFF -DLLVM_ENABLE_ZSTD=OFF \
    -DLLVM_PARALLEL_LINK_JOBS=1 -DCLANG_ENABLE_STATIC_ANALYZER=OFF \
    -DCLANG_ENABLE_ARCMT=OFF -DLLVM_ENABLE_LTO=OFF
"$ninja" -C "$work/clang-build" -j4 install-clang install-clang-resource-headers
compiler="$work/toolchain/llvm-xnu/bin/clang"
"$compiler" --version
printf '%s\n' '#if __has_builtin(__builtin_xnu_type_summary)' 'XNU_BUILTINS_OK' '#endif' \
    | "$compiler" -target arm64e-apple-ios26.0 -E - | grep -x XNU_BUILTINS_OK
