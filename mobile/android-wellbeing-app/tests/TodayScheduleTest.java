import com.jarvis.wellbeing.TodaySchedule;

import java.util.ArrayList;
import java.util.List;
import java.time.ZoneId;

public final class TodayScheduleTest {
    public static void main(String[] args) {
        List<TodaySchedule.Slot> slots = new ArrayList<TodaySchedule.Slot>();
        slots.add(new TodaySchedule.Slot("past", "09:00", "09:30", "Review", "focus", "planned"));
        slots.add(new TodaySchedule.Slot("now", "10:00", "10:30", "Write", "focus", "planned"));
        slots.add(new TodaySchedule.Slot("later", "11:00", "11:30", "Walk", "personal", "planned"));
        slots.add(new TodaySchedule.Slot("cancelled", "12:00", "12:30", "Old", "focus", "cancelled"));

        List<TodaySchedule.Slot> visible = TodaySchedule.visibleSlots(slots, "10:15");

        assertEquals(4, visible.size());
        assertTrue(!visible.get(0).actionable);
        assertTrue(visible.get(1).actionable);
        assertTrue(visible.get(2).actionable);
        assertTrue(!visible.get(3).actionable);

        assertEquals("15:30", TodaySchedule.formatLocalTime("2026-08-29T10:00:00Z", ZoneId.of("Asia/Kolkata")));
        assertEquals("06:00", TodaySchedule.formatLocalTime("2026-08-29T10:00:00+00:00", ZoneId.of("America/New_York")));
    }

    private static void assertEquals(int expected, int actual) {
        if (expected != actual) {
            throw new AssertionError("Expected " + expected + " but was " + actual);
        }
    }

    private static void assertEquals(String expected, String actual) {
        if (!expected.equals(actual)) {
            throw new AssertionError("Expected '" + expected + "' but was '" + actual + "'");
        }
    }

    private static void assertTrue(boolean value) {
        if (!value) {
            throw new AssertionError("Expected true");
        }
    }
}
