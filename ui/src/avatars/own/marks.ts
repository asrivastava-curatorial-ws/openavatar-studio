/** Looks at the model from the front, finds the face with the same finder as for photos, and puts its points onto the surface. */
import { AmbientLight, DirectionalLight, DoubleSide, Group, HemisphereLight, Matrix4, Mesh, MeshStandardMaterial, OrthographicCamera, Quaternion, Scene, Vector3, WebGLRenderer } from "three";
import { FaceFinder } from "../../studio/face";
import { bounds, type Piece } from "./rig";

/** 468 points in metres, in the space of the model: x, y, z after each other. */
export type Marks = Float32Array;
const SIZE = 768, GRID = 512;
export const mark = (m: Marks, i: number) => new Vector3(m[i * 3], m[i * 3 + 1], m[i * 3 + 2]);

export class Looker {
  private r = new WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }); private scene = new Scene(); private holder = new Group(); private cam = new OrthographicCamera(-1, 1, 1, -1, 0.01, 100);
  private sun = new DirectionalLight(0xffffff, 1.7);
  private constructor(private finder: FaceFinder) {
    this.r.setSize(SIZE, SIZE, false); this.r.setClearColor(0x808080); this.light(0);
    this.scene.add(this.holder, this.sun, new AmbientLight(0xffffff, 0.45), new HemisphereLight(0xffffff, 0x666666, 0.7));
  }
  private light(k: number): void { this.sun.position.fromArray([[0.35, 1, 1.5], [-0.9, 0.9, 1], [0.1, 0.35, 1.6]][k]); }
  static async open(): Promise<Looker> { return new Looker(await FaceFinder.open(1)); }
  async close(): Promise<void> { this.r.dispose(); await this.finder.close(); }

  show(pieces: Piece[]): void { // plain surfaces are shown in the colour of skin: the finder has learnt from photos
    this.holder.clear();
    for (const p of pieces) { const m = p.material as MeshStandardMaterial; this.holder.add(new Mesh(p.geometry, new MeshStandardMaterial({ map: m.map ?? null, color: m.map || p.geometry.attributes.color ? m.color ?? 0xffffff : 0xc79a7c, vertexColors: !!p.geometry.attributes.color, normalMap: m.normalMap ?? null, roughness: 0.9, alphaTest: m.transparent || m.alphaTest > 0 ? 0.5 : 0, side: DoubleSide }))); }
  }
  /** Face points in a square of the front view, in model units. Depth is only the finder's guess. */
  private async face(turn: Quaternion, x: number, y: number, side: number, deep: number): Promise<{ x: number; y: number; z: number }[] | null> {
    this.holder.quaternion.copy(turn); this.holder.updateMatrixWorld(true);
    const c = this.cam, h = side / 2; c.left = -h; c.right = h; c.top = h; c.bottom = -h; c.near = 0; c.far = deep * 4; c.position.set(x, y, deep * 2); c.updateProjectionMatrix();
    this.r.render(this.scene, c);
    const f = (await this.finder.find(this.r.domElement))[0];
    return f ? f.map((p) => ({ x: x + (p.x - 0.5) * side, y: y + (0.5 - p.y) * side, z: -p.z * side })) : null;
  }

  /** Which way does this scan look? Tries all sides, and models that lie on their back. */
  async direction(pieces: Piece[]): Promise<{ turn: Quaternion; x: number; y: number; size: number } | null> {
    this.show(pieces);
    const X = new Vector3(1, 0, 0), Y = new Vector3(0, 1, 0), Z = new Vector3(0, 0, 1), q = (a: Vector3, d: number) => new Quaternion().setFromAxisAngle(a, (d * Math.PI) / 180);
    let best: { turn: Quaternion; x: number; y: number; size: number; score: number } | null = null;
    for (const stand of [q(X, 0), q(X, -90), q(X, 90), q(Z, 90), q(Z, -90), q(X, 180)]) {
      for (const yaw of [0, 180, 90, -90]) {
        const turn = q(Y, yaw).multiply(stand), { lo, hi, topX } = this.box(pieces, turn), w = hi.x - lo.x, h = hi.y - lo.y, deep = Math.max(w, h, hi.z - lo.z);
        for (const part of [1, 0.5, 0.26, 0.15]) {
          const side = Math.max(w, h) * part * 1.08; if (part < 1 && side > Math.max(w, h)) continue;
          const f = await this.face(turn, part === 1 ? (lo.x + hi.x) / 2 : topX, part === 1 ? (lo.y + hi.y) / 2 : hi.y - side * 0.46, side, deep);
          if (!f) continue;
          const l = Math.hypot(f[234].x - f[1].x, f[234].y - f[1].y), r = Math.hypot(f[454].x - f[1].x, f[454].y - f[1].y), upright = (f[10].y - f[152].y) / Math.hypot(f[10].x - f[152].x, f[10].y - f[152].y), score = (Math.min(l, r) / Math.max(l, r)) * upright;
          if (upright > 0.5 && (!best || score > best.score)) best = { turn, x: (f[234].x + f[454].x) / 2, y: (f[10].y + f[152].y) / 2, size: Math.hypot(f[10].x - f[152].x, f[10].y - f[152].y), score };
          break;
        }
        if (best && best.score > 0.7) return best;
      }
      if (best) return best;
    }
    return best;
  }
  private box(pieces: Piece[], turn: Quaternion): { lo: Vector3; hi: Vector3; topX: number } {
    const lo = new Vector3().setScalar(Infinity), hi = new Vector3().setScalar(-Infinity), v = new Vector3(), pts: number[] = [];
    for (const { geometry: g } of pieces) { const p = g.attributes.position, step = Math.max(1, Math.floor(p.count / 6000)); for (let i = 0; i < p.count; i += step) { v.fromBufferAttribute(p, i).applyQuaternion(turn); lo.min(v); hi.max(v); pts.push(v.x, v.y); } }
    let s = 0, n = 0; const cut = hi.y - (hi.y - lo.y) * 0.12; for (let i = 0; i < pts.length; i += 2) if (pts[i + 1] > cut) { s += pts[i]; n++; }
    return { lo, hi, topX: n ? s / n : (lo.x + hi.x) / 2 };
  }

  /** Exact points on the surface. The model stands upright and looks forward; `x, y, size` say roughly where its face is. */
  async marks(pieces: Piece[], x: number, y: number, size: number): Promise<Marks | null> {
    this.show(pieces);
    const b = bounds(pieces), deep = Math.max(b.max.y - b.min.y, b.max.z - b.min.z, b.max.x - b.min.x), id = new Quaternion();
    const tall = (q: { x: number; y: number }[]) => Math.hypot(q[10].x - q[152].x, q[10].y - q[152].y), middle = (q: { x: number; y: number }[]): [number, number] => [(q[234].x + q[454].x) / 2, (q[10].y + q[152].y) / 2];
    let first: { x: number; y: number; z: number }[] | null = null;
    for (const [k, dy] of [[1.9, 0], [2.8, 0], [1.5, -0.15]]) if ((first = await this.face(id, x, y + size * dy, size * k, deep))) break;
    if (!first) return null;
    // look several times, in other light and from closer or farther, and keep the points that fit the surface best
    const [cx, cy] = middle(first), S = tall(first) * 2.2, front = depth(pieces, cx - S / 2, cy - S / 2, S); let best: { out: Marks; bad: number } | null = null;
    const weigh = (f: { x: number; y: number; z: number }[]) => {
      const H = tall(f), read = f.map((p) => front(p.x, p.y)), diff = read.map((z, i) => z - f[i].z).filter((v) => Number.isFinite(v)).sort((a, c) => a - c), mid = diff[diff.length >> 1] ?? 0, off = diff.map((v) => Math.abs(v - mid)).sort((a, c) => a - c), bad = diff.length < 300 ? 9 : off[Math.floor(off.length * 0.8)] / H;
      if (best && bad >= best.bad) return;
      const out = new Float32Array(468 * 3); f.forEach((p, i) => { const guess = p.z + mid, z = read[i]; out.set([p.x, p.y, Number.isFinite(z) && Math.abs(z - guess) < H * 0.14 ? z : guess], i * 3); }); best = { out, bad };
    };
    weigh(first);
    for (const k of [0, 1, 2]) for (const far of [1.45, 1.8, 2.4]) { this.light(k); const f = await this.face(id, cx, cy, tall(first) * far, deep); if (f) weigh(f); }
    this.light(0); return (best as { out: Marks } | null)?.out ?? null;
  }
}

