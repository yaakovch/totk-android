package com.aure.totk;

import android.os.Binder;
import android.os.IBinder;
import android.os.Parcel;
import android.os.Process;
import android.os.RemoteException;

/** A tiny same-UID protocol on the existing nonexported game control service. No runtime initialization,
 * environment text, file reads, or native calls occur on a Binder thread. */
public final class GameSettingsProtocol {
    public static final String ACTION = "com.aure.totk.GAME_SETTINGS";
    private static final String DESCRIPTOR = "com.aure.totk.GameSettings.v1";
    private static final int QUERY = IBinder.FIRST_CALL_TRANSACTION;
    private static final int MAX_PARCEL_BYTES = 1024;

    static IBinder binder() {
        return new Binder() {
            @Override protected boolean onTransact(int code, Parcel data, Parcel reply, int flags) throws RemoteException {
                if (code != QUERY) return super.onTransact(code, data, reply, flags);
                if (Binder.getCallingUid() != Process.myUid()) throw new SecurityException("game settings caller UID");
                if (data.dataSize() > MAX_PARCEL_BYTES) throw new SecurityException("game settings request size");
                data.enforceInterface(DESCRIPTOR);
                if (data.dataAvail() != 0 || reply == null) throw new SecurityException("game settings request format");
                GameSettings.Session session = GameSettings.current();
                reply.writeNoException();
                reply.writeInt(session == null ? 0 : 1);
                if (session != null) {
                    reply.writeInt(session.pid);
                    reply.writeString(session.id);
                    reply.writeString(session.fingerprint);
                }
                return true;
            }
        };
    }

    /** Call off the UI thread. A legacy binder or an empty service has no resumable settings proof. */
    public static GameSettings.Session query(IBinder binder) throws RemoteException {
        Parcel request = Parcel.obtain(), reply = Parcel.obtain();
        try {
            request.writeInterfaceToken(DESCRIPTOR);
            if (!binder.transact(QUERY, request, reply, 0)) return null;
            if (reply.dataSize() > MAX_PARCEL_BYTES) throw new IllegalArgumentException("game settings response size");
            reply.readException();
            int ready = reply.readInt();
            if (ready == 0 && reply.dataAvail() == 0) return null;
            if (ready != 1) throw new IllegalArgumentException("game settings response status");
            GameSettings.Session session = new GameSettings.Session(reply.readInt(), reply.readString(), reply.readString());
            if (reply.dataAvail() != 0) throw new IllegalArgumentException("game settings response format");
            return session;
        } finally { request.recycle(); reply.recycle(); }
    }

    private GameSettingsProtocol() { }
}
