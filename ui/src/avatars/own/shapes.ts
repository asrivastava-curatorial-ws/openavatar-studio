/** Gives a model the face shapes it lacks: opens a closed mouth, puts teeth behind it, and makes every movement from the points found on the face. */
import { BoxGeometry, BufferAttribute, BufferGeometry, Color, MeshBasicMaterial, MeshStandardMaterial, Vector3, type Material } from "three";
import { TRIANGLES } from "../facemesh";
import { mark, type Marks } from "./marks";
import { MIX, standard } from "./names";
import { compact } from "./rig";

/** A mesh with its face shapes by name: movements of every point at full strength. */
export interface Skin { name: string; geometry: BufferGeometry; material: Material; shapes: Record<string, Float32Array>; /** follows the head only, never the body */ inside?: boolean }

const OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109];
const UP_IN = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308], LOW_IN = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308];
const UP_LIP = [...UP_IN.slice(1, -1), 185, 40, 39, 37, 0, 267, 269, 270, 409, 184, 74, 73, 72, 11, 302, 303, 304, 408, 183, 42, 41, 38, 12, 268, 271, 272, 407], LOW_LIP = [...LOW_IN.slice(1, -1), 146, 91, 181, 84, 17, 314, 405, 321, 375, 77, 90, 180, 85, 16, 315, 404, 320, 307, 96, 89, 179, 86, 15, 316, 403, 319, 325];
const CORNERS = [61, 76, 62, 78, 291, 306, 292, 308], UPPER = new Set(UP_LIP), LOWER = new Set(LOW_LIP), LIPS = new Set([...UP_LIP, ...LOW_LIP, ...CORNERS]);
const LIDS: [number, number][] = [[246, 7], [161, 163], [160, 144], [159, 145], [158, 153], [157, 154], [173, 155], [466, 249], [388, 390], [387, 373], [386, 374], [385, 380], [384, 381], [398, 382]];
const CREASE: [number, number][] = [[247, 7], [30, 163], [29, 144], [27, 145], [28, 153], [56, 154], [190, 155], [467, 249], [260, 390], [259, 373], [257, 374], [258, 380], [286, 381], [414, 382]];
const BROWS: Record<number, number> = { 107: 1, 66: 0.95, 105: 0.7, 63: 0.4, 70: 0.2, 55: 1, 65: 0.9, 52: 0.6, 53: 0.35, 46: 0.15, 336: 1, 296: 0.95, 334: 0.7, 293: 0.4, 300: 0.2, 285: 1, 295: 0.9, 282: 0.6, 283: 0.35, 276: 0.15, 9: 0.45, 108: 0.7, 69: 0.45, 337: 0.7, 299: 0.45, 151: 0.4, 104: 0.3, 333: 0.3 };
const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v)), smooth = (a: number, b: number, v: number) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t); };

/** The face as a map: which three face points surround a place, and how each point moves for a shape. */
export class Face {
  readonly H: number; readonly W: number; readonly mouth: Vector3; readonly hinge: Vector3; readonly eyes: Vector3[]; readonly ball: number;
  private grid = new Int16Array(256 * 256).fill(-1); private x0: number; private y0: number; private k: number; private fields = new Map<string, Float32Array>();
  readonly m: Marks;
  constructor(m0: Marks, lips = 0) {
    const m = (this.m = Float32Array.from(m0)), p = (i: number) => mark(m, i);
    this.H = p(10).distanceTo(p(152));
    if (lips) { const c = p(13), w = p(61).distanceTo(p(291)); for (let i = 0; i < 468; i++) m[i * 3 + 1] += lips * this.H * (LIPS.has(i) ? 1 : Math.max(0, 1 - Math.hypot((m0[i * 3] - c.x) / (w * 0.9), (m0[i * 3 + 1] - c.y) / (this.H * 0.2))) ** 0.7); } // corrected by hand
    this.W = p(61).distanceTo(p(291)); this.mouth = p(13).add(p(14)).multiplyScalar(0.5); this.ball = this.H * 0.066;
    this.hinge = p(234).add(p(454)).multiplyScalar(0.5); this.hinge.y -= this.H * 0.05; this.hinge.z -= this.H * 0.06;
    this.eyes = [[362, 263], [33, 133]].map(([a, b]) => p(a).add(p(b)).multiplyScalar(0.5)); // left, right
    this.x0 = p(234).x - 0.01 * this.H; this.y0 = p(152).y - 0.02 * this.H; this.k = 255 / (Math.max(p(454).x - p(234).x, p(10).y - p(152).y) * 1.06);
    for (let t = 0; t < TRIANGLES.length; t += 3) {
      const [a, b, c] = [0, 1, 2].map((j) => { const i = TRIANGLES[t + j]; return [(m[i * 3] - this.x0) * this.k, (m[i * 3 + 1] - this.y0) * this.k]; });
      for (let y = Math.max(0, Math.floor(Math.min(a[1], b[1], c[1]))); y <= Math.min(255, Math.ceil(Math.max(a[1], b[1], c[1]))); y++) for (let x = Math.max(0, Math.floor(Math.min(a[0], b[0], c[0]))); x <= Math.min(255, Math.ceil(Math.max(a[0], b[0], c[0]))); x++) if (Math.min(...bary(x, y, a, b, c)) > -0.02) this.grid[y * 256 + x] = t / 3;
    }
  }
  /** Height of the line between the lips; NaN outside the mouth. */
  line(x: number): number {
    for (let i = 0; i < 10; i++) { const a = UP_IN[i] * 3, b = UP_IN[i + 1] * 3, c = LOW_IN[i] * 3, d = LOW_IN[i + 1] * 3, xa = this.m[a], xb = this.m[b]; if (x >= xa && x <= xb && xb > xa) { const t = (x - xa) / (xb - xa); return ((this.m[a + 1] + this.m[c + 1]) * (1 - t) + (this.m[b + 1] + this.m[d + 1]) * t) / 2; } }
    return NaN;
  }
  /** Is this place above (1) or below (-1) the line between the lips? 0 where there is no line. */
  side(x: number, y: number): number { const l = this.line(x); return Number.isNaN(l) || Math.abs(y - l) > this.H * 0.3 ? 0 : y >= l ? 1 : -1; }

