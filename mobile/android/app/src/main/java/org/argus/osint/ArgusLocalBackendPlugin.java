package org.argus.osint;

import android.content.Context;
import android.util.Log;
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
        final Context context = getContext().getApplicationContext();
        WORKER.execute(() -> {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
                File workspace = new File(context.getFilesDir(), "argus-workspace");
                String result = Python.getInstance().getModule("android_entry")
                    .callAttr("start", workspace.getAbsolutePath()).toString();
                call.resolve(new JSObject(result));
            } catch (Exception | LinkageError error) {
                Log.e("ArgusLocalBackend", "Embedded backend startup failed: " +
                    error.getClass().getSimpleName());
                call.reject("The local workspace could not start. Retry or choose Connected server.",
                    "LOCAL_BACKEND_STARTUP");
            }
        });
    }
}
