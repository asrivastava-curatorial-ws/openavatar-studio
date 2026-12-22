/** Workbench for avatar drivers, without the engine:  /dev.html?kind=robot&framing=upper&layout=screen  (not part of the release) */
import type { Look, StageSettings } from "./common/protocol";
import { Show } from "./stage/show";
import { findFace } from "./studio/face";

import * as photo from "./avatars/photo";

const q = new URLSearchParams(location.search), get = (k: string, d: string) => q.get(k) ?? d;
const look: Look = { kind: get("kind", "3d") as Look["kind"], model: get("model", "/dev/asha.glb"), gender: get("gender", "F") as "F" | "M", framing: get("framing", "upper") as Look["framing"], background: "studio", tint: "#0d1117", hair: q.get("hair") ?? undefined, marks: q.get("marks") ?? undefined };
if (q.get("colours")) look.colours = JSON.parse(q.get("colours")!);
const set = { layout: get("layout", "screen"), flip: false, rotate: +get("rotate", "0"), scale: +get("scale", "1"), offset: [0, 0], gap: +get("gap", "0.1"), accent: "#58a6ff" } as unknown as StageSettings;
const w = window as unknown as Record<string, unknown>, lips = new Float32Array(15);
const voice = { on: false, now() { return { lips: voice.on ? lips : null, loud: voice.on ? 0.5 : 0 }; } };
const show = new Show(document.getElementById("a")!, set, voice);
w.show = show; w.voice = voice; w.lips = lips;
/** ?own=/dev/head.glb,/dev/skin.jpg tries the preparation of a curator's own model. */
async function own(list: string): Promise<void> {
  const files = await Promise.all(list.split(",").map(async (u) => new File([await (await fetch(u)).blob()], u.split("/").pop()!))), { prepare } = await import("./avatars/own"), t = performance.now();
  const r = await prepare(files, { turn: q.get("turn") ? (q.get("turn")!.split(",").map(Number) as [number, number, number]) : undefined, still: q.has("still"), stone: q.has("stone") ? q.get("stone") === "1" : undefined }, (x) => console.info("step", Math.round(performance.now() - t), x));
  w.report = { ...r.report, ms: Math.round(performance.now() - t) }; w.blob = r.blob;
  Object.assign(look, { kind: r.report.kind, model: URL.createObjectURL(r.blob) }); await show.load(look, 0.8);
}
const ready = q.get("own") ? own(q.get("own")!) : look.kind === "photo" ? findFace(look.model).then((m) => { const { Photo } = photo; return Photo.load(look.model, URL.createObjectURL(new Blob([JSON.stringify(m)]))); }).then((a) => { show.avatar = a; (show as unknown as { look: Look }).look = look; (show as unknown as { holder: { add(o: unknown): void } }).holder.add(a.root); show.renderer.toneMapping = 0; show.resize(); }) : show.load(look, 0.8);
ready.then(() => { w.ok = true; }).catch((e) => { console.error(e); w.err = String(e?.stack ?? e); });
