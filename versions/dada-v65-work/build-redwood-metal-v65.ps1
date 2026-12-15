$ErrorActionPreference = 'Stop'

$work = 'F:\dada-v65-work'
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

$env:IPHONEOS_DEPLOYMENT_TARGET = '26.0'
$env:PAUTHTEST_SYSROOT = $sdk
$env:CC_arm64e_apple_ios_pauth = "$llvm/clang.exe"
$env:CFLAGS_arm64e_apple_ios_pauth = "-target arm64e-apple-ios26.0 -isysroot $sdk"
$env:AR_arm64e_apple_ios_pauth = "$mingw/llvm-ar.exe"
$env:RUSTFLAGS = '-Zpointer-authentication=+calls,+return-addresses,+auth-traps,+intrinsics -C codegen-units=16 -C debuginfo=0'

$cacheIdentity = @'
import hashlib
from pathlib import Path
import sys
digest = hashlib.sha256()
for base in map(Path, sys.argv[1:]):
    for source in sorted(base.rglob("*")):
        if source.is_file() and (source.suffix == ".rs" or source.name in ("Cargo.toml", "Cargo.lock")):
            relative = source.relative_to(base).as_posix().encode("utf-8")
            digest.update(relative + b"\0")
            digest.update(hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).digest())
print(digest.hexdigest()[:32])
'@
$env:NMB_RUNTIME_ID = $cacheIdentity | python - "$gpuRt" "$gpuBridge/frontend"
if ($LASTEXITCODE -or $env:NMB_RUNTIME_ID -notmatch '^[0-9a-f]{32}$') {
    throw 'Could not compute NMB_RUNTIME_ID'
}
$env:NMB_COMPONENT_ID = 'adrenometal-v65-dada-perf'
$env:NMB_FIXTURE_AIR = "$b/bridge-rebuild/runtime_examples.air"
$env:NMB_FC_AIR = "$b/bridge-rebuild/function_constant.air"
$env:NMB_SCANOUT_AIR = "$b/bridge-rebuild/scanout_convert.air"
$env:NMB_YCBCR_AIR = "$b/bridge-rebuild/ycbcr_convert.air"
$env:NMB_ROTATE_AIR = "$b/bridge-rebuild/rotate_surface.air"

$manifest = @"
[package]
name = "native-metal-bridge"
version = "0.1.0"
edition = "2024"
rust-version = "1.98"

[workspace]

[lib]
crate-type = ["staticlib", "rlib"]
path = "$gpuBridge/frontend/NativeMetalBridge.rs"

[dependencies]
metal2vulkan = { path = "$gpuRt/crates/metal2vulkan", features = ["ash"] }
metal2vulkan-runtime = { path = "$gpuRt/crates/metal2vulkan-runtime" }
libc = "0.2"
sha2 = { version = "0.11", default-features = false }

[profile.release]
opt-level = 3
debug = 0
strip = "debuginfo"
lto = false
codegen-units = 16
panic = "unwind"
incremental = false
"@
[IO.File]::WriteAllText("$gpuBridge/Cargo.toml", $manifest, [Text.UTF8Encoding]::new($false))
Write-Host "[1/5] Building libnative_metal_bridge.a (arm64e-apple-ios-pauth) NMB_RUNTIME_ID=$env:NMB_RUNTIME_ID ..."
$targetDir = "F:\dada-v64-work\ios-target"
& "$t\cargo.exe" build --release --offline -j4 --manifest-path "$gpuBridge/Cargo.toml" --target "$p/arm64e-apple-ios-pauth.json" -Zjson-target-spec '-Zbuild-std=std,panic_unwind' --target-dir $targetDir --lib
if ($LASTEXITCODE) { throw "cargo build failed ($LASTEXITCODE)" }

$archive = "$targetDir\arm64e-apple-ios-pauth\release\libnative_metal_bridge.a"
$feSrc = "$gpuBridge/NativeBridgeMetalFrontend.mm"
$feObj = "$work\NativeBridgeMetalFrontend.o"
$unsigned = "$work\RedwoodMetal.unsigned"
$pending = "$work\RedwoodMetal.pending"
$final = "$work\RedwoodMetal"