  /** Points and weights that carry the place x, y. `side` forces the upper or lower lip. The last number fades out beyond the face. */
  hold(x: number, y: number, side = 0): { i: number[]; w: number[]; fade: number; z: number } {
    const m = this.m, gx = Math.round((x - this.x0) * this.k), gy = Math.round((y - this.y0) * this.k), t = gx >= 0 && gy >= 0 && gx < 256 && gy < 256 ? this.grid[gy * 256 + gx] : -1;
    const near = Math.abs(x - this.mouth.x) < this.W * 0.5 && Math.abs(y - this.mouth.y) < this.H * 0.09, s = side || (near ? this.side(x, y) : 0);
    if (t >= 0) {
      const i = [TRIANGLES[t * 3], TRIANGLES[t * 3 + 1], TRIANGLES[t * 3 + 2]], wrong = s > 0 ? i.some((v) => LOWER.has(v)) : s < 0 ? i.some((v) => UPPER.has(v)) : false;
      if (!wrong) { const w = bary(x, y, ...(i.map((v) => [m[v * 3], m[v * 3 + 1]]) as [number[], number[], number[]])).map((v) => clamp(v)), n = w[0] + w[1] + w[2] || 1; return { i, w: w.map((v) => v / n), fade: 1, z: i.reduce((z, v, j) => z + (m[v * 3 + 2] * w[j]) / n, 0) }; }
    }
    if (s) { // between the lips
      const row = s > 0 ? UP_IN : LOW_IN; for (let j = 0; j < 10; j++) { const a = row[j], b = row[j + 1], xa = m[a * 3], xb = m[b * 3]; if ((x <= xb || j === 9) && (x >= xa || j === 0)) { const q = clamp((x - xa) / (xb - xa || 1)); return { i: [a, b], w: [1 - q, q], fade: 1, z: m[a * 3 + 2] * (1 - q) + m[b * 3 + 2] * q }; } }
    }
    let best = { d: Infinity, a: OVAL[0], b: OVAL[1], q: 0 };
    for (let j = 0; j < OVAL.length; j++) { const a = OVAL[j], b = OVAL[(j + 1) % OVAL.length], ax = m[a * 3], ay = m[a * 3 + 1], dx = m[b * 3] - ax, dy = m[b * 3 + 1] - ay, q = clamp(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)), d = Math.hypot(x - ax - dx * q, y - ay - dy * q); if (d < best.d) best = { d, a, b, q }; }
    return { i: [best.a, best.b], w: [1 - best.q, best.q], fade: clamp(1 - best.d / (this.H * 0.42)) ** 2, z: m[best.a * 3 + 2] * (1 - best.q) + m[best.b * 3 + 2] * best.q };
  }

  /** How strongly a face point follows the jaw: chin and lower lip fully, the corners a third of the way, the cheeks beside them more and more towards the chin. */
  private jaw(i: number): number {
    const x = Math.abs(this.m[i * 3] - this.mouth.x), t = (this.m[i * 3 + 1] - this.mouth.y) / this.H, q = Math.min(1, x / (this.W * 0.5)), a = x / (this.H * 0.4);
    if (UPPER.has(i)) return 0.34 * q ** 5;
    if (LIPS.has(i)) return CORNERS.includes(i) ? 0.34 : 0.34 + 0.66 * (1 - q ** 2.6);
    const beside = smooth(0.34, 0.6, x / this.W), side = 1 - smooth(-0.2, 0.13, t);
    return ((1 - beside) * (t < 0 ? 1 : 0) + beside * side) * clamp(1.08 - a * a * 0.72);
  }
  private lip(i: number): number { if (LIPS.has(i)) return 1; const x = this.m[i * 3] - this.mouth.x, y = this.m[i * 3 + 1] - this.mouth.y; return clamp(1 - (Math.hypot(x / (this.W * 0.5), y / (this.H * 0.105)) - 1) / 1.15) * 0.8; }

  field(name: string): Float32Array | null {
    const old = this.fields.get(name); if (old) return old;
    const { m, H, W, mouth: c } = this, out = new Float32Array(468 * 3), add = (i: number, x: number, y: number, z: number) => { out[i * 3] += x; out[i * 3 + 1] += y; out[i * 3 + 2] += z; }, sd = /Left$/.test(name) ? 1 : /Right$/.test(name) ? -1 : 0, base = name.replace(/(Left|Right)$/, "");
    const half = (x: number) => (sd ? smooth(-0.12, 0.12, ((x - c.x) * sd) / (W * 0.5)) : 1); let known = true;
    for (let i = 0; i < 468; i++) {
      const x = m[i * 3], y = m[i * 3 + 1], z = m[i * 3 + 2], dx = x - c.x, l = this.lip(i), s = half(x), corner = Math.exp(-(((Math.abs(dx) - W * 0.5) / (H * 0.17)) ** 2 + ((y - c.y) / (H * 0.19)) ** 2)) * (Math.sign(dx) === (sd || Math.sign(dx)) ? 1 : 0), mid = 1 - clamp(Math.abs(dx) / (W * 0.5)) ** 2, up = UPPER.has(i), low = LOWER.has(i);
      switch (base) {
        case "jawOpen": { const w = this.jaw(i); if (w > 0) { const d = this.turned(x, y, z, 17); add(i, 0, d.y * w, d.z * w); } break; }
        case "mouthFunnel": add(i, -dx * 0.3 * l, (up ? 0.02 : low ? -0.026 : 0) * H * mid, 0.045 * H * l * mid); break;
        case "mouthPucker": add(i, -dx * 0.44 * l, 0, 0.055 * H * l * mid); break;
        case "mouthSmile": add(i, sd * 0.05 * H * corner, 0.055 * H * corner, -0.022 * H * corner); break;
        case "mouthFrown": add(i, sd * 0.01 * H * corner, -0.045 * H * corner, 0); break;
        case "mouthStretch": add(i, sd * 0.055 * H * corner, -0.008 * H * corner, -0.018 * H * corner); break;
        case "mouthLowerDown": if (low) add(i, 0, -0.04 * H * mid ** 0.7 * s, -0.004 * H * s); else if (!up && y < c.y) add(i, 0, -0.018 * H * l * mid * s, 0); break;
        case "mouthUpperUp": if (up) add(i, 0, 0.032 * H * mid ** 0.7 * s, 0.003 * H * s); else if (!low && y > c.y) add(i, 0, 0.014 * H * l * mid * s, 0); break;
        case "mouthRollLower": if (low) add(i, 0, 0.02 * H * mid, -0.032 * H * mid); break;
        case "mouthPress": if (up || low) add(i, 0, (up ? -0.007 : 0.009) * H * mid * s, -0.012 * H * s); break;
        case "browInnerUp": { const b = BROWS[i]; if (b) add(i, 0, 0.05 * H * b, 0); break; }
        case "eyeBlink": case "cheekSquint": break;
        default: known = false;
      }
    }
    if (base === "eyeBlink") for (const [set, part] of [[LIDS, 1], [CREASE, 0.32]] as const) for (const [u, l] of set) if (Math.sign(m[u * 3] - c.x) === sd) add(u, (m[l * 3] - m[u * 3]) * part, (m[l * 3 + 1] - m[u * 3 + 1]) * part, (m[l * 3 + 2] - m[u * 3 + 2]) * part);
    if (base === "cheekSquint") for (let i = 0; i < 468; i++) { const x = m[i * 3], y = m[i * 3 + 1]; add(i, 0, 0.018 * H * Math.exp(-((((x - c.x) * sd - H * 0.27) / (H * 0.13)) ** 2 + ((y - c.y - H * 0.2) / (H * 0.1)) ** 2)), 0); }
    if (!known) return null;
    this.fields.set(name, out); return out;
  }
  /** What the opening jaw does to a point that belongs to it entirely. */
  turned(_x: number, y: number, z: number, degrees: number): Vector3 { const a = (degrees * Math.PI) / 180, dy = y - this.hinge.y, dz = z - this.hinge.z; return new Vector3(0, dy * Math.cos(a) - dz * Math.sin(a) - dy, dy * Math.sin(a) + dz * Math.cos(a) - dz); }
}
function bary(x: number, y: number, a: number[], b: number[], c: number[]): [number, number, number] {
  const area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]); if (Math.abs(area) < 1e-14) return [-1, -1, -1];
  const u = ((b[0] - x) * (c[1] - y) - (c[0] - x) * (b[1] - y)) / area, v = ((c[0] - x) * (a[1] - y) - (a[0] - x) * (c[1] - y)) / area; return [u, v, 1 - u - v];
}

