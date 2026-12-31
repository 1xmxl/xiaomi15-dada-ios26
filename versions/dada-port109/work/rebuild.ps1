# Offline V109 rebuild using the existing XNU build VM. Does not start a phone client.
[CmdletBinding()]
param([switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'
$root = 'F:\15ios\v109-build'
$project = 'F:\15ios'
$stage = Join-Path $root 'work'
$logs = Join-Path $root ('logs\rebuild-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$null = New-Item -ItemType Directory -Path $stage,$logs -Force
$env:TEMP = 'F:\15ios\tmp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:CLANG_MODULE_CACHE_PATH = 'F:\15ios\tmp\clang'
$env:PYTHONPYCACHEPREFIX = 'F:\15ios\tmp\pycache'
$env:PYTHONIOENCODING = 'utf-8'
if ($PSScriptRoot -ne $stage) {
    Get-ChildItem -LiteralPath $PSScriptRoot -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $stage
    }
    $ref = Join-Path $stage 'redmagic'
    $null = New-Item -ItemType Directory -Path $ref -Force
    Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'redmagic') | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination $ref -Recurse -Force
    }
}
function Invoke-Dada109OfflineStep([string]$file,[string[]]$options=@()) {
    Write-Host "Running $file"
    $log = Join-Path $logs ($file + '.log')
    & python -B -X utf8 (Join-Path $stage $file) @options *> $log
    if ($LASTEXITCODE -ne 0) { Get-Content $log -Tail 25; throw "Failed $file (see $log)" }
    Get-Content $log -Tail 2
}
Push-Location -LiteralPath $stage
try {
    if (-not $VerifyOnly) {
        foreach ($script in 'build_init_v109.py','build_poster_v109.py','build_cam_dylib_v103.py','build_icon.py','build_window.py','build_v103.py','build_vm.py') {
            Invoke-Dada109OfflineStep $script
        }
        if ((Get-FileHash -LiteralPath "$stage\radio103-dual32-kernel" -Algorithm SHA256).Hash -ne '66ee4cdc5c1ad4603b4d24a9fd847ba8329a53918e28d1c37ff279f413782887') {
            throw 'Kernel changed. Audit the new kernel before updating the launcher and verifier pins.'
        }
        Invoke-Dada109OfflineStep 'pack_v103.py'
        Invoke-Dada109OfflineStep 'host109.py'
        Invoke-Dada109OfflineStep 'host108.py'
    }
    Invoke-Dada109OfflineStep 'test_gpu106.py'
    Invoke-Dada109OfflineStep 'test_launcher.py'
    Invoke-Dada109OfflineStep 'verify_gpu42_import.py' @('--seconds','10')
    Set-Location -LiteralPath $project
    Invoke-Dada109OfflineStep 'test_flow.py'
    Invoke-Dada109OfflineStep 'verify108.py'
    if ($VerifyOnly) {
        Invoke-Dada109OfflineStep 'archive109.py' @('--verify')
    } else {
        Invoke-Dada109OfflineStep 'archive109.py'
    }
    Write-Host "PASS V109 offline checks. Logs in $logs"
} finally {
    Pop-Location
}

