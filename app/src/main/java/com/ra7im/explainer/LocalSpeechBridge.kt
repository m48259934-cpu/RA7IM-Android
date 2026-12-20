package com.ra7im.explainer

import android.content.Context
import android.util.Base64
import android.webkit.JavascriptInterface
import dev.ffmpegkit.whisper.Whisper
import dev.ffmpegkit.whisper.WhisperConfig
import dev.ffmpegkit.whisper.WhisperModel
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.io.File
import java.util.Locale

class LocalSpeechBridge(
    context: Context,
    private val listener: Listener,
) {
    interface Listener {
        fun onResult(requestId: String, transcript: String?, error: String?)
    }

    private val appContext = context.applicationContext
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    @JavascriptInterface
    fun transcribeAudio(dataUrl: String, fileName: String, language: String, requestId: String) {
        if (!requestId.matches(Regex("[a-fA-F0-9]{32}"))) {
            listener.onResult(requestId.take(64), null, "معرّف طلب التفريغ غير صالح")
            return
        }
        if (dataUrl.length > MAX_BASE64_CHARS) {
            listener.onResult(requestId, null, "حجم الصوت يتجاوز الحد المحلي المسموح")
            return
        }

        scope.launch {
            var model: WhisperModel? = null
            var audioFile: File? = null
            try {
                val encoded = dataUrl.substringAfter("base64,", dataUrl)
                val audioBytes = Base64.decode(encoded, Base64.DEFAULT)
                if (audioBytes.isEmpty() || audioBytes.size > MAX_AUDIO_BYTES) {
                    throw IllegalArgumentException("حجم ملف الصوت غير صالح أو يتجاوز 24 ميغابايت")
                }

                val extension = fileName.substringAfterLast('.', "mp3").lowercase(Locale.ROOT)
                if (extension !in setOf("mp3", "wav", "flac")) {
                    throw IllegalArgumentException("صيغة الصوت غير مدعومة للتفريغ المحلي؛ استخدم MP3 أو WAV أو FLAC")
                }
                val currentAudioFile = File.createTempFile("ra7im-audio-", ".$extension", appContext.cacheDir)
                audioFile = currentAudioFile
                currentAudioFile.writeBytes(audioBytes)

                val loadedModel = Whisper.loadModelFromAsset(appContext, MODEL_ASSET)
                model = loadedModel
                val selectedLanguage = language.lowercase(Locale.ROOT)
                    .takeIf { it in setOf("ar", "en", "auto") } ?: "auto"
                val result = Whisper.transcribe(
                    loadedModel,
                    currentAudioFile.absolutePath,
                    WhisperConfig(
                        language = selectedLanguage,
                        threads = Runtime.getRuntime().availableProcessors().coerceIn(2, 6),
                    ),
                )
                val transcript = result.text.trim()
                if (transcript.isEmpty()) {
                    listener.onResult(requestId, null, "لم يتم التعرف على كلام واضح في التسجيل")
                } else {
                    listener.onResult(requestId, transcript, null)
                }
            } catch (error: Exception) {
                listener.onResult(requestId, null, error.message ?: "تعذر تفريغ الصوت محليًا")
            } finally {
                model?.let { runCatching { Whisper.releaseModel(it) } }
                audioFile?.delete()
            }
        }
    }

    fun close() {
        scope.cancel()
    }

    companion object {
        private const val MODEL_ASSET = "models/ggml-tiny.bin"
        private const val MAX_AUDIO_BYTES = 24 * 1024 * 1024
        private const val MAX_BASE64_CHARS = 34 * 1024 * 1024
    }
}