// ------------------------------------------------------------------ what the model has already
const EYE = /(^|[^a-z])(eye|eyes|eyeball|cornea|iris|sclera)([^a-z]|$)/i, NOT_EYE = /lash|brow|lid|shadow|occlu|tear|wet/i, HAIR = /hair|fringe|bang|ponytail|braid|turban|hat|cap|helmet|glass|spect/i;

/** The model's own shapes under their standard names. Shapes for both halves of the face are split in the middle. */
export function ownShapes(g: BufferGeometry): Record<string, Float32Array> {
  const out: Record<string, Float32Array> = {}, names = (g.userData.shapes as string[] | undefined) ?? [], p = g.attributes.position;
  names.forEach((n, k) => {
    const to = standard(n), a = g.morphAttributes.position?.[k]; if (!to || !a) return;
    if (!to.endsWith("*")) { out[to] ??= Float32Array.from(a.array); return; }
    for (const [s, d] of [["Left", 1], ["Right", -1]] as const) { const key = to.slice(0, -1) + s; if (out[key]) continue; const x = Float32Array.from(a.array); for (let i = 0; i < p.count; i++) { const w = smooth(-0.004, 0.004, p.getX(i) * d); for (let j = 0; j < 3; j++) x[i * 3 + j] *= w; } out[key] = x; }
  });
  return out;
}

