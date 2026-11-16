import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from movesight.application.local_asr import LocalASR, MAX_BYTES

class LocalASRTests(unittest.TestCase):
    def test_missing_model_and_invalid_audio(self):
        with tempfile.TemporaryDirectory() as d:
            asr=LocalASR(d)
            self.assertFalse(asr.status()["available"])
            for data in (b"",b"0"*3201,b"0"*(MAX_BYTES+2)):
                with self.assertRaises(ValueError): asr.decode(data)
            with self.assertRaises(ValueError): asr.decode(b"0"*3200)

    def test_adapter_pcm_and_single_model_load(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ("model.int8.onnx","tokens.txt"): (root/name).write_bytes(b"fixture")
            calls=[]
            class Stream:
                result=SimpleNamespace(text="动见下一组")
                def accept_waveform(self,rate,samples):
                    assert rate==16000 and len(samples)==1600 and samples[0]==0
            class Recognizer:
                def create_stream(self): return Stream()
                def decode_stream(self,s): pass
            def factory(**kwargs):
                calls.append(kwargs)
                return Recognizer()
            asr=LocalASR(root,factory=factory)
            self.assertTrue(asr.prepare()["loaded"])
            self.assertEqual(asr.decode(bytes(3200))["text"],"动见下一组")
            self.assertTrue(asr.decode(bytes(3200))["offline"])
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0]["num_threads"],1)

if __name__=="__main__": unittest.main()
