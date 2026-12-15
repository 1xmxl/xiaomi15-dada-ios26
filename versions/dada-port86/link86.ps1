$ErrorActionPreference = 'Stop'

$v76Work = 'F:\dada-port85'
$work = $PSScriptRoot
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
$feObj = "$v76Work\NativeBridgeMetalFrontend.o"
$archive = "$v76Work\ios-target\arm64e-apple-ios-pauth\release\libnative_metal_bridge.a"
$unsigned = "$work\RedwoodMetal.unsigned"
$pending = "$work\RedwoodMetal.pending"
$final = "$work\RedwoodMetal"

foreach($unit in "RedwoodMetalPlugin","redwood_metal_primer"){
Write-Host "[2/4] Compiling NativeBridgeMetalFrontend.mm (arm64e-apple-ios26.0)..."
& "$llvm/clang++.exe" `
    -target arm64e-apple-ios26.0 `
    -isysroot $sdk `
    -O3 -fstack-protector-strong `
    -std=c++20 -fobjc-arc -Wno-deprecated-declarations `
    -idirafter "$sdk/usr/include/pthread" `
    -I "$sdk/usr/include/c++/v1" `
    -I $perf30 `
    -I $amDir `
    -I $pm4Dir `
    -I $vkHeaders `
    -I $mesaInc `
    -I $p `
    -x objective-c++ `
    -c "$work/$unit.mm" -o "$work/$unit.o"
if ($LASTEXITCODE) { throw "clang++ failed ($LASTEXITCODE)" }

}
Write-Host "[3/4] Linking RedwoodMetal.unsigned on build VM (/mnt/ios26-build/dada-port86/metal)..."
$knownHosts = 'C:\Users\LOCAL_USER\Documents\Codex\2026-12-09\read-thread-01a25660-7227-7cc2-b128\work\v25-buildvm.known_hosts'
$sshKey = Join-Path $env:USERPROFILE '.ssh\LOCAL_BUILD_KEY'
$sshOpts = @('-o','BindAddress=BUILD_HOST','-o','StrictHostKeyChecking=yes','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o',"UserKnownHostsFile=$knownHosts",'-o','ConnectTimeout=10','-i',$sshKey)
$guest = 'BUILD_USER@BUILD_HOST'
$remoteWork = '/mnt/ios26-build/dada-port86/metal'
$libs = @('-lobjc','-lz.1','-framework','Foundation','-framework','Metal','-framework','IOSurface','-framework','CoreFoundation','-lc++.1','-lSystem')

& ssh.exe @sshOpts $guest "mkdir -p $remoteWork"
if ($LASTEXITCODE) { throw "ssh prep failed ($LASTEXITCODE)" }
& scp.exe @sshOpts "$work/RedwoodMetalPlugin.o" $feObj "$bridgeRebuild/AdrenoPM4.o" $archive "${guest}:${remoteWork}/"
if ($LASTEXITCODE) { throw "scp upload failed ($LASTEXITCODE)" }
$linkCmd = "set -eu; export TMPDIR=/mnt/ios26-build/tmp; cd '$remoteWork'; ref=""`$HOME/.cache/codex-dada-ios26-20261202""; export LD_LIBRARY_PATH=""`$ref/linker/lib""; ""`$ref/linker/bin/arm64-apple-darwin20.0.0-ld"" -arch arm64e -platform_version ios 26.0 26.5 -syslibroot ""`$ref/SDK"" -bundle -dead_strip -x -o RedwoodMetal.unsigned RedwoodMetalPlugin.o NativeBridgeMetalFrontend.o AdrenoPM4.o libnative_metal_bridge.a " + ($libs -join ' ')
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
Write-Host "REDWOOD_METAL_V86_OK"


