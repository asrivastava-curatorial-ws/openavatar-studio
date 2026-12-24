/** The physical figure as a jointed doll: every joint turns exactly as signals.ts describes it, so it shows what a real mechanism would do. */
import { BufferAttribute, BufferGeometry, CapsuleGeometry, Color, CylinderGeometry, DoubleSide, Group, Mesh, MeshStandardMaterial, Object3D, SphereGeometry, TorusGeometry, Vector3 } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { AT, REST } from "../avatars/signals";

const RAD = Math.PI / 180, SHELL = "#c9d2dc", DARK = "#2b333d", RING = "#2f81f7", SKIN = "#dfe5ec";
/** Which movements belong to which joint: for the coloured rings and for picking a motor in the picture. */
export const JOINTS: Record<string, string[]> = {
  jaw: ["jaw"], mouth: ["wide", "round", "smile", "press"], upper: ["upper"], lower: ["lower"], eyes: ["eyeX", "eyeY"], lids: ["lidL", "lidR"], brows: ["browL", "browR"], neck: ["turn", "nod", "tilt"], body: ["bodyTurn", "bodyLean", "bodyTilt"], chest: ["breath"],
  ...Object.fromEntries(["L", "R"].flatMap((s) => [[`shoulder${s}`, [`forward${s}`, `out${s}`]], [`arm${s}`, [`twist${s}`]], [`elbow${s}`, [`elbow${s}`]], [`fore${s}`, [`fore${s}`]], [`wrist${s}`, [`wrist${s}`, `side${s}`]], [`hand${s}`, ["thumb", "index", "middle", "ring", "little"].map((f) => f + s)]])),
};
const OF: Record<string, string> = Object.fromEntries(Object.entries(JOINTS).flatMap(([j, l]) => l.map((s) => [s, j])));
export const jointOf = (signal: string): string | undefined => OF[signal];

// ---------------------------------------------------------------- the head: cross-sections one above the other, with a nose, brows and hollows for the eyes
type Row = [y: number, wide: number, front: number, back: number];
const between = (rows: Row[], y: number, k: 1 | 2 | 3) => { let i = 1; while (i < rows.length - 1 && y > rows[i][0]) i++; const a = rows[Math.max(0, i - 2)], b = rows[i - 1], c = rows[i], d = rows[Math.min(rows.length - 1, i + 1)], t = Math.min(1, Math.max(0, (y - b[0]) / (c[0] - b[0]))), m = ((c[k] - a[k]) / (c[0] - a[0] || 1)) * (c[0] - b[0]), n = ((d[k] - b[k]) / (d[0] - b[0] || 1)) * (c[0] - b[0]); return (2 * t ** 3 - 3 * t * t + 1) * b[k] + (t ** 3 - 2 * t * t + t) * m + (3 * t * t - 2 * t ** 3) * c[k] + (t ** 3 - t * t) * n; };
const bell = (d: number, w: number) => Math.exp(-((d / w) ** 2)), smooth = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
function relief(x: number, y: number): number {
  const s = Math.abs(x);
  return -0.0165 * bell(s - 0.0305, 0.0185) * bell(y - 0.146, 0.0135) + 0.0235 * bell(x, 0.0085 + 0.004 * smooth(0.135, 0.108, y)) * smooth(0.098, 0.107, y) * (1 - smooth(0.108, 0.162, y)) + 0.0045 * bell(s - 0.031, 0.021) * bell(y - 0.17, 0.0095) + 0.0045 * bell(s - 0.043, 0.02) * bell(y - 0.112, 0.018);
}
function loft(rows: Row[], up: number[], round: number, from: number, to: number, carve: boolean): BufferGeometry {
  const pos: number[] = [], ix: number[] = [];
  for (const y of up) for (let i = 0; i <= round; i++) { const a = from + ((to - from) * i) / round, c = Math.sin(a), d = Math.cos(a), bend = (v: number) => Math.sign(v) * Math.abs(v) ** 0.92, x = Math.max(0, between(rows, y, 1)) * bend(c), z = Math.max(0, between(rows, y, d > 0 ? 2 : 3)) * bend(d); pos.push(x, y, z + (carve && d > 0 ? relief(x, y) * smooth(0, 0.35, d) : 0)); }
  for (let r = 0; r < up.length - 1; r++) for (let i = 0; i < round; i++) { const a = r * (round + 1) + i, b = a + round + 1; ix.push(a, a + 1, b, b, a + 1, b + 1); }
  const g = new BufferGeometry(); g.setAttribute("position", new BufferAttribute(new Float32Array(pos), 3)); g.setIndex(ix); g.computeVertexNormals();
  if (to - from > 6.2) { const n = g.getAttribute("normal") as BufferAttribute; for (let r = 0; r < up.length; r++) { const a = r * (round + 1), b = a + round, v = new Vector3(n.getX(a) + n.getX(b), n.getY(a) + n.getY(b), n.getZ(a) + n.getZ(b)).normalize(); n.setXYZ(a, v.x, v.y, v.z); n.setXYZ(b, v.x, v.y, v.z); } } // no seam at the back
  return g;
}
const steps = (a: number, b: number, n: number) => Array.from({ length: n + 1 }, (_, i) => a + ((b - a) * i) / n);
const skull = () => loft([[0.052, 0.03, 0.03, 0.045], [0.066, 0.053, 0.062, 0.066], [0.0815, 0.063, 0.083, 0.078], [0.088, 0.0665, 0.0885, 0.082], [0.11, 0.0715, 0.0885, 0.091], [0.146, 0.0755, 0.0845, 0.099], [0.172, 0.0775, 0.0875, 0.1], [0.205, 0.0735, 0.081, 0.093], [0.2255, 0.0632, 0.0675, 0.0795], [0.2405, 0.0492, 0.0512, 0.0615], [0.2505, 0.0322, 0.0328, 0.0398], [0.2552, 0.0186, 0.0188, 0.0228], [0.2572, 0.0085, 0.0085, 0.0102], [0.2577, 0.0002, 0.0002, 0.0002]], [...steps(0.052, 0.09, 12), ...steps(0.0915, 0.18, 58), ...steps(0.183, 0.245, 20), ...steps(0.2462, 0.2577, 18)], 128, -Math.PI, Math.PI, true);
const chin = () => loft([[0.0145, 0.001, 0.04, 0.001], [0.0165, 0.02, 0.064, 0.001], [0.022, 0.034, 0.0765, 0.004], [0.034, 0.0475, 0.0865, 0.008], [0.05, 0.0575, 0.0875, 0.012], [0.066, 0.0645, 0.0878, 0.014], [0.0845, 0.0695, 0.089, 0.014]], steps(0.0145, 0.0815, 30), 72, -Math.PI * 0.54, Math.PI * 0.54, false);

