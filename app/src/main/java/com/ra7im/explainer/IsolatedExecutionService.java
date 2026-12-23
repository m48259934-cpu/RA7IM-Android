package com.ra7im.explainer;

import android.app.Service;
import android.content.Intent;
import android.os.Binder;
import android.os.IBinder;
import android.os.Parcel;
import android.os.Process;
import android.os.RemoteException;

/**
 * Minimal isolated-process endpoint.
 *
 * This first milestone exposes only a read-only identity probe. It deliberately
 * does not execute commands, open arbitrary paths, or receive app credentials.
 * Calls cross the process boundary through the explicit Binder transaction below.
 */
public final class IsolatedExecutionService extends Service {
    public static final String ACTION_BIND =
            "com.ra7im.explainer.action.BIND_ISOLATED_EXECUTION";

    private static final String DESCRIPTOR =
            "com.ra7im.explainer.IIsolatedExecutionProbe";
    private static final int TRANSACTION_GET_IDENTITY = IBinder.FIRST_CALL_TRANSACTION;

    private final IBinder binder = new ProbeBinder();

    @Override
    public IBinder onBind(Intent intent) {
        return binder;
    }

    private static final class ProbeBinder extends Binder {
        ProbeBinder() {
            attachInterface(null, DESCRIPTOR);
        }

        @Override
        protected boolean onTransact(
                int code, Parcel data, Parcel reply, int flags
        ) throws RemoteException {
            if (code == INTERFACE_TRANSACTION) {
                reply.writeString(DESCRIPTOR);
                return true;
            }
            if (code != TRANSACTION_GET_IDENTITY) {
                return super.onTransact(code, data, reply, flags);
            }

            data.enforceInterface(DESCRIPTOR);
            if (data.dataAvail() != 0) {
                throw new SecurityException("Identity probe accepts no arguments");
            }

            reply.writeNoException();
            reply.writeInt(Process.myUid());
            reply.writeInt(Process.myPid());
            return true;
        }
    }
}
