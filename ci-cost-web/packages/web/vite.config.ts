import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/graphql": "http://localhost:4000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: true,
    // Vitest's default CSS mock stubs out .css imports (including ?raw)
    // with an empty module. styles.test.ts reads styles.css?raw as text,
    // so real CSS processing has to stay on for tests.
    css: true,
  },
});
