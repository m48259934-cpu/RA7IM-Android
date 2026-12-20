import io
import json
import threading
import subprocess
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from engine.runtime.verification_engine import (
    _run_ffprobe,
    _validate_media_file,
    snapshot_workspace,
    verify_workspace,
)


def _fake_probe_process(completed):
    return SimpleNamespace(
        stdout=io.BytesIO(completed.stdout.encode("utf-8")),
        stderr=io.BytesIO(completed.stderr.encode("utf-8")),
        pid=12345,
        returncode=completed.returncode,
        wait=lambda timeout=None: completed.returncode,
        kill=lambda: None,
    )


class MediaOutputVerificationTests(unittest.TestCase):
    def test_ffprobe_drain_read_error_fails_closed_and_terminates_process(self):
        killed = threading.Event()

        class FailingPipe:
            def read(self, size):
                raise OSError("pipe read failed")

            def close(self):
                pass

        class RunningProcess:
            stdout = FailingPipe()
            stderr = io.BytesIO(b"")
            pid = 54322
            returncode = -9

            def wait(self, timeout=None):
                if timeout is None:
                    return self.returncode
                if killed.wait(timeout=timeout):
                    return self.returncode
                raise subprocess.TimeoutExpired("ffprobe", timeout)

            def kill(self):
                killed.set()

        process = RunningProcess()
        with (
            patch("engine.runtime.verification_engine.subprocess.Popen", return_value=process),
            patch("engine.runtime.verification_engine._kill_ffprobe_process_group",
                  side_effect=lambda proc: killed.set()) as terminate,
        ):
            started = time.monotonic()
            result = _run_ffprobe(["ffprobe", "input.mp4"], timeout=30)
            elapsed = time.monotonic() - started

        self.assertTrue(result["drain_error"])
        self.assertIn("pipe read failed", result["drain_errors"][0])
        self.assertTrue(terminate.called)
        self.assertLess(elapsed, 1)

    def test_ffprobe_kills_descendants_holding_pipes_after_parent_exits(self):
        release_pipes = threading.Event()

        class DescendantHeldPipe:
            def read(self, size):
                release_pipes.wait(timeout=5)
                return b""

            def close(self):
                pass

        process = SimpleNamespace(
            stdout=DescendantHeldPipe(),
            stderr=DescendantHeldPipe(),
            pid=54321,
            returncode=0,
            wait=lambda timeout=None: 0,
            kill=lambda: release_pipes.set(),
        )

        with (
            patch("engine.runtime.verification_engine.subprocess.Popen", return_value=process),
            patch(
                "engine.runtime.verification_engine.os.killpg",
                side_effect=lambda pid, sig: release_pipes.set(),
            ) as killpg,
        ):
            result = _run_ffprobe(["ffprobe", "-version"])

        self.assertTrue(killpg.called)
        self.assertFalse(result["drain_incomplete"])
        self.assertFalse(result["timed_out"])

    def test_valid_video_stream_and_duration_pass(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "result.mp4"
            path.write_bytes(b"synthetic media")
            payload = {
                "format": {"duration": "27.349"},
                "streams": [{
                    "codec_type": "video", "codec_name": "h264",
                    "width": 1920, "height": 1080,
                }],
            }
            completed = SimpleNamespace(
                returncode=0, stdout=json.dumps(payload), stderr=""
            )
            with (
                patch("engine.runtime.verification_engine.shutil.which", return_value="/usr/bin/ffprobe"),
                patch("engine.runtime.verification_engine.subprocess.Popen", return_value=_fake_probe_process(completed)) as run,
            ):
                passed, evidence = _validate_media_file(path)
            self.assertTrue(passed, evidence)
            self.assertIn("1920x1080", evidence)
            self.assertEqual(run.call_args.kwargs["shell"], False)
            self.assertIn("start_new_session", run.call_args.kwargs)

    def test_video_without_video_stream_fails(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "result.mp4"
            path.write_bytes(b"synthetic media")
            completed = SimpleNamespace(
                returncode=0,
                stdout=json.dumps({
                    "format": {"duration": "5"},
                    "streams": [{"codec_type": "audio", "codec_name": "aac"}],
                }),
                stderr="",
            )
            with (
                patch("engine.runtime.verification_engine.shutil.which", return_value="/usr/bin/ffprobe"),
                patch("engine.runtime.verification_engine.subprocess.Popen", return_value=_fake_probe_process(completed)),
            ):
                passed, evidence = _validate_media_file(path)
            self.assertFalse(passed)
            self.assertIn("No valid video stream", evidence)

    def test_missing_ffprobe_fails_closed_for_video(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "result.mp4"
            path.write_bytes(b"synthetic media")
            with patch("engine.runtime.verification_engine.shutil.which", return_value=None):
                passed, evidence = _validate_media_file(path)
            self.assertFalse(passed)
            self.assertIn("ffprobe is required", evidence)

    def test_invalid_media_container_fails(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "result.mp4"
            path.write_bytes(b"not a real video")
            completed = SimpleNamespace(
                returncode=1, stdout="", stderr="Invalid data found"
            )
            with (
                patch("engine.runtime.verification_engine.shutil.which", return_value="/usr/bin/ffprobe"),
                patch("engine.runtime.verification_engine.subprocess.Popen", return_value=_fake_probe_process(completed)),
            ):
                passed, evidence = _validate_media_file(path)
            self.assertFalse(passed)
            self.assertIn("Invalid data", evidence)

    def test_workspace_verification_rejects_a_corrupt_declared_video(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = snapshot_workspace(root)
            path = root / "result.mp4"
            path.write_bytes(b"not a real video")
            completed = SimpleNamespace(
                returncode=1, stdout="", stderr="Invalid data found"
            )
            with (
                patch("engine.runtime.verification_engine.shutil.which", return_value="/usr/bin/ffprobe"),
                patch("engine.runtime.verification_engine.subprocess.Popen", return_value=_fake_probe_process(completed)),
            ):
                report = verify_workspace(root, baseline)
            format_check = next(
                item for item in report["checks"]
                if item.get("id") == "format:result.mp4"
            )
            self.assertFalse(format_check["passed"])
            self.assertFalse(report["ok"])
            self.assertIn("Invalid data", format_check["evidence"])

    def test_audio_output_requires_an_audio_stream(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "voice.wav"
            path.write_bytes(b"synthetic media")
            completed = SimpleNamespace(
                returncode=0,
                stdout=json.dumps({
                    "format": {"duration": "2.5"},
                    "streams": [{
                        "codec_type": "audio", "codec_name": "pcm_s16le",
                        "sample_rate": "48000",
                    }],
                }),
                stderr="",
            )
            with (
                patch("engine.runtime.verification_engine.shutil.which", return_value="/usr/bin/ffprobe"),
                patch("engine.runtime.verification_engine.subprocess.Popen", return_value=_fake_probe_process(completed)),
            ):
                passed, evidence = _validate_media_file(path)
            self.assertTrue(passed, evidence)
            self.assertIn("48000 Hz", evidence)


    def test_ffprobe_stdout_is_bounded_and_truncated_json_fails_closed(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "result.mp4"
            path.write_bytes(b"synthetic media")
            completed = SimpleNamespace(
                returncode=0,
                stdout='{"format":{"duration":"5"},"streams":[]}' + (" " * (1024 * 1024)),
                stderr="",
            )
            with (
                patch("engine.runtime.verification_engine.shutil.which", return_value="/usr/bin/ffprobe"),
                patch("engine.runtime.verification_engine.subprocess.Popen", return_value=_fake_probe_process(completed)),
            ):
                passed, evidence = _validate_media_file(path)
            self.assertFalse(passed)
            self.assertIn("exceeded the 1 MiB", evidence)


if __name__ == "__main__":
    unittest.main()
