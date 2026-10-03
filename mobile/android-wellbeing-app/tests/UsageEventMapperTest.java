import com.jarvis.wellbeing.WellbeingSync;

import java.util.ArrayList;
import java.util.List;

public final class UsageEventMapperTest {
    public static void main(String[] args) {
        List<WellbeingSync.UsageEvent> events = new ArrayList<WellbeingSync.UsageEvent>();
        events.add(new WellbeingSync.UsageEvent("com.example.reader", WellbeingSync.UsageEvent.TYPE_FOREGROUND, 1719424800000L));
        events.add(new WellbeingSync.UsageEvent("android", WellbeingSync.UsageEvent.TYPE_FOREGROUND, 1719424860000L));
        events.add(new WellbeingSync.UsageEvent("com.example.reader", WellbeingSync.UsageEvent.TYPE_BACKGROUND, 1719424920000L));

        String actual = WellbeingSync.UsageEventMapper.toWellbeingPayload(events);
        String expected = "{\"platform\":\"android\",\"events\":[{\"event_type\":\"app_focused\",\"app_package\":\"com.example.reader\",\"occurred_at\":\"2024-06-26T18:00:00Z\"},{\"event_type\":\"app_blurred\",\"app_package\":\"com.example.reader\",\"occurred_at\":\"2024-06-26T18:02:00Z\"}]}";

        if (!expected.equals(actual)) {
            throw new AssertionError("Unexpected payload: " + actual);
        }
    }
}
