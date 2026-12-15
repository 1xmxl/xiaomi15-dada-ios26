param(
    [Parameter(Mandatory=$true)][string]$Prefix,
    [Parameter(Mandatory=$true)][ValidateSet('off','on','analyze')][string]$Stage
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
if (!(Split-Path -IsAbsolute $Prefix) -or !(Test-Path -LiteralPath (Split-Path -Parent $Prefix))) {
    throw 'Use an absolute prefix inside an existing directory'
}
if ($Stage -eq 'analyze') {
    foreach ($mode in 'off','on') {
        $run="$Prefix-$mode"
        $inputs=@(Get-ChildItem "$run-checkpoint-ui*.log" | ForEach-Object FullName) + "$run-final.log"
        if (Test-Path -LiteralPath "$run-frames.raw") { $inputs+= '--recording',"$run-frames.raw" }
        $report="$run-search-cpu.tsv"
        python build/native-mesh/summarize_interactions.py @inputs --repeat-search --search-cpu-report $report |
            Set-Content -LiteralPath "$run-interactions.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        $rows=@(Import-Csv -LiteralPath $report -Delimiter ([char]9))
        for ($i=1; $i -le 6; $i++) {
            $action=@($rows | Where-Object { $_.action -eq "SEARCH_$i" -and $_.swap })
            if (!$action) { throw "$mode did not capture an adjacent-frame gap for search $i" }
        }
        $samples=@($rows | Where-Object sample_start_us)
        if ($mode -eq 'on' -and !$samples) { throw 'Sampling on captured no CPU samples in search gaps' }
        if ($mode -eq 'off' -and $samples) { throw 'Sampling off unexpectedly captured process CPU samples' }
    }
    exit 0
}
$p='artifacts/performance-rpc-fixed/spotlight-warm-cpu-sampling-20261203'
$tools='G:/15系统/fastboot_build/tools/platform-tools'
$name="system-dada-spotlight-warm-cpu-sampling-$Stage.bin"
$manifest=@(Get-Content -LiteralPath "$p/SHA256SUMS.txt" |
    Where-Object { $_.EndsWith("  $name", [StringComparison]::Ordinal) })
if ($manifest.Count -ne 1) { throw 'Missing unique verified checksum' }
if (Test-Path -LiteralPath "$Prefix-$Stage-runner.log") { throw 'Use a new benchmark prefix' }
$digest=($manifest[0] -split '  ',2)[0]
$options=@('--seconds','530','--wait-device','16','--latest-log','--require-clean','--logs-only',
    '--require-checkpoints','--recording','--require-capture','--cold-android-cycle','--interaction-checkpoints',
    '--repeat-search','--checkpoint-prefix','MEM_LATENCY_PASS','--checkpoint-marker','GPU_1440P_END')
python -u build/run_dada_trial.py "$tools/adb.exe" "$tools/fastboot.exe" DADA_DEVICE_SERIAL artifacts/diagnostic/dada-usb.img "$p/$name" $digest "$Prefix-$Stage" @options |
    Tee-Object -FilePath "$Prefix-$Stage-runner.log"
exit $LASTEXITCODE
