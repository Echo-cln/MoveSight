$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
$speaker.SelectVoice('Microsoft Huihui Desktop')
$speaker.Rate = 2
$dir = Join-Path $PSScriptRoot 'web/assets/voice'
New-Item -Path $dir -ItemType Directory -Force | Out-Null
$map = Get-Content -Encoding UTF8 -Raw -LiteralPath (Join-Path $PSScriptRoot 'cues.json') | ConvertFrom-Json
try {
  foreach ($entry in $map.PSObject.Properties) {
    if ($entry.Name -notmatch '^[A-Za-z_]+$') {throw 'Invalid cue'}
    $speaker.SetOutputToWaveFile((Join-Path $dir ($entry.Name+'.wav')))
    $speaker.Speak($entry.Value)
    $speaker.SetOutputToNull()
  }
} finally {$speaker.Dispose()}
Get-ChildItem -LiteralPath $dir -Filter *.wav | Measure-Object -Property Length -Sum
