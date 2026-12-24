/** A camera and what it sees: places of faces for eye contact, and for acting how a face is held and moved. No picture is kept or sent anywhere. */
import { AT } from "../avatars/signals";
import { clamp } from "../avatars/types";
import { locate } from "../stage/mic";
import { script, type Mesh, type Point } from "../studio/face";
import type { Device } from "./store";

export class Camera {
  readonly video = document.createElement("video"); private stream: MediaStream | null = null; private mesh: Mesh | null = null; private found: Point[][] = []; private busy = false; private timer = 0; private ended = false;
  /** `faces` people at most, `every` ms a look; `fine`: with the pupils, for acting. */
  constructor(private onFaces: (f: Point[][], ratio: number) => void, private o: { faces: number; every: number; fine: boolean }) { this.video.muted = true; this.video.playsInline = true; }

  async start(device: Device | null): Promise<void> {
    if (!navigator.mediaDevices) throw new Error("The camera can be used only on the PC itself, or over a secure address (https).");
    const id = await locate("videoinput", device), size = { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 } };
    try { this.stream = await navigator.mediaDevices.getUserMedia({ video: id ? { ...size, deviceId: { exact: id } } : size }); }
    catch (e) { const n = (e as DOMException).name; throw new Error(n === "NotAllowedError" ? "The camera may not be used by this page. Allow it in the browser, next to the address." : n === "NotFoundError" || n === "OverconstrainedError" ? "No camera was found." : n === "NotReadableError" || n === "AbortError" ? "Another program is using the camera, for example the display of the avatar. Choose a second camera, or switch it off there." : `The camera could not be started: ${String(e)}`); }
    if (this.ended) { this.stop(); return; }
    this.video.srcObject = this.stream; await this.video.play().catch(() => {});
    const w = window as unknown as { FaceMesh?: new (o: object) => Mesh }; if (!w.FaceMesh) await script("/face/face_mesh.js"); if (this.ended) return;
    const m = (this.mesh = new w.FaceMesh!({ locateFile: (f: string) => `/face/${f}` })); m.setOptions({ maxNumFaces: this.o.faces, refineLandmarks: this.o.fine, minDetectionConfidence: 0.5, minTrackingConfidence: 0.5 }); m.onResults((r) => { this.found = r.multiFaceLandmarks ?? []; });
    this.timer = window.setInterval(() => void this.look(), this.o.every);
  }
  private async look(): Promise<void> {
    const v = this.video; if (this.busy || !v.videoWidth || v.readyState < 2) return; this.busy = true;
    try { this.found = []; await this.mesh!.send({ image: v as unknown as HTMLCanvasElement }); if (!this.ended) this.onFaces(this.found, v.videoWidth / v.videoHeight); } catch { /* the next picture will do */ } finally { this.busy = false; }
  }
  stop(): void { this.ended = true; clearInterval(this.timer); this.stream?.getTracks().forEach((t) => t.stop()); this.stream = null; this.video.srcObject = null; void this.mesh?.close().catch(() => {}); this.mesh = null; }
}
/** Middle and width of every face, as shares of the picture. */
export const places = (faces: Point[][], ratio: number) => faces.map((f) => { let a = 1, b = 0; for (const p of f) { a = Math.min(a, p.x); b = Math.max(b, p.x); } const eyes = (f[33].y + f[263].y) / 2; return { x: +((a + b) / 2).toFixed(4), y: +eyes.toFixed(4), w: +(b - a).toFixed(4), ratio: +ratio.toFixed(3) }; });

// ---------------------------------------------------------------- acting
type V3 = [number, number, number];
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], len = (a: V3) => Math.hypot(...a), unit = (a: V3): V3 => { const n = len(a) || 1; return [a[0] / n, a[1] / n, a[2] / n]; }, cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const DEG = 180 / Math.PI;
interface Marks { turn: number; nod: number; tilt: number; jaw: number; wide: number; smile: number; lidL: number; lidR: number; browL: number; browR: number; eyeX: number; eyeY: number; upper: number; lower: number }

