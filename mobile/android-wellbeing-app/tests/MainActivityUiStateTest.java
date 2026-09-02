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
        assertEquals("Already saved", MainActivity.feedbackResultMessage(409));
        assertEquals(null, MainActivity.feedbackResultMessage(500));
        assertEquals(5, MainActivity.ratingColumns());
        assertTrue(MainActivity.ratingButtonMinHeightDp() >= 44);
    }

    private static void assertEquals(String expected, String actual) {
        if (expected == null ? actual != null : !expected.equals(actual)) {
            throw new AssertionError("Expected '" + expected + "' but was '" + actual + "'");
        }
    }

    private static void assertEquals(int expected, int actual) {
        if (expected != actual) {
            throw new AssertionError("Expected '" + expected + "' but was '" + actual + "'");
        }
    }

    private static void assertTrue(boolean value) {
        if (!value) {
            throw new AssertionError("Expected true");
        }
    }
}
