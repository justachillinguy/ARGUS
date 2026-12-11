package org.argus.osint;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkInfo;
import android.net.NetworkRequest;
import android.os.Build;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** Observes the device's default network independently of the ARGUS backend. */
@CapacitorPlugin(name = "ArgusNetwork")
public final class ArgusNetworkPlugin extends Plugin {
    private ConnectivityManager manager;
    private ConnectivityManager.NetworkCallback callback;
    private String lastStatus;
    private boolean destroyed;

    @Override
    public void load() {
        manager = (ConnectivityManager) getContext().getApplicationContext()
            .getSystemService(Context.CONNECTIVITY_SERVICE);
    }

    static String classify(boolean connected, boolean capabilitiesKnown,
                           boolean internet, boolean validated) {
        if (!connected) return "offline";
        if (!capabilitiesKnown) return "checking";
        return internet && validated ? "online" : "limited";
    }

    @SuppressWarnings("deprecation") // API 22 is supported only by the connected edition.
    private String readStatus() {
        if (manager == null) return "checking";
        try {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
                NetworkInfo active = manager.getActiveNetworkInfo();
                // Android 5 does not expose private validation of Internet reachability.
                return active != null && active.isConnected() ? "limited" : "offline";
            }
            Network active = manager.getActiveNetwork();
            NetworkCapabilities capabilities = active == null ? null : manager.getNetworkCapabilities(active);
            return classify(active != null, capabilities != null,
                capabilities != null && capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET),
                capabilities != null && capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED));
        } catch (SecurityException unavailable) {
            return "checking";
        }
    }

    private JSObject statusPayload(String status) {
        JSObject payload = new JSObject();
        payload.put("status", status);
        return payload;
    }

    private void updateStatus() {
        if (destroyed) return;
        String status = readStatus();
        if (status.equals(lastStatus)) return;
        lastStatus = status;
        notifyListeners("networkStatusChanged", statusPayload(status));
    }

    private void observeDefaultNetwork() {
        if (manager == null || callback != null || destroyed) return;
        callback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(Network network) {
                getBridge().execute(ArgusNetworkPlugin.this::updateStatus);
            }

            @Override
            public void onLost(Network network) {
                getBridge().execute(ArgusNetworkPlugin.this::updateStatus);
            }

            @Override
            public void onCapabilitiesChanged(Network network, NetworkCapabilities capabilities) {
                getBridge().execute(ArgusNetworkPlugin.this::updateStatus);
            }
        };
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                manager.registerDefaultNetworkCallback(callback);
            } else {
                // Older Android cannot observe the default network directly.
                // Treat any Internet-capable network change as a signal to re-read the default.
                NetworkRequest request = new NetworkRequest.Builder()
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build();
                manager.registerNetworkCallback(request, callback);
            }
        } catch (RuntimeException unavailable) {
            // Callback quota or permission errors need not break snapshot/resume detection.
            callback = null;
        }
    }

    @PluginMethod
    public void getStatus(PluginCall call) {
        observeDefaultNetwork();
        call.resolve(statusPayload(readStatus()));
    }

    private static final String TERMUX_PACKAGE = "com.termux";

    private Intent termuxLaunchIntent() {
        return getContext().getPackageManager().getLaunchIntentForPackage(TERMUX_PACKAGE);
    }

    @PluginMethod
    public void getTermuxStatus(PluginCall call) {
        JSObject result = new JSObject();
        result.put("installed", termuxLaunchIntent() != null);
        call.resolve(result);
    }

    /** Opens the public launcher or store listing only. Never executes terminal commands. */
    @PluginMethod
    public void openTermuxOrStore(PluginCall call) {
        Intent launch = termuxLaunchIntent();
        if (launch != null && openIntent(launch)) {
            call.resolve();
            return;
        }
        Intent market = new Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=" + TERMUX_PACKAGE));
        market.setPackage("com.android.vending");
        if (openIntent(market) || openIntent(new Intent(Intent.ACTION_VIEW,
                Uri.parse("https://play.google.com/store/apps/details?id=" + TERMUX_PACKAGE)))) {
            call.resolve();
        } else {
            call.reject("No app can open the Termux listing");
        }
    }

    private boolean openIntent(Intent intent) {
        try {
            getActivity().startActivity(intent);
            return true;
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    @Override
    protected void handleOnResume() {
        getBridge().execute(() -> {
            if (destroyed) return;
            observeDefaultNetwork();
            updateStatus();
            notifyListeners("appResumed", new JSObject());
        });
    }

    @Override
    protected void handleOnDestroy() {
        getBridge().execute(() -> {
            destroyed = true;
            if (manager != null && callback != null) {
                try {
                    manager.unregisterNetworkCallback(callback);
                } catch (IllegalArgumentException alreadyUnregistered) {
                    // Android may already have removed this callback.
                }
                callback = null;
            }
        });
    }
}
