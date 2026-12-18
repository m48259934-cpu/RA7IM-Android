# جسر RA7IM عبر GitHub ↔ Termux

## قرار الاتصال

وثائق OpenAI الحالية تقصر إنشاء اتصالات MCP مخصصة مباشرةً في ChatGPT على Business وEnterprise/Edu. وبما أن الحساب الحالي Free، فلن نعتمد على MCP مباشر. البديل في هذا الفرع هو مرحّل GitHub: ChatGPT يضع مهمة في فرع GitHub عبر الاتصال الموجود، وعامل Termux يسحبها وينفذ العمليات المسموحة ويرفع النتيجة إلى GitHub ليقرأها ChatGPT.

هذا اتصال غير متزامن عبر GitHub، وليس قناة شبكة مباشرة للهاتف.

## الملفات

- `github_worker.py`: عامل Termux الذي يراقب طابور المهام ويرفع النتائج.
- `server.py`: نموذج MCP تجريبي منفصل، غير مطلوب لطريقة GitHub relay الحالية.
- `requirements.txt`: متطلبات نموذج MCP فقط؛ العامل لا يحتاج مكتبات Python خارجية.

## صلاحيات العامل الحالية

- health وبيانات بيئة التشغيل.
- git status وآخر commit.
- py_compile لملفات أساسية ثابتة.
- اختبارات قارئ المستندات.
- بناء الواجهة.
- استعراض الملفات وقراءة ملف نصي على أجزاء محددة (`offset` و`limit`) حتى نهاية الملف.
- لا توجد أوامر shell حرة أو تعديل ملفات في هذه النسخة.
- كل مهمة تتطلب `approved: true`.
- رفض المسارات المخفية والخروج من مجلد المشروع.

## تفعيل أولي لازم على الهاتف

لا يمكن لـ GitHub أو ChatGPT بدء عملية محلية على الهاتف أو إنشاء جلسة GitHub CLI نيابةً عن المستخدم. يلزم تسجيل دخول GitHub CLI مرة واحدة من Termux، ثم تشغيل العامل. بعد ذلك يتولى العامل مراقبة الطابور تلقائيًا طالما بقيت العملية نشطة.

من جذر المشروع:
```sh
gh auth status
python termux_bridge/github_worker.py
```

إذا لم تكن gh مصادقًا:
```sh
gh auth login
```

## صيغة المهمة

يوضع ملف JSON جديد في `termux_bridge/jobs/<job-id>.json` على الفرع `feature/termux-bridge`:

```json
{
  "id": "health-check-001",
  "operation": "health",
  "args": {},
  "approved": true
}
```

تُرفع النتيجة إلى `termux_bridge/results/<job-id>.json`. لا يعاد تنفيذ المهمة إذا كانت نتيجة بهذا المعرّف موجودة.

العمليات المدعومة: `health`, `git_status`, `git_last_commit`, `python_syntax`, `document_tests`, `frontend_build`, `list_files`, `read_file`.

### القراءة المجزأة

تقبل عملية `read_file` الحقول `offset` (موضع حرفي يبدأ من صفر) و`limit` (من 1 إلى 30000 حرف، والافتراضي 20000). تعيد `next_offset` و`eof` و`total_chars`؛ أرسل `next_offset` في الطلب التالي حتى تصبح `eof=true`. تظل حدود المسار وحجم الملف قائمة.

## الحالة

الملفات أضيفت إلى فرع تطوير منفصل ولم تُختبر بعد على هاتف Termux. لا نعلن الاتصال ناجحًا حتى تُرسل مهمة health من GitHub ويظهر رد الهاتف في مجلد النتائج.
