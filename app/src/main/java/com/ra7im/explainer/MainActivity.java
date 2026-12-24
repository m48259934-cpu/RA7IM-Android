package com.ra7im.explainer;

import android.app.Activity;
import android.content.Intent;
import android.content.res.AssetManager;
import android.net.Uri;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import org.json.JSONObject;
import java.io.InputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.TimeUnit;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Arrays;

public class MainActivity extends Activity {
    private WebView webView;
    private FileChooserClient fileChooser;
    private LocalSpeechBridge localSpeechBridge;
    private IsolatedSandboxConnection isolatedSandboxConnection;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.rgb(9, 11, 18));
        getWindow().setNavigationBarColor(Color.rgb(9, 11, 18));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            getWindow().getAttributes().layoutInDisplayCutoutMode =
                android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        }
        getWindow().getDecorView().setSystemUiVisibility(0);

        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(9, 11, 18));
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        webView.setVerticalScrollBarEnabled(false);
        webView.setHorizontalScrollBarEnabled(false);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setLoadsImagesAutomatically(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);

        webView.setWebViewClient(new WebViewClient() {
            private WebResourceResponse serve(String url) {
                Uri uri = Uri.parse(url);
                if (!"appassets.androidplatform.net".equals(uri.getHost())) return null;

                String path = uri.getPath();
                if (path == null || path.equals("/")) path = "/index.html";
                if (path.contains("..")) return null;

                String assetPath = "web" + path;
                String lower = assetPath.toLowerCase(Locale.ROOT);
                String mime = "application/octet-stream";
                if (lower.endsWith(".html")) mime = "text/html";
                else if (lower.endsWith(".js")) mime = "text/javascript";
                else if (lower.endsWith(".css")) mime = "text/css";
                else if (lower.endsWith(".json")) mime = "application/json";
                else if (lower.endsWith(".svg")) mime = "image/svg+xml";
                else if (lower.endsWith(".png")) mime = "image/png";
                else if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) mime = "image/jpeg";
                else if (lower.endsWith(".webp")) mime = "image/webp";
                else if (lower.endsWith(".woff2")) mime = "font/woff2";
                else if (lower.endsWith(".woff")) mime = "font/woff";
                else if (lower.endsWith(".ttf")) mime = "font/ttf";
                else if (lower.endsWith(".mjs")) mime = "text/javascript";
                else if (lower.endsWith(".wasm")) mime = "application/wasm";

                try {
                    InputStream stream = getAssets().open(assetPath);
                    Map<String, String> headers = new HashMap<>();
                    headers.put("Access-Control-Allow-Origin", "*");
                    headers.put("Cache-Control", "no-cache");
                    String encoding = mime.startsWith("text/") || mime.contains("javascript")
                        || mime.equals("application/json") || mime.equals("image/svg+xml")
                        ? "UTF-8" : null;
                    return new WebResourceResponse(mime, encoding, 200, "OK", headers, stream);
                } catch (Exception e) {
                    return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                            new HashMap<String, String>(),
                            new java.io.ByteArrayInputStream("Asset not found".getBytes()));
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if ("http".equals(uri.getScheme())
                    && "127.0.0.1".equals(uri.getHost())
                    && uri.getPath() != null
                    && uri.getPath().startsWith("/api/tasks/")
                    && uri.getPath().contains("/outputs/")) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    } catch (Exception ignored) { }
                    return true;
                }
                return !("https".equals(uri.getScheme())
                    && "appassets.androidplatform.net".equals(uri.getHost()));
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                Uri uri = Uri.parse(url);
                if ("http".equals(uri.getScheme())
                    && "127.0.0.1".equals(uri.getHost())
                    && uri.getPath() != null
                    && uri.getPath().startsWith("/api/tasks/")
                    && uri.getPath().contains("/outputs/")) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    } catch (Exception ignored) { }
                    return true;
                }
                return !("https".equals(uri.getScheme())
                    && "appassets.androidplatform.net".equals(uri.getHost()));
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return serve(request.getUrl().toString());
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, String url) {
                return serve(url);
            }
        });
        fileChooser = new FileChooserClient(this);
        localSpeechBridge = new LocalSpeechBridge(this, new LocalSpeechBridge.Listener() {
            @Override
            public void onResult(String requestId, String transcript, String error) {
                runOnUiThread(() -> {
                    if (webView == null) return;
                    String script = "window.__ra7imSpeechResult && window.__ra7imSpeechResult("
                        + JSONObject.quote(requestId) + ","
                        + (transcript == null ? "null" : JSONObject.quote(transcript)) + ","
                        + (error == null ? "null" : JSONObject.quote(error)) + ");";
                    webView.evaluateJavascript(script, null);
                });
            }
        });
        webView.addJavascriptInterface(localSpeechBridge, "RA7IMNative");
        createIsolatedSandboxSentinel();
        IsolatedSandboxConnection sandboxConnection = new IsolatedSandboxConnection(this);
        isolatedSandboxConnection = sandboxConnection;
        if (sandboxConnection.bind()) {
            Thread probeThread = new Thread(() -> {
                try {
                    try (ServerSocket loopbackProbe = new ServerSocket(
                            0, 1, InetAddress.getByName("127.0.0.1"))) {
                        Bundle probe = sandboxConnection.probe(
                            loopbackProbe.getLocalPort(), 5, TimeUnit.SECONDS);
                    if (probe == null) {
                        Log.w("RA7IM-Sandbox", "Isolated service did not connect");
                    } else {
                        Log.i("RA7IM-Sandbox", "UID isolated=" + probe.getBoolean("uid_isolated")
                            + ", private sentinel readable="
                            + probe.getBoolean("app_private_sentinel_readable")
                            + ", INTERNET permission="
                            + probe.getBoolean("internet_permission_granted")
                            + ", loopback blocked (expected for isolated UID)="
                            + !probe.getBoolean("loopback_connection_allowed")
                            + ", loopback probe error="
                            + probe.getString("loopback_connection_error"));

                        IIsolatedExecutionService remote = sandboxConnection.awaitService(
                            5, TimeUnit.SECONDS);
                        if (remote != null) {
                            byte[] boundaryPayload = new byte[IsolatedExecutionService.MAX_PAYLOAD_BYTES];
                            for (int i = 0; i < boundaryPayload.length; i++) {
                                boundaryPayload[i] = (byte) (i & 0xff);
                            }
                            byte[] echoed = remote.boundedEcho(boundaryPayload);
                            boolean exactBoundaryRoundTrip = Arrays.equals(boundaryPayload, echoed);
                            boolean oversizedRejected = false;
                            try {
                                remote.boundedEcho(new byte[
                                    IsolatedExecutionService.MAX_PAYLOAD_BYTES + 1]);
                            } catch (IllegalArgumentException expected) {
                                oversizedRejected = true;
                            }
                            Log.i("RA7IM-Sandbox", "64KiB Binder round-trip="
                                + exactBoundaryRoundTrip
                                + ", oversized payload rejected by service="
                                + oversizedRejected);
                        } else {
                            Log.w("RA7IM-Sandbox", "Binder boundary checks skipped: service unavailable");
                        }
                    }
                    }
                } catch (Exception error) {
                    Log.e("RA7IM-Sandbox", "Binder probe failed", error);
                }
            }, "RA7IM-Isolated-Probe");
            probeThread.start();
        } else {
            Log.e("RA7IM-Sandbox", "Unable to bind isolated service");
        }
        webView.setWebChromeClient(fileChooser);
        setContentView(webView);

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState);
        } else {
            webView.loadUrl("https://appassets.androidplatform.net/");
        }
    }

    private void createIsolatedSandboxSentinel() {
        File sentinel = new File(getFilesDir(), IsolatedExecutionService.SENTINEL_NAME);
        if (sentinel.exists()) return;
        try (FileOutputStream output = new FileOutputStream(sentinel)) {
            output.write("RA7IM isolated-process boundary check"
                .getBytes(java.nio.charset.StandardCharsets.UTF_8));
            output.flush();
        } catch (Exception error) {
            Log.e("RA7IM-Sandbox", "Unable to create private sentinel", error);
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        if (webView != null) webView.saveState(outState);
        super.onSaveInstanceState(outState);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (fileChooser != null && fileChooser.handleResult(requestCode, resultCode, data)) return;
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (fileChooser != null) { fileChooser.cancel(); fileChooser = null; }
        if (localSpeechBridge != null) { localSpeechBridge.close(); localSpeechBridge = null; }
        if (isolatedSandboxConnection != null) { isolatedSandboxConnection.close(); isolatedSandboxConnection = null; }
        if (webView != null) { webView.stopLoading(); webView.destroy(); webView = null; }
        super.onDestroy();
    }
}