interface Arm { shoulder: Group; twist: Group; elbow: Group; fore: Group; wrist: Group; fingers: Group[][]; side: 1 | -1 }

export class Mannequin {
  readonly root = new Group();
  private body = new Group(); private chest = new Group(); private neck = new Group(); private jaw = new Group(); private eyes: Group[] = []; private lids: Group[] = []; private brows: Mesh[] = []; private arms: Arm[] = [];
  private lips: Mesh; private inner: Mesh; private rings = new Map<string, MeshStandardMaterial[]>(); private parts: Mesh[] = [];
  private mats = { shell: new MeshStandardMaterial({ color: SHELL, roughness: 0.42, metalness: 0.05 }), skin: new MeshStandardMaterial({ color: SKIN, roughness: 0.46, side: DoubleSide }), dark: new MeshStandardMaterial({ color: DARK, roughness: 0.45, metalness: 0.4 }), white: new MeshStandardMaterial({ color: "#ffffff", roughness: 0.18 }), iris: new MeshStandardMaterial({ color: "#23384f", roughness: 0.25 }), lip: new MeshStandardMaterial({ color: "#a8656a", roughness: 0.55 }), mouth: new MeshStandardMaterial({ color: "#2a1215", roughness: 0.9 }) };

  constructor() {
    const { shell, skin, dark, white, iris, lip, mouth } = this.mats, r = this.root;
    this.add(r, new CylinderGeometry(0.2, 0.235, 0.05, 48), dark, 0, 0.785); this.add(r, new CylinderGeometry(0.045, 0.055, 0.14, 24), dark, 0, 0.87);
    this.body.position.y = 0.94; r.add(this.body);
    this.add(this.body, new RoundedBoxGeometry(0.27, 0.15, 0.17, 6, 0.06), shell, 0, 0.05); this.add(this.body, new CylinderGeometry(0.075, 0.085, 0.12, 28), dark, 0, 0.16); this.ring("body", this.body, 0.09, 0.012, 0, 0.125);
    this.chest.position.y = 0.33; this.body.add(this.chest); this.add(this.chest, new RoundedBoxGeometry(0.34, 0.28, 0.19, 8, 0.085), shell, 0, 0); this.ring("chest", this.chest, 0.045, 0.007, 0, 0.02, 0.097).rotation.x = 0;
    this.add(this.body, new CylinderGeometry(0.043, 0.052, 0.1, 24), dark, 0, 0.51);

    const h = this.neck; h.position.y = 0.565; this.body.add(h); this.ring("neck", h, 0.052, 0.009, 0, -0.012);
    this.add(h, new CylinderGeometry(0.034, 0.041, 0.13, 28), dark, 0, 0.045, -0.014); this.add(h, skull(), skin);
    for (const s of [-1, 1]) { const ear = this.add(h, new SphereGeometry(0.019, 24, 16), skin, s * 0.0765, 0.13, -0.004); ear.scale.set(0.36, 1.25, 0.8); ear.rotation.y = s * 0.3; }
    for (const s of [1, -1]) { // the figure's own left first
      const eye = new Group(), lid = new Group(), x = s * 0.0305, y = 0.146, z = 0.0615; eye.position.set(x, y, z); lid.position.set(x, y, z); h.add(eye, lid);
      this.add(eye, new SphereGeometry(0.0158, 32, 24), white); const i = this.add(eye, new SphereGeometry(0.0084, 24, 16), iris, 0, 0, 0.0108); i.scale.z = 0.62;
      this.add(lid, new SphereGeometry(0.0171, 32, 18, 0, Math.PI * 2, 0, Math.PI / 2), skin); this.eyes.push(eye); this.lids.push(lid);
      const low = this.add(h, new SphereGeometry(0.0169, 32, 14, 0, Math.PI * 2, 0, Math.PI / 2), skin, x, y, z); low.rotation.x = Math.PI + 0.5;
      const brow = this.add(h, new TorusGeometry(0.034, 0.0029, 10, 24, 0.86), dark, x, y + 0.029, z + 0.0262); brow.geometry.rotateZ(Math.PI / 2 - 0.43).translate(0, -0.034, 0); brow.rotation.y = s * 0.3; this.brows.push(brow);
    }
    this.jaw.position.set(0, 0.112, 0.004); h.add(this.jaw); this.add(this.jaw, chin(), skin, 0, -0.112, -0.004);
    this.inner = this.add(h, new SphereGeometry(1, 28, 18), mouth, 0, 0.078, 0.0835); this.lips = new Mesh(new BufferGeometry(), lip); this.lips.position.set(0, 0.078, 0.0885); h.add(this.lips);
    this.ring("jaw", this.jaw, 0.0095, 0.0036, 0.0735, 0, 0).rotation.set(0, Math.PI / 2, 0); this.ring("jaw", this.jaw, 0.0095, 0.0036, -0.0735, 0, 0).rotation.set(0, Math.PI / 2, 0);

    for (const side of [1, -1] as const) {
      const n = side === 1 ? "L" : "R", shoulder = new Group(), twist = new Group(), elbow = new Group(), fore = new Group(), wrist = new Group(), fingers: Group[][] = [];
      shoulder.position.set(side * 0.215, 0.425, 0); this.body.add(shoulder); this.add(shoulder, new SphereGeometry(0.052, 30, 22), dark); this.ring(`shoulder${n}`, shoulder, 0.052, 0.008, 0, 0).rotation.set(0, Math.PI / 2, 0);
      shoulder.add(twist); this.add(twist, new CapsuleGeometry(0.04, 0.16, 8, 24), shell, 0, -0.145); this.ring(`arm${n}`, twist, 0.041, 0.006, 0, -0.08);
      elbow.position.y = -0.275; twist.add(elbow); this.add(elbow, new SphereGeometry(0.037, 26, 18), dark); this.ring(`elbow${n}`, elbow, 0.037, 0.007, 0, 0).rotation.set(0, Math.PI / 2, 0);
      elbow.add(fore); const lower = this.add(fore, new CapsuleGeometry(0.031, 0.15, 8, 24), shell, 0, -0.13); lower.scale.set(1, 1, 1.05); this.ring(`fore${n}`, fore, 0.0325, 0.0055, 0, -0.17);
      wrist.position.y = -0.245; fore.add(wrist); this.add(wrist, new SphereGeometry(0.022, 20, 14), dark); this.ring(`wrist${n}`, wrist, 0.022, 0.0045, 0, 0).rotation.set(0, Math.PI / 2, 0);
      this.add(wrist, new RoundedBoxGeometry(0.026, 0.078, 0.074, 5, 0.012), shell, 0, -0.062); this.ring(`hand${n}`, wrist, 0.012, 0.003, side * 0.0135, -0.06).rotation.set(0, Math.PI / 2, 0);
      for (const [z, len, y] of [[0.029, 0.036, -0.1], [0.0098, 0.04, -0.103], [-0.0096, 0.037, -0.1], [-0.028, 0.03, -0.094]]) fingers.push(this.finger(wrist, new Vector3(0, y, z), len));
      const base = new Group(); base.position.set(-side * 0.004, -0.032, 0.036); base.rotation.set(-0.62, 0, -side * 0.38); wrist.add(base); fingers.unshift(this.finger(base, new Vector3(), 0.032));
      this.arms.push({ shoulder, twist, elbow, fore, wrist, fingers, side });
    }
    this.root.traverse((o) => { o.frustumCulled = false; });
    this.pose(REST);
  }

