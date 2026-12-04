"""Exercise production Binder protocol/client with deterministic Android contract doubles.

The tests control disconnects, death, timeout and reply ordering; they do not claim
to emulate Android process priority or replace the full APK/device acceptance gate.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest
from android_game_settings_fixture import game_settings_sources

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'games/totk/android/java/com/aure/totk'

STUBS = {
    'android/os/RemoteException.java': 'package android.os; public class RemoteException extends Exception {}',
    'android/os/Process.java': '''package android.os;
public class Process { public static int myUid() { return 100; } }''',
    'android/os/IBinder.java': '''package android.os;
public interface IBinder {
    int FIRST_CALL_TRANSACTION = 1;
    interface DeathRecipient { void binderDied(); }
    boolean transact(int code, Parcel data, Parcel reply, int flags) throws RemoteException;
    boolean isBinderAlive();
    void linkToDeath(DeathRecipient recipient, int flags) throws RemoteException;
    boolean unlinkToDeath(DeathRecipient recipient, int flags);
}''',
    'android/os/Parcel.java': '''package android.os;
public class Parcel {
    private final java.util.List<Object> values = new java.util.ArrayList<>(); private int at;
    public static Parcel obtain() { return new Parcel(); }
    public void recycle() {}
    public int dataSize() { int size=0; for(Object v:values) size += v instanceof String ? 4+((String)v).length()*2 : 4; return size; }
    public int dataAvail() { return values.size()-at; }
    public void rewind() { at=0; }
    public void writeInt(int value) { values.add(value); }
    public int readInt() { return (Integer)values.get(at++); }
    public void writeString(String value) { values.add(value); }
    public String readString() { return (String)values.get(at++); }
    public void writeInterfaceToken(String value) { writeString(value); }
    public void enforceInterface(String value) { if(!value.equals(readString())) throw new SecurityException("token"); }
    public void writeNoException() { writeInt(0); }
    public void readException() { if(readInt()!=0) throw new SecurityException("remote"); }
}''',
    'android/os/Binder.java': '''package android.os;
public class Binder implements IBinder {
    public static int callingUid=100;
    private boolean alive=true;
    private final java.util.List<DeathRecipient> deaths=new java.util.ArrayList<>();
    public static int getCallingUid() { return callingUid; }
    protected boolean onTransact(int code, Parcel data, Parcel reply, int flags) throws RemoteException { return false; }
    public boolean transact(int code, Parcel data, Parcel reply, int flags) throws RemoteException {
        if(!alive) throw new RemoteException(); data.rewind(); boolean handled=onTransact(code,data,reply,flags); reply.rewind(); return handled;
    }
    public boolean isBinderAlive() { return alive; }
    public void linkToDeath(DeathRecipient recipient,int flags) throws RemoteException { if(!alive) throw new RemoteException(); deaths.add(recipient); }
    public boolean unlinkToDeath(DeathRecipient recipient,int flags) { return deaths.remove(recipient); }
    public void kill() { alive=false; for(DeathRecipient recipient:java.util.List.copyOf(deaths)) recipient.binderDied(); deaths.clear(); }
}''',
    'android/os/Handler.java': '''package android.os;
public class Handler {
    private static final class Task { final Runnable run; final long at; Task(Runnable run,long at){this.run=run;this.at=at;} }
    private final java.util.List<Task> tasks=new java.util.ArrayList<>(); private long now;
    public boolean post(Runnable run) { return postDelayed(run,0); }
    public boolean postDelayed(Runnable run,long delay) { tasks.add(new Task(run,now+delay)); return true; }
    public void removeCallbacks(Runnable run) { tasks.removeIf(task->task.run==run); }
    public void advance(long delay) {
        long until=now+delay;
        for(;;) {
            Task first=null; for(Task task:tasks) if(task.at<=until && (first==null || task.at<first.at)) first=task;
            if(first==null)break; tasks.remove(first); now=first.at; first.run.run();
        }
        now=until;
    }
}''',
    'android/content/ComponentName.java': 'package android.content; public class ComponentName {}',
    'android/content/ServiceConnection.java': '''package android.content;
public interface ServiceConnection {
    void onServiceConnected(ComponentName name,android.os.IBinder service);
    void onServiceDisconnected(ComponentName name);
    void onBindingDied(ComponentName name);
    void onNullBinding(ComponentName name);
}''',
    'android/content/Intent.java': '''package android.content;
public class Intent {
    public String action; public Class<?> target;
    public Intent(Context context,Class<?> target) { this.target=target; }
    public Intent setAction(String action) { this.action=action; return this; }
    public String getAction() { return action; }
}''',
    'android/content/Context.java': '''package android.content;
public class Context {
    public static final int BIND_AUTO_CREATE=1;
    public final java.util.List<ServiceConnection> connections=new java.util.ArrayList<>();
    public final java.util.Set<ServiceConnection> active=new java.util.HashSet<>();
    public boolean accept=true; public int unbound,flags; public Intent intent;
    public boolean bindService(Intent intent,ServiceConnection connection,int flags) {
        this.intent=intent;this.flags=flags;connections.add(connection);if(accept)active.add(connection);return accept;
    }
    public void unbindService(ServiceConnection connection) { unbound++;if(!active.remove(connection))throw new IllegalArgumentException(); }
}''',
    'android/app/Service.java': '''package android.app;
public class Service extends android.content.Context {
    public android.os.IBinder onBind(android.content.Intent intent){return null;}
    public boolean onUnbind(android.content.Intent intent){return false;}
    public void onDestroy(){}
}''',
    'com/aure/totk/GameHold.java': '''package com.aure.totk;
public class GameHold {
    public static final String ACTION="hold"; public static int calls;
    public static void settingsActive(android.content.Context context,boolean active){calls++;}
}''',
}

PROBE = r'''package com.aure.totk.setup;
import android.content.*;
import android.os.*;
import com.aure.totk.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.Executor;

public final class GameSettingsBinderProbe {
    static final String A="TOTK_FPS_OUTPUT_HZ=120\nTOTK_FPS_REAL_CAP=30\n";
    static final String B="TOTK_FPS_OUTPUT_HZ=120\nTOTK_FPS_REAL_CAP=60\n";
    static void check(boolean value,String why){if(!value)throw new AssertionError(why);}
    static final class Work implements Executor {
        final ArrayDeque<Runnable> queue=new ArrayDeque<>();
        public void execute(Runnable run){queue.add(run);}
        void one(){queue.remove().run();}
    }
    static final class Menu {
        final Context context=new Context(); final Handler main=new Handler(); final Work work=new Work();
        int updates;
        final RunningGameSettings settings=new RunningGameSettings(context,main,work,()->updates++);
        ServiceConnection connect(IBinder binder) {
            settings.update(true); check(settings.pending(),"bind did not become pending");
            ServiceConnection connection=context.connections.get(context.connections.size()-1);
            connection.onServiceConnected(new ComponentName(),binder); return connection;
        }
        void finish(){work.one();main.advance(0);}
    }
    static Binder service() {
        GameControlService service=new GameControlService();
        return (Binder)service.onBind(new Intent(service,GameControlService.class).setAction(GameSettingsProtocol.ACTION));
    }
    static void start(File dir) throws Exception {
        Files.writeString(new File(dir,"settings.env").toPath(),A);
        GameSettings.started(dir,GameSettings.capture(dir,(int)ProcessHandle.current().pid()));
    }
    static void denied(Throwing action,String why) throws Exception {
        try { action.run(); } catch(SecurityException | IllegalArgumentException expected){return;}
        throw new AssertionError(why);
    }
    interface Throwing{void run() throws Exception;}
    public static void main(String[] args) throws Exception {
        File dir=new File(args[1]);dir.mkdirs();
        GameSettingsHostProc.prepare(dir);
        if(!args[0].equals("empty"))start(dir);
        Binder game=service();
        switch(args[0]) {
            case "empty": {
                File state=new File(dir,"state");state.mkdirs();
                Files.writeString(new File(state,"game-settings").toPath(),"totk-game-settings-v1\n42\n0\n"+A);
                check(GameSettingsProtocol.query(game)==null,"empty service restored disk snapshot");
                Menu menu=new Menu();menu.connect(game);menu.finish();
                check(!menu.settings.pending() && menu.settings.matchReason(A).equals("session-unknown"),"unknown session looked resumable");
                check(GameHold.calls==0,"settings query enabled game-hold lifecycle");
                break;
            }
            case "authentication": {
                GameSettings.Session live=GameSettingsProtocol.query(game);
                check(live.matches(A)&&!live.matches(B)&&live.pid==(int)ProcessHandle.current().pid(),"session payload mismatch");
                Files.writeString(new File(dir,"settings.env").toPath(),B);
                check(GameSettingsProtocol.query(game).id.equals(live.id)&&GameSettingsProtocol.query(game).matches(A),"later file edit replaced live session");
                Binder.callingUid=200;
                denied(()->GameSettingsProtocol.query(game),"foreign UID read session");
                Binder.callingUid=100;
                Parcel wrong=Parcel.obtain();wrong.writeInterfaceToken("other.interface");
                denied(()->game.transact(IBinder.FIRST_CALL_TRANSACTION,wrong,Parcel.obtain(),0),"wrong interface accepted");
                Parcel huge=Parcel.obtain();huge.writeInterfaceToken("x".repeat(1100));
                denied(()->game.transact(IBinder.FIRST_CALL_TRANSACTION,huge,Parcel.obtain(),0),"unbounded request accepted");
                check(GameSettingsProtocol.query(new Binder())==null,"legacy binder authenticated settings");
                Binder bad=new Binder(){@Override protected boolean onTransact(int c,Parcel d,Parcel r,int f){r.writeNoException();r.writeInt(1);r.writeInt(42);r.writeString("bad");r.writeString("0".repeat(64));return true;}};
                denied(()->GameSettingsProtocol.query(bad),"malformed live identity accepted");
                Binder oversized=new Binder(){@Override protected boolean onTransact(int c,Parcel d,Parcel r,int f){r.writeString("x".repeat(1100));return true;}};
                denied(()->GameSettingsProtocol.query(oversized),"unbounded response accepted");
                break;
            }
            case "matching": {
                Menu menu=new Menu();menu.connect(game);
                check(menu.settings.matchReason(A).equals("query-pending"),"pending query guessed a match");
                check(menu.context.flags==Context.BIND_AUTO_CREATE && GameSettingsProtocol.ACTION.equals(menu.context.intent.action),"query altered opt-in hold flags");
                menu.finish();
                check(menu.updates==1&&!menu.settings.pending()&&menu.settings.matchReason(A).equals("match"),"asynchronous reply did not refresh match");
                check(menu.settings.matchReason(B).equals("environment-mismatch")&&menu.settings.matchReason(A).equals("match"),"edit/revert did not compare effective environment");
                menu.settings.update(true);check(menu.context.connections.size()==1,"stable session re-bound unnecessarily");
                menu.settings.dispose();check(menu.context.active.isEmpty(),"dispose leaked connection");
                break;
            }
            case "death": {
                Menu menu=new Menu();menu.connect(game);menu.finish();game.kill();
                check(!menu.settings.matchReason(A).equals("match"),"dead binder stayed resumable before death callback");
                menu.main.advance(0);check(menu.context.active.isEmpty(),"death leaked binding");
                menu.settings.update(false);menu.connect(service());menu.finish();
                check(menu.settings.matchReason(A).equals("match"),"new live connection did not replace dead session");
                break;
            }
            case "disconnect": {
                for(int kind=0;kind<3;kind++) {
                    Menu menu=new Menu();ServiceConnection connection=menu.connect(service());
                    if(kind==0)connection.onServiceDisconnected(new ComponentName());
                    if(kind==1)connection.onBindingDied(new ComponentName());
                    if(kind==2)connection.onNullBinding(new ComponentName());
                    menu.finish();
                    check(!menu.settings.pending()&&!menu.settings.matchReason(A).equals("match"),"late reply survived disconnect "+kind);
                    check(menu.context.active.isEmpty(),"disconnect leaked binding");
                }
                break;
            }
            case "stop-reconnect": {
                Menu menu=new Menu();ServiceConnection old=menu.connect(game);
                menu.settings.stop();ServiceConnection current=menu.connect(service());
                menu.finish();check(menu.settings.pending(),"old worker reply finished new connection");
                old.onServiceDisconnected(new ComponentName());
                check(menu.settings.pending(),"old disconnect cancelled new connection");
                menu.finish();check(menu.settings.matchReason(A).equals("match"),"new connection lost valid reply");
                menu.settings.update(false);
                check(!menu.settings.matchReason(A).equals("match")&&menu.context.active.isEmpty(),"game lock clearing retained session");
                current.onServiceConnected(new ComponentName(),game);
                check(!menu.settings.matchReason(A).equals("match"),"late connected callback resurrected stopped session");
                break;
            }
            case "new-binder": {
                Menu menu=new Menu();ServiceConnection connection=menu.connect(game);
                connection.onServiceConnected(new ComponentName(),new Binder());
                menu.finish();check(menu.settings.pending(),"old binder's reply authenticated replacement");
                menu.finish();check(menu.settings.matchReason(A).equals("session-unknown"),"new legacy binder reused old settings");
                break;
            }
            case "timeout": {
                for(boolean connected:new boolean[]{false,true}) {
                    Menu menu=new Menu();ServiceConnection old;
                    if(connected)old=menu.connect(game);
                    else {menu.settings.update(true);old=menu.context.connections.get(0);}
                    menu.main.advance(2000);
                    check(!menu.settings.pending()&&menu.settings.matchReason(A).equals("query-timeout"),"query did not time out");
                    check(menu.context.active.isEmpty(),"timeout leaked binding");
                    if(connected)menu.finish();else old.onServiceConnected(new ComponentName(),game);
                    check(!menu.settings.matchReason(A).equals("match"),"late timeout result authenticated session");
                    menu.settings.update(true);check(menu.context.connections.size()==1,"timeout retry loop not bounded");
                    menu.settings.stop();menu.connect(service());menu.finish();
                    check(menu.settings.matchReason(A).equals("match"),"later menu visit did not retry query");
                }
                Menu refused=new Menu();refused.context.accept=false;refused.settings.update(true);
                check(!refused.settings.pending()&&refused.settings.matchReason(A).equals("bind-refused"),"refused bind stayed pending");
                break;
            }
            default:throw new AssertionError("unknown mode");
        }
        System.out.println("passed "+args[0]);
    }
}
'''


class GameSettingsBinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.java, javac = shutil.which('java'), shutil.which('javac')
        if not cls.java or not javac:
            raise unittest.SkipTest('host JDK required')
        scratch = Path(os.environ.get('TOTK_SETUP_WORK', ROOT / '.scratch/setup-tests')).resolve() / 'game-settings-binder'
        scratch.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(prefix='binder-', dir=scratch)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        sources = []
        for name, text in STUBS.items():
            path = cls.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            sources.append(path)
        probe = cls.work / 'GameSettingsBinderProbe.java'
        probe.write_text(PROBE)
        cls.classes = cls.work / 'classes'
        cls.command([javac, '--release', '17', '-d', cls.classes, *sources, probe,
                     *game_settings_sources(JAVA, cls.work), JAVA / 'GameSettingsProtocol.java', JAVA / 'GameControlService.java',
                     JAVA / 'setup/RunningGameSettings.java'])

    @staticmethod
    def command(args):
        result = subprocess.run(list(map(str, args)), text=True, capture_output=True, timeout=30)
        if result.returncode:
            raise AssertionError(f'{args}\n{result.stdout}\n{result.stderr}')
        return result

    def probe(self, mode):
        case = tempfile.mkdtemp(prefix='case-', dir=self.work)
        result = self.command([self.java, '-cp', self.classes, 'com.aure.totk.setup.GameSettingsBinderProbe', mode, case])
        self.assertIn('passed ' + mode, result.stdout)

    def test_empty_service_cannot_authenticate_a_stale_disk_snapshot(self):
        self.probe('empty')

    def test_same_uid_interface_authentication_and_bounded_message_contract(self):
        self.probe('authentication')

    def test_async_match_supports_changes_and_reverts_with_one_live_connection(self):
        self.probe('matching')

    def test_binder_death_immediately_invalidates_matching_and_allows_next_visit(self):
        self.probe('death')

    def test_disconnect_binding_death_and_null_binding_reject_queued_replies(self):
        self.probe('disconnect')

    def test_stop_game_exit_and_reconnect_reject_old_replies_and_callbacks(self):
        self.probe('stop-reconnect')

    def test_new_binder_never_reuses_previous_connection_snapshot(self):
        self.probe('new-binder')

    def test_bind_and_query_timeouts_are_bounded_and_late_replies_are_ignored(self):
        self.probe('timeout')
