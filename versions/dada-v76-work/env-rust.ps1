$ErrorActionPreference = 'Stop'

$work = 'F:\dada-v76-work'
$gpuRt = "$work\gpu-rt".Replace('\', '/')
$gpuBridge = "$work\gpu-bridge".Replace('\', '/')
$scratchRoot = 'F:\download-edge\ios-dada\.ios26-build-scratch'
$b = "$scratchRoot\metal-render-target-20261203".Replace('\', '/')
$i = "$b/inputs"
$p = "$i/nx789j-hakios-ios26-trial-121/patches/gpu2"
$rt = "$scratchRoot\metal-bridge-rebuild"
$perf30 = 'F:/15-ios-2/dada-performance-30h-20261206'
$root = "G:/15$([char]0x7cfb)$([char]0x7edf)/ios26-dada"
$tools = "$root/build/native-mesh/tools"
$sdk = (Get-ChildItem "$tools/sdk" -Directory | Select-Object -First 1).FullName.Replace('\', '/') + '/iPhoneOS26.5.sdk'
$baseline = "$root/sources/redmagic-trial-121-gpu/RedwoodMetal.bundle"
$llvm = 'C:/Program Files/LLVM/bin'
$amDir = (Get-ChildItem "$b/inputs" -Directory -Filter 'AdrenoMetal-*' | Select-Object -First 1).FullName
$pm4Dir = (Get-ChildItem "$b/inputs" -Directory -Filter 'AdrenoPM4-*' | Select-Object -First 1).FullName
$vkHeaders = "$scratchRoot/mesh-trilayer-20261203/vulkan-headers"
$mesaInc = 'F:/15-ios-2/mesa-85fda3b-source/include'
$bridgeRebuild = "$b/bridge-rebuild"

$env:CARGO_HOME = "$rt\cargo"
$env:RUSTUP_HOME = "$rt\rustup"
$t = "$env:RUSTUP_HOME\toolchains\nightly-2026-11-03-x86_64-pc-windows-gnu\bin"
$env:RUSTC = "$t\rustc.exe"
$env:LIBRARY_PATH = (Resolve-Path "$t\..\lib\rustlib\x86_64-pc-windows-gnu\lib\self-contained").Path
$mingw = "$scratchRoot\mesh-trilayer-20261203\llvm-mingw-nightly-ucrt-x86_64\bin"
$env:PATH = "$mingw;$t;$env:PATH"
$env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = "$mingw\x86_64-w64-mingw32-clang.exe"
$env:TMP = (New-Item -ItemType Directory -Force "$work\tmp").FullName
$env:TEMP = $env:TMP


$ndk="$scratchRoot/android-ndk-r30"
$env:PATH="$ndk/shader-tools/windows-x86_64;$ndk/toolchains/llvm/prebuilt/windows-x86_64/bin;$env:PATH"
$env:METAL2VULKAN_REPRO_DIR="$work/tmp/repro"
$env:CARGO_TARGET_DIR="$work/target"
$env:CARGO_NET_OFFLINE="true"
$env:CARGO_INCREMENTAL="0"