  private add(to: Object3D, g: BufferGeometry, m: MeshStandardMaterial, x = 0, y = 0, z = 0): Mesh { const k = new Mesh(g, m); k.position.set(x, y, z); to.add(k); this.parts.push(k); return k; }
  /** A ring marks a joint; it lights up when a motor moves it. */
  private ring(joint: string, to: Object3D, r: number, thick: number, x: number, y: number, z = 0): Mesh {
    const m = new MeshStandardMaterial({ color: DARK, roughness: 0.4, metalness: 0.2 }); this.rings.set(joint, [...(this.rings.get(joint) ?? []), m]);
    const k = this.add(to, new TorusGeometry(r, thick, 14, 40), m, x, y, z); k.rotation.x = Math.PI / 2; return k;
  }
  private finger(to: Object3D, at: Vector3, len: number): Group[] {
    const out: Group[] = []; let on = to, p = at;
    for (const [k, r] of [[1, 0.0088], [0.72, 0.0081], [0.56, 0.0074]]) { const g = new Group(); g.position.copy(p); on.add(g); const l = len * k; this.add(g, new CapsuleGeometry(r, l * 0.72, 5, 12), this.mats.shell, 0, -l / 2); out.push(g); on = g; p = new Vector3(0, -l, 0); }
    return out;
  }

