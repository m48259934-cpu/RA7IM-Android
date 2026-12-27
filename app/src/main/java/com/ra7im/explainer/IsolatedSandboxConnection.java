package com.ra7im.explainer;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.IBinder;
import android.os.RemoteException;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * Lifecycle-safe Binder client for the isolated execution service.
 * Reconnection after service death uses a fresh latch; close() is idempotent.
 */
public final class IsolatedSandboxConnection implements AutoCloseable {
    private final Context appContext;
    private final Object lock = new Object();
    private volatile IIsolatedExecutionService service;
    private volatile boolean bound;
    private CountDownLatch connected = new CountDownLatch(1);

    private final ServiceConnection connection = new ServiceConnection() {
        @Override
        public void onServiceConnected(ComponentName name, IBinder binder) {
            synchronized (lock) {
                service = IIsolatedExecutionService.Stub.asInterface(binder);
                connected.countDown();
            }
        }

        @Override
        public void onServiceDisconnected(ComponentName name) {
            synchronized (lock) {
                service = null;
                connected = new CountDownLatch(1);
            }
        }

        @Override
        public void onBindingDied(ComponentName name) {
            synchronized (lock) {
                service = null;
                connected.countDown();
                if (bound) {
                    try {
                        appContext.unbindService(this);
                    } catch (IllegalArgumentException ignored) {
                        // The framework may already have removed the dead binding.
                    }
                    bound = false;
                }
            }
        }

        @Override
        public void onNullBinding(ComponentName name) {
            synchronized (lock) {
                service = null;
                connected.countDown();
                if (bound) {
                    try {
                        appContext.unbindService(this);
                    } catch (IllegalArgumentException ignored) {
                        // Defensive: tolerate an already-removed binding.
                    }
                    bound = false;
                }
            }
        }
    };

    public IsolatedSandboxConnection(Context context) {
        appContext = context.getApplicationContext();
    }

    public boolean bind() {
        synchronized (lock) {
            if (bound) return true;
            connected = new CountDownLatch(1);
            Intent intent = new Intent(appContext, IsolatedExecutionService.class);
            bound = appContext.bindService(intent, connection, Context.BIND_AUTO_CREATE);
            if (!bound) connected.countDown();
            return bound;
        }
    }

    public IIsolatedExecutionService awaitService(long timeout, TimeUnit unit)
            throws InterruptedException {
        if (!bind()) return null;
        CountDownLatch waitFor;
        synchronized (lock) {
            if (service != null) return service;
            waitFor = connected;
        }
        if (!waitFor.await(timeout, unit)) return null;
        return service;
    }

    public android.os.Bundle probe(int loopbackPort, long timeout, TimeUnit unit)
            throws InterruptedException, RemoteException {
        IIsolatedExecutionService remote = awaitService(timeout, unit);
        return remote == null ? null : remote.probe(loopbackPort);
    }

    public byte[] boundedEcho(byte[] payload, long timeout, TimeUnit unit)
            throws InterruptedException, RemoteException {
        if (payload != null && payload.length > IsolatedExecutionService.MAX_PAYLOAD_BYTES) {
            throw new IllegalArgumentException("Binder payload exceeds 64 KiB");
        }
        IIsolatedExecutionService remote = awaitService(timeout, unit);
        return remote == null ? null : remote.boundedEcho(payload);
    }

    @Override
    public void close() {
        synchronized (lock) {
            if (bound) {
                try {
                    appContext.unbindService(connection);
                } catch (IllegalArgumentException ignored) {
                    // Safe to close even after framework-side binding death.
                }
                bound = false;
            }
            service = null;
            connected.countDown();
        }
    }
}
