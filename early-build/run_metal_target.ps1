param(
    [Parameter(Mandatory=$true)][string]$Prefix,
    [Parameter(Mandatory=$true)][ValidateSet('private-first','offset-first','analyze')][string]$Stage
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
if (!(Split-Path -IsAbsolute $Prefix) -or !(Test-Path -LiteralPath (Split-Path -Parent $Prefix))) {
    throw 'Use an absolute prefix inside the logs folder'
}
if ($Stage -eq 'analyze') {
    python build/native-mesh/summarize_metal_target.py --private-first "$Prefix-private-first" --offset-first "$Prefix-offset-first" |
        Set-Content -LiteralPath "$Prefix-metal-target.tsv" -Encoding ascii
    exit $LASTEXITCODE
}
$p = 'artifacts/performance-rpc-fixed'
$tools = 'G:/15系统/fastboot_build/tools/platform-tools'
$name = "system-mesh-dada-interactions-ready-metal-target-v2-$Stage.bin"
$manifest = @(Get-Content -LiteralPath "$p/SHA256-metal-target-v2-20261203.txt" |
    Where-Object { $_.EndsWith("  $name", [StringComparison]::Ordinal) })
if ($manifest.Count -ne 1) { throw 'Missing unique published checksum' }
$digest = ($manifest[0] -split '  ', 2)[0]
$run = "$Prefix-$Stage"
if (Test-Path -LiteralPath "$run-runner.log") { throw 'Use a new benchmark prefix' }
$options = @('--seconds','550','--wait-device','16','--latest-log','--require-clean','--logs-only',
    '--require-checkpoints','--recording','--require-capture','--cold-android-cycle','--interaction-checkpoints',
    '--checkpoint-prefix','MEM_LATENCY_PASS','--checkpoint-marker','GPU_1440P_END')
foreach ($case in 1..5) { $options += '--checkpoint-marker',"METAL_TARGET_${case}_END" }
python -u build/run_dada_trial.py "$tools/adb.exe" "$tools/fastboot.exe" DADA_DEVICE_SERIAL artifacts/diagnostic/dada-usb.img "$p/$name" $digest $run @options |
    Tee-Object -FilePath "$run-runner.log"
exit $LASTEXITCODE
