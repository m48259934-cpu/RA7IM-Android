import unittest

from engine.runtime.command_mapper import classify_and_map_commands
from engine.runtime.skill_analyzer import analyze_skill_data


ANIMATOR_SKILL_MD = """---
name: arabic-story-animator
description: Arabic 2D story animation
---

## المراحل (بالترتيب، ولا تقفز)
1. **الأسئلة**: اللهجة والأبعاد والمدة.
2. **الموضوع**: اقترح عشرة مواضيع وانتظر الاختيار.
3. **السكريبت**: اكتب script.txt وانتظر الموافقة.
4. **الصوت**: اطلب تسجيل الراوي ولا تكمل بدونه.
5. **التفريغ**: `python scripts/transcribe.py voice.mp3 script.txt > words.json`
6. **لوحة القصة**: اكتب story.json حسب مرجع التنسيق.
7. **فحص اللقطات**: `python scripts/render.py story.json --stills sheet.jpg`
8. **الإخراج**: `python scripts/render.py story.json --audio voice.mp3 --words words.json --out video.mp4`
9. **التسليم**: سلّم الفيديو واطلب التعديلات.
"""


class AnimatorSkillAnalysisTests(unittest.TestCase):
    def test_nine_documented_stages_and_three_production_commands_are_mapped(self):
        analysis = analyze_skill_data({
            "ok": True,
            "skill_id": "arabic-story-animator",
            "skill_md": ANIMATOR_SKILL_MD,
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": ANIMATOR_SKILL_MD,
            }],
            "file_count": 1,
            "truncated": False,
            "errors": [],
        })

        self.assertTrue(analysis["ok"])
        self.assertEqual(len(analysis["stages"]), 9)

        commands = classify_and_map_commands(analysis)
        self.assertEqual(len(commands), 3)
        self.assertEqual(
            [item["stage_id"] for item in commands],
            ["stage_005", "stage_007", "stage_008"],
        )
        self.assertTrue(all(
            item["category"] == "production_candidate"
            and item["eligible_for_execution"] is True
            for item in commands
        ))
        self.assertIn("> words.json", commands[0]["command"])
        self.assertIn("--stills sheet.jpg", commands[1]["command"])
        self.assertIn("--out video.mp4", commands[2]["command"])


if __name__ == "__main__":
    unittest.main()