/** Reads one face. The actor's left is the figure's left, whatever the picture looks like. */
export function read(f: Point[], ratio: number): Marks {
  const p = (i: number): V3 => [f[i].x * ratio, -f[i].y, -f[i].z * ratio], left = unit(sub(p(263), p(33))), raw = sub(p(10), p(152)), up = unit(sub(raw, left.map((x) => x * dot(raw, left)) as V3)), ahead = cross(left, up);
  const wideness = len(sub(p(263), p(33))), tall = len(raw), gap = (a: number, b: number) => len(sub(p(a), p(b))), along = (a: number, b: number) => dot(sub(p(a), p(b)), up);
  const eye = (top: number, low: number, out: number, inner: number) => gap(top, low) / (gap(out, inner) || 1), middle = along(13, 61) + along(13, 291);
  const pupil = (c: number, inner: number, out: number, top: number, low: number): [number, number] => { const m = p(c), a = p(inner), b = p(out), w = dot(sub(b, a), left), h = dot(sub(p(top), p(low)), up); return [w ? dot(sub(m, a), left) / w - 0.5 : 0, h ? dot(sub(m, p(low)), up) / Math.max(h, wideness * 0.03) - 0.5 : 0]; };
  const fine = f.length > 470, [lx, ly] = fine ? pupil(473, 362, 263, 386, 374) : [0, 0], [rx, ry] = fine ? pupil(468, 33, 133, 159, 145) : [0, 0];
  return {
    turn: Math.atan2(ahead[0], ahead[2]) * DEG, nod: Math.asin(clamp(ahead[1], -1, 1)) * DEG, tilt: Math.atan2(up[0], up[1]) * DEG, jaw: gap(13, 14) / tall, wide: gap(61, 291) / wideness, smile: -middle / tall,
    lidL: eye(386, 374, 263, 362), lidR: eye(159, 145, 33, 133), browL: along(334, 386) / tall, browR: along(105, 159) / tall, eyeX: ((lx + rx) / 2) * 75, eyeY: ((ly + ry) / 2) * 34, upper: gap(0, 13) / tall, lower: gap(14, 17) / tall,
  };
}

/** Turns what the camera sees into movements. The first second, in which the actor looks straight ahead, is its measure. */
export class Actor {
  private calm: Marks | null = null; private many: Marks[] = []; private now: Partial<Record<keyof Marks, number>> = {}; seen = false;
  get ready(): boolean { return this.calm !== null; }
  measure(): void { this.calm = null; this.many = []; }
  see(faces: Point[][], ratio: number): void {
    this.seen = faces.length > 0; if (!this.seen) return; const m = read(faces[0], ratio);
    if (!this.calm) { this.many.push(m); if (this.many.length >= 18) { const mid = (k: keyof Marks) => this.many.map((x) => x[k]).sort((a, b) => a - b)[this.many.length >> 1]; this.calm = Object.fromEntries(Object.keys(m).map((k) => [k, mid(k as keyof Marks)])) as unknown as Marks; } return; }
    for (const k of Object.keys(m) as (keyof Marks)[]) { const soft = k === "jaw" || k === "lidL" || k === "lidR" ? 0.75 : k === "eyeX" || k === "eyeY" || k === "wide" ? 0.5 : 0.4; this.now[k] = (this.now[k] ?? m[k]) + (m[k] - (this.now[k] ?? m[k])) * soft; }
  }
  /** Writes head, eyes and mouth; arms and body are left as they are. */
  write(v: Float32Array): void {
    const c = this.calm, n = this.now as Marks; if (!c || n.turn === undefined) return;
    const open = clamp((n.jaw - c.jaw - 0.008) / 0.2), wide = n.wide / c.wide - 1, brow = (k: "browL" | "browR") => clamp((n[k] / c[k] - 1) * 5, -1, 1), lid = (k: "lidL" | "lidR") => clamp((0.72 - n[k] / c[k]) / 0.42);
    v[AT.turn] = clamp((n.turn - c.turn) * 1.1, -80, 80); v[AT.nod] = clamp((n.nod - c.nod) * 1.1, -45, 45); v[AT.tilt] = clamp(n.tilt - c.tilt, -35, 35); v[AT.eyeX] = clamp(n.eyeX - c.eyeX, -35, 35); v[AT.eyeY] = clamp(n.eyeY - c.eyeY, -25, 25);
    v[AT.jaw] = open; v[AT.round] = clamp(-wide * 3.2); v[AT.smile] = clamp((n.smile - c.smile) * 28, -1, 1); v[AT.wide] = clamp(wide * 3 - Math.max(0, v[AT.smile]) * 0.4); v[AT.upper] = open * 0.35; v[AT.lower] = open * 0.7; v[AT.press] = clamp((1 - (n.upper + n.lower) / (c.upper + c.lower)) * 3);
    v[AT.lidL] = lid("lidL"); v[AT.lidR] = lid("lidR"); v[AT.browL] = brow("browL"); v[AT.browR] = brow("browR"); v[AT.bodyTurn] = v[AT.turn] * 0.18;
  }
}
