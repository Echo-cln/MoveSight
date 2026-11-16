param(
    [int]$Camera = 0,
    [string]$Model,
    [string]$Video,
    [ValidateSet('squat', 'pushup')][string]$Exercise = 'squat',
    [ValidateSet('unknown', 'front', 'left_side', 'right_side')][string]$View = 'unknown',
    [string]$Python
)
$ErrorActionPreference = 'Stop'
$repoDir = Split-Path -Parent $PSScriptRoot
$pythonArgs = @()
if (-not $Python) {
    $portable = Join-Path (Split-Path -Parent $repoDir) 'tools\python-3.13.17\python.exe'
    $venv = Join-Path $repoDir '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venv) { $Python = $venv }
    elseif (Test-Path -LiteralPath $portable) { $Python = $portable }
    else { $Python = 'py'; $pythonArgs = @('-3.13') }
}
$previewArgs = @((Join-Path $PSScriptRoot 'preview.py'), '--exercise', $Exercise, '--view', $View)
if ($Video) { $previewArgs += @('--video', $Video) }
else { $previewArgs += @('--camera', "$Camera") }
if ($Model) { $previewArgs += @('--model', $Model) }
& $Python @pythonArgs @previewArgs
if ($LASTEXITCODE -ne 0) { throw "MoveSight preview exited with code $LASTEXITCODE" }