Write-Host "[2/5] Compiling NativeBridgeMetalFrontend.mm (arm64e-apple-ios26.0)..."
& "$llvm/clang++.exe" `
    -target arm64e-apple-ios26.0 `
    -isysroot $sdk `
    -O2 -fstack-protector-strong `
    -std=c++20 -fobjc-arc -Wno-deprecated-declarations `
    -I "$sdk/usr/include/pthread" `
    -I "$sdk/usr/include/c++/v1" `
    -I $perf30 `
    -I $amDir `
    -I $pm4Dir `
    -I $vkHeaders `
    -I $mesaInc `
    -I $p `
    -x objective-c++ `
    -c $feSrc -o $feObj
if ($LASTEXITCODE) { throw "clang++ failed ($LASTEXITCODE)" }

Write-Host "[3/5] Linking RedwoodMetal.unsigned on build VM (/mnt/ios26-build/v65-metal)..."
$knownHosts = 'C:\Users\LOCAL_USER\Documents\Codex\2026-12-09\read-thread-01a25660-7227-7cc2-b128\work\v25-buildvm.known_hosts'
$sshKey = Join-Path $env:USERPROFILE '.ssh\LOCAL_BUILD_KEY'
$sshOpts = @('-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
    '-o',"UserKnownHostsFile=$knownHosts",'-o','ConnectTimeout=10','-i',$sshKey)
$guest = 'BUILD_USER@BUILD_HOST'
$remoteWork = '/mnt/ios26-build/v65-metal'
$libs = @('-lobjc','-lz.1','-framework','Foundation','-framework','Metal','-framework','IOSurface','-framework','CoreFoundation','-lc++.1','-lSystem')

& ssh.exe @sshOpts $guest "mkdir -p $remoteWork"
if ($LASTEXITCODE) { throw "ssh mkdir failed ($LASTEXITCODE)" }
& scp.exe @sshOpts "$bridgeRebuild/RedwoodMetalPlugin.o" $feObj "$bridgeRebuild/AdrenoPM4.o" $archive "${guest}:${remoteWork}/"
if ($LASTEXITCODE) { throw "scp upload failed ($LASTEXITCODE)" }
$linkCmd = "set -eu; cd '$remoteWork'; ref=""`$HOME/.cache/codex-dada-ios26-20261202""; export LD_LIBRARY_PATH=""`$ref/linker/lib""; ""`$ref/linker/bin/arm64-apple-darwin20.0.0-ld"" -arch arm64e -platform_version ios 26.0 26.5 -syslibroot ""`$ref/SDK"" -bundle -dead_strip -x -o RedwoodMetal.unsigned RedwoodMetalPlugin.o NativeBridgeMetalFrontend.o AdrenoPM4.o libnative_metal_bridge.a " + ($libs -join ' ')
& ssh.exe @sshOpts $guest $linkCmd
if ($LASTEXITCODE) { throw "VM ld64 failed ($LASTEXITCODE)" }
& scp.exe @sshOpts "${guest}:${remoteWork}/RedwoodMetal.unsigned" $unsigned
if ($LASTEXITCODE) { throw "scp download failed ($LASTEXITCODE)" }

Write-Host "[4/5] Ad-hoc signing RedwoodMetal with rcodesign..."
Copy-Item -LiteralPath $unsigned -Destination $pending -Force
$sign = (Get-ChildItem $tools -Recurse -File -Filter rcodesign.exe | Select-Object -First 1).FullName
Push-Location -LiteralPath $baseline
try {
    & $sign sign --binary-identifier com.apple.RedwoodMetal --info-plist-file 'Info.plist' --code-resources-file '_CodeSignature/CodeResources' $pending
    if ($LASTEXITCODE) { throw "rcodesign failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}

Write-Host "[5/5] Verifying bundle ABI, PAC00, and CodeDirectory hashes..."
python "$bridgeRebuild/verify-plugin.py" $pending $baseline
if ($LASTEXITCODE) { throw "verify-plugin.py failed ($LASTEXITCODE)" }

Move-Item -LiteralPath $pending -Destination $final -Force
Get-FileHash $final, $feObj, $archive | Format-Table Hash, Path -AutoSize
Write-Host "REDWOOD_METAL_V65_OK"
