import com.jarvis.wellbeing.MainActivity;

public final class MainActivityUiStateTest {
    public static void main(String[] args) {
        assertEquals(
                "Not paired yet. Enter a pairing code.",
                MainActivity.buildStateSummary(false, false)
        );
        assertEquals(
                "Paired. Grant usage access to sync events.",
                MainActivity.buildStateSummary(true, false)
        );
        assertEquals(
                "Paired. Sync is ready.",
                MainActivity.buildStateSummary(true, true)
        );
    }

    private static void assertEquals(String expected, String actual) {
        if (!expected.equals(actual)) {
            throw new AssertionError("Expected '" + expected + "' but was '" + actual + "'");
        }
    }
}
