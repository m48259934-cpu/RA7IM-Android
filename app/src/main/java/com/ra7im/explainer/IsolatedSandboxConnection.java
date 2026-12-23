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
 * Small lifecycle-safe Binder client for the isolated execution service.
 * The caller must close this connection when its owning component is destroyed.
 */
public final class IsolatedSandboxConnection implements AutoCloseable {
    private final Context appContext;
    private final CountDownLatch connected = new CountDownLatch(1);
    private volatile IIsolatedExecutionService service;
    private volatile boolean bound;

    private final ServiceConnection connection = new ServiceConnection() {
        @Override
        public void onServiceConnected(ComponentName name, IBinder binder) {
            service = IIsolatedExecutionService.Stub.asInterface(binder);
            connected.countDown();
        }

        @Override
        public void onServiceDisconnected(ComponentName name) {
            service = null;
        }

        @Override
        public void onBindingDied(ComponentName name) {
            service = null;
            connected.countDown();
        }

        @Override
        public void onNullBinding(ComponentName name) {
            service = null;
            connected.countDown();
        }
    };

    public IsolatedSandboxConnection(Context context) {
        appContext = context.getApplicationContext();
    }

    public synchronized boolean bind() {
        if (bound) return true;
        Intent intent = new Intent(appContext, IsolatedExecutionService.class);
        bound = appContext.bindService(intent, connection, Context.BIND_AUTO_CREATE);
        return bound;
    }

    public IIsolatedExecutionService awaitService(long timeout, TimeUnit unit)
            throws InterruptedException {
        if (!bound && !bind()) return null;
        if (!connected.await(timeout, unit)) return null;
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
    public synchronized void close() {
        if (bound) {
            appContext.unbindService(connection);
            bound = false;
        }
        service = null;
    }
}