/** Separate lumps of the mesh, joined where points share a place. */
function lumps(g: BufferGeometry): { of: Int32Array; box: { min: Vector3; max: Vector3; n: number }[] } {
  const p = g.attributes.position, up = new Int32Array(p.count).map((_, i) => i), find = (i: number): number => { while (up[i] !== i) { up[i] = up[up[i]]; i = up[i]; } return i; }, seen = new Map<string, number>(), ix = g.index!.array;
  for (let i = 0; i < p.count; i++) { const k = `${Math.round(p.getX(i) * 2e4)},${Math.round(p.getY(i) * 2e4)},${Math.round(p.getZ(i) * 2e4)}`, o = seen.get(k); if (o === undefined) seen.set(k, i); else up[find(i)] = find(o); }
  for (let t = 0; t < ix.length; t += 3) { const a = find(ix[t]); up[find(ix[t + 1])] = a; up[find(ix[t + 2])] = a; }
  const ids = new Map<number, number>(), box: { min: Vector3; max: Vector3; n: number }[] = [], v = new Vector3(), of = new Int32Array(p.count);
  for (let i = 0; i < p.count; i++) { const r = find(i); let k = ids.get(r); if (k === undefined) { k = box.length; ids.set(r, k); box.push({ min: new Vector3().setScalar(Infinity), max: new Vector3().setScalar(-Infinity), n: 0 }); } of[i] = k; v.fromBufferAttribute(p, i); box[k].min.min(v); box[k].max.max(v); box[k].n++; }
  return { of, box };
}

type Role = "skin" | "eye" | "still" | "jaw";
/** Eyeballs and upper teeth stay, lower teeth and tongue follow the jaw, everything else is skin. */
function roles(s: Skin, f: Face): Role[] {
  const { of, box } = lumps(s.geometry), label = `${s.name} ${s.material.name}`, whole = EYE.test(label) && !NOT_EYE.test(label);
  const role = box.map(({ min, max }): Role => {
    const c = min.clone().add(max).multiplyScalar(0.5), size = max.clone().sub(min), big = Math.max(size.x, size.y, size.z), eye = f.eyes.some((e) => Math.hypot(c.x - e.x, c.y - e.y) < f.H * 0.07 && c.z < e.z + f.H * 0.03 && c.z > e.z - f.H * 0.2);
    if ((whole && big < f.H * 0.6) || (eye && big < f.H * 0.24 && size.y > size.x * 0.55 && size.y < size.x * 1.5)) return "eye";
    const inMouth = Math.abs(c.x - f.mouth.x) < f.W * 0.25 && size.x < f.W * 1.6 && big < f.H * 0.5 && Math.abs(c.y - f.mouth.y) < f.H * 0.14 && c.z < f.mouth.z - f.H * 0.01 && c.z > f.mouth.z - f.H * 0.45 && max.z < f.mouth.z + f.H * 0.01;
    if (inMouth) return c.y > f.mouth.y + f.H * 0.012 ? "still" : "jaw";
    return HAIR.test(label) ? "still" : "skin";
  });
  return Array.from(of, (k) => role[k]);
}

