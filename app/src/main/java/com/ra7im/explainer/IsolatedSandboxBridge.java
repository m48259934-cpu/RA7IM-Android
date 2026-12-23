package com.ra7im.explainer;

import android.os.Bundle;
import android.os.RemoteException;
import android.webkit.JavascriptInterface;

import org.json.JSONObject;

import java.util.concurrent.TimeUnit;
import java.io.File;
import java.io.FileOutputStream;

/** Narrow WebView bridge for checking the Android isolated-process boundary. */
public final class IsolatedSandboxBridge implements AutoCloseable {
    private final IsolatedSandboxConnection connection;

    public IsolatedSandboxBridge(android.content.Context context) {
        createPrivateSentinel(context.getApplicationContext());
        connection = new IsolatedSandboxConnection(context);
        connection.bind();
    }

    private void createPrivateSentinel(android.content.Context context) {
        File sentinel = new File(context.getFilesDir(), IsolatedExecutionService.SENTINEL_NAME);
        if (sentinel.exists()) return;
        try (FileOutputStream output = new FileOutputStream(sentinel)) {
            output.write("RA7IM isolated-process boundary check".getBytes(java.nio.charset.StandardCharsets.UTF_8));
            output.flush();
        } catch (Exception ignored) {
            // Probe will report access status; failure to prepare a sentinel is not hidden.
        }
    }

    @JavascriptInterface
    public String probe() {
        try {
            Bundle result = connection.probe(4, TimeUnit.SECONDS);
            if (result == null) {
                return new JSONObject().put("ok", false)
                    .put("error", "isolated_service_unavailable").toString();
            }
            JSONObject json = new JSONObject();
            json.put("ok", true);
            json.put("process_uid", result.getInt("process_uid", -1));
            json.put("app_uid", result.getInt("app_uid", -1));
            json.put("process_pid", result.getInt("process_pid", -1));
            json.put("uid_isolated", result.getBoolean("uid_isolated", false));
            json.put("app_private_sentinel_readable",
                     result.getBoolean("app_private_sentinel_readable", true));
            json.put("internet_permission_granted",
                     result.getBoolean("internet_permission_granted", true));
            return json.toString();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return error("probe_interrupted");
        } catch (RemoteException | RuntimeException e) {
            return error("probe_failed");
        } catch (Exception e) {
            return error("probe_failed");
        }
    }

    @JavascriptInterface
    public String echoBase64(String encoded) {
        if (encoded == null || encoded.length() > 90000) return error("payload_too_large");
        try {
            byte[] input = android.util.Base64.decode(encoded, android.util.Base64.DEFAULT);
            if (input.length > IsolatedExecutionService.MAX_PAYLOAD_BYTES) {
                return error("payload_too_large");
            }
            byte[] output = connection.boundedEcho(input, 4, TimeUnit.SECONDS);
            if (output == null) return error("isolated_service_unavailable");
            JSONObject json = new JSONObject();
            json.put("ok", java.util.Arrays.equals(input, output));
            json.put("bytes", output.length);
            json.put("data", android.util.Base64.encodeToString(output, android.util.Base64.NO_WRAP));
            return json.toString();
        } catch (IllegalArgumentException e) {
            return error("invalid_base64_or_payload");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return error("request_interrupted");
        } catch (RemoteException | RuntimeException e) {
            return error("binder_transport_failed");
        } catch (Exception e) {
            return error("binder_transport_failed");
        }
    }

    private String error(String code) {
        try {
            return new JSONObject().put("ok", false).put("error", code).toString();
        } catch (Exception ignored) {
            return "{\"ok\":false}";
        }
    }

    @Override
    public void close() {
        connection.close();
    }
}