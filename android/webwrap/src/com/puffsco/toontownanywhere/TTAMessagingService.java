package com.puffsco.toontownanywhere;

import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;
import java.util.Map;

/** Receives the server's event messages while the app is closed and shows them as notifications. */
public class TTAMessagingService extends FirebaseMessagingService {
    @Override
    public void onMessageReceived(RemoteMessage m) {
        Map<String, String> d = m.getData();
        String title = d.get("title"), body = d.get("body");
        if (title == null && body == null) return;
        TTAPush.show(this, title == null ? "Toontown: Anywhere" : title, body == null ? "" : body);
    }

    @Override
    public void onNewToken(String token) {
        TTAPush.tokenChanged(this, token);       // the old token stops working: tell the server the new one, if the player has notifications on
    }
}