// ------------------------------------------------------------------ opening a closed mouth
/** Cuts the skin along the line between the lips when nothing separates them. Returns which side of the cut every point is on, or null if the mouth is open already. */
function cut(s: Skin, f: Face): Int8Array | null {
  const g = s.geometry, p = g.attributes.position.array, ix = Array.from(g.index!.array), x0 = f.m[78 * 3], x1 = f.m[308 * 3], line = (x: number) => f.line(clamp(x, x0 + 1e-6, x1 - 1e-6)), above = (i: number) => p[i * 3 + 1] - line(p[i * 3]);
  const near = (i: number) => { const x = p[i * 3], y = p[i * 3 + 1]; return Math.abs(y - f.mouth.y) < f.H * 0.2 && x > x0 - f.H * 0.1 && x < x1 + f.H * 0.1 && Math.abs(p[i * 3 + 2] - f.hold(clamp(x, x0, x1), y).z) < f.H * 0.13; };
  const todo: number[] = [], seen = new Uint8Array(24);
  for (let t = 0; t < ix.length; t += 3) {
    const v = [ix[t], ix[t + 1], ix[t + 2]], a = v.map(above); if (!(Math.min(...a) < 0 && Math.max(...a) >= 0) || !v.every(near)) continue;
    const cross: number[] = []; for (let j = 0; j < 3; j++) { const u = v[j], w = v[(j + 1) % 3], q = a[j] / (a[j] - a[(j + 1) % 3]); if (a[j] < 0 !== a[(j + 1) % 3] < 0) cross.push(p[u * 3] + (p[w * 3] - p[u * 3]) * q); }
    if (cross.length < 2 || Math.max(...cross) < x0 || Math.min(...cross) > x1) continue;
    todo.push(t); for (let k = 0; k < 24; k++) { const x = x0 + ((k + 0.5) / 24) * (x1 - x0); if (x >= Math.min(...cross) && x <= Math.max(...cross)) seen[k] = 1; }
  }
  if (seen.reduce((n, v) => n + v, 0) < 14) return null;
  const from: { a: number; b: number; q: number }[] = [], made = new Map<string, [number, number]>(), count = g.attributes.position.count, gone = new Set(todo), next: number[] = [], sides: number[] = [];
  const pair = (u: number, w: number): [number, number] => { const [a, b] = u < w ? [u, w] : [w, u], k = `${a}-${b}`, o = made.get(k); if (o) return o; const ya = above(a), yb = above(b), q = ya / (ya - yb), n = count + from.length; from.push({ a, b, q }, { a, b, q }); sides.push(1, -1); const r: [number, number] = [n, n + 1]; made.set(k, r); return r; };
  for (let t = 0; t < ix.length; t += 3) {
    if (!gone.has(t)) { next.push(ix[t], ix[t + 1], ix[t + 2]); continue; }
    let v = [ix[t], ix[t + 1], ix[t + 2]]; const alone = [0, 1, 2].find((j) => { const u = above(v[j]) < 0; return u !== above(v[(j + 1) % 3]) < 0 && u !== above(v[(j + 2) % 3]) < 0; })!; v = [v[alone], v[(alone + 1) % 3], v[(alone + 2) % 3]];
    const e1 = pair(v[0], v[1]), e2 = pair(v[0], v[2]), top = above(v[0]) >= 0 ? 0 : 1; // the lone corner, then the other two
    next.push(v[0], e1[top], e2[top], e1[1 - top], v[1], v[2], e1[1 - top], v[2], e2[1 - top]);
  }
  const grow = (a: BufferAttribute) => { const n = a.itemSize, out = new Float32Array((count + from.length) * n); out.set(a.array as Float32Array); from.forEach(({ a: i, b: j, q }, k) => { const nearer = q < 0.5 ? i : j; for (let c = 0; c < n; c++) out[(count + k) * n + c] = a === g.attributes.skinIndex || a === g.attributes.skinWeight ? a.getComponent(nearer, c) : a.getComponent(i, c) * (1 - q) + a.getComponent(j, c) * q; }); return new BufferAttribute(a.array instanceof Uint16Array ? Uint16Array.from(out) : out, n); };
  const all = new BufferGeometry(); for (const k in g.attributes) all.setAttribute(k, grow(g.attributes[k] as BufferAttribute));
  for (const k in s.shapes) s.shapes[k] = grow(new BufferAttribute(s.shapes[k], 3)).array as Float32Array;
  all.setIndex(next); all.userData = g.userData; s.geometry = all;
  const out = new Int8Array(count + from.length); sides.forEach((v, k) => { out[count + k] = v; });
  return out;
}

