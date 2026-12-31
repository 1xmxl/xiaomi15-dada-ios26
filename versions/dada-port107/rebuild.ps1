$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not (Test-Path -LiteralPath (Join-Path $root 'work/build_v103.py'))) {
    $root = Split-Path -Parent $PSScriptRoot
}
$savedTemp = $env:TEMP
$savedTmp = $env:TMP
Push-Location -LiteralPath $root
try {
if (-not (Test-Path -LiteralPath 'F:\dada106\v78-boot-images.zip')) { throw 'Missing RedMagic v78 archive in F:\dada106' }
$env:TEMP = 'F:\dada106'
$env:TMP = $env:TEMP
$old='C:\Users\LOCAL_USER\Documents\Codex\2026-12-29\read-thread-01a2b75e-5ecc-73f1-80ce\work\v103'
foreach ($name in 'init-v103','libdada-ap-media-v103.dylib','test_v103_host.c') {
    Copy-Item -LiteralPath (Join-Path $old $name) -Destination work/
}
python -B -X utf8 -u work/build_cam_dylib_v103.py
if ($LASTEXITCODE) { throw 'camera build' }
python -B -X utf8 -u work/build_v103.py
if ($LASTEXITCODE) { throw 'kernel build' }
python -B -X utf8 -u work/build_vm.py
if ($LASTEXITCODE) { throw 'kernel link' }
python -B -X utf8 -u work/build_icon.py
if ($LASTEXITCODE) { throw 'icon build' }
python -B -X utf8 -u work/build_window.py
if ($LASTEXITCODE) { throw 'expanded memory loader' }
python -B -X utf8 -u work/pack_v103.py
if ($LASTEXITCODE) { throw 'pack' }
python -B -X utf8 F:/dada106/outputs/V107/launch_v103_7core.py --check
if ($LASTEXITCODE) { throw 'USB validation' }
python -B -X utf8 work/test_gpu106.py
if ($LASTEXITCODE) { throw 'GPU42 package verification' }
} finally {
    $env:TEMP = $savedTemp
    $env:TMP = $savedTmp
    Pop-Location
}
