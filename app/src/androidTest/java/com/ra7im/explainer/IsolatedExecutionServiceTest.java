package com.ra7im.explainer;

import static org.junit.Assert.*;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.IBinder;
import android.os.Process;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.File;
import java.io.FileOutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

@RunWith(AndroidJUnit4.class)
public final class IsolatedExecutionServiceTest {
    private static final long BIND_TIMEOUT_SECONDS = 10;

    private IIsolatedExecutionService bindIsolated(Context context) throws Exception {
        CountDownLatch connected = new CountDownLatch(1);
        final IIsolatedExecutionService[] remote = new IIsolatedExecutionService[1];
        final Throwable[] failure = new Throwable[1];
        ServiceConnection connection = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder binder) {
                remote[0] = IIsolatedExecutionService.Stub.asInterface(binder);
                connected.countDown();
            }
            @Override public void onServiceDisconnected(ComponentName name) {
                remote[0] = null;
            }
        };
        Intent intent = new Intent(context, IsolatedExecutionService.class);
        assertTrue("Isolated service binding was rejected",
            context.bindService(intent, connection, Context.BIND_AUTO_CREATE));
        try {
            assertTrue("Isolated service did not connect",
                connected.await(BIND_TIMEOUT_SECONDS, TimeUnit.SECONDS));
            assertNotNull(remote[0]);
            return remote[0];
        } finally {
            // The caller performs its assertions before unbinding via the helper below.
            boundConnection = connection;
            boundContext = context;
        }
    }

    private ServiceConnection boundConnection;
    private Context boundContext;

    private void unbind() {
        if (boundContext != null && boundConnection != null) {
            try { boundContext.unbindService(boundConnection); }
            catch (IllegalArgumentException ignored) { }
        }
        boundConnection = null;
        boundContext = null;
    }

    @Test
    public void isolatedUidCannotReadAppPrivateSentinelAndHasNoInternetPermission() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        File sentinel = new File(context.getFilesDir(), IsolatedExecutionService.SENTINEL_NAME);
        try (FileOutputStream output = new FileOutputStream(sentinel)) {
            output.write("private-to-main-app".getBytes(StandardCharsets.UTF_8));
        }

        try {
            IIsolatedExecutionService remote = bindIsolated(context);
            android.os.Bundle result = remote.probe(0);
            assertNotNull(result);
            assertTrue("Service must run under a different UID",
                result.getBoolean("uid_isolated"));
            assertNotEquals(Process.myUid(), result.getInt("process_uid"));
            assertFalse("Isolated UID must not read the app-private sentinel",
                result.getBoolean("app_private_sentinel_readable"));
            assertFalse("Isolated UID must not hold INTERNET permission",
                result.getBoolean("internet_permission_granted"));
        } finally {
            unbind();
            // Keep the sentinel only for the duration of this test.
            //noinspection ResultOfMethodCallIgnored
            sentinel.delete();
        }
    }

    @Test
    public void binderTransportEnforcesThe64KiBBoundary() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        try {
            IIsolatedExecutionService remote = bindIsolated(context);
            byte[] payload = new byte[IsolatedExecutionService.MAX_PAYLOAD_BYTES];
            for (int i = 0; i < payload.length; i++) payload[i] = (byte) (i & 0xff);
            assertArrayEquals(payload, remote.boundedEcho(payload));

            boolean rejected = false;
            try {
                remote.boundedEcho(new byte[IsolatedExecutionService.MAX_PAYLOAD_BYTES + 1]);
            } catch (RuntimeException expected) {
                rejected = true;
            }
            assertTrue("Service must reject payloads larger than 64 KiB", rejected);
        } finally {
            unbind();
        }
    }

    @Test
    public void isolatedProcessCannotOpenLoopbackSocket() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        try (ServerSocket listener = new ServerSocket(0, 1,
                InetAddress.getByName("127.0.0.1"))) {
            try {
                IIsolatedExecutionService remote = bindIsolated(context);
                android.os.Bundle result = remote.probe(listener.getLocalPort());
                assertNotNull(result);
                assertFalse("Isolated process must not be able to connect to app loopback",
                    result.getBoolean("loopback_connection_allowed"));
            } finally {
                unbind();
            }
        }
    }
}