// ------------------------------------------------------------------ the inside of the mouth
/** A dark pocket behind the lips and two rows of teeth. A statue gets the pocket only, in its own colour. */
function inside(f: Face, stone: Color | null): Skin[] {
  const { m, H, W } = f, U = 20, R = 12, pos: number[] = [], col: number[] = [], row: { i: number[]; w: number[]; up: number }[] = [], index: number[] = [], dark = stone ? stone.clone().multiplyScalar(0.16) : new Color(0.055, 0.008, 0.008), at = (list: number[], q: number) => { const a = Math.min(9, Math.floor(q * 10)), t = q * 10 - a; return { i: [list[a], list[a + 1]], w: [1 - t, t], v: mark(m, list[a]).lerp(mark(m, list[a + 1]), t) }; };
  for (let u = 0; u <= U; u++) for (let r = 0; r <= R; r++) {
    const q = u / U, t = r / R, a = at(UP_IN, q), b = at(LOW_IN, q), wide = Math.sin(Math.PI * clamp(q, 0.02, 0.98)) ** 0.6, back = Math.sin(Math.PI * t), v = a.v.clone().lerp(b.v, t);
    v.y += Math.cos(Math.PI * t) * H * 0.05 * wide * back ** 0.5 + (t < 0.5 ? 1 : -1) * H * 0.012 * (1 - back) * wide; v.z -= H * 0.018 + H * 0.17 * wide * back;
    pos.push(v.x, v.y, v.z); const lit = 1 - 0.75 * back; col.push(dark.r * lit, dark.g * lit, dark.b * lit); row.push({ i: t < 0.5 ? a.i : b.i, w: t < 0.5 ? a.w : b.w, up: 1 - smooth(0.25, 0.75, t) });
    if (u < U && r < R) { const k = u * (R + 1) + r; index.push(k, k + R + 1, k + 1, k + 1, k + R + 1, k + R + 2); }
  }
  const g = new BufferGeometry(); g.setAttribute("position", new BufferAttribute(new Float32Array(pos), 3)); g.setAttribute("color", new BufferAttribute(new Float32Array(col), 3)); g.setIndex(index); g.computeVertexNormals();
  const bag: Skin = { name: "MouthInside", geometry: g, material: Object.assign(new MeshBasicMaterial({ vertexColors: true, side: 2 }), { name: "oa_MouthInside" }), shapes: {}, inside: true };
  for (const n of BASE) { const F = f.field(n); if (!F) continue; const d = new Float32Array(pos.length); let any = false; row.forEach((h, k) => { const u = h.up, p = [0, 0, 0]; for (const [list, s] of [[UP_IN, u], [LOW_IN, 1 - u]] as const) { const q = Math.floor(k / (R + 1)) / U, a = at(list, q); a.i.forEach((i, j) => { for (let c = 0; c < 3; c++) p[c] += F[i * 3 + c] * a.w[j] * s; }); } for (let c = 0; c < 3; c++) { d[k * 3 + c] = p[c]; any ||= Math.abs(p[c]) > 1e-6; } }); if (any) bag.shapes[n] = d; }
  if (stone) return [bag];
  const teeth = (upper: boolean): Skin => {
    const p: number[] = [], nrm: number[] = [], ix: number[] = [], shade: number[] = [], widths = upper ? [0.105, 0.085, 0.092, 0.085, 0.082] : [0.066, 0.072, 0.082, 0.082, 0.082], front = mark(m, upper ? 13 : 14).z - H * 0.058 - (upper ? 0 : H * 0.012), lineY = f.mouth.y;
    for (const s of [1, -1]) { let x = 0; widths.forEach((w0, k) => {
      const w = w0 * W * 1.9 * 0.5, cx = x + w / 2, arc = cx / (W * 0.62), z = front - arc * arc * W * 0.42, h = H * (upper ? 0.056 : 0.05) * (k > 2 ? 0.86 : 1), y = lineY + (upper ? h / 2 - H * 0.008 : -h / 2 - H * 0.012), turn = -Math.atan(2 * arc * 0.42 / 0.62) * s, b = new BoxGeometry(w * 0.96, h, w * 0.55, 3, 4, 2), bp = b.attributes.position, start = p.length / 3; x += w;
      for (let i = 0; i < bp.count; i++) { const u = (bp.getX(i) / (w * 0.48)), v = bp.getY(i) / (h / 2), d = bp.getZ(i) / (w * 0.275), r = 1 / Math.max(1, (Math.abs(u) ** 4 + Math.abs(v) ** 6 + Math.abs(d) ** 4) ** 0.2), X = u * r * w * 0.48, Y = v * r * (h / 2), Z = d * r * w * 0.275; p.push(s * cx + X * Math.cos(turn) + Z * Math.sin(turn) + f.mouth.x, y + Y, z - X * Math.sin(turn) + Z * Math.cos(turn)); nrm.push(u * r * 0.6, v * r * 0.4, 1); const near = clamp(1 - k * 0.2) * (0.62 + 0.38 * clamp((upper ? -Y : Y) / h + 0.6)); shade.push(0.62 * near, 0.56 * near, 0.48 * near); }
      ix.push(...Array.from(b.index!.array, (i) => i + start));
    }); }
    const t = new BufferGeometry(); t.setAttribute("position", new BufferAttribute(new Float32Array(p), 3)); t.setAttribute("color", new BufferAttribute(new Float32Array(shade), 3)); t.setIndex(ix); t.computeVertexNormals(); void nrm;
    const s: Skin = { name: upper ? "TeethUpper" : "TeethLower", geometry: t, material: Object.assign(new MeshStandardMaterial({ vertexColors: true, roughness: 0.4 }), { name: "oa_Teeth" }), shapes: {}, inside: true };
    if (!upper) { const d = new Float32Array(p.length); for (let i = 0; i < p.length; i += 3) { const v = f.turned(p[i], p[i + 1], p[i + 2], 17); d[i + 1] = v.y; d[i + 2] = v.z; } s.shapes.jawOpen = d; }
    return s;
  };
  return [bag, teeth(true), teeth(false)];
}

export const BASE = ["jawOpen", "mouthFunnel", "mouthPucker", ...["mouthSmile", "mouthFrown", "mouthStretch", "mouthLowerDown", "mouthUpperUp", "mouthPress", "eyeBlink", "cheekSquint"].flatMap((n) => [`${n}Left`, `${n}Right`]), "mouthRollLower", "browInnerUp"];
export interface Made { shapes: "own" | "completed" | "made"; cut: boolean; teeth: boolean; blink: boolean; stone: boolean }

