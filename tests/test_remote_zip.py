"""Bounded source reads must preserve byte identity on both Range variants."""
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

spec = importlib.util.spec_from_file_location(
    "fetch_zip_members", Path(__file__).resolve().parents[1]/"scripts/fetch_zip_members.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class RemoteZipTests(unittest.TestCase):
    def test_known_size_uses_absolute_ranges_and_reads_a_real_zip(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
            archive.writestr("large.txt", b"x"*70_000)
            archive.writestr("chosen.csv", b"point,x,y\n0,0.1,0.2\n")
        payload = buffer.getvalue()
        calls = []

        def request(remote, header):
            calls.append(header)
            start, end = map(int, header.removeprefix("bytes=").split("-"))
            return f"bytes {start}-{end}/{len(payload)}", payload[start:end+1]

        with patch.object(module.RemoteZip, "_request", request):
            with module.RemoteZip("https://example.invalid/data.zip",
                                  expected_archive_bytes=len(payload)) as remote:
                with zipfile.ZipFile(remote) as archive:
                    self.assertEqual(archive.read("large.txt"), b"x"*70_000)
                    self.assertEqual(archive.read("chosen.csv"), b"point,x,y\n0,0.1,0.2\n")
        self.assertEqual(calls[0], f"bytes={len(payload)-65557}-{len(payload)-1}")
        self.assertTrue(all(not header.startswith("bytes=-") for header in calls))

    def test_unspecified_size_retains_suffix_range(self):
        with patch.object(module.RemoteZip, "_request", return_value=("bytes 0-3/4", b"1234")) as request:
            with module.RemoteZip("https://example.invalid/data.zip") as remote:
                self.assertEqual(remote.read(), b"1234")
            request.assert_called_once_with("bytes=-65557")

    def test_wrong_or_truncated_tail_is_rejected(self):
        for response, payload in [("bytes 0-3/4", b"123"), ("bytes 1-3/4", b"234"),
                                  ("bytes 0-2/4", b"123"), ("bytes 0-0/0", b"1")]:
            with self.subTest(response=response, payload=payload):
                with patch.object(module.RemoteZip, "_request", return_value=(response, payload)):
                    with self.assertRaises(OSError):
                        module.RemoteZip("https://example.invalid/data.zip")

    def test_published_size_mismatch_is_rejected(self):
        with patch.object(module.RemoteZip, "_request", return_value=("bytes 0-4/5", b"12345")):
            with self.assertRaisesRegex(OSError, "size changed"):
                module.RemoteZip("https://example.invalid/data.zip", expected_archive_bytes=4)

    def test_invalid_published_size_does_not_send_a_request(self):
        with patch.object(module.RemoteZip, "_request") as request:
            for size in [0, -1, True, 1.5, "4"]:
                with self.subTest(size=size), self.assertRaises(ValueError):
                    module.RemoteZip("https://example.invalid/data.zip", expected_archive_bytes=size)
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
