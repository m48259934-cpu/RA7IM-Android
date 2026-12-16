import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine.runtime.verification_engine import verify_declared_outputs


class VideoAudioSyncTests(unittest.TestCase):
    def make_workspace(self, directory, extra_audio=False):
        root = Path(directory)
        (root / "inputs").mkdir()
        (root / "outputs").mkdir()
        (root / "inputs" / "narration.mp3").write_bytes(b"audio")
        if extra_audio:
            (root / "inputs" / "music.mp3").write_bytes(b"music")
        (root / "outputs" / "final.mp4").write_bytes(b"video")
        return root

    def metadata(self, duration, include_audio=True, include_video=True):
        streams = []
        if include_video:
            streams.append({
                "codec_type": "video", "codec_name": "h264",
                "width": 1920, "height": 1080, "avg_frame_rate": "30/1",
                "duration": duration,
            })
        if include_audio:
            streams.append({
                "codec_type": "audio", "codec_name": "aac",
                "sample_rate": "48000", "duration": duration,
            })
        return {"duration": duration, "streams": streams}

    def verify(self, root, video, audio):
        def probe(path):
            return (True, video if path.suffix == ".mp4" else audio)
        with patch("engine.runtime.verification_engine._probe_media_metadata", side_effect=probe):
            return verify_declared_outputs(root, ["final.mp4"], ["outputs/final.mp4"])

    def test_video_duration_matches_source_narration(self):
        with TemporaryDirectory() as directory:
            root = self.make_workspace(directory)
            report = self.verify(
                root,
                self.metadata(27.349),
                self.metadata(27.349, include_video=False),
            )
        self.assertTrue(report["passed"], report["evidence"])
        self.assertIn("container delta 0.000s", report["evidence"])
        self.assertIn("audio stream delta 0.000s", report["evidence"])

    def test_video_duration_mismatch_fails_final_output_verification(self):
        with TemporaryDirectory() as directory:
            root = self.make_workspace(directory)
            report = self.verify(
                root,
                self.metadata(30.0),
                self.metadata(27.349, include_video=False),
            )
        self.assertFalse(report["passed"])
        self.assertIn("differs from source narration", report["evidence"])

    def test_video_without_audio_stream_fails_when_narration_is_attached(self):
        with TemporaryDirectory() as directory:
            root = self.make_workspace(directory)
            report = self.verify(
                root,
                self.metadata(27.349, include_audio=False),
                self.metadata(27.349, include_video=False),
            )
        self.assertFalse(report["passed"])
        self.assertIn("no narration/audio stream", report["evidence"])

    def test_short_audio_stream_fails_even_when_container_duration_matches(self):
        with TemporaryDirectory() as directory:
            root = self.make_workspace(directory)
            video = self.metadata(27.349)
            video["streams"][1]["duration"] = 20.0
            report = self.verify(
                root,
                video,
                self.metadata(27.349, include_video=False),
            )
        self.assertFalse(report["passed"])
        self.assertIn("audio stream duration", report["evidence"])
        self.assertIn("differs from source narration", report["evidence"])

    def test_ambiguous_multiple_audio_inputs_fail_closed(self):
        with TemporaryDirectory() as directory:
            root = self.make_workspace(directory, extra_audio=True)
            report = self.verify(
                root,
                self.metadata(27.349),
                self.metadata(27.349, include_video=False),
            )
        self.assertFalse(report["passed"])
        self.assertIn("found 2 audio inputs", report["evidence"])


if __name__ == "__main__":
    unittest.main()
