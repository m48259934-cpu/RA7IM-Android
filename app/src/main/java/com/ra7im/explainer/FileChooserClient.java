package com.ra7im.explainer;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;

public class FileChooserClient extends WebChromeClient {
    private final Activity activity;
    private ValueCallback<Uri[]> callback;
    private static final int REQUEST_CODE = 1001;

    public FileChooserClient(Activity activity) {
        this.activity = activity;
    }

    @Override
    public boolean onShowFileChooser(
            WebView view,
            ValueCallback<Uri[]> filePathCallback,
            FileChooserParams params) {

        if (callback != null) callback.onReceiveValue(null);
        callback = filePathCallback;

        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        intent.putExtra(Intent.EXTRA_MIME_TYPES,
                new String[]{"audio/*", "application/zip", "application/x-zip-compressed"});

        try {
            activity.startActivityForResult(
                    Intent.createChooser(intent, "اختر ملفًا صوتيًا أو ZIP"),
                    REQUEST_CODE);
            return true;
        } catch (Exception e) {
            callback = null;
            filePathCallback.onReceiveValue(null);
            return false;
        }
    }

    public boolean handleResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != REQUEST_CODE || callback == null) return false;

        Uri[] result = null;
        if (resultCode == Activity.RESULT_OK && data != null && data.getData() != null) {
            result = new Uri[]{data.getData()};
        }

        callback.onReceiveValue(result);
        callback = null;
        return true;
    }

    public void cancel() {
        if (callback != null) {
            callback.onReceiveValue(null);
            callback = null;
        }
    }
}