  /** Joints with a motor are blue, the chosen one is orange. */
  mark(moving: Iterable<string>, chosen: string[] = []): void {
    const on = new Set([...moving].map(jointOf)), pick = new Set(chosen.map(jointOf));
    for (const [j, list] of this.rings) for (const m of list) { const c = pick.has(j) ? "#f0883e" : on.has(j) ? RING : DARK; m.color.set(c); m.emissive.set(c === DARK ? "#000000" : c); m.emissiveIntensity = c === DARK ? 0 : pick.has(j) ? 0.75 : 0.32; }
    const tint = (m: MeshStandardMaterial, j: string, plain: string) => { m.color.set(plain); if (pick.has(j)) m.color.lerp(new Color("#f0883e"), 0.6); };
    tint(this.mats.lip, "mouth", "#a8656a"); tint(this.mats.iris, "eyes", "#23384f");
  }

  pose(v: ArrayLike<number>): void {
    const g = (s: string) => v[AT[s]], set = (o: Object3D, x: number, y: number, z: number, order: "XYZ" | "YXZ" = "YXZ") => o.rotation.set(x * RAD, y * RAD, z * RAD, order);
    set(this.body, g("bodyLean"), g("bodyTurn"), -g("bodyTilt")); const air = 1 + (g("breath") - 0.3) * 0.045; this.chest.scale.set(1, 1, 1 + (air - 1) * 1.6); this.chest.position.y = 0.33 + (air - 1) * 0.05;
    set(this.neck, -g("nod"), g("turn"), -g("tilt"));
    this.eyes.forEach((e) => set(e, -g("eyeY"), g("eyeX"), 0));
    this.lids.forEach((l, i) => { l.rotation.x = -0.5 + g(i ? "lidR" : "lidL") * 1.42 - Math.min(0, g("eyeY")) * 0.6 * RAD; });
    this.brows.forEach((b, i) => { const x = g(i ? "browR" : "browL"); b.position.y = 0.175 + x * 0.007; b.rotation.z = (i ? 1 : -1) * Math.min(0, x) * 0.26 - (i ? 1 : -1) * Math.max(0, x) * 0.08; });
    const jaw = g("jaw"), wide = g("wide"), round = g("round"), smile = g("smile"); this.jaw.rotation.x = jaw * 0.36; this.mouth(jaw, wide, round, smile, g("upper"), g("lower"), g("press"));
    for (const a of this.arms) {
      const n = a.side === 1 ? "L" : "R", s = a.side, k = (x: string) => g(x + n);
      set(a.shoulder, -k("forward"), 0, s * k("out"), "XYZ"); set(a.twist, 0, -s * k("twist"), 0); set(a.elbow, -k("elbow"), 0, 0); set(a.fore, 0, -s * k("fore"), 0);
      a.wrist.rotation.set(-k("side") * RAD, 0, -s * k("wrist") * RAD, "ZYX");
      ["thumb", "index", "middle", "ring", "little"].forEach((f, i) => { const c = k(f); a.fingers[i].forEach((j, q) => { j.rotation.z = -s * c * (i ? [1.25, 1.5, 0.8][q] : [0.55, 0.7, 0.7][q]); }); });
    }
  }

