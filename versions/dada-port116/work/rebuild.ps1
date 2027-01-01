# Offline V116 rebuild using the existing XNU build VM. Does not start a phone client.
[CmdletBinding()]
param([switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'
$env:TEMP = 'F:\15ios\tmp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:XDG_CACHE_HOME = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONOPTIMIZE = '0'
$env:CLANG_MODULE_CACHE_PATH = 'F:\15ios\tmp\clang'
$env:PYTHONPYCACHEPREFIX = 'F:\15ios\tmp\pycache'
$env:PYTHONIOENCODING = 'utf-8'
$root = 'F:\15ios\v116-build'
$project = 'F:\15ios'
$stage = Join-Path $root 'work'
$logs = Join-Path $root ('logs\rebuild-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
$null = New-Item -ItemType Directory -Path $stage,$logs -Force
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
function Invoke-Dada116OfflineStep([string]$file,[string[]]$options=@()) {
    Write-Host "Running $file"
    $log = Join-Path $logs ($file + '.log')
    & python -B -X utf8 (Join-Path $stage $file) @options *> $log
    if ($LASTEXITCODE -ne 0) { Get-Content $log -Tail 25; throw "Failed $file (see $log)" }
    Get-Content $log -Tail 2
}
Push-Location -LiteralPath $stage
try {
    if (-not $VerifyOnly) {
        foreach ($script in 'activity_check.py','build_init_v109.py','build_poster_v109.py','build_cam_dylib_v103.py','build_icon.py','build_window.py','build_v103.py','build_vm.py') {
            Invoke-Dada116OfflineStep $script
        }
        if ((Get-FileHash -LiteralPath "$stage\radio103-dual32-kernel" -Algorithm SHA256).Hash -ne 'b639c0c0dedb3542bcfc3fb83e844d26b8d6e5b7549ff0e5e8feebc88ec5dd51') {
            throw 'Kernel changed. Audit the new kernel before updating the launcher and verifier pins.'
        }
        Invoke-Dada116OfflineStep 'pack_v103.py'
        Invoke-Dada116OfflineStep 'host109.py'
        Invoke-Dada116OfflineStep 'host108.py'
        Invoke-Dada116OfflineStep 'host110.py'
        Invoke-Dada116OfflineStep 'host111.py'
        Invoke-Dada116OfflineStep 'host112.py'
        Invoke-Dada116OfflineStep 'host113.py'
        Invoke-Dada116OfflineStep 'host114.py'
        Invoke-Dada116OfflineStep 'host115.py'
        Invoke-Dada116OfflineStep 'host116.py'
    }
    Invoke-Dada116OfflineStep 'test_gpu106.py'
    Invoke-Dada116OfflineStep 'test_launcher.py'
    Invoke-Dada116OfflineStep 'verify_gpu42_import.py' @('--seconds','10')
    Set-Location -LiteralPath $project
    Invoke-Dada116OfflineStep 'test_flow.py'
    Invoke-Dada116OfflineStep 'verify108.py'
    if ($VerifyOnly) {
        Invoke-Dada116OfflineStep 'archive109.py' @('--verify')
    } else {
        Invoke-Dada116OfflineStep 'archive109.py'
    }
    Invoke-Dada116OfflineStep 'audit110.py'
    Invoke-Dada116OfflineStep 'audit112.py'
    Invoke-Dada116OfflineStep 'audit113.py'
    Invoke-Dada116OfflineStep 'audit114.py'
    Invoke-Dada116OfflineStep 'audit115.py'
    Invoke-Dada116OfflineStep 'audit116.py'
    Write-Host "PASS V116 offline checks. Logs in $logs"
} finally {
    Pop-Location
}

