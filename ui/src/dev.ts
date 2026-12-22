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
const ready = look.kind === "photo" ? findFace(look.model).then((m) => { const { Photo } = photo; return Photo.load(look.model, URL.createObjectURL(new Blob([JSON.stringify(m)]))); }).then((a) => { show.avatar = a; (show as unknown as { look: Look }).look = look; (show as unknown as { holder: { add(o: unknown): void } }).holder.add(a.root); show.renderer.toneMapping = 0; show.resize(); }) : show.load(look, 0.8);
ready.then(() => { w.ok = true; }).catch((e) => { console.error(e); w.err = String(e?.stack ?? e); });
