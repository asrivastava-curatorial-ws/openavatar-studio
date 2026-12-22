import preact from "@preact/preset-vite";
import { rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import { copyFaceFinder } from "./face-finder";

/** The face finder for photo avatars is copied into the app, never fetched from the internet. */
function faceFinder(): Plugin {
  return { name: "face-finder", closeBundle() { copyFaceFinder(resolve(import.meta.dirname, "dist/face")); rmSync(resolve(import.meta.dirname, "dist/dev"), { recursive: true, force: true }); }, configureServer() { copyFaceFinder(resolve(import.meta.dirname, "public/face")); } };
}

export default defineConfig({
  plugins: [preact(), faceFinder()],
  base: "/",
  resolve: { dedupe: ["three"] }, // two copies of three.js in one page break textures
  build: {
    target: "es2022", assetsDir: "static", assetsInlineLimit: 0, chunkSizeWarningLimit: 2500, sourcemap: false,
    rollupOptions: { input: { studio: resolve(import.meta.dirname, "studio.html"), stage: resolve(import.meta.dirname, "stage.html") } },
  },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8765", "/avatars": "http://127.0.0.1:8765", "/ws": { target: "ws://127.0.0.1:8765", ws: true } } },
});
