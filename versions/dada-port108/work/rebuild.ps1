# Offline V108 rebuild using the existing XNU build VM. Does not start a phone client.
[CmdletBinding()]
param([switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'
$root = 'F:\dada106\v108'
$project = 'C:\Users\LOCAL_USER\Documents\Codex\2026-12-30\read-continue-fixing-porting-issues-thread'
$stage = Join-Path $root 'work'
$logs = Join-Path $root ('logs\rebuild-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$null = New-Item -ItemType Directory -Path $stage,$logs -Force
$env:TEMP = 'F:\dada106'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'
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
function Invoke-Dada108OfflineStep([string]$file,[string[]]$options=@()) {
    Write-Host "Running $file"
    $log = Join-Path $logs ($file + '.log')
    & python -B -X utf8 (Join-Path $stage $file) @options *> $log
    if ($LASTEXITCODE -ne 0) { Get-Content $log -Tail 25; throw "Failed $file (see $log)" }
    Get-Content $log -Tail 2
}
Push-Location -LiteralPath $stage
try {
    if (-not $VerifyOnly) {
        foreach ($script in 'build_cam_dylib_v103.py','build_icon.py','build_window.py','build_v103.py','build_vm.py') {
            Invoke-Dada108OfflineStep $script
        }
        if ((Get-FileHash -LiteralPath "$stage\radio103-dual32-kernel" -Algorithm SHA256).Hash -ne '40ee5af18e78b54b5d3c0c3de993374377c2d2071fc4a466cdf0c5ac30f158f2') {
            throw 'Kernel changed. Audit the new kernel before updating the launcher and verifier pins.'
        }
        Invoke-Dada108OfflineStep 'pack_v103.py'
        Invoke-Dada108OfflineStep 'host108.py'
    }
    Invoke-Dada108OfflineStep 'test_gpu106.py'
    Invoke-Dada108OfflineStep 'test_launcher.py'
    Invoke-Dada108OfflineStep 'verify_gpu42_import.py' @('--seconds','10')
    Set-Location -LiteralPath $project
    Invoke-Dada108OfflineStep 'test_flow.py'
    Invoke-Dada108OfflineStep 'verify108.py'
    Write-Host "PASS V108 offline checks. Logs in $logs"
} finally {
    Pop-Location
}

