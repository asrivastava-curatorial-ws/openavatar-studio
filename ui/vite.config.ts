import preact from "@preact/preset-vite";
import { cpSync, existsSync, mkdirSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";

/** The face finder for photo avatars is a ready-made WebAssembly program; it is copied, never fetched from the internet. */
function faceFinder(): Plugin {
  const from = resolve(__dirname, "node_modules/@mediapipe/face_mesh");
  const files = ["face_mesh.js", "face_mesh.binarypb", "face_mesh_solution_packed_assets.data", "face_mesh_solution_packed_assets_loader.js",
    "face_mesh_solution_simd_wasm_bin.js", "face_mesh_solution_simd_wasm_bin.wasm", "face_mesh_solution_wasm_bin.js", "face_mesh_solution_wasm_bin.wasm"];
  const copy = (to: string) => { mkdirSync(to, { recursive: true }); for (const f of files) if (existsSync(resolve(from, f))) cpSync(resolve(from, f), resolve(to, f)); };
  return { name: "face-finder", closeBundle() { copy(resolve(__dirname, "dist/face")); rmSync(resolve(__dirname, "dist/dev"), { recursive: true, force: true }); }, configureServer() { copy(resolve(__dirname, "public/face")); } };
}

export default defineConfig({
  plugins: [preact(), faceFinder()],
  base: "/",
  resolve: { dedupe: ["three"] }, // two copies of three.js in one page break textures
  build: {
    target: "es2022", assetsDir: "static", assetsInlineLimit: 0, chunkSizeWarningLimit: 2500, sourcemap: false,
    rollupOptions: { input: { studio: resolve(__dirname, "studio.html"), stage: resolve(__dirname, "stage.html") } },
  },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8765", "/avatars": "http://127.0.0.1:8765", "/ws": { target: "ws://127.0.0.1:8765", ws: true } } },
});
