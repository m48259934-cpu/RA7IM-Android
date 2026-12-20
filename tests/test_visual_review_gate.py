import unittest
import hashlib
import tempfile
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.runtime.visual_review_gate import (
    require_visual_review,
    required_preview_for_video_stage,
)


def plan(video_argv=None, preview_argv=None):
    video_argv = video_argv or [
        "python", "scripts/render.py", "../work/scenes.json",
        "--audio", "../inputs/voice.mp3", "--out", "../outputs/video.mp4",
    ]
    preview_argv = preview_argv or [
        "python", "scripts/render.py", "../work/scenes.json",
        "--stills", "../work/contact.jpg",
    ]
    return {
        "execution_preparation": {
            "execution_manifest": [
                {"order": 1, "stage_id": "stage_005", "argv": preview_argv},
                {"order": 2, "stage_id": "stage_006", "argv": video_argv},
            ]
        }
    }


class VisualReviewGateTests(unittest.TestCase):
    def test_stills_protocol_requires_exact_contact_sheet(self):
        task_id = "a" * 32
        with self.assertRaises(PermissionError):
            require_visual_review(task_id, "stage_006", plan(), {})
        with TemporaryDirectory() as directory:
            image = Path(directory) / "work" / "contact.jpg"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"reviewed-image")
            digest = hashlib.sha256(image.read_bytes()).hexdigest()
            report = require_visual_review(
                task_id, "stage_006", plan(),
                {task_id: {"work/contact.jpg": digest}}, workspace=directory,
            )
            self.assertEqual(report["paths"], ["work/contact.jpg"])
            self.assertTrue(report["content_bound"])

    def test_inspecting_different_image_does_not_satisfy_stills_gate(self):
        task_id = "b" * 32
        with self.assertRaises(PermissionError):
            require_visual_review(task_id, "stage_006", plan(), {task_id: {"work/other.jpg": "0" * 64}}, workspace=tempfile.gettempdir())

    def test_non_video_stage_does_not_require_visual_review(self):
        report = require_visual_review("c" * 32, "stage_005", plan(), {})
        self.assertFalse(report["required"])
        self.assertTrue(report["passed"])

    def test_invalid_preview_path_fails_closed(self):
        data = plan()
        data["execution_preparation"]["execution_manifest"][0]["argv"][-1] = "../outputs/contact.jpg"
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_006")

    def test_missing_preview_stage_fails_closed_for_video(self):
        data = plan()
        data["execution_preparation"]["execution_manifest"].pop(0)
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_006")

    def test_equals_form_video_and_stills_flags_are_supported(self):
        data = plan(
            video_argv=[
                "python3", "scripts/render.py", "../work/scenes.json",
                "--audio=../inputs/voice.mp3", "--out=../outputs/video.mp4",
            ],
            preview_argv=[
                "python3", "scripts/render.py", "../work/scenes.json",
                "--stills=../work/contact.jpg",
            ],
        )
        self.assertEqual(required_preview_for_video_stage(data, "stage_006"), ["work/contact.jpg"])

    def test_silent_video_render_still_requires_visual_review(self):
        data = plan(video_argv=[
            "python", "scripts/render.py", "../work/scenes.json",
            "--out", "../outputs/silent.mp4",
        ])
        with self.assertRaises(PermissionError):
            require_visual_review("silent-video-task", "stage_006", data, {})

    def test_direct_ffmpeg_video_output_requires_visual_review(self):
        data = plan(video_argv=[
            "ffmpeg", "-y", "-i", "../inputs/voice.mp3",
            "../outputs/direct.mp4",
        ])
        with self.assertRaises(PermissionError):
            require_visual_review("ffmpeg-task", "stage_006", data, {})

    def test_alternate_python_executable_is_still_gated(self):
        data = plan(video_argv=[
            "python3.14", "scripts/render.py", "../work/scenes.json",
            "--audio", "../inputs/voice.mp3", "--out", "../outputs/video.mp4",
        ])
        with self.assertRaises(PermissionError):
            require_visual_review("d" * 32, "stage_006", data, {})

    def test_multiple_video_commands_in_one_stage_do_not_bypass_gate(self):
        data = plan()
        data["execution_preparation"]["execution_manifest"].append({
            "order": 3, "stage_id": "stage_006",
            "argv": ["python", "scripts/render.py", "../work/other.json",
                     "--audio", "../inputs/other.mp3", "--out", "../outputs/other.mp4"],
        })
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_006")

    def test_missing_stills_value_fails_closed(self):
        data = plan(preview_argv=[
            "python", "scripts/render.py", "../work/scenes.json", "--stills",
        ])
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_006")

    def test_actual_render_py_preview_requires_every_generated_image(self):
        task_id = "e" * 32
        data = plan(preview_argv=[
            "python", "scripts/render.py", "../work/scenes.json",
            "--audio", "../inputs/voice.mp3", "--preview",
        ])
        with TemporaryDirectory() as directory:
            preview = Path(directory) / "work" / "preview"
            preview.mkdir(parents=True)
            (preview / "s01.png").write_bytes(b"png")
            (preview / "s02.png").write_bytes(b"png")
            (preview / "t_s01_s02_fade.png").write_bytes(b"png")
            with self.assertRaises(PermissionError):
                require_visual_review(task_id, "stage_006", data, {}, workspace=directory)
            partial = {task_id: {
                "work/preview/s01.png": hashlib.sha256(b"png").hexdigest(),
                "work/preview/s02.png": hashlib.sha256(b"png").hexdigest(),
            }}
            with self.assertRaises(PermissionError):
                require_visual_review(task_id, "stage_006", data, partial, workspace=directory)
            complete = {task_id: {
                f"work/preview/{name}": hashlib.sha256(b"png").hexdigest()
                for name in ("s01.png", "s02.png", "t_s01_s02_fade.png")
            }}
            report = require_visual_review(task_id, "stage_006", data, complete, workspace=directory)
            self.assertEqual(report["paths"], [
                "work/preview/s01.png", "work/preview/s02.png",
                "work/preview/t_s01_s02_fade.png",
            ])


    def test_changed_preview_content_requires_reinspection(self):
        task_id = "f" * 32
        data = plan(preview_argv=[
            "python", "scripts/render.py", "../work/scenes.json",
            "--audio", "../inputs/voice.mp3", "--preview",
        ])
        with TemporaryDirectory() as directory:
            preview = Path(directory) / "work" / "preview"
            preview.mkdir(parents=True)
            image = preview / "scene.png"
            image.write_bytes(b"original-reviewed-image")
            original_digest = hashlib.sha256(image.read_bytes()).hexdigest()
            reviewed = {task_id: {"work/preview/scene.png": original_digest}}
            self.assertTrue(require_visual_review(
                task_id, "stage_006", data, reviewed, workspace=directory
            )["passed"])
            image.write_bytes(b"modified-after-inspection")
            with self.assertRaises(PermissionError):
                require_visual_review(
                    task_id, "stage_006", data, reviewed, workspace=directory
                )

    def test_preview_mode_without_generated_images_fails_closed(self):
        data = plan(preview_argv=[
            "python", "scripts/render.py", "../work/scenes.json",
            "--audio", "../inputs/voice.mp3", "--preview",
        ])
        with TemporaryDirectory() as directory:
            (Path(directory) / "work").mkdir()
            with self.assertRaises(PermissionError):
                required_preview_for_video_stage(data, "stage_006", workspace=directory)

    def test_preview_directory_symlink_fails_closed(self):
        data = plan(preview_argv=[
            "python", "scripts/render.py", "../work/scenes.json",
            "--audio", "../inputs/voice.mp3", "--preview",
        ])
        with TemporaryDirectory() as directory, TemporaryDirectory() as outside:
            root = Path(directory)
            (root / "work").mkdir()
            (root / "work" / "preview").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(PermissionError):
                required_preview_for_video_stage(data, "stage_006", workspace=root)


if __name__ == "__main__":
    unittest.main()
