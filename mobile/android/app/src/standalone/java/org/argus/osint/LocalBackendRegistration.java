package org.argus.osint;

import com.getcapacitor.BridgeActivity;

final class LocalBackendRegistration {
    private LocalBackendRegistration() {}

    static void register(BridgeActivity activity) {
        activity.registerPlugin(ArgusLocalBackendPlugin.class);
    }
}
