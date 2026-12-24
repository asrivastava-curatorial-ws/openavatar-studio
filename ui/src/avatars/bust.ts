/** Scans, busts and statues. They have no skeleton, so only the face, the head and the neck move; the rest stands still as it was made. */
import { Euler, Object3D, Quaternion, type Mesh, type Vector3 } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { VISEMES, type State } from "../common/protocol";
import { AT } from "./signals";
import { between, Blink, clamp, drift, ease, type Avatar, type Frame } from "./types";

/** Noted in the file when the model was added: height of the eyes, size of the face, extent of the model. */
export interface BustFacts { eye: number; face: number; top: number; bottom: number }

export class Bust implements Avatar {
  readonly root: Object3D;
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame>;
  readonly flat = false; readonly limbs = false;
  private shapes = new Map<string, [number[], number][]>(); private neck: Object3D | null = null; private head: Object3D | null = null; private rest = new Map<Object3D, Quaternion>();
  private t = Math.random() * 40; private blink = new Blink(); private now: State = "idle"; private smile = 0.12; private smileTo = 0.12; private smileFor = 0; private brow = 0; private nod = 0; private shake = 0;
  private dart = { x: 0, y: 0, in: 0.5 }; private shut = 0; private eyes = { x: 0, y: 0 };
  private yaw = 0; private pitch = 0; private roll = 0; private wander = { x: 0, y: 0, in: 1 }; private gaze: Vector3 | null = null; private beat = 0; private e = new Euler(); private q = new Quaternion();

  private constructor(scene: Object3D, private f: BustFacts, private energy: number) {
    this.root = scene;
    scene.traverse((o) => {
      const m = o as Mesh; m.frustumCulled = false;
      if (o.name === "OA_Neck") this.neck = o; if (o.name === "OA_Head") this.head = o;
      if (m.morphTargetDictionary && m.morphTargetInfluences) for (const [n, i] of Object.entries(m.morphTargetDictionary)) this.shapes.set(n, [...(this.shapes.get(n) ?? []), [m.morphTargetInfluences, i]]);
    });
    for (const b of [this.neck, this.head]) if (b) this.rest.set(b, b.quaternion.clone());
    const all = f.top - f.bottom, fit = (y: number, h: number): Frame => { const hh = Math.min(h, all * 1.12); return { h: hh, y: clamp(y, f.bottom + hh / 2 - all * 0.04, Math.max(f.bottom + hh / 2, f.top - hh / 2 + all * 0.05)) }; }, k = f.face / 0.185;
    this.frames = { head: fit(f.eye - 0.03 * k, 0.44 * k), upper: fit(f.eye - 0.17 * k, 0.78 * k), mid: fit(f.eye - 0.36 * k, 1.18 * k), full: { y: (f.top + f.bottom) / 2, h: all * 1.1 } };
  }

  static async load(url: string, energy: number): Promise<Bust> {
    const g = await new GLTFLoader().loadAsync(url); let f: BustFacts | null = null;
    g.scene.traverse((o) => { f ??= (o.userData as { bust?: BustFacts }).bust ?? null; });
    if (!f) throw new Error("This model was not prepared for speaking. Please add it again in the Studio.");
    return new Bust(g.scene, f, energy);
  }

