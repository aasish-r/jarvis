// TODO(#135): port to Kotlin; delete this Java source.
package com.jarvis.wellbeing;

import java.util.ArrayList;
import java.util.List;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;

/** Small, Android-free Today state so the display rules stay unit-testable. */
public final class TodaySchedule {
    private static final DateTimeFormatter LOCAL_TIME = DateTimeFormatter.ofPattern("HH:mm");

    private TodaySchedule() {}

    public static final class Slot {
        public final String id;
        public final String startsAt;
        public final String endsAt;
        public final String title;
        public final String type;
        public final String status;
        public boolean actionable;

        public Slot(String id, String startsAt, String endsAt, String title, String type, String status) {
            this.id = id;
            this.startsAt = startsAt;
            this.endsAt = endsAt;
            this.title = title;
            this.type = type;
            this.status = status;
        }
    }

    public static List<Slot> visibleSlots(List<Slot> slots, String now) {
        for (Slot slot : slots) {
            slot.actionable = "planned".equals(slot.status) && slot.endsAt.compareTo(now) > 0;
        }
        return new ArrayList<Slot>(slots);
    }

    public static String formatLocalTime(String value, ZoneId zone) {
        return OffsetDateTime.parse(value).atZoneSameInstant(zone).format(LOCAL_TIME);
    }
}
