import unittest

from engine.runtime.visual_review_gate import (
    require_visual_review,
    required_preview_for_video_stage,
)


def plan(video_argv=None, stills_argv=None):
    video_argv = video_argv or [
        "python", "scripts/render.py",
        "../work/story.json", "--audio", "../inputs/voice.mp3",
        "--words", "../work/words.json", "--out",
        "../outputs/video.mp4",
    ]
    stills_argv = stills_argv or [
        "python", "scripts/render.py",
        "../work/story.json", "--stills", "../work/contact.jpg",
    ]
    return {
        "execution_preparation": {
            "execution_manifest": [
                {"order": 1, "stage_id": "stage_007", "argv": stills_argv},
                {"order": 2, "stage_id": "stage_008", "argv": video_argv},
            ]
        }
    }


class VisualReviewGateTests(unittest.TestCase):
    def test_video_stage_requires_exact_preceding_contact_sheet(self):
        task_id = "a" * 32
        with self.assertRaises(PermissionError):
            require_visual_review(task_id, "stage_008", plan(), {})
        report = require_visual_review(
            task_id, "stage_008", plan(),
            {task_id: {"work/contact.jpg"}},
        )
        self.assertEqual(report, {
            "required": True, "passed": True, "path": "work/contact.jpg",
        })

    def test_inspecting_different_image_does_not_satisfy_gate(self):
        task_id = "b" * 32
        with self.assertRaises(PermissionError):
            require_visual_review(
                task_id, "stage_008", plan(),
                {task_id: {"work/other.jpg"}},
            )

    def test_non_video_stage_does_not_require_visual_review(self):
        report = require_visual_review("c" * 32, "stage_007", plan(), {})
        self.assertFalse(report["required"])
        self.assertTrue(report["passed"])

    def test_invalid_preview_path_fails_closed(self):
        data = plan()
        data["execution_preparation"]["execution_manifest"][0]["argv"][-1] = (
            "../outputs/contact.jpg"
        )
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_008")

    def test_missing_stills_stage_fails_closed_for_video(self):
        data = plan()
        data["execution_preparation"]["execution_manifest"].pop(0)
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_008")

    def test_equals_form_video_flags_require_visual_review(self):
        data = plan(
            video_argv=[
                "python3", "scripts/render.py", "../work/story.json",
                "--audio=../inputs/voice.mp3",
                "--words=../work/words.json",
                "--out=../outputs/video.mp4",
            ],
            stills_argv=[
                "python3", "scripts/render.py", "../work/story.json",
                "--stills=../work/contact.jpg",
            ],
        )
        self.assertEqual(
            required_preview_for_video_stage(data, "stage_008"),
            "work/contact.jpg",
        )

    def test_video_command_with_alternate_executable_is_still_gated(self):
        data = plan(video_argv=[
            "python3.14", "scripts/render.py", "../work/story.json",
            "--audio", "../inputs/voice.mp3", "--out", "../outputs/video.mp4",
        ])
        with self.assertRaises(PermissionError):
            require_visual_review("d" * 32, "stage_008", data, {})

    def test_multiple_commands_in_video_stage_do_not_bypass_gate(self):
        data = plan()
        data["execution_preparation"]["execution_manifest"].append({
            "order": 3, "stage_id": "stage_008",
            "argv": [
                "python", "scripts/render.py", "../work/other.json",
                "--audio", "../inputs/other.mp3", "--out", "../outputs/other.mp4",
            ],
        })
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_008")

    def test_missing_stills_value_fails_closed(self):
        data = plan(stills_argv=[
            "python", "scripts/render.py", "../work/story.json", "--stills",
        ])
        with self.assertRaises(PermissionError):
            required_preview_for_video_stage(data, "stage_008")


if __name__ == "__main__":
    unittest.main()
