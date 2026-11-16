param(
    [Parameter(Mandatory=$true)][string]$RequestPath,
    [Parameter(Mandatory=$true)][string]$AckPath,
    [int]$CancelAfterMs = -1,
    [int]$HoldMs = 400,
    [switch]$ForceVoiceFailure
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$taskRequest = Get-Content -LiteralPath $RequestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$taskEncoding = New-Object System.Text.UTF8Encoding($false)
$taskWriter = New-Object System.IO.StreamWriter($AckPath, $false, $taskEncoding)
$taskForm = $null
$taskVoice = $null
function Get-TaskMonoNs {
    return [long]([System.Diagnostics.Stopwatch]::GetTimestamp() * (1000000000.0 / [System.Diagnostics.Stopwatch]::Frequency))
}
function Write-TaskAck([string]$Channel, [string]$Status, [object]$Reason) {
    $taskNow = Get-TaskMonoNs
    $taskAck = [ordered]@{
        meta = [ordered]@{schema_version='2.0.0'; event_id=[guid]::NewGuid().ToString();
            session_id=$taskRequest.meta.session_id; set_id=$taskRequest.meta.set_id;
            context_rev=$taskRequest.meta.context_rev; source_t_ms=$taskRequest.meta.source_t_ms;
            emitted_mono_ns=$taskNow; producer='application'}
        event_type='feedback.delivery'; feedback_id=$taskRequest.feedback_id;
        channel=$Channel; status=$Status; reason_code=$Reason; delivered_mono_ns=$taskNow
    }
    $taskWriter.WriteLine(($taskAck | ConvertTo-Json -Depth 8 -Compress))
    $taskWriter.Flush()
}
function Test-TaskExpired {
    return (Get-TaskMonoNs) -ge ($taskRequest.meta.emitted_mono_ns + $taskRequest.ttl_ms * 1000000)
}
try {
    if (Test-TaskExpired) {
        foreach ($taskChannel in $taskRequest.channels) { Write-TaskAck $taskChannel 'cancelled' 'EXPIRED' }
        exit 0
    }
    if ($taskRequest.channels -contains 'text') {
        try {
            $taskForm = New-Object System.Windows.Forms.Form
            $taskForm.Text = 'MoveSight | C feedback test'
            $taskForm.Size = New-Object System.Drawing.Size(700,210)
            $taskForm.StartPosition = 'CenterScreen'
            $taskForm.BackColor = [System.Drawing.Color]::FromArgb(18,27,42)
            $taskForm.FormBorderStyle = 'FixedDialog'
            $taskForm.MaximizeBox = $false
            $taskLabel = New-Object System.Windows.Forms.Label
            $taskLabel.Text = $taskRequest.text
            $taskLabel.Font = New-Object System.Drawing.Font('Microsoft YaHei UI',18)
            $taskLabel.ForeColor = [System.Drawing.Color]::White
            $taskLabel.Dock = 'Fill'
            $taskLabel.TextAlign = 'MiddleCenter'
            $taskForm.Controls.Add($taskLabel)
            $taskForm.Show()
            $taskForm.Refresh()
            [System.Windows.Forms.Application]::DoEvents()
            if (Test-TaskExpired) { Write-TaskAck 'text' 'cancelled' 'EXPIRED' }
            else { Write-TaskAck 'text' 'displayed' $null }
        } catch { Write-TaskAck 'text' 'failed' 'WINDOW_RENDER_FAILED' }
    }
    if ($taskRequest.channels -contains 'voice') {
        $taskStarted = $false
        try {
            if ($ForceVoiceFailure) { throw 'INJECTED_VOICE_FAILURE' }
            if (Test-TaskExpired) { Write-TaskAck 'voice' 'cancelled' 'EXPIRED' }
            else {
                $taskVoice = New-Object -ComObject SAPI.SpVoice
                foreach ($taskToken in $taskVoice.GetVoices()) {
                    if ($taskToken.GetDescription() -match 'Chinese|Huihui') { $taskVoice.Voice = $taskToken; break }
                }
                $taskVoice.Volume = 70
                $taskSpeechStart = Get-TaskMonoNs
                if (Test-TaskExpired) { Write-TaskAck 'voice' 'cancelled' 'EXPIRED' }
                else {
                    $null = $taskVoice.Speak($taskRequest.text,1)
                    while ($true) {
                        [System.Windows.Forms.Application]::DoEvents()
                        $taskElapsed = ((Get-TaskMonoNs)-$taskSpeechStart)/1000000
                        if ($CancelAfterMs -ge 0 -and $taskElapsed -ge $CancelAfterMs) {
                            $null = $taskVoice.Speak('',3)
                            Write-TaskAck 'voice' 'cancelled' 'PROBE_INTERRUPTED'
                            break
                        }
                        if ($taskForm -and $taskForm.IsDisposed) {
                            $null = $taskVoice.Speak('',3)
                            Write-TaskAck 'voice' 'cancelled' 'WINDOW_CLOSED'
                            break
                        }
                        $taskRunning = $taskVoice.Status.RunningState
                        if ($taskRunning -eq 2 -and -not $taskStarted) {
                            Write-TaskAck 'voice' 'started' $null
                            $taskStarted = $true
                        }
                        if ($taskVoice.WaitUntilDone(10)) {
                            if ($taskStarted) { Write-TaskAck 'voice' 'completed' $null }
                            else { Write-TaskAck 'voice' 'failed' 'START_NOT_OBSERVED' }
                            break
                        }
                        if ($taskElapsed -gt 15000) {
                            $null = $taskVoice.Speak('',3)
                            Write-TaskAck 'voice' 'failed' 'DELIVERY_TIMEOUT'
                            break
                        }
                    }
                }
            }
        } catch {
            $taskReason = if ($ForceVoiceFailure) {'INJECTED_VOICE_FAILURE'} else {'SAPI_FAILED'}
            Write-TaskAck 'voice' 'failed' $taskReason
        }
    }
    $taskHold = [System.Diagnostics.Stopwatch]::StartNew()
    while ($taskHold.ElapsedMilliseconds -lt $HoldMs -and $taskForm -and -not $taskForm.IsDisposed) {
        [System.Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 20
    }
} finally {
    if ($taskVoice) { [System.Runtime.InteropServices.Marshal]::ReleaseComObject($taskVoice) | Out-Null }
    if ($taskForm) { $taskForm.Dispose() }
    $taskWriter.Dispose()
}
