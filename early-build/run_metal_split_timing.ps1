param(
    [Parameter(Mandatory=$true)][string]$Prefix,
    [Parameter(Mandatory=$true)][ValidateSet('metal-first','vulkan-first','analyze','settings-cold','settings-warm','settings-cold-delayed','settings-warm-delayed','settings-analyze','settings-analyze-delayed')][string]$Stage,
    [switch]$LowerResolution,
    [switch]$DynamicRendering,
    [switch]$TurnipModes,
    [switch]$ShaderAudit,
    [switch]$FragmentFold,
    [switch]$EarlyDepth,
    [switch]$DescriptorIndex,
    [switch]$DepthState,
    [switch]$Lrz,
    [switch]$RenderMemory,
    [switch]$FeedbackShadow,
    [switch]$FeedbackSpecialized,
    [switch]$SponzaCompare,
    [switch]$FeedbackProfiled,
    [switch]$FeedbackAttachment,
    [switch]$FeedbackFixed,
    [ValidateSet('Control','Binning','History')][string]$TurnipProfile,
    [switch]$StartFromFastboot
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
Set-Location -LiteralPath (Join-Path $PSScriptRoot '..')
if (!(Split-Path -IsAbsolute $Prefix) -or !(Test-Path -LiteralPath (Split-Path -Parent $Prefix))) {
    throw 'Use an absolute prefix inside an existing directory'
}
$tools='G:/15系统/fastboot_build/tools/platform-tools'
$startupOptions = @()
if (!$StartFromFastboot) { $startupOptions += '--cold-android-cycle' }
if ($Stage -in 'settings-analyze','settings-analyze-delayed') {
    $modes = if ($Stage -eq 'settings-analyze-delayed') { @('cold-delayed','warm-delayed') } else { @('cold','warm') }
    foreach ($mode in $modes) {
        $run="$Prefix-$mode"
        $cacheEntries = if ($mode.StartsWith('warm')) { 908 } else { 0 }
        python build/native-mesh/summarize_spotlight.py $run --app-launch --expected-cache-entries $cacheEntries |
            Set-Content -LiteralPath "$run-settings-trace.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    exit 0
}
if ($Stage -in 'settings-cold','settings-warm','settings-cold-delayed','settings-warm-delayed') {
    $mode = $Stage.Substring('settings-'.Length)
    $variant = switch ($mode) {
        'cold' { 'TraceCold' }
        'warm' { 'TraceWarm' }
        'cold-delayed' { 'TraceCold-delay30' }
        'warm-delayed' { 'TraceWarm-delay30' }
    }
    $folder='artifacts/performance-rpc-fixed'
    $name="system-mesh-dada-spotlight-$variant.bin"
    $manifest=@(Get-Content -LiteralPath "$folder/SHA256-spotlight-$variant.txt" |
        Where-Object { $_.EndsWith("  $name", [StringComparison]::Ordinal) })
    if ($manifest.Count -ne 1) { throw 'Missing unique verified Settings payload checksum' }
    $run="$Prefix-$mode"
    if (Test-Path -LiteralPath "$run-runner.log") { throw 'Use a new benchmark prefix' }
    $checksum=($manifest[0] -split '  ',2)[0]
    $timeout = if ($mode.EndsWith('-delayed')) { '565' } else { '535' }
    $capture=@('--seconds',$timeout,'--wait-device','16','--latest-log','--require-clean','--logs-only',
        '--require-checkpoints','--render-trace','--require-capture','--require-pipeline-journal',
        '--require-pipeline-descriptors','--repeat-search','--interaction-checkpoints',
        '--checkpoint-prefix','MEM_LATENCY_PASS','--checkpoint-marker','GPU_1440P_END')
    $capture += $startupOptions
    python -u build/run_dada_trial.py "$tools/adb.exe" "$tools/fastboot.exe" DADA_DEVICE_SERIAL artifacts/diagnostic/dada-usb.img "$folder/$name" $checksum $run @capture |
        Tee-Object -FilePath "$run-runner.log"
    exit $LASTEXITCODE
}
if ($EarlyDepth) { $FragmentFold = $true }
if ($TurnipProfile) {
    if ($FeedbackFixed -or $FeedbackAttachment) { throw 'Choose one feedback comparison' }
    $FeedbackProfiled = $true
}
if ($FeedbackFixed) {
    if ($FeedbackProfiled -or $FeedbackAttachment) { throw 'Choose either fixed or profiled feedback' }
    $FeedbackSpecialized = $true
    $SponzaCompare = $true
}
if ($FeedbackAttachment) { $FeedbackProfiled = $true }
if ($FeedbackProfiled) {
    $FeedbackSpecialized = $true
    $SponzaCompare = $true
}
if ($SponzaCompare -and !$FeedbackSpecialized) { throw 'Sponza comparison requires FeedbackSpecialized' }
if (@($LowerResolution,$DynamicRendering,$TurnipModes,$ShaderAudit,$FragmentFold,$DescriptorIndex,$DepthState,$Lrz,$RenderMemory,$FeedbackShadow,$FeedbackSpecialized).Where({$_}).Count -gt 1) { throw 'Choose one split trial variant' }
if ($Stage -eq 'analyze') {
    $sizeArgs=[string[]]@(if ($LowerResolution) { '--720p' } elseif ($DynamicRendering) { '--dynamic' } elseif ($TurnipModes) { '--turnip' } elseif ($EarlyDepth) { '--fragment-early' } elseif ($FragmentFold) { '--fragment-fold' } elseif ($DescriptorIndex) { '--descriptor-index' } elseif ($DepthState) { '--depth-state' } elseif ($Lrz) { '--lrz' } elseif ($RenderMemory) { '--render-memory' } elseif ($FeedbackShadow) { '--feedback-shadow' } elseif ($FeedbackProfiled) { '--feedback-profiled' } elseif ($FeedbackSpecialized) { '--feedback-specialized' })
    if ($FeedbackFixed) { $sizeArgs = @('--feedback-fixed') }
    python build/native-mesh/summarize_metal_split_timing.py $Prefix @sizeArgs |
        Set-Content -LiteralPath "$Prefix-gpu-split.tsv" -Encoding ascii
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    $interactionExit=0
    foreach ($order in 'metal-first','vulkan-first') {
        $run="$Prefix-$order"
        python build/native-mesh/summarize_sponza.py "$run-checkpoint-sponza_end.log" --texture-format bgra8 |
            Set-Content -LiteralPath "$run-sponza.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        if ($SponzaCompare) {
            python build/native-mesh/summarize_sponza.py "$run-checkpoint-sponza_specialized_end.log" --texture-format bgra8 --feedback-specialized |
                Set-Content -LiteralPath "$run-sponza-specialized.tsv" -Encoding ascii
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
        }
        if ($FeedbackProfiled) {
            python build/native-mesh/summarize_sponza.py "$run-checkpoint-sponza_profiled_end.log" --texture-format bgra8 --feedback-profiled |
                Set-Content -LiteralPath "$run-sponza-profiled.tsv" -Encoding ascii
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
        }
        python build/summarize_performance.py "$run-final.log" |
            Set-Content -LiteralPath "$run-performance.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        $ui=@(Get-ChildItem "$run-checkpoint-ui*.log" | ForEach-Object FullName) + "$run-final.log"
        if (Test-Path -LiteralPath "$run-frames.raw") { $ui+= '--recording',"$run-frames.raw" }
        python build/native-mesh/summarize_interactions.py @ui |
            Set-Content -LiteralPath "$run-interactions.tsv" -Encoding ascii
        if ($LASTEXITCODE -and !$interactionExit) { $interactionExit=$LASTEXITCODE }
        if ($FeedbackAttachment) {
            $appActions = @('SETTINGS_1','SETTINGS_HOME_1','SETTINGS_2','SETTINGS_HOME_2')
            $appRows = @(Import-Csv -LiteralPath "$run-interactions.tsv" -Delimiter ([char]9) |
                Where-Object { $_.action -in $appActions })
            if ($appRows.Count -ne $appActions.Count) { throw "Missing marked Settings actions in $order" }
            $appRows | Select-Object action,touch_evidence,app_spawn_pid,max_gap_1s_ms,max_gap_1s_swap,
                next_submit_ms,next_completion_ms,previous_done_to_begin_ms,begin_to_submit_ms,
                submit_to_ready_ms,ready_to_shown_ms,copy_ms,animation_sample_changes_2s |
                Export-Csv -LiteralPath "$run-settings-launch.tsv" -Delimiter ([char]9) -NoTypeInformation
        }
    }
    if ($FeedbackProfiled) {
        python build/native-mesh/summarize_sponza.py $Prefix --texture-format bgra8 --compare-feedback |
            Set-Content -LiteralPath "$Prefix-sponza-comparison.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    if ($FeedbackAttachment) {
        python build/native-mesh/summarize_metal_split_timing.py $Prefix --attachment-fetch |
            Set-Content -LiteralPath "$Prefix-attachment-fetch.tsv" -Encoding ascii
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    exit $interactionExit
}
$sizeSuffix = if ($LowerResolution) { '-720p' } elseif ($DynamicRendering) { '-dynamic' } elseif ($TurnipModes) { '-turnip' } elseif ($ShaderAudit) { '-shader-audit' } elseif ($EarlyDepth) { '-fragment-early' } elseif ($FragmentFold) { '-fragment-fold' } elseif ($DescriptorIndex) { '-descriptor-index' } elseif ($DepthState) { '-depth-state' } elseif ($Lrz) { '-lrz' } else { '' }
$artifactSuffix = if ($FeedbackSpecialized) { '-feedback-specialized' } elseif ($FeedbackShadow) { '-feedback-shadow' } elseif ($RenderMemory) { '-render-memory' } elseif ($Lrz) { '-lrz-counters' } else { $sizeSuffix }
if ($FeedbackProfiled) { $artifactSuffix = '-feedback-profiled' } elseif ($SponzaCompare) { $artifactSuffix = '-feedback-sponza' }
if ($FeedbackAttachment) { $artifactSuffix = '-feedback-profiled-attachment' }
if ($FeedbackFixed) { $artifactSuffix = '-feedback-fixed' }
$artifactDate='20261203'
if ($TurnipProfile) {
    $artifactSuffix = switch ($TurnipProfile) {
        'Binning' { '-turnip-serial-binning' }
        'History' { '-turnip-draw-history' }
        'Control' { '-turnip-serial-binning-control' }
    }
    $artifactDate='launchfix-20261204'
}
$p="artifacts/performance-rpc-fixed/metal-split-timing$artifactSuffix-$artifactDate"
$name="system-dada-metal-split-$Stage.bin"
$manifest=@(Get-Content -LiteralPath "$p/SHA256SUMS.txt" |
    Where-Object { $_.EndsWith("  $name", [StringComparison]::Ordinal) })
if ($manifest.Count -ne 1) { throw 'Missing unique verified checksum' }
if (Test-Path -LiteralPath "$Prefix-$Stage-runner.log") { throw 'Use a new benchmark prefix' }
$digest=($manifest[0] -split '  ',2)[0]
$timeout=if ($FeedbackProfiled) { '705' } elseif ($TurnipModes -or $FragmentFold -or $DescriptorIndex -or $DepthState -or $Lrz -or $RenderMemory -or $FeedbackShadow -or $FeedbackSpecialized) { '640' } else { '550' }
$options=@('--seconds',$timeout,'--wait-device','16','--latest-log','--require-clean','--logs-only',
    '--require-checkpoints','--recording','--require-capture','--interaction-checkpoints',
    '--checkpoint-prefix','MEM_LATENCY_PASS','--checkpoint-marker','LAYER_METAL_END',
    '--checkpoint-marker','LAYER_VULKAN_END','--checkpoint-marker','SPLIT_PRIVATE_END','--checkpoint-marker','SPONZA_END')
$options += $startupOptions
if ($TurnipModes) {
    foreach ($mode in 'AUTO_A','AUTO_B','GMEM','SYSMEM') { $options+= '--checkpoint-marker',"TURNIP_$($mode)_END" }
}
if ($FragmentFold) {
    foreach ($mode in 'OFF_A','OFF_B','ON_A','ON_B') { $options+= '--checkpoint-marker',"FRAG_$($mode)_END" }
}
if ($DescriptorIndex) {
    foreach ($phase in '720P_FIXED','720P_DYNAMIC','1440P_FIXED','1440P_DYNAMIC','SLOT1') {
        $options += '--checkpoint-marker',"DESCRIPTOR_${phase}_END"
    }
}
if ($DepthState) {
    foreach ($phase in '720P_STATIC','720P_DYNAMIC','1440P_STATIC','1440P_DYNAMIC') {
        $options += '--checkpoint-marker',"DEPTH_${phase}_END"
    }
}
if ($Lrz) {
    foreach ($phase in 'METAL_AUTO','METAL_NOLRZ','VULKAN_AUTO','VULKAN_NOLRZ') {
        $options += '--checkpoint-marker',"LRZ_${phase}_END"
    }
}
if ($RenderMemory) {
    foreach ($phase in 'METAL_AUTO','METAL_GMEM','VULKAN_AUTO','VULKAN_SYSMEM') {
        $options += '--checkpoint-marker',"MEMORY_${phase}_END"
    }
}
if ($FeedbackFixed) {
    foreach ($phase in 'AUTO','SYSMEM','GMEM') {
        $options += '--checkpoint-marker',"FEEDBACK_1440P_${phase}_END"
    }
} elseif ($FeedbackShadow -or $FeedbackSpecialized) {
    $candidate = if ($FeedbackSpecialized) { 'SPECIALIZED' } else { 'SHADOW' }
    foreach ($phase in '720P_AUTO',"720P_$candidate",'1440P_AUTO',"1440P_$candidate") {
        $options += '--checkpoint-marker',"FEEDBACK_${phase}_END"
    }
}
if ($SponzaCompare) { $options += '--checkpoint-marker','SPONZA_SPECIALIZED_END' }
if ($FeedbackProfiled) {
    $options += '--checkpoint-marker','FEEDBACK_720P_PROFILED_END','--checkpoint-marker','FEEDBACK_1440P_PROFILED_END',
        '--checkpoint-marker','SPONZA_PROFILED_END'
}
if ($FeedbackAttachment) {
    foreach ($mode in 'AUTO','SPECIALIZED','PROFILED') {
        $options += '--checkpoint-marker',"ATTACHMENT_FETCH_${mode}_END"
    }
}
python -u build/run_dada_trial.py "$tools/adb.exe" "$tools/fastboot.exe" DADA_DEVICE_SERIAL artifacts/diagnostic/dada-usb.img "$p/$name" $digest "$Prefix-$Stage" @options |
    Tee-Object -FilePath "$Prefix-$Stage-runner.log"
exit $LASTEXITCODE
