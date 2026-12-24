import preact from "@preact/preset-vite";
import { cpSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import { copyFaceFinder } from "./face-finder";

const here = (p: string) => resolve(import.meta.dirname, p);

/** The face finder and the unpackers for compressed 3D models are copied into the app, never fetched from the internet. */
function helpers(out: string, faces: boolean, models: boolean): Plugin {
  const copy = (to: string) => { if (faces) copyFaceFinder(here(`${to}/face`)); for (const [d, from] of models ? [["draco", "draco/gltf"], ["basis", "basis"]] : []) cpSync(here(`node_modules/three/examples/jsm/libs/${from}`), here(`${to}/decoders/${d}`), { recursive: true, filter: (f) => !f.endsWith(".md") }); };
  return { name: "helpers", closeBundle() { for (const x of ["dev", "face", "decoders"]) rmSync(here(`${out}/${x}`), { recursive: true, force: true }); copy(out); }, configureServer() { copy("public"); } };
}

/** `vite build` makes the Studio, `--mode runner` only what a kiosk needs, `--mode animator` the pages of the Animator. */
export default defineConfig(({ mode }) => {
  const runner = mode === "runner", animator = mode === "animator", out = runner ? "dist-runner" : animator ? "dist-animator" : "dist", pages = runner ? ["stage", "setup"] : animator ? ["animator"] : ["studio", "stage", "setup"];
  return {
    plugins: [preact(), helpers(out, !runner, !animator)],
    base: "/",
    resolve: { dedupe: ["three"] }, // two copies of three.js in one page break textures
    build: {
      outDir: out, target: "es2022", assetsDir: "static", assetsInlineLimit: 0, chunkSizeWarningLimit: 2500, sourcemap: false,
      rollupOptions: { input: Object.fromEntries(pages.map((p) => [p, here(`${p}.html`)])) },
    },
    server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8765", "/avatars": "http://127.0.0.1:8765", "/ws": { target: "ws://127.0.0.1:8765", ws: true } } },
  };
});
