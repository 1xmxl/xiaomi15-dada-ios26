param(
    [Parameter(Mandatory=$true)][string]$Prefix,
    [ValidateSet('Android','MetalFirst','VulkanFirst','Legacy','Analyze','ReturnAndroid')]
    [Parameter(Mandatory=$true)][string]$Stage,
    [Nullable[double]]$AmbientC
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
$tools = 'G:/15系统/fastboot_build/tools/platform-tools'
$p = 'artifacts/performance-rpc-fixed'
$serial = 'DADA_DEVICE_SERIAL'
$adb = "$tools/adb.exe"
$fastboot = "$tools/fastboot.exe"
if (!(Split-Path -IsAbsolute $Prefix) -or !(Test-Path -LiteralPath (Split-Path -Parent $Prefix))) {
    throw 'Use an absolute log prefix inside an existing directory'
}
if ($null -ne $AmbientC -and $Stage -in 'Android','MetalFirst','VulkanFirst','Legacy') {
    "$(Get-Date -Format o) $Stage ambient_C=$AmbientC" |
        Add-Content -LiteralPath "$Prefix-ambient.txt" -Encoding utf8
}
if ($Stage -eq 'Android') {
    python build/run_android_trilayer.py $adb 'artifacts/android-baseline' $serial "$Prefix-android.log"
    exit $LASTEXITCODE
}
if ($Stage -eq 'ReturnAndroid') {
    $env:PYTHONPATH = 'build'
    @'
from pathlib import Path
import sys
from run_dada_trial import cmd, has_device, reboot_loader_to_android, wait_for_android
adb, fastboot = map(Path, sys.argv[1:3])
serial = sys.argv[3]
if has_device(fastboot, 'xnuloader'):
    reboot_loader_to_android(fastboot)
wait_for_android(adb, serial, recover_fastboot=fastboot)
print('Android verified: dada, boot_completed=1')
state = cmd(adb, '-s', serial, 'shell', 'dumpsys', 'battery')
print('\n'.join(line.strip() for line in state.splitlines() if line.strip().startswith(('level:', 'temperature:'))))
'@ | python - $adb $fastboot $serial | Tee-Object -FilePath "$Prefix-android-return.txt"
    exit $LASTEXITCODE
}
if ($Stage -eq 'Analyze') {
    $f = "$Prefix-metal-first"
    $r = "$Prefix-vulkan-first"
    $inputs = @('--android',"$Prefix-android.log",
        '--metal-first',"$f-checkpoint-layer_metal_end.log","$f-checkpoint-layer_vulkan_end.log",
        '--vulkan-first',"$r-checkpoint-layer_vulkan_end.log","$r-checkpoint-layer_metal_end.log",
        '--thermal-out',"$Prefix-trilayer-thermal.tsv",'--delta-out',"$Prefix-trilayer-deltas.tsv")
    python build/native-mesh/summarize_mesh_trilayer.py @inputs |
        Set-Content -LiteralPath "$Prefix-trilayer.tsv" -Encoding ascii
    exit $LASTEXITCODE
}

$label = @{MetalFirst='metal-first'; VulkanFirst='vulkan-first'; Legacy='legacy'}[$Stage]
$run = "$Prefix-$label"
if (Test-Path -LiteralPath "$run-runner.log") { throw 'Use a new log prefix for a repeat' }
$file = "system-mesh-dada-interactions-ready-trilayer-$label.bin"
$manifest = @(Get-Content -LiteralPath "$p/SHA256-trilayer-20261203.txt" |
    Where-Object { $_.EndsWith("  $file",[StringComparison]::Ordinal) })
if ($manifest.Count -ne 1) { throw 'iOS payload is missing its unique checksum' }
$digest = ($manifest[0] -split '  ',2)[0]
$options = @('--seconds','435','--wait-device','16','--latest-log','--require-clean','--require-checkpoints',
    '--recording','--require-capture','--cold-android-cycle','--logs-only','--interaction-checkpoints',
    '--checkpoint-prefix','MEM_LATENCY_PASS','--checkpoint-marker','LAYER_METAL_END',
    '--checkpoint-marker','LAYER_VULKAN_END')
python -u build/run_dada_trial.py $adb $fastboot $serial artifacts/diagnostic/dada-usb.img "$p/$file" $digest $run @options |
    Tee-Object -FilePath "$run-runner.log"
$code = $LASTEXITCODE
if (Test-Path -LiteralPath "$run-final.log") {
    $fg = @(Get-ChildItem -Path "$run-checkpoint-mesh_stress_phase*.log" | ForEach-Object FullName) + "$run-final.log"
    $ui = @(Get-ChildItem -Path "$run-checkpoint-ui*.log" | ForEach-Object FullName) + "$run-final.log"
    if (Test-Path -LiteralPath "$run-frames.raw") {
        $fg += '--recording',"$run-frames.raw"
        $ui += '--recording',"$run-frames.raw"
    }
    python build/native-mesh/summarize_foreground.py @fg |
        Set-Content -LiteralPath "$run-foreground.tsv" -Encoding ascii
    python build/native-mesh/summarize_interactions.py @ui |
        Set-Content -LiteralPath "$run-interactions.tsv" -Encoding ascii
    python build/summarize_performance.py "$run-final.log" |
        Set-Content -LiteralPath "$run-performance.tsv" -Encoding ascii
    python build/native-mesh/summarize_display_path.py $run |
        Set-Content -LiteralPath "$run-display-path.tsv" -Encoding ascii
    if ($Stage -eq 'Legacy') {
        $legacyLogs = @("$run-checkpoint-layer_metal_end.log","$run-checkpoint-layer_vulkan_end.log")
        python build/native-mesh/summarize_mesh_wall_time.py @legacyLogs --vulkan-timestamps on --legacy-metal |
            Set-Content -LiteralPath "$run-vulkan-detail.tsv" -Encoding ascii
    }
}
exit $code
