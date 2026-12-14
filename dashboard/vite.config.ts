import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const RACER_DEV_URL = "http://localhost:8770";

export default defineConfig({
  base: "./",
  plugins: [react()],
  build: {
    // The racer serves these files over the robot's Wi-Fi; the Astryx-heavy
    // entry chunk is about 1.2 MB minified.
    chunkSizeWarningLimit: 1280,
  },
  server: {
    proxy: {
      "/ws": { target: RACER_DEV_URL, ws: true },
    },
  },
  test: {
    include: ["src/**/*.test.ts"],
  },
});
