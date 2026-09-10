import com.jarvis.wellbeing.NotificationAction;

import java.util.HashMap;
import java.util.Map;

public final class NotificationActionTest {
    public static void main(String[] args) {
        Map<String, String> slot = new HashMap<String, String>();
        slot.put("kind", "slot_start");
        slot.put("slot_id", "slot-123");
        slot.put("title", "Writing starts soon");
        slot.put("body", "Draft the brief");
        assertEquals(NotificationAction.Type.SLOT, NotificationAction.from(slot).type);
        assertEquals("slot-123", NotificationAction.from(slot).slotId);
        assertEquals("Writing starts soon", NotificationAction.from(slot).title);
        assertEquals("Draft the brief", NotificationAction.from(slot).body);
        assertTrue(NotificationAction.from(slot).hasActions());

        Map<String, String> anotherSlot = new HashMap<String, String>();
        anotherSlot.put("kind", "slot_start");
        anotherSlot.put("slot_id", "slot-456");
        NotificationAction first = NotificationAction.from(slot);
        NotificationAction second = NotificationAction.from(anotherSlot);
        assertTrue(first.notificationId() != second.notificationId());
        assertTrue(first.requestCode("snooze") != first.requestCode("cancel"));

        Map<String, String> checkin = new HashMap<String, String>();
        checkin.put("kind", "focus_checkin");
        checkin.put("slot_id", "focus-123");
        assertEquals(NotificationAction.Type.FOCUS_CHECKIN, NotificationAction.from(checkin).type);
        assertTrue(!NotificationAction.from(checkin).hasActions());

        Map<String, String> taskReminder = new HashMap<String, String>();
        taskReminder.put("kind", "task_reminder");
        taskReminder.put("slot_id", "task-123");
        taskReminder.put("title", "Task starts soon");
        taskReminder.put("body", "Start the report");
        NotificationAction reminder = NotificationAction.from(taskReminder);
        assertEquals(NotificationAction.Type.GENERIC, reminder.type);
        assertEquals("task_reminder", reminder.kind);
        assertEquals("task-123", reminder.slotId);
        assertEquals("Task starts soon", reminder.title);
        assertEquals("Start the report", reminder.body);
        assertTrue(!reminder.hasActions());

        Map<String, String> taskDue = new HashMap<String, String>();
        taskDue.put("kind", "task_due");
        taskDue.put("slot_id", "task-456");
        taskDue.put("title", "Task due today");
        taskDue.put("body", "Finish the report");
        NotificationAction due = NotificationAction.from(taskDue);
        assertEquals(NotificationAction.Type.GENERIC, due.type);
        assertEquals("task_due", due.kind);
        assertEquals("task-456", due.slotId);
        assertEquals("Task due today", due.title);
        assertEquals("Finish the report", due.body);
        assertTrue(!due.hasActions());
    }

    private static void assertEquals(Object expected, Object actual) {
        if (!expected.equals(actual)) {
            throw new AssertionError("Expected " + expected + " but was " + actual);
        }
    }

    private static void assertTrue(boolean value) {
        if (!value) {
            throw new AssertionError("Expected true");
        }
    }
}
