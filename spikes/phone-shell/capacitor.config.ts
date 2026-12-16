import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "com.jarvis.spike.phoneshell",
  appName: "Jarvis T13",
  webDir: "app/dist",
  android: { path: "android", webContentsDebuggingEnabled: true },
};

export default config;
