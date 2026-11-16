param([Parameter(Mandatory=$true)][string]$Folder)
# D-side measurement fixture only; production D must own pause/switch queues.
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$taskEncoding=New-Object System.Text.UTF8Encoding($false)
$taskForm=New-Object System.Windows.Forms.Form
$taskForm.Text='MoveSight | warm feedback measurement'
$taskForm.Size=New-Object System.Drawing.Size(700,180)
$taskForm.StartPosition='CenterScreen'
$taskLabel=New-Object System.Windows.Forms.Label
$taskLabel.Dock='Fill'
$taskLabel.Font=New-Object System.Drawing.Font('Microsoft YaHei UI',18)
$taskLabel.TextAlign='MiddleCenter'
$taskForm.Controls.Add($taskLabel)
$taskVoice=New-Object -ComObject SAPI.SpVoice
foreach($taskToken in $taskVoice.GetVoices()) {
    if($taskToken.GetDescription() -match 'Chinese|Huihui') {$taskVoice.Voice=$taskToken; break}
}
$taskVoice.Volume=70
function Get-TaskNs {return [long]([Diagnostics.Stopwatch]::GetTimestamp()*(1000000000.0/[Diagnostics.Stopwatch]::Frequency))}
function Write-TaskAck([string]$Channel,[string]$Status,[object]$Reason) {
    $taskNow=Get-TaskNs
    $taskAck=[ordered]@{meta=[ordered]@{schema_version='2.0.0';event_id=[guid]::NewGuid().ToString();
        session_id=$taskRequest.meta.session_id;set_id=$taskRequest.meta.set_id;context_rev=$taskRequest.meta.context_rev;
        source_t_ms=$taskRequest.meta.source_t_ms;emitted_mono_ns=$taskNow;producer='application'};
        event_type='feedback.delivery';feedback_id=$taskRequest.feedback_id;channel=$Channel;status=$Status;
        reason_code=$Reason;delivered_mono_ns=$taskNow}
    $taskWriter.WriteLine(($taskAck|ConvertTo-Json -Depth 8 -Compress)); $taskWriter.Flush()
}
try {
    $taskForm.Show(); $taskForm.Refresh(); [Windows.Forms.Application]::DoEvents()
    [IO.File]::WriteAllText((Join-Path $Folder 'ready'),'ready',$taskEncoding)
    $taskDeadline=[Diagnostics.Stopwatch]::StartNew()
    $taskIndex=1
    while($taskDeadline.Elapsed.TotalSeconds -lt 120 -and -not (Test-Path -LiteralPath (Join-Path $Folder 'stop'))) {
        $taskName='{0:D2}' -f $taskIndex
        $taskPath=Join-Path $Folder ($taskName+'-request.json')
        if(-not (Test-Path -LiteralPath $taskPath)) {
            [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 10; continue
        }
        $taskRequest=Get-Content -LiteralPath $taskPath -Raw -Encoding UTF8|ConvertFrom-Json
        $taskWriter=New-Object IO.StreamWriter((Join-Path $Folder ($taskName+'-acks.jsonl')),$false,$taskEncoding)
        try {
            $taskExpiry=$taskRequest.meta.emitted_mono_ns+$taskRequest.ttl_ms*1000000
            if((Get-TaskNs) -ge $taskExpiry) {
                foreach($taskChannel in $taskRequest.channels) {Write-TaskAck $taskChannel 'cancelled' 'EXPIRED'}
            } else {
                $taskLabel.Text=$taskRequest.text; $taskForm.Refresh(); [Windows.Forms.Application]::DoEvents()
                if($taskRequest.channels -contains 'text') {Write-TaskAck 'text' 'displayed' $null}
                if($taskRequest.channels -contains 'voice') {
                    if((Get-TaskNs) -ge $taskExpiry) {Write-TaskAck 'voice' 'cancelled' 'EXPIRED'}
                    else {
                        $null=$taskVoice.Speak($taskRequest.text,1); $taskStarted=$false
                        $taskSpeechTimer=[Diagnostics.Stopwatch]::StartNew()
                        while($true) {
                            [Windows.Forms.Application]::DoEvents()
                            if($taskForm.IsDisposed -or $taskSpeechTimer.Elapsed.TotalSeconds -gt 15) {
                                $null=$taskVoice.Speak('',3); Write-TaskAck 'voice' 'cancelled' 'PROBE_INTERRUPTED'; break
                            }
                            if($taskVoice.Status.RunningState -eq 2 -and -not $taskStarted) {
                                Write-TaskAck 'voice' 'started' $null; $taskStarted=$true
                            }
                            if($taskVoice.WaitUntilDone(10)) {
                                if($taskStarted) {Write-TaskAck 'voice' 'completed' $null}
                                else {Write-TaskAck 'voice' 'failed' 'START_NOT_OBSERVED'}
                                break
                            }
                        }
                    }
                }
            }
        } finally {$taskWriter.Dispose()}
        [IO.File]::WriteAllText((Join-Path $Folder ($taskName+'-done')),'done',$taskEncoding)
        $taskIndex++
    }
} finally {
    $null=$taskVoice.Speak('',3)
    [Runtime.InteropServices.Marshal]::ReleaseComObject($taskVoice)|Out-Null
    $taskForm.Dispose()
}
