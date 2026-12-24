/** A talking picture: one photo, bent gently so that it speaks, blinks and moves its head. Everything happens on this PC. */
import { BufferAttribute, BufferGeometry, CanvasTexture, Color, DoubleSide, Group, Mesh, MeshBasicMaterial, PlaneGeometry, ShapeUtils, SRGBColorSpace, Texture, Vector2, type Vector3 } from "three";
import type { State } from "../common/protocol";
import { AT } from "./signals";
import { between, Blink, clamp, drift, ease, mouth, type Avatar, type Frame } from "./types";
import { TRIANGLES } from "./facemesh";

export interface FaceMarks { width: number; height: number; points: [number, number, number][] } // 0..1 in x and y; z in units of the width

const OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109];
const UPPER_IN = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308], LOWER_IN = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308];
const LIPS = new Set([61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 146, 91, 181, 84, 17, 314, 405, 321, 375, 76, 184, 74, 73, 72, 11, 302, 303, 304, 408, 306, 77, 90, 180, 85, 16, 315, 404, 320, 307, 62, 183, 42, 41, 38, 12, 268, 271, 272, 407, 292, 96, 89, 179, 86, 15, 316, 403, 319, 325, ...UPPER_IN, ...LOWER_IN]);
const UPPER = new Set([...UPPER_IN.slice(1, -1), 185, 40, 39, 37, 0, 267, 269, 270, 409, 184, 74, 73, 72, 11, 302, 303, 304, 408, 183, 42, 41, 38, 12, 268, 271, 272, 407]);
// upper lid -> lower lid, and the crease above that follows half way
const LIDS: [number, number][] = [[246, 7], [161, 163], [160, 144], [159, 145], [158, 153], [157, 154], [173, 155], [466, 249], [388, 390], [387, 373], [386, 374], [385, 380], [384, 381], [398, 382]];
const CREASE: [number, number][] = [[247, 7], [30, 163], [29, 144], [27, 145], [28, 153], [56, 154], [190, 155], [467, 249], [260, 390], [259, 373], [257, 374], [258, 380], [286, 381], [414, 382]];
const BROWS = [70, 63, 105, 66, 107, 46, 53, 52, 65, 55, 300, 293, 334, 296, 336, 276, 283, 282, 295, 285];
const RINGS = 9, N = 468;

export class Photo implements Avatar {
  readonly root = new Group();
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame>;
  readonly flat = true;
  private base: Float32Array; // x, y, depth of every point, in metres
  private jaw = new Float32Array(N); private lip = new Float32Array(N); private hold: Float32Array; // how strongly a point follows
  private pos: BufferAttribute; private inner: BufferAttribute; private geo = new BufferGeometry(); private mouthGeo = new BufferGeometry(); private mouthTex: CanvasTexture;
  private scale: number; private centre: [number, number]; private faceH: number; private mid: [number, number]; private lipW: number;
  private t = Math.random() * 30; private blink = new Blink(); private now: State = "idle"; private m = { open: 0, wide: 0, round: 0 };
  readonly limbs = false; private shut = 0;
  private yaw = 0; private pitch = 0; private roll = 0; private nod = 0; private shake = 0; private smile = 0; private smileTo = 0; private smileFor = 0; private brow = 0;
  private wander = { x: 0, y: 0, in: 1 }; private gaze: { x: number; y: number } | null = null;

