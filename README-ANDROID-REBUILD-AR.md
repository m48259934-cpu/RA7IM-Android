# مشروع RA7IM Android — بنية البناء الجديدة

هذه الحزمة تضيف بنية Android Gradle رسمية إلى مصدر RA7IM الحالي، وتحتفظ بملفات الواجهة الحالية وملف اختيار الملفات كما هي.

## المتطلبات
- JDK 17
- Android SDK Platform 35 و Build Tools المناسبة
- Gradle 8.9
- Android Gradle Plugin 8.7.3 (يُنزّل تلقائيًا عبر Gradle عند أول بناء)

## البناء
من جذر المشروع:

```bash
gradle assembleDebug
```

الناتج المتوقع:
`app/build/outputs/apk/debug/app-debug.apk`

## ملاحظات مهمة
- لم يتم بناء APK في بيئة إعداد هذه الحزمة؛ يلزم توفر JDK/Gradle/Android SDK.
- لا تتضمن الحزمة مكتبات ضخمة لمجرد تضخيم الحجم.
- لم يتم تعديل محرك Gemini أو خادم Termux أو ملفات المهارات.
- واجهة المحادثة الحالية ما زالت داخل `app/src/main/assets/index.html`؛ هذه المرحلة تؤسس بناء Android وهوية التطبيق، ولا تدّعي اكتمال إعادة تصميم الواجهة الاحترافية بالكامل.
