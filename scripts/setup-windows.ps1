param([switch]$Voice)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
python -c "import sys; assert sys.version_info[:2] == (3,13), 'Activate Python 3.13 first'"
if ($LASTEXITCODE -ne 0) { throw 'Please activate the movesight Python 3.13 Conda environment.' }
$extras = if ($Voice) { '.[vision,web,voice]' } else { '.[vision,web]' }
python -m pip install -e $extras
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
New-Item -ItemType Directory -Force models | Out-Null
$pose = 'models\pose_landmarker_lite.task'
if (-not (Test-Path $pose)) {
    curl.exe -L --fail --retry 3 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task' -o "$pose.part"
    if ($LASTEXITCODE -ne 0) { throw 'Pose model download failed.' }
    Move-Item "$pose.part" $pose -Force
}
if ($Voice) {
    $dir = 'models\sherpa-onnx-paraformer-zh-2023-09-14'
    if (-not ((Test-Path "$dir\model.int8.onnx") -and (Test-Path "$dir\tokens.txt"))) {
        $archive = 'models\asr-model.tar.bz2'
        curl.exe -L --fail --retry 3 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-paraformer-zh-2023-09-14.tar.bz2' -o "$archive.part"
        if ($LASTEXITCODE -ne 0) { throw 'Voice model download failed.' }
        Move-Item "$archive.part" $archive -Force
        tar.exe -xjf $archive -C models
        if ($LASTEXITCODE -ne 0) { throw 'Voice model extraction failed.' }
        if (-not ((Test-Path "$dir\model.int8.onnx") -and (Test-Path "$dir\tokens.txt"))) { throw 'Voice model files missing.' }
    }
}
python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed.' }
Write-Host 'Setup complete. Run: python scripts/run-web.py or python scripts/run-desktop.py'
