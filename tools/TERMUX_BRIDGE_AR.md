# تشغيل جسر RA7IM مع Termux

هذا الجسر يجعل Termux يسحب المهام من تعليق في Issue خاص على GitHub؛ لا يفتح منفذًا على الهاتف ولا يحتاج Cloudflare أو عنوان IP عام.

## الصلاحيات المطلوبة

أنشئ Fine-grained Personal Access Token من GitHub:
- Repository access: **Only select repositories** ثم اختر `RA7IM-Android`.
- Repository permissions: **Issues — Read and write** فقط.
- لا تمنح صلاحية Contents أو Actions أو Administration لهذا الجسر.
- لا ترسل الرمز في المحادثة أو Issue أو ملف داخل المشروع.

## إعداد Termux مرة واحدة

تأكد أنك داخل نسخة المشروع، ثم حدّث فرع التطوير:

```bash
cd ~/RA7IM_Explainer_Studio
git fetch origin
git checkout claude-grade-rebuild
git pull --ff-only origin claude-grade-rebuild
```

شغّل الجسر دون حفظ الرمز في ملف:

```bash
read -s -p "GitHub token: " RA7IM_BRIDGE_TOKEN
echo
export RA7IM_BRIDGE_TOKEN
python tools/termux_bridge.py
```

أوقفه في أي وقت باستخدام `Ctrl+C`. حذف متغير الرمز عند إغلاق جلسة Termux.

## إرسال مهمة من ChatGPT

Issue الخاص بالجسر:
https://github.com/m48259934-cpu/RA7IM-Android/issues/1

صيغة الطلب في تعليق جديد (JSON بعد البادئة):

```text
RA7IM-BRIDGE {"version":1,"action":"health"}
```

الأفعال المتاحة حاليًا:
- `health`: فحص البيئة وحالة Git.
- `git_status`: حالة ملفات المشروع والفرع.
- `check_diff`: فحص أخطاء المسافات والتعارضات.
- `compile`: ترجمة ملفات Python للتحقق من الصياغة فقط.
- `tests`: تشغيل اختبارات unittest.

ينشر Termux النتيجة في تعليق لاحق على Issue نفسه. لا ينفّذ الجسر أوامر Shell حرة، ولا يثبت تبعيات، ولا يشغّل كود مهارات. توسيع قائمة الأفعال يجب أن يكون بتعديل ومراجعة كود الجسر نفسه.

## الحدود الحالية

- هذا جسر تنفيذ اختبارات وتشخيص محدود، وليس تحكمًا كاملًا بالهاتف.
- يحتاج اتصال إنترنت وGitHub token بصلاحية Issues فقط.
- إذا لم يكن الجسر يعمل في Termux فلن تصل أي مهمة إلى الهاتف.
- لا تضع مفاتيح Gemini أو أي أسرار في Issue.
