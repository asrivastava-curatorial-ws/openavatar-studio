import preact from "@preact/preset-vite";
import { cpSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import { copyFaceFinder } from "./face-finder";

/** The face finder and the unpackers for compressed 3D models are copied into the app, never fetched from the internet. */
function helpers(): Plugin {
  const here = (p: string) => resolve(import.meta.dirname, p);
  const copy = (to: string) => { copyFaceFinder(here(`${to}/face`)); for (const [d, from] of [["draco", "draco/gltf"], ["basis", "basis"]]) cpSync(here(`node_modules/three/examples/jsm/libs/${from}`), here(`${to}/decoders/${d}`), { recursive: true, filter: (f) => !f.endsWith(".md") }); };
  return { name: "helpers", closeBundle() { copy("dist"); rmSync(here("dist/dev"), { recursive: true, force: true }); }, configureServer() { copy("public"); } };
}

export default defineConfig({
  plugins: [preact(), helpers()],
  base: "/",
  resolve: { dedupe: ["three"] }, // two copies of three.js in one page break textures
  build: {
    target: "es2022", assetsDir: "static", assetsInlineLimit: 0, chunkSizeWarningLimit: 2500, sourcemap: false,
    rollupOptions: { input: { studio: resolve(import.meta.dirname, "studio.html"), stage: resolve(import.meta.dirname, "stage.html"), setup: resolve(import.meta.dirname, "setup.html") } },
  },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8765", "/avatars": "http://127.0.0.1:8765", "/ws": { target: "ws://127.0.0.1:8765", ws: true } } },
});
