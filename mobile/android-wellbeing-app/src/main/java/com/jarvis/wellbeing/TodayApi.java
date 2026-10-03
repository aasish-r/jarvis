// TODO(#135): port to Kotlin; delete this Java source.
package com.jarvis.wellbeing;

import android.content.SharedPreferences;
import android.text.TextUtils;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

import org.json.JSONObject;

final class TodayApi {
    private TodayApi() {}

    static final class HttpStatusException extends IOException {
        final int statusCode;

        HttpStatusException(int statusCode, String response) {
            super("HTTP " + statusCode + ": " + response);
            this.statusCode = statusCode;
        }
    }

    static String getToday(SharedPreferences prefs) throws IOException {
        return request(prefs, "GET", "/api/planner/device/today", null);
    }

    static String snooze(SharedPreferences prefs, String slotId) throws IOException {
        return request(prefs, "POST", "/api/planner/device/slots/" + slotId + "/snooze", "{}");
    }

    static String cancel(SharedPreferences prefs, String slotId) throws IOException {
        return request(prefs, "POST", "/api/planner/device/slots/" + slotId + "/cancel", "{}");
    }

    static String feedback(SharedPreferences prefs, String slotId, String body) throws IOException {
        return request(prefs, "POST", "/api/planner/device/slots/" + slotId + "/feedback", body);
    }

    static void enrollFcm(SharedPreferences prefs, String token) throws Exception {
        JSONObject body = new JSONObject();
        body.put("kind", "fcm");
        body.put("token", token);
        body.put("platform", "android");
        request(prefs, "POST", "/api/notifications/device/enroll", body.toString());
    }

    private static String request(SharedPreferences prefs, String method, String path, String body) throws IOException {
        String serverUrl = prefs.getString("server_url", "https://jarvis-assist.help");
        String token = prefs.getString("device_token", "");
        if (TextUtils.isEmpty(token)) {
            throw new IOException("Pair the device first");
        }
        HttpURLConnection connection = (HttpURLConnection) new URL(serverUrl + path).openConnection();
        connection.setConnectTimeout(30000);
        connection.setReadTimeout(30000);
        connection.setRequestMethod(method);
        connection.setRequestProperty("Authorization", "Bearer " + token);
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        if (body != null) {
            connection.setDoOutput(true);
            BufferedWriter writer = new BufferedWriter(new OutputStreamWriter(connection.getOutputStream(), StandardCharsets.UTF_8));
            try {
                writer.write(body);
            } finally {
                writer.close();
            }
        }
        int code = connection.getResponseCode();
        String response = readBody(code >= 400 ? connection.getErrorStream() : connection.getInputStream());
        connection.disconnect();
        if (code >= 400) {
            throw new HttpStatusException(code, response);
        }
        return response;
    }

    private static String readBody(InputStream stream) throws IOException {
        if (stream == null) return "";
        BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8));
        try {
            StringBuilder out = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) out.append(line);
            return out.toString();
        } finally {
            reader.close();
        }
    }
}