  /** Lips as a soft ring around the opening. */
  private mouth(jaw: number, wide: number, round: number, smile: number, upper: number, lower: number, press: number): void {
    const N = 40, M = 8, w = 0.0225 * (1 + 0.3 * wide + 0.14 * Math.max(0, smile) - 0.42 * round), up = 0.0012 + 0.006 * upper + 0.004 * round + 0.0025 * jaw, down = 0.0012 + 0.026 * jaw + 0.005 * lower + 0.004 * round, fat = 0.0042 * (1 + 0.35 * round - 0.45 * press), out = 0.006 * round, curve = 0.0065 * smile;
    const g = this.lips.geometry; let p = g.getAttribute("position") as BufferAttribute | undefined;
    if (!p) { p = new BufferAttribute(new Float32Array(N * M * 3), 3); g.setAttribute("position", p); const ix: number[] = []; for (let i = 0; i < N; i++) for (let k = 0; k < M; k++) { const a = i * M + k, b = ((i + 1) % N) * M + k, c = ((i + 1) % N) * M + ((k + 1) % M), d = i * M + ((k + 1) % M); ix.push(a, b, c, a, c, d); } g.setIndex(ix); }
    for (let i = 0; i < N; i++) {
      const t = (i / N) * 2 * Math.PI, c = Math.cos(t), s = Math.sin(t), x = w * c, y = (s > 0 ? up : down) * s + curve * c * c, z = -14 * x * x + out + 0.002 * Math.abs(s) - (s < 0 ? jaw * 0.006 * -s : 0), r = fat * (0.5 + 0.5 * Math.abs(s)) * (s < 0 ? 1.15 : 1);
      for (let k = 0; k < M; k++) { const q = (k / M) * 2 * Math.PI, d = Math.cos(q) * r; p.setXYZ(i * M + k, x + d * c * 0.7, y + d * (s >= 0 ? 1 : -1) * (0.35 + 0.65 * Math.abs(s)), z + Math.sin(q) * r); }
    }
    p.needsUpdate = true; g.computeVertexNormals();
    this.inner.scale.set(w * 0.96, (up + down) / 2 + 0.0006, 0.006); this.inner.position.y = 0.078 + (up - down) / 2 + curve * 0.3;
  }

  /** How far the hands reach to the side, seen from an angle: the picture gets wider when the arms are spread. */
  reach(turn: number): number { let most = 0; const p = new Vector3(); this.root.updateMatrixWorld(); for (const a of this.arms) for (const o of [a.elbow, a.wrist]) { o.getWorldPosition(p); most = Math.max(most, Math.abs(p.x * Math.cos(turn) - p.z * Math.sin(turn)) + (o === a.wrist ? 0.15 : 0.04)); } return most; }

  /** The joint under the pointer, for choosing a motor by clicking. */
  pick(hit: Object3D): string | undefined {
    for (const [j, o] of [["jaw", this.jaw], ["lids", this.lids[0]], ["lids", this.lids[1]], ["eyes", this.eyes[0]], ["eyes", this.eyes[1]], ["mouth", this.lips], ["mouth", this.inner], ["brows", this.brows[0]], ["brows", this.brows[1]], ...this.arms.flatMap((a) => { const n = a.side === 1 ? "L" : "R"; return [[`hand${n}`, a.fingers[0][0]], [`hand${n}`, a.fingers[1][0]], [`hand${n}`, a.fingers[2][0]], [`hand${n}`, a.fingers[3][0]], [`hand${n}`, a.fingers[4][0]], [`wrist${n}`, a.wrist], [`fore${n}`, a.fore], [`elbow${n}`, a.elbow], [`arm${n}`, a.twist], [`shoulder${n}`, a.shoulder]] as [string, Object3D][]; }), ["neck", this.neck], ["chest", this.chest], ["body", this.body]] as [string, Object3D][])
      for (let x: Object3D | null = hit; x; x = x.parent) if (x === o) return j;
    return undefined;
  }
  dispose(): void { for (const m of [...this.parts, this.lips]) m.geometry.dispose(); for (const m of Object.values(this.mats)) m.dispose(); for (const l of this.rings.values()) for (const m of l) m.dispose(); }
}