/** The front of the model as heights above a grid: how far the first surface is at x, y. */
export function depth(pieces: { geometry: Piece["geometry"] }[], x0: number, y0: number, side: number): (x: number, y: number) => number {
  const z = new Float32Array(GRID * GRID).fill(-Infinity), k = GRID / side;
  for (const { geometry: g } of pieces) {
    const p = g.attributes.position.array, ix = g.index!.array;
    for (let t = 0; t < ix.length; t += 3) {
      const a = ix[t] * 3, b = ix[t + 1] * 3, c = ix[t + 2] * 3, ax = (p[a] - x0) * k, ay = (p[a + 1] - y0) * k, bx = (p[b] - x0) * k, by = (p[b + 1] - y0) * k, cx = (p[c] - x0) * k, cy = (p[c + 1] - y0) * k;
      const l = Math.max(0, Math.floor(Math.min(ax, bx, cx))), r = Math.min(GRID - 1, Math.ceil(Math.max(ax, bx, cx))), d = Math.max(0, Math.floor(Math.min(ay, by, cy))), u = Math.min(GRID - 1, Math.ceil(Math.max(ay, by, cy))); if (l > r || d > u) continue;
      const area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay); if (Math.abs(area) < 1e-9) continue;
      for (let yy = d; yy <= u; yy++) for (let xx = l; xx <= r; xx++) {
        const w0 = ((bx - xx) * (cy - yy) - (cx - xx) * (by - yy)) / area, w1 = ((cx - xx) * (ay - yy) - (ax - xx) * (cy - yy)) / area, w2 = 1 - w0 - w1; if (w0 < -1e-3 || w1 < -1e-3 || w2 < -1e-3) continue;
        const v = p[a + 2] * w0 + p[b + 2] * w1 + p[c + 2] * w2, i = yy * GRID + xx; if (v > z[i]) z[i] = v;
      }
    }
  }
  return (x, y) => { const i = Math.round((x - x0) * k), j = Math.round((y - y0) * k); return i < 0 || j < 0 || i >= GRID || j >= GRID ? -Infinity : z[j * GRID + i]; };
}
export const asMatrix = (q: Quaternion) => new Matrix4().makeRotationFromQuaternion(q);
