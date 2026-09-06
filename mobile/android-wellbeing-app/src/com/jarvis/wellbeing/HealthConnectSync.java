package com.jarvis.wellbeing;

import java.util.Arrays;
import java.util.List;
import java.util.Set;

public final class HealthConnectSync {
    private HealthConnectSync() {}

    public static List<String> categories() {
        return Arrays.asList("periods", "steps", "workouts", "active calories");
    }

    public static List<String> requestedPermissions() {
        return Arrays.asList(
                "android.permission.health.READ_MENSTRUATION",
                "android.permission.health.READ_STEPS",
                "android.permission.health.READ_EXERCISE",
                "android.permission.health.READ_ACTIVE_CALORIES_BURNED"
        );
    }

    public static boolean shouldScheduleBackgroundSync(
            boolean paired, boolean backgroundFeatureAvailable, boolean backgroundPermissionGranted
    ) {
        return paired && backgroundFeatureAvailable && backgroundPermissionGranted;
    }

    public static boolean hasReadPermissions(Set<String> grantedPermissions) {
        return grantedPermissions.containsAll(requestedPermissions());
    }

    public static String afterUpload(String previousCursor, String uploadedCursor, boolean succeeded) {
        return succeeded ? uploadedCursor : previousCursor;
    }

    public static String payload(
            String cursor, String periodId, String periodStart, String periodEnd,
            String workoutId, String workoutDate, String workoutStart, String workoutEnd,
            String workoutType, String stepDate, int steps, double activeCaloriesBurned
    ) {
        return "{\"cursor\":\"" + escape(cursor) + "\",\"periods\":[{\"source_id\":\"" + escape(periodId)
                + "\",\"start_date\":\"" + escape(periodStart) + "\",\"end_date\":\"" + escape(periodEnd)
                + "\"}],\"workouts\":[{\"source_id\":\"" + escape(workoutId) + "\",\"date\":\"" + escape(workoutDate)
                + "\",\"start_time\":\"" + escape(workoutStart) + "\",\"end_time\":\"" + escape(workoutEnd)
                + "\",\"workout_type\":\"" + escape(workoutType) + "\"}],\"daily_activity\":[{\"date\":\""
                + escape(stepDate) + "\",\"steps\":" + steps + ",\"active_calories_burned\":"
                + activeCaloriesBurned + "}]}";
    }

    private static String escape(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"");
    }
}
