$ErrorActionPreference = 'Stop'

$v68Work = 'F:\dada-v68-work'
$work = 'F:\dada-v71-work'
New-Item -ItemType Directory -Force $work | Out-Null

$scratchRoot = 'F:\download-edge\ios-dada\.ios26-build-scratch'
$b = "$scratchRoot\metal-render-target-20261203".Replace('\', '/')
$i = "$b/inputs"
$p = "$i/nx789j-hakios-ios26-trial-121/patches/gpu2"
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

$feSrc = "$work\NativeBridgeMetalFrontend.mm"
$feObj = "$work\NativeBridgeMetalFrontend.o"
$archive = "$v68Work\ios-target\arm64e-apple-ios-pauth\release\libnative_metal_bridge.a"
$unsigned = "$work\RedwoodMetal.unsigned"
$pending = "$work\RedwoodMetal.pending"
$final = "$work\RedwoodMetal"

Write-Host "[1/4] Patching NativeBridgeMetalFrontend.mm for v71 (safe surface flush + wait_scheduled present commit)..."
@'
from pathlib import Path

src = Path(r"F:\dada-v68-work\gpu-bridge\NativeBridgeMetalFrontend.mm").read_text(encoding="utf-8")

def replace_once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    assert n == 1, f"{label}: expected 1 match, got {n}"
    return text.replace(old, new, 1)

# 1. Restore default surface flush ON (matches gpu_surface_coherent=0); allow NB_SURFACE_FLUSH=0 opt-out.
old_flush = (
    'static const bool gSurfaceFlushEnabled=[]{\n'
    ' const char *v=getenv("NB_SURFACE_FLUSH");\n'
    ' if(v && v[0]==\'1\')return true;\n'
    ' return false;\n'
    '}();\n'
)
new_flush = (
    'static const bool gSurfaceFlushEnabled=[]{\n'
    ' const char *v=getenv("NB_SURFACE_FLUSH");\n'
    ' if(v && v[0]==\'0\')return false;\n'
    ' return true;\n'
    '}();\n'
)
src = replace_once(src, old_flush, new_flush, "restore gSurfaceFlushEnabled default ON")

# 2. For backboardd presentation commits, default to wait_scheduled (mode=2) so surface->drawn
#    is guaranteed updated in RedwoodGPU::submit() BEFORE SwapEnd without blocking on GPU execution.
#    NB_SYNC_PRESENT_COMMIT=1 restores full completion wait; =0 disables wait (v68 behavior).
old_sync = (
    ' static const bool gSyncPresentCommit=[]{\n'
    '  const char *v=getenv("NB_SYNC_PRESENT_COMMIT");\n'
    '  return v && v[0]==\'1\';\n'
    ' }();\n'
    ' if(gSyncPresentCommit && nativeIsRenderServer() && self.nativePresentation) {\n'
    '  encodeDrain();\n'
    '  if(!self.failedLocally && _handle)nmb_command_buffer_wait(_handle,0);\n'
    ' }\n'
)
new_sync = (
    ' static const int gSyncPresentCommit=[]{\n'
    '  const char *v=getenv("NB_SYNC_PRESENT_COMMIT");\n'
    '  if(v && v[0]==\'1\')return 1;\n'
    '  if(v && v[0]==\'0\')return 0;\n'
    '  return 2;\n'
    ' }();\n'
    ' if(gSyncPresentCommit && nativeIsRenderServer() && self.nativePresentation) {\n'
    '  encodeDrain();\n'
    '  if(!self.failedLocally && _handle) {\n'
    '   if(gSyncPresentCommit==1)nmb_command_buffer_wait(_handle,0);\n'
    '   else nmb_command_buffer_wait_scheduled(_handle);\n'
    '  }\n'
    ' }\n'
)
src = replace_once(src, old_sync, new_sync, "wait_scheduled default for render server presentation")

Path(r"F:\dada-v71-work\NativeBridgeMetalFrontend.mm").write_text(src, encoding="utf-8", newline="\n")
print("Patched NativeBridgeMetalFrontend.mm OK")
'@ | python -
if ($LASTEXITCODE) { throw "patch failed ($LASTEXITCODE)" }

Write-Host "[2/4] Compiling NativeBridgeMetalFrontend.mm (arm64e-apple-ios26.0)..."
& "$llvm/clang++.exe" `
    -target arm64e-apple-ios26.0 `
    -isysroot $sdk `
    -O3 -fstack-protector-strong `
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

Write-Host "[3/4] Linking RedwoodMetal.unsigned on build VM (/mnt/ios26-build/v71-metal)..."
$knownHosts = 'C:\Users\LOCAL_USER\Documents\Codex\2026-12-09\read-thread-01a25660-7227-7cc2-b128\work\v25-buildvm.known_hosts'
$sshKey = Join-Path $env:USERPROFILE '.ssh\LOCAL_BUILD_KEY'
$sshOpts = @('-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o',"UserKnownHostsFile=$knownHosts",'-o','ConnectTimeout=10','-i',$sshKey)
$guest = 'BUILD_USER@BUILD_HOST'
$remoteWork = '/mnt/ios26-build/v71-metal'
$libs = @('-lobjc','-lz.1','-framework','Foundation','-framework','Metal','-framework','IOSurface','-framework','CoreFoundation','-lc++.1','-lSystem')

& ssh.exe @sshOpts $guest "mkdir -p $remoteWork && cp /mnt/ios26-build/v68-metal/RedwoodMetalPlugin.o /mnt/ios26-build/v68-metal/AdrenoPM4.o /mnt/ios26-build/v68-metal/libnative_metal_bridge.a $remoteWork/"
if ($LASTEXITCODE) { throw "ssh prep failed ($LASTEXITCODE)" }
& scp.exe @sshOpts $feObj "${guest}:${remoteWork}/NativeBridgeMetalFrontend.o"
if ($LASTEXITCODE) { throw "scp upload failed ($LASTEXITCODE)" }
$linkCmd = "set -eu; cd '$remoteWork'; ref=""`$HOME/.cache/codex-dada-ios26-20261202""; export LD_LIBRARY_PATH=""`$ref/linker/lib""; ""`$ref/linker/bin/arm64-apple-darwin20.0.0-ld"" -arch arm64e -platform_version ios 26.0 26.5 -syslibroot ""`$ref/SDK"" -bundle -dead_strip -x -o RedwoodMetal.unsigned RedwoodMetalPlugin.o NativeBridgeMetalFrontend.o AdrenoPM4.o libnative_metal_bridge.a " + ($libs -join ' ')
& ssh.exe @sshOpts $guest $linkCmd
if ($LASTEXITCODE) { throw "VM ld64 failed ($LASTEXITCODE)" }
& scp.exe @sshOpts "${guest}:${remoteWork}/RedwoodMetal.unsigned" $unsigned
if ($LASTEXITCODE) { throw "scp download failed ($LASTEXITCODE)" }

Write-Host "[4/4] Signing and verifying RedwoodMetal..."
Copy-Item -LiteralPath $unsigned -Destination $pending -Force
$sign = (Get-ChildItem $tools -Recurse -File -Filter rcodesign.exe | Select-Object -First 1).FullName
Push-Location -LiteralPath $baseline
try {
    & $sign sign --binary-identifier com.apple.RedwoodMetal --info-plist-file 'Info.plist' --code-resources-file '_CodeSignature/CodeResources' $pending
    if ($LASTEXITCODE) { throw "rcodesign failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
python "$bridgeRebuild/verify-plugin.py" $pending $baseline
if ($LASTEXITCODE) { throw "verify-plugin.py failed ($LASTEXITCODE)" }
Move-Item -LiteralPath $pending -Destination $final -Force
Get-FileHash $final, $feObj | Format-Table Hash, Path -AutoSize
Write-Host "REDWOOD_METAL_V71_OK"
