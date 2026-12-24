package com.ra7im.explainer;

import android.app.Service;
import android.content.pm.PackageManager;
import android.os.Binder;
import android.os.Bundle;
import android.os.IBinder;
import android.os.Process;
import android.os.RemoteException;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;

/**
 * Minimal Android isolated-process boundary probe.
 *
 * This service deliberately does not execute arbitrary commands or expose a
 * generic filesystem API. It reports its process identity, tests access to one
 * fixed app-private sentinel, and supports a strictly bounded Binder payload
 * round-trip for transport verification.
 */
public final class IsolatedExecutionService extends Service {
    public static final int MAX_PAYLOAD_BYTES = 64 * 1024;
    public static final String SENTINEL_NAME = ".ra7im_isolation_sentinel";

    private final IIsolatedExecutionService.Stub binder =
        new IIsolatedExecutionService.Stub() {
            @Override
            public Bundle probe(int loopbackPort) throws RemoteException {
                Bundle result = new Bundle();
                int processUid = Process.myUid();
                int appUid = getApplicationInfo().uid;

                result.putInt("process_uid", processUid);
                result.putInt("app_uid", appUid);
                result.putInt("process_pid", Process.myPid());
                result.putBoolean("uid_isolated", processUid != appUid);

                File sentinel = new File(getFilesDir(), SENTINEL_NAME);
                boolean readable = false;
                try (FileInputStream ignored = new FileInputStream(sentinel)) {
                    readable = true;
                } catch (IOException | SecurityException expected) {
                    // Expected when Android's isolated UID cannot read app data.
                }
                result.putBoolean("app_private_sentinel_readable", readable);

                boolean internetPermission =
                    checkSelfPermission(android.Manifest.permission.INTERNET)
                        == PackageManager.PERMISSION_GRANTED;
                result.putBoolean("internet_permission_granted", internetPermission);

                boolean loopbackConnected = false;
                String loopbackError = null;
                if (loopbackPort > 0 && loopbackPort <= 65535) {
                    try (Socket socket = new Socket()) {
                        socket.connect(new InetSocketAddress(
                            InetAddress.getByName("127.0.0.1"), loopbackPort), 1200);
                        loopbackConnected = socket.isConnected();
                    } catch (IOException | SecurityException denied) {
                        loopbackError = denied.getClass().getSimpleName();
                    }
                } else {
                    loopbackError = "invalid_probe_port";
                }
                result.putBoolean("loopback_connection_allowed", loopbackConnected);
                result.putString("loopback_connection_error", loopbackError);
                result.putString("service_process", getApplicationInfo().processName);
                return result;
            }

            @Override
            public byte[] boundedEcho(byte[] payload) throws RemoteException {
                if (payload == null) {
                    return new byte[0];
                }
                if (payload.length > MAX_PAYLOAD_BYTES) {
                    throw new IllegalArgumentException("Binder payload exceeds 64 KiB");
                }
                return payload.clone();
            }
        };

    @Override
    public IBinder onBind(android.content.Intent intent) {
        return binder;
    }
}