package com.puffsco.toontownanywhere;

import android.app.Application;

/** Starts Firebase (when this build has its keys) before anything else, so a message that wakes the app finds it ready. */
public class TTAApp extends Application {
    @Override
    public void onCreate() {
        super.onCreate();
        TTAPush.init(this);
    }
}
