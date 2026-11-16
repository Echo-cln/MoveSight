param(
    [switch]$Test,
    [switch]$Evaluate,
    [switch]$Suggest,
    [string[]]$Events,
    [string]$Labels,
    [ValidateSet('motion', 'c-replay')][string]$Format = 'motion',
    [string]$CoachingConfig,
    [ValidateSet('squat', 'pushup')][string]$Demo = 'squat',
    [ValidateSet('complete', 'shallow', 'stop_midway')][string]$Scenario = 'complete',
    [string]$Poses,
    [string]$Context,
    [string]$Output,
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
if ($Test -and $Evaluate) { throw '-Test and -Evaluate are mutually exclusive' }
if ($Evaluate) {
    if (-not $Events -or -not $Labels -or -not $Output) { throw '-Evaluate requires -Events, -Labels and -Output' }
    $module = 'movesight.motion.evaluate'
    $moduleArgs = @('--events') + $Events + @('--labels', $Labels, '--out', $Output)
} elseif ($Test) {
    $module = 'unittest'
    $moduleArgs = @('discover', '-s', (Join-Path $repoDir 'tests'), '-v')
} else {
    $module = 'movesight.motion'
    if ($Poses) {
        if (-not $Context) { throw '-Poses requires -Context' }
        $moduleArgs = @('--poses', $Poses, '--context', $Context)
    } else {
        $moduleArgs = @('--demo', $Demo, '--scenario', $Scenario)
    }
    if ($Output) { $moduleArgs += @('--output', $Output) }
    $moduleArgs += @('--format', $Format)
    if ($CoachingConfig) { $moduleArgs += @('--coaching-config', $CoachingConfig) }
    if ($Suggest) { $moduleArgs += '--suggest' }
}
# Explicit source path also supports the isolated official embedded Python;
# no pip installation, environment-variable changes or global settings needed.
$bootstrap = @'
import runpy, sys
if sys.version_info[:2] != (3, 13):
    raise SystemExit('Use CPython 3.13.x to verify the team baseline')
sys.path.insert(0, sys.argv.pop(1))
module = sys.argv.pop(1)
sys.argv[0] = module
runpy.run_module(module, run_name='__main__')
'@
& $Python @pythonArgs -c $bootstrap (Join-Path $repoDir 'src') $module @moduleArgs
if ($LASTEXITCODE -ne 0) { throw "B module exited with code $LASTEXITCODE" }
