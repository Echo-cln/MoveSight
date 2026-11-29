"""Generate fixed coaching WAVs with the device's Windows Mandarin voice."""
from base64 import b64decode
from functools import lru_cache
import os
from pathlib import Path
import subprocess
import sys

from movesight.coaching.feedback import voice_prompt
from .training_feedback import ATTEMPT_PROMPTS, FRAMING_PROMPTS


_CUES = {
    "voice_test": "动见语音测试。请让全身完整入镜。",
    **{f"framing-{code}": text for code,text in FRAMING_PROMPTS.items()},
    **{f"attempt-{code}": text for code,text in ATTEMPT_PROMPTS.items()},
}

_SYNTHESIZE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.SpeechSynthesis.SpeechSynthesisStream, Windows.Media.SpeechSynthesis, ContentType=WindowsRuntime] | Out-Null
$voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices |
    Where-Object Language -eq 'zh-CN' | Select-Object -First 1
if (-not $voice) { exit 1 }
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
$synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
$synth.Voice = $voice
$operation = $synth.SynthesizeTextToStreamAsync($env:MOVESIGHT_FIXED_CUE)
$task = $method.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($operation))
$task.Wait()
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($task.Result)
$buffer = [System.IO.MemoryStream]::new()
$stream.CopyTo($buffer)
[Console]::Write([Convert]::ToBase64String($buffer.ToArray()))
"""


def cue_audio(cue_id):
    text = _CUES.get(cue_id) or voice_prompt(cue_id)
    if not text and cue_id.startswith("correction-"):
        correction = voice_prompt(cue_id.removeprefix("correction-"))
        if correction:
            text = "动作不规范。" + correction
    if not text or sys.platform != "win32":
        return None
    return _windows_audio(text)


@lru_cache(maxsize=24)
def _windows_audio(text):
    executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-Command", _SYNTHESIZE],
                                env={**os.environ, "MOVESIGHT_FIXED_CUE": text}, capture_output=True,
                                check=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
        audio = b64decode(result.stdout, validate=True)
    except (subprocess.SubprocessError, OSError, ValueError):
        return None
    return audio if audio[:4] == b"RIFF" and audio[8:12] == b"WAVE" else None
