param(
    [Parameter(Mandatory=$true)][ValidateSet('off','on','indices','offset','analyze')][string]$Stage,
    [Parameter(Mandatory=$true)][string]$Prefix,
    [switch]$BufferOffset
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
if (!(Split-Path -IsAbsolute $Prefix) -or !(Test-Path -LiteralPath (Split-Path -Parent $Prefix))) {
    throw 'Use an absolute prefix inside an existing log directory'
}
$modes = if ($BufferOffset) { @('off','offset') } else { @('off','on','indices') }
$trial = if ($BufferOffset) { 'metal-buffer-offset' } else { 'metal-index-binding' }
$report = if ($BufferOffset) { "$Prefix-buffer-offset.tsv" } else { "$Prefix-index-binding.tsv" }
if ($Stage -eq 'analyze') {
    python build/native-mesh/summarize_metal_index_binding.py $Prefix --modes @modes |
        Set-Content -LiteralPath $report -Encoding ascii
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    foreach ($mode in $modes) {
        $run = "$Prefix-$mode"
        $final = "$run-final.log"
        python build/summarize_performance.py $final |
            Set-Content -LiteralPath "$run-performance.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        $ui = @(Get-ChildItem -Path "$run-checkpoint-ui*.log" | ForEach-Object FullName) + $final
        if (Test-Path -LiteralPath "$run-frames.raw") {
            $ui += '--recording',"$run-frames.raw"
        }
        python build/native-mesh/summarize_interactions.py @ui |
            Set-Content -LiteralPath "$run-interactions.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    exit 0
}
if ($Stage -notin $modes) { throw "Unsupported stage for $trial" }
$p = "artifacts/performance-rpc-fixed/$trial-20261203"
$tools = 'G:/15系统/fastboot_build/tools/platform-tools'
$name = "system-dada-$trial-$Stage.bin"
$manifest = @(Get-Content -LiteralPath "$p/SHA256SUMS.txt" |
    Where-Object { $_.EndsWith("  $name", [StringComparison]::Ordinal) })
if ($manifest.Count -ne 1) { throw 'Missing unique verified checksum' }
$digest = ($manifest[0] -split '  ', 2)[0]
$run = "$Prefix-$Stage"
if (Test-Path -LiteralPath "$run-runner.log") { throw 'Use a new benchmark prefix' }
$options = @('--seconds','550','--wait-device','16','--latest-log','--require-clean','--logs-only',
    '--require-checkpoints','--recording','--require-capture','--cold-android-cycle','--interaction-checkpoints',
    '--checkpoint-prefix','MEM_LATENCY_PASS','--checkpoint-marker','GPU_1440P_END','--checkpoint-marker','SPONZA_END')
python -u build/run_dada_trial.py "$tools/adb.exe" "$tools/fastboot.exe" DADA_DEVICE_SERIAL artifacts/diagnostic/dada-usb.img "$p/$name" $digest $run @options |
    Tee-Object -FilePath "$run-runner.log"
exit $LASTEXITCODE