/** `loose` tells how much each point belongs to the left eye, right eye and jaw bone, where the skeleton has them. */
export function complete(skins: Skin[], loose: Float32Array[] | null, joint: (n: string) => Vector3 | null, face: Face | null, options: { stone?: boolean } = {}): Made {
  const has = (n: string) => skins.some((s) => s.shapes[n]), had = { visemes: ["viseme_aa", "viseme_O", "viseme_PP"].every(has), jaw: has("jawOpen") }, eyes: (Role[] | null)[] = skins.map((s) => (face ? roles(s, face) : null));
  // bones for jaw and eyes become shapes, as on the built-in characters
  const pivot = joint("Jaw");
  if (!had.jaw && pivot && loose?.some((l) => l.some((v, i) => i % 3 === 2 && v > 0.3))) skins.forEach((s, k) => { const p = s.geometry.attributes.position.array, l = loose[k], d = new Float32Array(p.length); let any = false; for (let i = 0; i < p.length / 3; i++) if (l[i * 3 + 2] > 0) { const v = spin(p, i, pivot, "x", 16); any = true; for (let c = 0; c < 3; c++) d[i * 3 + c] = v[c] * l[i * 3 + 2]; } if (any) s.shapes.jawOpen = d; });
  if (!has("eyeLookOutLeft")) skins.forEach((s, k) => {
    const p = s.geometry.attributes.position.array, n = p.length / 3;
    [["Left", 1], ["Right", -1]].forEach(([side, sg], e) => {
      const w = new Float32Array(n); let c = joint(`${side}Eye`), any = false;
      if (loose) for (let i = 0; i < n; i++) if ((w[i] = loose[k][i * 3 + e]) > 0) any = true;
      if (!any && face && eyes[k]) { const mid = new Vector3(); let q = 0; eyes[k]!.forEach((r, i) => { if (r === "eye" && Math.sign(p[i * 3] - face.mouth.x) === sg) { w[i] = 1; mid.x += p[i * 3]; mid.y += p[i * 3 + 1]; mid.z += p[i * 3 + 2]; q++; } }); if (q > 8) { any = true; c = mid.divideScalar(q); } }
      if (!any || !c) return;
      for (const [name, axis, a] of [[`eyeLookOut${side}`, "y", 25 * +sg], [`eyeLookIn${side}`, "y", -25 * +sg], [`eyeLookUp${side}`, "x", -18], [`eyeLookDown${side}`, "x", 20]] as [string, "x" | "y", number][]) { const d = new Float32Array(p.length); for (let i = 0; i < n; i++) if (w[i] > 0) { const v = spin(p, i, c, axis, a); for (let j = 0; j < 3; j++) d[i * 3 + j] = v[j] * w[i]; } s.shapes[name] = d; }
    });
  });

  const out: Made = { shapes: had.visemes ? "own" : had.jaw || has("jawOpen") ? "completed" : "made", cut: false, teeth: false, blink: has("eyeBlinkLeft"), stone: false };
  if (face && !had.visemes) {
    // shapes that some mesh has already are left alone everywhere
    const need = BASE.filter((n) => !has(n)), mouthNeeded = need.includes("jawOpen");
    if (mouthNeeded) {
      const colour = stoneColour(skins, face), stone = options.stone ?? !!colour; out.stone = stone;
      const sides = skins.map((s, k) => (eyes[k]!.includes("skin") ? cut(s, face) : null)); out.cut = sides.some((x) => x);
      sides.forEach((x, k) => { if (x) { const r = eyes[k]!, all = new Array<Role>(x.length).fill("skin"); r.forEach((v, i) => { all[i] = v; }); eyes[k] = all; } });
      skins.forEach((s, k) => paint(s, face, need, eyes[k]!, sides[k]));
      const lips = eyes.some((r) => r!.some((v) => v === "still" || v === "jaw")) && !out.cut;
      if (out.cut || !lips) { skins.push(...inside(face, stone ? colour ?? new Color(0.35, 0.33, 0.3) : null)); out.teeth = !stone; }
    } else skins.forEach((s, k) => paint(s, face, need, eyes[k]!, null));
    out.blink = true;
  }
  for (const [v, mix] of Object.entries(MIX)) if (!has(v)) for (const s of skins) {
    const parts = Object.entries(mix).filter(([n]) => s.shapes[n]); if (!parts.length) continue;
    const d = new Float32Array(s.geometry.attributes.position.count * 3); for (const [n, w] of parts) { const a = s.shapes[n]; for (let i = 0; i < d.length; i++) d[i] += a[i] * w; } s.shapes[v] = d;
  }
  return out;
}

function spin(p: ArrayLike<number>, i: number, c: Vector3, axis: "x" | "y", degrees: number): [number, number, number] {
  const a = (degrees * Math.PI) / 180, x = p[i * 3] - c.x, y = p[i * 3 + 1] - c.y, z = p[i * 3 + 2] - c.z, C = Math.cos(a), S = Math.sin(a);
  return axis === "x" ? [0, y * C - z * S - y, y * S + z * C - z] : [x * C + z * S - x, 0, z * C - x * S - z];
}

/** Moves the points of a mesh as the face points around them move. */
function paint(s: Skin, f: Face, need: string[], role: Role[], cutSide: Int8Array | null): void {
  const p = s.geometry.attributes.position.array, n = p.length / 3, H = f.H, held: ({ i: number[]; w: number[]; k: number } | null)[] = new Array(n).fill(null), y0 = f.m[152 * 3 + 1] - H * 0.45, y1 = f.m[10 * 3 + 1] + H * 0.45;
  for (let i = 0; i < n; i++) {
    const x = p[i * 3], y = p[i * 3 + 1], z = p[i * 3 + 2]; if (role[i] !== "skin" || y < y0 || y > y1 || Math.abs(x - f.mouth.x) > H * 0.95) continue;
    const h = f.hold(x, y, cutSide?.[i] || 0), k = h.fade * (1 - smooth(H * 0.26, H * 0.55, h.z - z)); if (k > 0.002) held[i] = { i: h.i, w: h.w, k };
  }
  for (const name of need) {
    const F = f.field(name); if (!F) continue;
    const d = new Float32Array(p.length); let any = false;
    for (let i = 0; i < n; i++) {
      if (role[i] === "jaw" && name === "jawOpen") { const v = f.turned(p[i * 3], p[i * 3 + 1], p[i * 3 + 2], 17); d[i * 3 + 1] = v.y; d[i * 3 + 2] = v.z; any = true; continue; }
      const h = held[i]; if (!h) continue;
      for (let c = 0; c < 3; c++) { let v = 0; for (let j = 0; j < h.i.length; j++) v += F[h.i[j] * 3 + c] * h.w[j]; d[i * 3 + c] = v * h.k; }
      if (Math.abs(d[i * 3]) + Math.abs(d[i * 3 + 1]) + Math.abs(d[i * 3 + 2]) > 1e-6) any = true;
    }
    if (any && name.startsWith("eyeBlink")) over(p, d, f, name.endsWith("Left") ? 0 : 1);
    if (any) s.shapes[name] = d;
  }
}
/** A closing lid slides over the eyeball instead of through it. */
function over(p: ArrayLike<number>, d: Float32Array, f: Face, eye: number): void {
  const e = f.eyes[eye], r = f.ball, c = new Vector3(e.x, e.y, e.z - r * 0.78);
  for (let i = 0; i < d.length; i += 3) if (d[i] || d[i + 1] || d[i + 2]) { const x = p[i] + d[i] - c.x, y = p[i + 1] + d[i + 1] - c.y, z = p[i + 2] + d[i + 2] - c.z, l = Math.hypot(x, y, z); if (l < r * 1.06 && z > 0) d[i + 2] += Math.sqrt(Math.max(0, (r * 1.06) ** 2 - x * x - y * y)) - z; }
}