  private set(n: string, v: number): void { for (const [a, i] of this.shapes.get(n) ?? []) a[i] = v; }
  update(dt: number, lips: Float32Array | null, loud: number): void {
    dt = Math.min(dt, 0.1); this.t += dt; const { t } = this;
    VISEMES.forEach((v, i) => { if (v !== "sil") this.set(`viseme_${v}`, lips ? lips[i] : 0); });
    if (this.smileFor > 0 && (this.smileFor -= dt) <= 0) this.smileTo = 0.12;
    this.smile = ease(this.smile, this.smileTo, dt, 0.3); this.brow = ease(this.brow, (this.now === "thinking" ? 0.6 : this.now === "hearing" ? 0.35 : 0.08) + loud * 0.4, dt, 0.18);
    const s = Math.max(0, this.smile) * (lips ? 0.45 : 1), sad = Math.max(0, -this.smile), shut = (this.shut = this.blink.update(dt));
    for (const e of ["Left", "Right"]) { this.set(`mouthSmile${e}`, s); this.set(`cheekSquint${e}`, s * 0.7); this.set(`mouthFrown${e}`, sad * 0.7); this.set(`eyeBlink${e}`, shut); }
    this.set("browInnerUp", clamp(this.brow));

    if ((this.wander.in -= dt) <= 0) this.wander = { x: between(-1, 1), y: between(-1, 1), in: between(1, 3.6) };
    this.nod = Math.max(0, this.nod - dt); this.shake = Math.max(0, this.shake - dt); this.beat = Math.max(0, this.beat - dt);
    const calm = this.now === "idle" ? 1 : 0.35, k = 0.6 + this.energy * 0.6, g = this.gaze, thinking = this.now === "thinking" ? 1 : 0;
    const wantYaw = g ? clamp(Math.atan2(g.x - this.root.position.x, Math.max(0.3, g.z - this.root.position.z)), -0.6, 0.6) : this.wander.x * 0.16 * calm * k + thinking * 0.2, wantPitch = g ? clamp(Math.atan2(this.f.eye - g.y, 1.2), -0.35, 0.35) : -this.wander.y * 0.07 * calm * k - thinking * 0.14;
    this.yaw = ease(this.yaw, wantYaw + drift(t, 1) * 0.05 * k + Math.sin(this.shake * 12) * 0.16 * Math.min(1, this.shake * 3), dt, 0.24);
    this.pitch = ease(this.pitch, wantPitch + drift(t, 5) * 0.025 * k + Math.sin(this.nod * 11) * 0.13 * Math.min(1, this.nod * 3) + loud * 0.05 * Math.sin(t * 7.5) + Math.sin(this.beat * 9) * 0.05, dt, 0.11);
    this.roll = ease(this.roll, drift(t, 3) * 0.035 * k + (this.now === "listening" || this.now === "hearing" ? 0.045 : 0), dt, 0.4);
    if ((this.dart.in -= dt) <= 0) this.dart = { x: between(-0.06, 0.06), y: between(-0.04, 0.04), in: between(0.4, 1.9) };
    const x = clamp((wantYaw - this.yaw) * 1.6 + this.dart.x, -1, 1), y = clamp((this.pitch - wantPitch) * 1.6 + this.dart.y, -1, 1); // the eyes go first, the head follows
    this.eyes = { x, y };
    this.set("eyeLookOutLeft", Math.max(0, x)); this.set("eyeLookInRight", Math.max(0, x)); this.set("eyeLookInLeft", Math.max(0, -x)); this.set("eyeLookOutRight", Math.max(0, -x));
    for (const e of ["Left", "Right"]) { this.set(`eyeLookUp${e}`, Math.max(0, y)); this.set(`eyeLookDown${e}`, Math.max(0, -y)); }
    for (const [b, part] of [[this.neck, 0.4], [this.head, 0.6]] as const) if (b) b.quaternion.copy(this.rest.get(b)!).multiply(this.q.setFromEuler(this.e.set(this.pitch * part, this.yaw * part, this.roll * part, "YXZ")));
  }
  cue(name: string): void {
    if (name.startsWith("face:")) { this.smileTo = name === "face:happy" ? 0.9 : name === "face:warm" ? 0.5 : name === "face:sad" ? -0.6 : 0.12; this.smileFor = 3.5; }
    else if (name === "nod" || name === "namaste" || name === "thumbs") { this.nod = 1.1; if (name !== "nod") this.cue("face:happy"); }
    else if (name === "shake" || name === "shrug") this.shake = name === "shake" ? 1.1 : 0.55;
    else this.beat = 0.7;
  }
  state(s: State): void { this.now = s; if (s === "hearing") this.nod = 0.5; }
  look(at: Vector3 | null): void { this.gaze = at; }
  signals(out: Float32Array): void {
    const deg = 180 / Math.PI; out[AT.turn] = this.yaw * deg; out[AT.nod] = -this.pitch * deg; out[AT.tilt] = -this.roll * deg; out[AT.eyeX] = this.eyes.x * 24; out[AT.eyeY] = this.eyes.y * 16; out[AT.lidL] = out[AT.lidR] = this.shut;
    out[AT.smile] = clamp((this.smile - 0.12) / 0.8, -1, 1); out[AT.browL] = out[AT.browR] = clamp(this.brow - 0.08); out[AT.breath] = 0.5 + 0.5 * Math.sin(this.t * 1.6);
  }
  dispose(): void { this.root.traverse((o) => { const m = o as Mesh; if (m.isMesh) { m.geometry.dispose(); for (const x of [m.material].flat()) { for (const v of Object.values(x)) if ((v as { isTexture?: boolean } | null)?.isTexture) (v as { dispose(): void }).dispose(); x.dispose(); } } }); this.root.removeFromParent(); }
}
