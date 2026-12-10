package org.argus.osint;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(ArgusSecureStoragePlugin.class);
        super.onCreate(savedInstanceState);
    }
}
