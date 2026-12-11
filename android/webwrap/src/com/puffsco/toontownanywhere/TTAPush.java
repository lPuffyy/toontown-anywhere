package com.puffsco.toontownanywhere;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import com.google.android.gms.tasks.OnCompleteListener;
import com.google.android.gms.tasks.Task;
import com.google.firebase.FirebaseApp;
import com.google.firebase.FirebaseOptions;
import com.google.firebase.messaging.FirebaseMessaging;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Event notifications for the Android app. A WebView has no Web Push, so the app asks Firebase Cloud Messaging for a token, tells the
 * game server (POST /push/fcm) which kinds of message the player wants, and shows what the server sends as ordinary notifications.
 * A build without the Firebase keys (BuildConfig.FCM_*) leaves all of this off and the page says so.
 */
public final class TTAPush {
    private TTAPush() { }

    static final String CHANNEL = "tta_events";
    private static final String PREFS = "tta_push";

    interface Done { void done(boolean ok, String message); }

    static boolean configured() {
        return !BuildConfig.FCM_APP_ID.isEmpty() && !BuildConfig.FCM_API_KEY.isEmpty() && !BuildConfig.FCM_PROJECT_ID.isEmpty() && !BuildConfig.FCM_SENDER_ID.isEmpty();
    }

    static void init(Context c) {
        if (!configured()) return;
        try {
            if (FirebaseApp.getApps(c).isEmpty()) {
                FirebaseApp.initializeApp(c, new FirebaseOptions.Builder().setApplicationId(BuildConfig.FCM_APP_ID).setApiKey(BuildConfig.FCM_API_KEY)
                    .setProjectId(BuildConfig.FCM_PROJECT_ID).setGcmSenderId(BuildConfig.FCM_SENDER_ID).build());
            }
        } catch (Throwable t) { }
    }

    static SharedPreferences prefs(Context c) { return c.getSharedPreferences(PREFS, Context.MODE_PRIVATE); }

    static boolean isOn(Context c) { return prefs(c).getBoolean("on", false); }

    static String topics(Context c) { return prefs(c).getString("topics", "[\"invasions\",\"bingo\",\"beans\",\"events\",\"players\"]"); }

    /** the server the page was loaded from, e.g. https://toontown.puffsco.com */
    private static String origin(Context c) {
        String u = c.getString(R.string.page_url);
        int i = u.indexOf("/", 8);
        return i > 0 ? u.substring(0, i) : u;
    }

    static boolean notificationsAllowed(Context c) {
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        return nm != null && nm.areNotificationsEnabled();
    }

    static void ensureChannel(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null && nm.getNotificationChannel(CHANNEL) == null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Toontown events", NotificationManager.IMPORTANCE_DEFAULT);
            ch.setDescription("Cog invasions, bingo nights and other things happening in Toontown");
            nm.createNotificationChannel(ch);
        }
    }

    static void show(Context c, String title, String body) {
        if (!notificationsAllowed(c)) return;
        ensureChannel(c);
        Intent open = new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pi = PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0));
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CHANNEL) : new Notification.Builder(c);
        b.setSmallIcon(R.drawable.ic_stat).setContentTitle(title).setContentText(body).setStyle(new Notification.BigTextStyle().bigText(body))
            .setContentIntent(pi).setAutoCancel(true);
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) nm.notify((int) (System.currentTimeMillis() & 0x7fffffff), b.build());
    }

    /** turn notifications on: get a token, then tell the server which kinds of message to send */
    static void enable(final Context c, final String topicsJson, final Done cb) {
        if (!configured()) { cb.done(false, "This copy of the app was built without notifications."); return; }
        init(c);
        ensureChannel(c);
        prefs(c).edit().putString("topics", topicsJson).apply();
        try {
            FirebaseMessaging.getInstance().getToken().addOnCompleteListener(new OnCompleteListener<String>() {
                @Override
                public void onComplete(Task<String> t) {
                    if (!t.isSuccessful() || t.getResult() == null) { cb.done(false, "Could not reach Google's notification service. Notifications need Google Play services."); return; }
                    final String tok = t.getResult();
                    send(c, "/push/fcm", tok, topicsJson, new Done() {
                        public void done(boolean ok, String msg) {
                            if (ok) prefs(c).edit().putBoolean("on", true).putString("token", tok).apply();
                            cb.done(ok, msg);
                        }
                    });
                }
            });
        } catch (Throwable e) { cb.done(false, "Notifications are not available on this phone."); }
    }

    static void setTopics(final Context c, String topicsJson) {
        prefs(c).edit().putString("topics", topicsJson).apply();
        String tok = prefs(c).getString("token", null);
        if (isOn(c) && tok != null) send(c, "/push/fcm", tok, topicsJson, null);
    }

    static void disable(final Context c) {
        String tok = prefs(c).getString("token", null);
        prefs(c).edit().putBoolean("on", false).remove("token").apply();
        if (tok != null) send(c, "/push/fcm/unsubscribe", tok, null, null);
        try { FirebaseMessaging.getInstance().deleteToken(); } catch (Throwable e) { }
    }

    static void tokenChanged(Context c, String token) {
        if (!isOn(c)) return;
        prefs(c).edit().putString("token", token).apply();
        send(c, "/push/fcm", token, topics(c), null);
    }

    private static void send(final Context c, final String path, final String token, final String topicsJson, final Done cb) {
        new Thread(new Runnable() {
            public void run() {
                boolean ok = false; String msg = "Could not reach the server. Try again later.";
                try {
                    JSONObject j = new JSONObject().put("token", token);
                    if (topicsJson != null) j.put("topics", new JSONArray(topicsJson));
                    HttpURLConnection h = (HttpURLConnection) new URL(origin(c) + path).openConnection();
                    h.setRequestMethod("POST"); h.setConnectTimeout(10000); h.setReadTimeout(10000); h.setDoOutput(true);
                    h.setRequestProperty("Content-Type", "application/json");
                    OutputStream o = h.getOutputStream(); o.write(j.toString().getBytes("UTF-8")); o.close();
                    ok = h.getResponseCode() == 200;
                    if (!ok) msg = h.getResponseCode() == 429 ? "Too many tries. Try again later." : "The server turned notifications down. Try again later.";
                    h.disconnect();
                } catch (Throwable e) { }
                if (cb != null) cb.done(ok, ok ? "" : msg);
            }
        }).start();
    }
}