  private constructor(private tex: Texture, marks: FaceMarks) {
    const aspect = marks.width / marks.height, p = marks.points;
    const eyes = [(p[33][0] + p[263][0]) / 2, (p[33][1] + p[263][1]) / 2], chin = p[152], brow = p[10];
    this.faceH = 0.235; // a face is about 23 cm high
    this.scale = this.faceH / Math.max(0.05, chin[1] - brow[1]); // picture height in metres
    const S = this.scale, X = (u: number) => (u - eyes[0]) * aspect * S, Y = (v: number) => (eyes[1] - v) * S;
    this.centre = [0, Y((brow[1] + chin[1]) / 2)];
    this.mid = [(X(p[78][0]) + X(p[308][0])) / 2, (Y(p[13][1]) + Y(p[14][1])) / 2];
    this.lipW = Math.abs(X(p[291][0]) - X(p[61][0]));

    // face points, then rings from the outline of the face to the edge of the picture
    const count = N + OVAL.length * RINGS;
    this.base = new Float32Array(count * 3); this.hold = new Float32Array(count);
    const uv = new Float32Array(count * 2), put = (i: number, u: number, v: number, z: number, h: number) => { this.base.set([X(u), Y(v), z], i * 3); uv.set([u, 1 - v], i * 2); this.hold[i] = h; };
    for (let i = 0; i < N; i++) put(i, p[i][0], p[i][1], -p[i][2] * aspect * S, 1);
    const cx = (p[234][0] + p[454][0]) / 2, cy = (p[10][1] + p[152][1]) / 2;
    OVAL.forEach((o, k) => {
      const [u, v, z] = p[o], du = u - cx, dv = v - cy, f = Math.min(du > 0 ? (1 - cx) / du : du < 0 ? -cx / du : 99, dv > 0 ? (1 - cy) / dv : dv < 0 ? -cy / dv : 99);
      for (let r = 0; r < RINGS; r++) { const s = (r + 1) / RINGS, q = 1 + (f - 1) * s * s; put(N + k * RINGS + r, clamp(cx + du * q), clamp(cy + dv * q), -z * aspect * S * (1 - s), (1 - s) ** 1.6 * (dv > 0 ? 1 - 0.45 * clamp(dv / Math.hypot(du, dv)) : 1)); }
    });
    const index: number[] = [...TRIANGLES];
    OVAL.forEach((o, k) => {
      const k2 = (k + 1) % OVAL.length;
      let a = o, b = OVAL[k2];
      for (let r = 0; r < RINGS; r++) { const c = N + k * RINGS + r, d = N + k2 * RINGS + r; index.push(a, c, b, b, c, d); a = c; b = d; }
    });
    this.pos = new BufferAttribute(new Float32Array(this.base), 3);
    this.geo.setAttribute("position", this.pos); this.geo.setAttribute("uv", new BufferAttribute(uv, 2)); this.geo.setIndex(index);

    // weights: the chin and lower lip follow the jaw, the cheeks a little; the lips change their width
    for (let i = 0; i < N; i++) {
      const x = this.base[i * 3] - this.mid[0], y = this.base[i * 3 + 1] - this.mid[1], side = Math.abs(x) / (this.faceH * 0.36);
      this.jaw[i] = UPPER.has(i) ? 0 : y > 0.001 && !LOWER_IN.includes(i) ? Math.max(0, 0.3 - y / (this.faceH * 0.2)) * clamp(side - 0.35) * 0.8 : clamp(1.05 - side * side * 0.75) * (LIPS.has(i) ? Math.max(0.1, 1 - Math.min(1, Math.abs(x) / (this.lipW * 0.52)) ** 2.4) ** 0.6 : 1);
      this.lip[i] = LIPS.has(i) ? 1 : clamp(1 - (Math.hypot(x / (this.lipW * 0.5), y / (this.faceH * 0.1)) - 1) / 1.1) * 0.8;
    }
    const mat = new MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false, side: DoubleSide });
    const back = new Mesh(new PlaneGeometry(aspect * S, S), mat); back.position.set((0.5 - eyes[0]) * aspect * S, (eyes[1] - 0.5) * S, -0.004); back.renderOrder = 0;
    // inside of the mouth: dark, with teeth above and a tongue below
    const poly = [...UPPER_IN, ...LOWER_IN.slice(1, -1).reverse()];
    this.inner = new BufferAttribute(new Float32Array(poly.length * 3), 3); this.mouthGeo.setAttribute("position", this.inner);
    this.mouthGeo.setAttribute("uv", new BufferAttribute(new Float32Array(poly.length * 2), 2));
    this.mouthGeo.setIndex(ShapeUtils.triangulateShape(poly.map((_, i) => { const a = (i / poly.length) * Math.PI * 2; return new Vector2(-Math.cos(a), Math.sin(a)); }), []).flat());
    this.mouthTex = teeth(); const mouthMesh = new Mesh(this.mouthGeo, new MeshBasicMaterial({ map: this.mouthTex, side: DoubleSide, toneMapped: false, depthTest: false, transparent: true })); mouthMesh.renderOrder = 1;
    const face = new Mesh(this.geo, mat.clone()); (face.material as MeshBasicMaterial).depthTest = false; face.renderOrder = 2;
    for (const o of [back, mouthMesh, face]) o.frustumCulled = false;
    const board = new Group(); board.position.y = 1.55; board.add(back, mouthMesh, face); this.root.add(board);
    this.poly = poly;
    const top = 1.55 + eyes[1] * S, bottom = 1.55 - (1 - eyes[1]) * S, full = { y: (top + bottom) / 2, h: top - bottom };
    const fit = (y: number, h: number): Frame => { const hh = Math.min(h, full.h); return { h: hh, y: clamp(y, bottom + hh / 2, top - hh / 2) }; };
    this.frames = { head: fit(1.53, 0.42), upper: fit(1.42, 0.72), mid: fit(1.3, 1.05), full };
    this.shape(0);
  }
  private poly: number[];

  static async load(url: string, marksUrl: string): Promise<Photo> {
    const [img, marks] = await Promise.all([
      new Promise<HTMLImageElement>((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("The photo could not be loaded.")); i.src = url; }),
      fetch(marksUrl).then((r) => { if (!r.ok) throw new Error("The face points of this photo are missing. Choose the photo again in the Studio."); return r.json() as Promise<FaceMarks>; }),
    ]);
    const tex = new Texture(img); tex.colorSpace = SRGBColorSpace; tex.anisotropy = 8; tex.needsUpdate = true;
    return new Photo(tex, marks);
  }

  update(dt: number, lips: Float32Array | null, loud: number): void {
    dt = Math.min(dt, 0.1); this.t += dt; const t = this.t, m = mouth(lips);
    this.m.open = ease(this.m.open, m.open * (0.7 + loud * 0.5), dt, 0.032); this.m.wide = ease(this.m.wide, m.wide, dt, 0.05); this.m.round = ease(this.m.round, m.round, dt, 0.05);
    if (this.smileFor > 0 && (this.smileFor -= dt) <= 0) this.smileTo = 0;
    this.smile = ease(this.smile, this.smileTo, dt, 0.3); this.brow = ease(this.brow, (this.now === "hearing" ? 0.5 : this.now === "thinking" ? 0.8 : 0) + loud * 0.45, dt, 0.2);
    if ((this.wander.in -= dt) <= 0) this.wander = { x: between(-1, 1), y: between(-1, 1), in: between(0.9, 3.4) };
    this.nod = Math.max(0, this.nod - dt); this.shake = Math.max(0, this.shake - dt);
    const g = this.gaze ?? { x: this.wander.x * 0.5 + (this.now === "thinking" ? 0.6 : 0), y: this.wander.y * 0.4 + (this.now === "thinking" ? 0.7 : 0) };
    this.yaw = ease(this.yaw, g.x * 0.085 + drift(t, 1) * 0.05 + Math.sin(this.shake * 12) * 0.12 * Math.min(1, this.shake * 3), dt, 0.22);
    this.pitch = ease(this.pitch, -g.y * 0.05 + drift(t, 5) * 0.03 + Math.sin(this.nod * 11) * 0.1 * Math.min(1, this.nod * 3) + loud * 0.05 * Math.sin(t * 7.5), dt, 0.12);
    this.roll = ease(this.roll, drift(t, 3) * 0.028 + (this.now === "listening" || this.now === "hearing" ? 0.03 : 0), dt, 0.4);
    this.shape((this.shut = this.blink.update(dt)));
  }

  private shape(closed: number): void {
    const { base, hold, jaw, lip, m, smile } = this, out = this.pos.array as Float32Array, H = this.faceH, mx = this.mid[0];
    const drop = m.open * 0.1 * H, wide = 1 + m.wide * 0.09 - m.round * 0.25 + smile * 0.09;
    const tmp = new Float32Array(N * 2);
    for (let i = 0; i < N; i++) {
      let x = base[i * 3], y = base[i * 3 + 1];
      const w = lip[i], dx = x - mx;
      if (w > 0) { x += dx * (wide - 1) * w; y += smile * 0.03 * H * w * clamp((Math.abs(dx) / (this.lipW * 0.5)) ** 2, 0, 1.3); if (UPPER.has(i)) y += (m.open * 0.012 + m.round * 0.008) * H * (1 - clamp(Math.abs(dx) / (this.lipW * 0.5)) ** 2); }
      y -= drop * jaw[i];
      tmp[i * 2] = x; tmp[i * 2 + 1] = y;
    }
    for (const b of BROWS) tmp[b * 2 + 1] += this.brow * 0.018 * H;
    if (closed > 0) {
      for (const [u, l] of CREASE) { tmp[u * 2 + 1] += (tmp[l * 2 + 1] - tmp[u * 2 + 1]) * closed * 0.28; }
      for (const [u, l] of LIDS) { tmp[u * 2] += (tmp[l * 2] - tmp[u * 2]) * closed; tmp[u * 2 + 1] += (tmp[l * 2 + 1] - tmp[u * 2 + 1]) * closed; }
    }
    // turn the head about a point behind the face; the surroundings follow less and less
    const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), cp = Math.cos(this.pitch), sp = Math.sin(this.pitch), cr = Math.cos(this.roll), sr = Math.sin(this.roll), [ox, oy] = this.centre, py0 = oy - H * 0.35;
    for (let i = 0; i < hold.length; i++) {
      let x0 = base[i * 3], y0 = base[i * 3 + 1];
      const z0 = base[i * 3 + 2] + H * 0.32, h = hold[i];
      if (i < N) { x0 = tmp[i * 2]; y0 = tmp[i * 2 + 1]; } // the skin below the chin gives way when the jaw opens
      else { const o = OVAL[Math.floor((i - N) / RINGS)], s = (((i - N) % RINGS) + 1) / RINGS, k = (1 - s) ** 2.2; x0 += (tmp[o * 2] - base[o * 3]) * k; y0 += (tmp[o * 2 + 1] - base[o * 3 + 1]) * k; }
      let x = x0 - ox, y = y0 - py0, z = z0;
      [x, z] = [x * cy + z * sy, z * cy - x * sy]; [y, z] = [y * cp - z * sp, z * cp + y * sp]; [x, y] = [x * cr - y * sr, x * sr + y * cr];
      const persp = 1 + (z - z0) * 0.6;
      out[i * 3] = x0 + (x * persp + ox - x0) * h; out[i * 3 + 1] = y0 + (y * persp + py0 - y0) * h; out[i * 3 + 2] = 0.0;
    }
    this.pos.needsUpdate = true;
    const inn = this.inner.array as Float32Array, uv = this.mouthGeo.attributes.uv as BufferAttribute;
    const L = 78 * 3, R = 308 * 3, w = Math.max(1e-4, out[R] - out[L]), topY = out[13 * 3 + 1], unit = H * 0.13;
    this.poly.forEach((v, k) => { inn.set([out[v * 3], out[v * 3 + 1], 0], k * 3); uv.setXY(k, (out[v * 3] - out[L]) / w, 1 - clamp((topY - out[v * 3 + 1]) / unit, -0.05, 1)); });
    this.inner.needsUpdate = true; uv.needsUpdate = true;
  }

  cue(name: string): void {
    if (name.startsWith("face:")) { this.smileTo = name === "face:happy" ? 1 : name === "face:warm" ? 0.45 : name === "face:sad" ? -0.5 : 0; this.smileFor = 3; }
    else if (name === "nod" || name === "namaste" || name === "thumbs") { this.nod = 1.1; if (name !== "nod") this.cue("face:happy"); }
    else if (name === "shake" || name === "shrug") this.shake = name === "shake" ? 1.1 : 0.5;
    else if (name === "beat" || name === "wide" || name === "index") this.nod = Math.max(this.nod, 0.35);
  }
  state(s: State): void { this.now = s; if (s === "hearing") this.nod = 0.4; }
  /** A photo moves little; a head of metal and silicone may move more. */
  signals(out: Float32Array): void {
    const k = 130, x = this.gaze?.x ?? this.wander.x * 0.5; out[AT.turn] = this.yaw * k; out[AT.nod] = -this.pitch * k; out[AT.tilt] = -this.roll * k; out[AT.eyeX] = x * 14; out[AT.eyeY] = (this.gaze?.y ?? this.wander.y * 0.4) * 9 + (this.now === "thinking" ? 8 : 0);
    out[AT.lidL] = out[AT.lidR] = this.shut; out[AT.smile] = clamp(this.smile, -1, 1); out[AT.browL] = out[AT.browR] = clamp(this.brow); out[AT.breath] = 0.5 + 0.5 * Math.sin(this.t * 1.6);
  }
  look(at: Vector3 | null): void { this.gaze = at ? { x: clamp(at.x / Math.max(0.5, at.z), -1, 1), y: clamp((at.y - 1.55) / Math.max(0.5, at.z), -1, 1) } : null; }
  dispose(): void { this.tex.dispose(); this.mouthTex.dispose(); this.geo.dispose(); this.mouthGeo.dispose(); }
}