/** Stone, bronze and plaster have lips in the colour of the face. */
function stoneColour(skins: Skin[], f: Face): Color | null {
  const pick = (i: number) => { const at = mark(f.m, i); let best = Infinity, col: Color | null = null; for (const s of skins) { const g = s.geometry, p = g.attributes.position; for (let k = 0; k < p.count; k++) { const d = (p.getX(k) - at.x) ** 2 + (p.getY(k) - at.y) ** 2 + (p.getZ(k) - at.z) ** 2; if (d < best) { best = d; col = colourAt(s, k); } } } return col; };
  const lip = [0, 17, 37, 267].map(pick), cheek = [50, 280, 205, 425].map(pick); if ([...lip, ...cheek].some((c) => !c)) return null;
  const mean = (l: (Color | null)[]) => l.reduce<Color>((a, c) => a.add(c!), new Color(0, 0, 0)).multiplyScalar(1 / l.length), a = mean(lip), b = mean(cheek), sat = (c: Color) => { const m = Math.max(c.r, c.g, c.b); return m ? (m - Math.min(c.r, c.g, c.b)) / m : 0; }, red = (c: Color) => c.r / (c.r + c.g + c.b || 1);
  return Math.abs(red(a) - red(b)) < 0.02 && (sat(b) < 0.3 || Math.abs(sat(a) - sat(b)) < 0.05) ? b : null;
}
const pictures = new WeakMap<object, ImageData | null>();
function colourAt(s: Skin, k: number): Color | null {
  const m = s.material as MeshStandardMaterial, base = (m.color ?? new Color(1, 1, 1)).clone(), g = s.geometry;
  if (g.attributes.color) { const c = g.attributes.color; base.multiply(new Color(c.getX(k), c.getY(k), c.getZ(k))); }
  const img = m.map?.image as (CanvasImageSource & { width: number; height: number }) | undefined; if (!img || !g.attributes.uv) return base;
  if (!pictures.has(img)) { try { const c = document.createElement("canvas"); c.width = c.height = 256; const x = c.getContext("2d", { willReadFrequently: true })!; x.drawImage(img, 0, 0, 256, 256); pictures.set(img, x.getImageData(0, 0, 256, 256)); } catch { pictures.set(img, null); } }
  const d = pictures.get(img); if (!d) return base;
  const u = g.attributes.uv.getX(k), v = g.attributes.uv.getY(k), x = Math.floor((((u % 1) + 1) % 1) * 255), y = Math.floor((((m.map!.flipY ? 1 - v : v) % 1 + 1) % 1) * 255), o = (y * 256 + x) * 4; return base.multiply(new Color().setRGB(d.data[o] / 255, d.data[o + 1] / 255, d.data[o + 2] / 255, "srgb"));
}

/** Splits off the part that never moves, so that only the face carries shapes, and hands the shapes to the geometry. */
export function store(s: Skin): Skin[] {
  const names = Object.keys(s.shapes), g = s.geometry, n = g.attributes.position.count;
  g.morphAttributes = {}; g.userData = {};
  if (!names.length) return [s];
  const moves = new Uint8Array(n); for (const k of names) { const a = s.shapes[k]; for (let i = 0; i < n; i++) if (!moves[i] && Math.abs(a[i * 3]) + Math.abs(a[i * 3 + 1]) + Math.abs(a[i * 3 + 2]) > 1e-6) moves[i] = 1; }
  const live: number[] = [], still: number[] = [], ix = g.index!.array; for (let t = 0; t < ix.length; t += 3) (moves[ix[t]] || moves[ix[t + 1]] || moves[ix[t + 2]] ? live : still).push(ix[t], ix[t + 1], ix[t + 2]);
  const make = (list: number[], shapes: boolean, name: string): Skin => { const c = new BufferGeometry(); for (const k in g.attributes) c.setAttribute(k, g.attributes[k]); c.setIndex(list); if (shapes) { c.morphAttributes.position = names.map((k) => new BufferAttribute(s.shapes[k], 3)); c.morphTargetsRelative = true; } const t = g.attributes.skinIndex ? uintSkin(compact(c)) : compact(c); t.userData = shapes ? { targetNames: names } : {}; return { ...s, name, geometry: t, shapes: {} }; };
  if (!live.length) return [make(still, false, s.name)];
  return still.length > live.length * 0.35 ? [make(live, true, s.name), make(still, false, `${s.name}_still`)] : [make([...live, ...still], true, s.name)];
}
function uintSkin(g: BufferGeometry): BufferGeometry { const a = g.attributes.skinIndex; g.setAttribute("skinIndex", new BufferAttribute(Uint16Array.from(a.array), 4)); return g; }
