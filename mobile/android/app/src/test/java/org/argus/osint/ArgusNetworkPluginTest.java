package org.argus.osint;

import static org.junit.Assert.assertEquals;
import org.junit.Test;

public final class ArgusNetworkPluginTest {
    @Test
    public void disconnectedIsOffline() {
        assertEquals("offline", ArgusNetworkPlugin.classify(false, false, false, false));
    }

    @Test
    public void defaultNetworkWithoutCapabilitySnapshotIsChecking() {
        assertEquals("checking", ArgusNetworkPlugin.classify(true, false, false, false));
    }

    @Test
    public void captivePortalOrPrivateNetworkIsLimited() {
        assertEquals("limited", ArgusNetworkPlugin.classify(true, true, true, false));
        assertEquals("limited", ArgusNetworkPlugin.classify(true, true, false, false));
    }

    @Test
    public void validatedInternetNetworkIsOnline() {
        assertEquals("online", ArgusNetworkPlugin.classify(true, true, true, true));
    }
}