function teeth(): CanvasTexture {
  const c = document.createElement("canvas"); c.width = 256; c.height = 256; const g = c.getContext("2d")!;
  const d = g.createLinearGradient(0, 0, 0, 256); d.addColorStop(0, "#2a0b0c"); d.addColorStop(1, "#4a1516"); g.fillStyle = d; g.fillRect(0, 0, 256, 256);
  g.fillStyle = "#e9dfd3"; for (let i = 0; i < 8; i++) { const w = i === 3 || i === 4 ? 30 : i === 2 || i === 5 ? 25 : 21, x = 128 + [-92, -73, -53, -29, 1, 29, 52, 72][i] * 1.05; g.beginPath(); g.roundRect(x, -14, w, 62 - Math.abs(i - 3.5) * 5, 7); g.fill(); }
  const s = g.createLinearGradient(0, 0, 0, 60); s.addColorStop(0, "rgba(40,8,8,.75)"); s.addColorStop(1, "rgba(40,8,8,0)"); g.fillStyle = s; g.fillRect(0, 0, 256, 60);
  const t = g.createRadialGradient(128, 250, 10, 128, 250, 110); t.addColorStop(0, "#b4524f"); t.addColorStop(1, "rgba(120,40,40,0)"); g.fillStyle = t; g.fillRect(0, 120, 256, 136);
  const x = new CanvasTexture(c); x.colorSpace = SRGBColorSpace; void Color; return x;
}
