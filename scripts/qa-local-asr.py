"""Smoke-test the official local model and bundled sample; never a command accuracy claim."""
from pathlib import Path
import argparse
import sys
import wave
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from movesight.application.local_asr import LocalASR, MODEL_NAME, MAX_BYTES

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model-dir",type=Path,default=ROOT/"models"/MODEL_NAME)
    p.add_argument("--wav",type=Path)
    args=p.parse_args()
    source=args.wav or args.model_dir/"test_wavs"/"0.wav"
    with wave.open(str(source),"rb") as wav:
        if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())!=(1,2,16000):
            raise SystemExit("Use a mono 16-bit 16kHz WAV")
        pcm=wav.readframes(MAX_BYTES//2)
    result=LocalASR(args.model_dir).decode(pcm)
    if not any("\u4e00"<=c<="\u9fff" for c in result["text"]):
        raise SystemExit("Expected non-empty Mandarin transcript")
    print("PASS: official local model decoded Mandarin PCM; no microphone or command accuracy claim")
    print("Transcript (escaped for Windows console):",ascii(result["text"]))
if __name__=="__main__":
    main()
