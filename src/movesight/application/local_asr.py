"""Optional offline Mandarin recognition; no cloud, audio persistence or model downloads."""
from pathlib import Path
from threading import Lock
from importlib.util import find_spec

MODEL_NAME = "sherpa-onnx-paraformer-zh-2023-09-14"
MAX_BYTES = 16000 * 2 * 6

class LocalASR:
    def __init__(self, model_dir, *, factory=None):
        self.root = Path(model_dir)
        self.factory = factory
        self.recognizer = None
        self.lock = Lock()

    def status(self):
        present = all((self.root / name).is_file() for name in ("model.int8.onnx", "tokens.txt"))
        installed = self.factory is not None or find_spec("sherpa_onnx") is not None
        return {"available": present and installed, "model_present": present,
                "package_installed": installed, "loaded": self.recognizer is not None,
                "engine": "sherpa-onnx/paraformer", "offline": True}

    def _load(self):
        if self.recognizer is None:
            factory=self.factory
            if factory is None:
                import sherpa_onnx
                factory=sherpa_onnx.OfflineRecognizer.from_paraformer
            self.recognizer=factory(paraformer=str(self.root/"model.int8.onnx"),
                tokens=str(self.root/"tokens.txt"), num_threads=1, sample_rate=16000, provider="cpu")

    def prepare(self):
        """Load model explicitly without capturing microphone audio."""
        if not self.status()["available"]:
            raise ValueError("本地语音模型或依赖未安装，请按语音安装说明配置")
        if not self.lock.acquire(blocking=False):
            raise ValueError("语音识别正在处理，请稍后重试")
        try:
            self._load()
            return self.status()
        except (ImportError, RuntimeError, OSError, AssertionError, TypeError) as exc:
            raise ValueError("本地语音模型加载失败，请检查依赖、模型文件及内存") from exc
        finally:
            self.lock.release()

    def decode(self, pcm):
        if not isinstance(pcm, bytes) or len(pcm)%2 or not 3200 <= len(pcm) <= MAX_BYTES:
            raise ValueError("无效语音片段：需要 16kHz 单声道 PCM16，0.1–6 秒")
        if not self.status()["available"]:
            raise ValueError("本地语音模型或依赖未安装，请按语音安装说明配置")
        if not self.lock.acquire(blocking=False):
            raise ValueError("语音识别正在处理，请稍后重试")
        try:
            import numpy as np
            self._load()
            stream = self.recognizer.create_stream()
            stream.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768)
            self.recognizer.decode_stream(stream)
            return {"text": str(stream.result.text).strip()[:160], "offline": True}
        except (ImportError, RuntimeError, OSError, AssertionError, TypeError) as exc:
            raise ValueError("本地语音识别失败，请检查模型、依赖及内存") from exc
        finally:
            self.lock.release()
