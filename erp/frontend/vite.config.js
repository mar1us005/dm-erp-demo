import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/static/",
  // Scanerele de depozit au un Chrome vechi: codul se scrie pe intelesul lui (functiile lipsa sunt in lib/oldBrowsers.js).
  build: {
    target: ["chrome64", "safari12"], cssTarget: ["chrome64", "safari12"],
    // Bibliotecile se schimba rar: stau in bucata lor, pe care browserul o tine minte de la o versiune la alta.
    rollupOptions: { output: { manualChunks: { react: ["react", "react-dom"], icons: ["lucide-react"] } } },
  },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
