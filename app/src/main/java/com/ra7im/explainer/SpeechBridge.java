package com.ra7im.explainer;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import java.util.ArrayList;
import java.util.Locale;
import org.json.JSONObject;

public final class SpeechBridge {
    private static final int REQUEST_RECORD_AUDIO = 7102;
    private final Activity activity;
    private final WebView webView;
    private SpeechRecognizer recognizer;
    private String pendingLanguage = "ar-DZ";
    private boolean destroyed;

    public SpeechBridge(Activity activity, WebView webView) {
        this.activity = activity;
        this.webView = webView;
    }

    @JavascriptInterface
    public void startListening(String language) {
        activity.runOnUiThread(() -> {
            if (destroyed || !isTrustedPage()) return;
            if (!SpeechRecognizer.isRecognitionAvailable(activity)) {
                emit("error", "خدمة التعرف على الكلام غير متاحة على هذا الجهاز.");
                return;
            }
            if (language != null && !language.trim().isEmpty()) pendingLanguage = language.trim();
            if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                    != PackageManager.PERMISSION_GRANTED) {
                activity.requestPermissions(
                        new String[]{Manifest.permission.RECORD_AUDIO}, REQUEST_RECORD_AUDIO);
                return;
            }
            beginListening();
        });
    }

    @JavascriptInterface
    public void stopListening() {
        activity.runOnUiThread(() -> {
            if (recognizer != null) {
                try { recognizer.stopListening(); } catch (Exception ignored) {}
            }
            emit("state", "stopped");
        });
    }

    public void onPermissionResult(int requestCode, int[] grantResults) {
        if (requestCode != REQUEST_RECORD_AUDIO) return;
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            beginListening();
        } else {
            emit("error", "لم تسمح RA7IM باستخدام الميكروفون. يمكنك تفعيل الإذن من إعدادات التطبيق.");
        }
    }

    private void beginListening() {
        if (destroyed || !isTrustedPage()) return;
        try {
            if (recognizer != null) recognizer.destroy();
            recognizer = SpeechRecognizer.createSpeechRecognizer(activity);
            recognizer.setRecognitionListener(new RecognitionListener() {
                @Override public void onReadyForSpeech(Bundle params) { emit("state", "listening"); }
                @Override public void onBeginningOfSpeech() {}
                @Override public void onRmsChanged(float rmsdB) {}
                @Override public void onBufferReceived(byte[] buffer) {}
                @Override public void onEndOfSpeech() { emit("state", "processing"); }
                @Override public void onError(int error) {
                    emit("state", "stopped");
                    emit("error", errorMessage(error));
                }
                @Override public void onResults(Bundle results) {
                    emit("state", "stopped");
                    ArrayList<String> values = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    if (values != null && !values.isEmpty()) emit("result", values.get(0));
                }
                @Override public void onPartialResults(Bundle results) {
                    ArrayList<String> values = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                    if (values != null && !values.isEmpty()) emit("partial", values.get(0));
                }
                @Override public void onEvent(int eventType, Bundle params) {}
            });
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, pendingLanguage);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, pendingLanguage);
            intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
            recognizer.startListening(intent);
        } catch (Exception e) {
            emit("state", "stopped");
            emit("error", "تعذر بدء التعرف على الكلام: " + e.getMessage());
        }
    }

    private boolean isTrustedPage() {
        String url = webView.getUrl();
        return url != null && url.startsWith("https://appassets.androidplatform.net/");
    }

    private void emit(String type, String value) {
        if (destroyed || webView == null) return;
        String detail = "{\"type\":" + JSONObject.quote(type)
                + ",\"value\":" + JSONObject.quote(value == null ? "" : value) + "}";
        webView.post(() -> {
            if (!destroyed) webView.evaluateJavascript(
                    "window.dispatchEvent(new CustomEvent('ra7im-speech',{detail:" + detail + "}))", null);
        });
    }

    private String errorMessage(int error) {
        switch (error) {
            case SpeechRecognizer.ERROR_AUDIO: return "حدث خطأ أثناء تسجيل الصوت.";
            case SpeechRecognizer.ERROR_CLIENT: return "تعذر تشغيل خدمة التعرف على الكلام.";
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS: return "إذن الميكروفون غير متاح.";
            case SpeechRecognizer.ERROR_NETWORK:
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT: return "تحقق من اتصال الإنترنت ثم حاول مجددًا.";
            case SpeechRecognizer.ERROR_NO_MATCH: return "لم أتعرف على كلام واضح. حاول مرة أخرى.";
            case SpeechRecognizer.ERROR_RECOGNIZER_BUSY: return "خدمة التعرف مشغولة. حاول بعد لحظة.";
            case SpeechRecognizer.ERROR_SERVER: return "خدمة التعرف على الكلام واجهت خطأ.";
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT: return "لم أسمع كلامًا. حاول مرة أخرى.";
            default: return "توقف التعرف على الكلام (رمز " + error + ").";
        }
    }

    public void destroy() {
        destroyed = true;
        if (recognizer != null) {
            recognizer.cancel();
            recognizer.destroy();
            recognizer = null;
        }
    }
}
