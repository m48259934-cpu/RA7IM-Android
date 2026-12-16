package com.ra7im.explainer;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;

/**
 * Native document picker for WebView uploads.
 *
 * Use WebView's own chooser parameters so the browser's accept filters and
 * single/multiple selection mode are respected. The previous implementation
 * hard-coded audio and ZIP MIME types, which silently hid image and document
 * attachments from the Android picker.
 */
public final class FileChooserClient extends WebChromeClient {
    private static final int REQUEST_CODE = 1001;

    private final Activity activity;
    private ValueCallback<Uri[]> callback;
    private FileChooserParams pendingParams;

    public FileChooserClient(Activity activity) {
        this.activity = activity;
    }

    @Override
    public boolean onShowFileChooser(
            WebView view,
            ValueCallback<Uri[]> filePathCallback,
            FileChooserParams params) {

        cancel();
        callback = filePathCallback;
        pendingParams = params;

        try {
            Intent intent = params.createIntent();
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            activity.startActivityForResult(intent, REQUEST_CODE);
            return true;
        } catch (ActivityNotFoundException | SecurityException exception) {
            clearWithNullResult();
            return false;
        } catch (RuntimeException exception) {
            clearWithNullResult();
            return false;
        }
    }

    public boolean handleResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != REQUEST_CODE || callback == null) return false;

        Uri[] result = null;
        if (pendingParams != null) {
            try {
                result = pendingParams.parseResult(resultCode, data);
            } catch (RuntimeException ignored) {
                result = null;
            }
        }

        if (result == null && resultCode == Activity.RESULT_OK && data != null) {
            if (data.getClipData() != null) {
                int count = data.getClipData().getItemCount();
                result = new Uri[count];
                for (int i = 0; i < count; i++) {
                    result[i] = data.getClipData().getItemAt(i).getUri();
                }
            } else if (data.getData() != null) {
                result = new Uri[]{data.getData()};
            }
        }

        ValueCallback<Uri[]> completed = callback;
        callback = null;
        pendingParams = null;
        completed.onReceiveValue(result);
        return true;
    }

    public void cancel() {
        clearWithNullResult();
    }

    private void clearWithNullResult() {
        ValueCallback<Uri[]> current = callback;
        callback = null;
        pendingParams = null;
        if (current != null) current.onReceiveValue(null);
    }
}
