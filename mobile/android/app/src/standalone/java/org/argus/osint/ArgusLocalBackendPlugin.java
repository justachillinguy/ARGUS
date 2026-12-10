package org.argus.osint;

import android.content.Context;
import android.util.Log;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** A single app-process backend survives Activity recreation, not app force-stop. */
@CapacitorPlugin(name = "ArgusLocalBackend")
public final class ArgusLocalBackendPlugin extends Plugin {
    private static final ExecutorService WORKER = Executors.newSingleThreadExecutor();

    @PluginMethod
    public void start(PluginCall call) {
        startOrRestart(call, false);
    }

    /** Explicit recovery only. Backend and persisted sessions share the original workspace. */
    @PluginMethod
    public void restart(PluginCall call) {
        startOrRestart(call, true);
    }

    private void startOrRestart(PluginCall call, boolean restart) {
        final Context context = getContext().getApplicationContext();
        WORKER.execute(() -> {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
                File workspace = new File(context.getFilesDir(), "argus-workspace");
                PyObject backend = Python.getInstance().getModule("android_entry");
                // Stop must succeed before starting another writer of the same workspace.
                if (restart) backend.callAttr("stop");
                String result = backend.callAttr("start", workspace.getAbsolutePath()).toString();
                call.resolve(new JSObject(result));
            } catch (Exception | LinkageError error) {
                Log.e("ArgusLocalBackend", (restart ? "Restart" : "Startup") + " failed: " +
                    error.getClass().getSimpleName());
                call.reject(
                    restart
                        ? "The local workspace could not restart. Close and reopen ARGUS before trying again."
                        : "The local workspace could not start. Retry or choose Connected server.",
                    restart ? "LOCAL_BACKEND_RESTART" : "LOCAL_BACKEND_STARTUP"
                );
            }
        });
    }
}
