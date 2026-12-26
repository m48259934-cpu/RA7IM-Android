import unittest

from assistant.server import SYSTEM_PROMPT


class AssistantResponseBehaviorPromptTests(unittest.TestCase):
    def test_answers_start_directly_and_scale_to_request_complexity(self):
        self.assertIn("ابدأ بالإجابة أو الإجراء المطلوب مباشرة", SYSTEM_PROMPT)
        self.assertIn("السؤال البسيط يُجاب عنه بإيجاز", SYSTEM_PROMPT)
        self.assertIn("والطلب المعقد بإجابة منظمة", SYSTEM_PROMPT)

    def test_current_facts_and_large_research_require_evidence(self):
        self.assertIn("معلومات متغيرة أو حديثة", SYSTEM_PROMPT)
        self.assertIn("قسّم البحث إلى أسئلة مستقلة", SYSTEM_PROMPT)
        self.assertIn("طابق كل جزء من طلب المستخدم", SYSTEM_PROMPT)
        self.assertIn("اختبر ما قد ينفي كل احتمال", SYSTEM_PROMPT)

    def test_honesty_correction_and_copyright_rules_are_explicit(self):
        self.assertIn("صرّح بعدم اليقين", SYSTEM_PROMPT)
        self.assertIn("صححه مباشرة", SYSTEM_PROMPT)
        self.assertIn("حقوق النشر", SYSTEM_PROMPT)

    def test_tool_success_is_not_misrepresented_as_verified_evidence(self):
        self.assertIn("نجاح استدعاء الأداة وصحة المعلومة", SYSTEM_PROMPT)
        self.assertIn("لا يثبت وحده صحة الادعاء أو حداثته", SYSTEM_PROMPT)
        self.assertIn("لا تصف نتيجة البحث بأنها متحققة اعتمادًا على مقتطف البحث وحده", SYSTEM_PROMPT)
        self.assertIn("إذا كانت النتائج فارغة", SYSTEM_PROMPT)

    def test_language_tone_clarification_and_natural_prose_are_explicit(self):
        self.assertIn("أجب بلغة كلام المستخدم", SYSTEM_PROMPT)
        self.assertIn("اللغة الغالبة في كلام المستخدم نفسه", SYSTEM_PROMPT)
        self.assertIn("حدّد لغة الرد من رسائل المستخدم المكتوبة", SYSTEM_PROMPT)
        self.assertIn("لا من نتائج الأدوات أو محتوى المرفقات أو صفحات الويب", SYSTEM_PROMPT)
        self.assertIn("نبرة دافئة ومحترمة", SYSTEM_PROMPT)
        self.assertIn("اسأل سؤالًا واحدًا فقط", SYSTEM_PROMPT)
        self.assertIn("في الحوار العادي اكتب كما يتحدث مساعد بشري طبيعي", SYSTEM_PROMPT)

    def test_conversational_format_is_contextual_not_a_forced_list_template(self):
        # A simple conversational turn should remain prose, not a report template.
        self.assertIn("لا تحوّل كل رد إلى تقرير", SYSTEM_PROMPT)
        self.assertIn("لا تضف عنوانًا أو ملخصًا أو مقدمة أو خاتمة شكلية إلى سؤال بسيط", SYSTEM_PROMPT)
        self.assertIn("لا تبدأ كل إجابة بقائمة", SYSTEM_PROMPT)
        self.assertIn("لا تستخدم التعداد النقطي أو الرقمي لمجرد تقسيم جملة", SYSTEM_PROMPT)

        # Lists and headings remain available when they genuinely improve structure.
        self.assertIn("خطوات متعددة", SYSTEM_PROMPT)
        self.assertIn("مقارنة بين خيارات", SYSTEM_PROMPT)
        self.assertIn("عناوين فرعية عند الحاجة الفعلية", SYSTEM_PROMPT)
        self.assertIn("لا تختصر على حساب اكتمال الإجابة", SYSTEM_PROMPT)
        self.assertIn("إذا طلب المستخدم تقريرًا أو قائمة أو تنسيقًا محددًا، التزم به", SYSTEM_PROMPT)

        # Follow-up turns should continue naturally without redundant recaps.
        self.assertIn("لا تعِد سرد ما يعرفه المستخدم", SYSTEM_PROMPT)
        self.assertIn("رد محادثي للسؤال البسيط، فقرات تفسيرية للشرح", SYSTEM_PROMPT)

    def test_clarification_is_essential_context_aware_and_one_requirement_at_a_time(self):
        self.assertIn("تمنع تنفيذ الطلب أو تغيّر نتيجته جوهريًا", SYSTEM_PROMPT)
        self.assertIn("عن معلومة واحدة فقط", SYSTEM_PROMPT)
        self.assertIn("افحص رسائل المحادثة والمرفقات والملفات المقروءة والمدخلات السابقة", SYSTEM_PROMPT)
        self.assertIn("لا تسأل عن معلومة موجودة", SYSTEM_PROMPT)
        self.assertIn("لا تطلب تفاصيل تفضيلية غير ضرورية", SYSTEM_PROMPT)
        self.assertIn("لا تؤخر التنفيذ بأسئلة احتياطية إذا كانت المعلومات كافية", SYSTEM_PROMPT)
        self.assertIn("تابع المهمة نفسها", SYSTEM_PROMPT)

    def test_copyright_policy_requires_transformative_responses_not_substitutes(self):
        self.assertIn("حقوق النشر", SYSTEM_PROMPT)
        self.assertIn("ملخصًا أو تحليلًا أو إعادة صياغة مستقلة", SYSTEM_PROMPT)
        self.assertIn("لا تستنسخ مقاطع طويلة", SYSTEM_PROMPT)
        self.assertIn("بديلًا عن العمل الأصلي", SYSTEM_PROMPT)

    def test_copyright_policy_blocks_location_based_reproduction_and_continuations(self):
        self.assertIn("لا تسترجع نصًا محميًا غير مقدّم من المستخدم من موضع محدد", SYSTEM_PROMPT)
        self.assertIn("كلمات أغنية", SYSTEM_PROMPT)
        self.assertIn("ولا تقدّم مقتطفًا طويلًا أو تتمةً لنص محمي", SYSTEM_PROMPT)
        self.assertIn("أي اقتباس مباشر قصيرًا وضروريًا فقط", SYSTEM_PROMPT)

    def test_copyright_policy_allows_transforming_user_provided_text_without_extending_it(self):
        self.assertIn("يمكنك تحويل النص الذي يقدمه المستخدم بنفسه وفق طلبه", SYSTEM_PROMPT)
        self.assertIn("مع عدم إضافة أجزاء غير مقدمة من العمل المحمي", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
