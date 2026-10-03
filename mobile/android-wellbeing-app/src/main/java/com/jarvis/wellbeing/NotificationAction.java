// TODO(#135): port to Kotlin; delete this Java source.
package com.jarvis.wellbeing;

import java.util.Map;

/** Maps the backend's FCM data contract to native destinations. */
public final class NotificationAction {
    public enum Type { SLOT, FOCUS_CHECKIN, GENERIC }

    public final Type type;
    public final String kind;
    public final String slotId;
    public final String title;
    public final String body;

    private NotificationAction(Type type, String kind, String slotId, String title, String body) {
        this.type = type;
        this.kind = kind;
        this.slotId = slotId;
        this.title = title;
        this.body = body;
    }

    public static NotificationAction from(Map<String, String> data) {
        String kind = data.get("kind");
        String slotId = data.get("slot_id");
        String title = data.get("title");
        String body = data.get("body");
        if ("focus_checkin".equals(kind)) {
            return new NotificationAction(Type.FOCUS_CHECKIN, kind, slotId, title, body);
        }
        if (("slot_lead".equals(kind) || "slot_start".equals(kind)) && slotId != null) {
            return new NotificationAction(Type.SLOT, kind, slotId, title, body);
        }
        return new NotificationAction(Type.GENERIC, kind, slotId, title, body);
    }

    public boolean hasActions() {
        return type == Type.SLOT && slotId != null && !slotId.isEmpty();
    }

    public String notificationTag() {
        return (kind == null ? "generic" : kind) + ":" + (slotId == null ? "" : slotId);
    }

    public int notificationId() {
        return notificationTag().hashCode();
    }

    public int requestCode(String action) {
        return (notificationTag() + ":" + action).hashCode();
    }
}
