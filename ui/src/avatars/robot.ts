/** A friendly robot, built from simple shapes. Light enough for any PC, and bright shapes suit hologram fans. */
import { CanvasTexture, CapsuleGeometry, Color, CylinderGeometry, Group, Mesh, MeshBasicMaterial, MeshStandardMaterial, Object3D, SphereGeometry, SRGBColorSpace, TorusGeometry, Vector3 } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import type { Look, State } from "../common/protocol";
import { Posture, type Limb } from "./body";
import { AT } from "./signals";
import { between, Blink, clamp, drift, ease, mouth, type Avatar, type Frame } from "./types";

type Arm = { shoulder: Group; elbow: Group; hand: Group; side: 1 | -1 };
type ArmPose = [out: number, forward: number, bend: number, twist: number]; // radians

const REST: ArmPose = [0.16, 0.05, 0.35, 0];
const POSES: Record<string, { l?: ArmPose; r?: ArmPose; hold: number }> = {
  namaste: { l: [0.34, 0.75, 1.75, -0.72], r: [0.34, 0.75, 1.75, -0.72], hold: 1.7 },
  wave: { r: [2.35, 0.1, 0.65, 0.3], hold: 1.9 }, index: { r: [0.35, 1.05, 1.15, 0], hold: 1.6 }, thumbs: { r: [0.3, 0.9, 1.3, -0.2], hold: 1.6 },
  side: { r: [0.75, 0.45, 1.05, 0.5], hold: 1.6 }, shrug: { l: [0.7, 0.35, 1.45, 0.6], r: [0.7, 0.35, 1.45, 0.6], hold: 1.7 }, wide: { l: [1.15, 0.35, 0.5, 0.4], r: [1.15, 0.35, 0.5, 0.4], hold: 1.5 },
  think: { r: [0.35, 1.0, 2.15, -0.45], hold: 1.8 },
};

export class Robot implements Avatar {
  readonly root = new Group();
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame> = { head: { y: 1.2, h: 0.72 }, upper: { y: 1.03, h: 1.08 }, mid: { y: 0.92, h: 1.3 }, full: { y: 0.76, h: 1.72 } };
  readonly flat = false; readonly limbs = true;
  private body = new Group();
  private head = new Group();
  private arms: Arm[] = [];
  private face = document.createElement("canvas");
  private tex: CanvasTexture;
  private lamp: MeshBasicMaterial;
  private t = Math.random() * 50;
  private blink = new Blink();
  private now: State = "idle";
  private smile = 0.55; private smileTo = 0.55; private smileFor = 0;
  private pose: { l: ArmPose; r: ArmPose } = { l: [...REST], r: [...REST] };
  private goal: { l: ArmPose; r: ArmPose; left: number } = { l: REST, r: REST, left: 0 };
  private waving = 0; private nod = 0; private shake = 0; private last = "";
  private yaw = 0; private pitch = 0; private gaze: Vector3 | null = null; private wander = { x: 0, y: 0, in: 1 };
  private shut = 0; private posture!: Posture;
  private lipsOpen = 0; private lipsWide = 0; private lipsRound = 0;

  constructor(look: Look, private energy: number) {
    const c = { body: "#e9eef5", accent: "#2f81f7", dark: "#1c2530", glow: "#7ee7ff", ...(look.colours ?? {}) };
    const shell = new MeshStandardMaterial({ color: c.body, roughness: 0.32, metalness: 0.08 });
    const accent = new MeshStandardMaterial({ color: c.accent, roughness: 0.35, metalness: 0.15 });
    const dark = new MeshStandardMaterial({ color: c.dark, roughness: 0.5, metalness: 0.3 });
    this.glow = c.glow;
    this.lamp = new MeshBasicMaterial({ color: new Color(c.glow) });
    const add = (to: Object3D, g: ConstructorParameters<typeof Mesh>[0], m: ConstructorParameters<typeof Mesh>[1], x = 0, y = 0, z = 0) => { const k = new Mesh(g, m); k.position.set(x, y, z); to.add(k); return k; };

    // base and body
    add(this.root, new CylinderGeometry(0.2, 0.25, 0.1, 40), dark, 0, 0.05);
    add(this.root, new TorusGeometry(0.225, 0.012, 12, 48), this.lamp, 0, 0.1).rotation.x = Math.PI / 2;
    add(this.root, new CylinderGeometry(0.05, 0.06, 0.3, 24), dark, 0, 0.24);
    this.root.add(this.body);
    this.body.position.y = 0.38;
    add(this.body, new RoundedBoxGeometry(0.42, 0.44, 0.3, 8, 0.12), shell, 0, 0.24);
    add(this.body, new RoundedBoxGeometry(0.25, 0.2, 0.05, 6, 0.02), dark, 0, 0.27, 0.135);
    const badge = add(this.body, new CylinderGeometry(0.045, 0.045, 0.02, 32), this.lamp, 0, 0.27, 0.165); badge.rotation.x = Math.PI / 2;
    add(this.body, new TorusGeometry(0.175, 0.018, 12, 48), accent, 0, 0.03).rotation.x = Math.PI / 2;
    add(this.body, new CylinderGeometry(0.055, 0.07, 0.1, 24), dark, 0, 0.5);

    // head with a screen for a face
    this.head.position.y = 0.55;
    this.body.add(this.head);
    add(this.head, new RoundedBoxGeometry(0.52, 0.4, 0.36, 10, 0.15), shell, 0, 0.2);
    add(this.head, new RoundedBoxGeometry(0.44, 0.31, 0.06, 8, 0.03), dark, 0, 0.2, 0.158);
    this.face.width = 512; this.face.height = 352;
    this.tex = new CanvasTexture(this.face);
    this.tex.colorSpace = SRGBColorSpace;
    const screen = add(this.head, new RoundedBoxGeometry(0.41, 0.282, 0.012, 6, 0.006), new MeshBasicMaterial({ map: this.tex }), 0, 0.2, 0.187);
    screen.geometry.attributes.uv.needsUpdate = true;
    this.fitScreen(screen);
    for (const s of [-1, 1]) {
      const ear = add(this.head, new CylinderGeometry(0.075, 0.085, 0.06, 32), accent, s * 0.275, 0.2); ear.rotation.z = Math.PI / 2;
      add(this.head, new SphereGeometry(0.03, 20, 16), this.lamp, s * 0.312, 0.2);
    }
    add(this.head, new CylinderGeometry(0.008, 0.012, 0.12, 12), dark, 0, 0.45);
    add(this.head, new SphereGeometry(0.03, 20, 16), this.lamp, 0, 0.52);

    for (const side of [-1, 1] as const) {
      const shoulder = new Group(), elbow = new Group(), hand = new Group();
      shoulder.position.set(side * 0.245, 0.38, 0);
      add(shoulder, new SphereGeometry(0.065, 24, 18), accent);
      add(shoulder, new CapsuleGeometry(0.04, 0.14, 6, 18), shell, 0, -0.12);
      elbow.position.y = -0.22; shoulder.add(elbow);
      add(elbow, new SphereGeometry(0.043, 20, 16), dark);
      add(elbow, new CapsuleGeometry(0.036, 0.11, 6, 18), shell, 0, -0.1);
      hand.position.y = -0.2; elbow.add(hand);
      add(hand, new SphereGeometry(0.046, 20, 16), accent);
      for (const [x, z, len] of [[-0.024, 0.01, 0.045], [0.0, 0.018, 0.05], [0.024, 0.01, 0.045]] as const) add(hand, new CapsuleGeometry(0.0125, len, 4, 10), shell, x, -0.055, z);
      const thumb = add(hand, new CapsuleGeometry(0.013, 0.032, 4, 10), shell, -side * 0.045, -0.02, 0.012); thumb.rotation.z = side * -0.9;
      this.body.add(shoulder);
      this.arms.push({ shoulder, elbow, hand, side });
    }
    this.root.traverse((o) => { o.frustumCulled = false; });
    const [R, L] = this.arms.map((a): Limb => ({ arm: a.shoulder, fore: a.elbow, hand: a.hand, fingers: {} })), ahead = new Vector3(0, 0, 1), up = new Vector3(0, 1, 0);
    this.posture = new Posture({ root: this.root, chest: this.body, chestAxes: [ahead, up], head: this.head, headAxes: [ahead, up], L, R });
    this.draw(0);
  }
  private glow: string;

  private fitScreen(m: Mesh): void { // spread the picture over the front of the box
    const p = m.geometry.attributes.position, uv = m.geometry.attributes.uv;
    for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / 0.41 + 0.5, p.getY(i) / 0.282 + 0.5);
  }

  private draw(closed: number): void {
    const g = this.face.getContext("2d")!, w = 512, h = 352;
    g.fillStyle = "#070c12"; g.fillRect(0, 0, w, h);
    g.fillStyle = g.strokeStyle = this.glow; g.shadowColor = this.glow; g.shadowBlur = 22;
    const thinking = this.now === "thinking", gx = this.wander.x * 14, gy = -this.wander.y * 10 + (thinking ? -14 : 0);
    for (const s of [-1, 1]) {
      const x = 256 + s * 98 + gx, y = 132 + gy, tall = Math.max(5, 84 * (1 - closed) * (this.now === "hearing" ? 1.1 : 1));
      g.beginPath();
      if (this.smile > 0.8 && closed < 0.5) { g.lineWidth = 20; g.lineCap = "round"; g.arc(x, y + 18, 34, Math.PI * 1.12, Math.PI * 1.88); g.stroke(); }
      else { g.roundRect(x - 29, y - tall / 2, 58, tall, Math.min(29, tall / 2)); g.fill(); }
    }
    const open = this.lipsOpen, wide = 62 + this.lipsWide * 34 - this.lipsRound * 30, y = 258 + gy * 0.4;
    g.beginPath();
    if (open > 0.04) {
      const hgt = 14 + open * 62;
      g.roundRect(256 - wide + gx * 0.5, y - hgt / 2, wide * 2, hgt, Math.min(hgt / 2, 34)); g.fill();
    } else {
      const c = this.smile * 30; g.lineWidth = 11; g.lineCap = "round";
      g.moveTo(256 - 54, y - c * 0.35); g.quadraticCurveTo(256, y + c, 256 + 54, y - c * 0.35); g.stroke();
    }
    g.shadowBlur = 0;
    if (thinking) for (let i = 0; i < 3; i++) { g.globalAlpha = 0.35 + 0.65 * Math.max(0, Math.sin(this.t * 5 - i * 0.9)); g.beginPath(); g.arc(410 + i * 26, 52, 8, 0, 7); g.fill(); g.globalAlpha = 1; }
    this.tex.needsUpdate = true;
  }

  update(dt: number, lips: Float32Array | null, loud: number): void {
    dt = Math.min(dt, 0.1); this.t += dt;
    const m = mouth(lips), t = this.t;
    this.lipsOpen = ease(this.lipsOpen, m.open * (0.75 + loud * 0.5), dt, 0.028); this.lipsWide = ease(this.lipsWide, m.wide, dt, 0.045); this.lipsRound = ease(this.lipsRound, m.round, dt, 0.045);
    if (this.smileFor > 0 && (this.smileFor -= dt) <= 0) this.smileTo = 0.55;
    this.smile = ease(this.smile, this.smileTo, dt, 0.25);
    if ((this.wander.in -= dt) <= 0) this.wander = { x: between(-1, 1) * (this.now === "idle" ? 1 : 0.25), y: between(-0.6, 0.6) * (this.now === "idle" ? 1 : 0.3), in: between(0.8, 3.2) };
    this.draw((this.shut = this.blink.update(dt)));

    // body: breathing, swaying, turning towards the visitor
    let yaw = this.wander.x * 0.12 + drift(t, 3) * 0.05, pitch = this.wander.y * -0.05 + (this.now === "thinking" ? -0.12 : 0) + (this.now === "hearing" ? 0.05 : 0);
    if (this.gaze) {
      const d = this.root.worldToLocal(this.gaze.clone()).sub(new Vector3(0, 1.15, 0));
      yaw = clamp(Math.atan2(d.x, d.z), -0.8, 0.8); pitch = clamp(-Math.atan2(d.y, Math.hypot(d.x, d.z)), -0.4, 0.4);
    }
    this.yaw = ease(this.yaw, yaw, dt, 0.35); this.pitch = ease(this.pitch, pitch, dt, 0.35);
    this.nod = Math.max(0, this.nod - dt); this.shake = Math.max(0, this.shake - dt);
    this.head.rotation.set(this.pitch + Math.sin(this.nod * 11) * 0.13 * Math.min(1, this.nod * 3) + loud * 0.05 * Math.sin(t * 9), this.yaw * 0.7 + Math.sin(this.shake * 12) * 0.2 * Math.min(1, this.shake * 3), drift(t, 7) * 0.035 + (this.now === "listening" || this.now === "hearing" ? 0.07 : 0));
    this.body.rotation.set(0, this.yaw * 0.3, drift(t, 1) * 0.018);
    this.body.position.y = 0.38 + Math.sin(t * 1.7) * 0.007 + loud * 0.012;
    this.lamp.color.set(this.glow).multiplyScalar(0.75 + 0.25 * Math.sin(t * 2.2) + loud * 0.4);

    // arms glide between poses
    if (this.goal.left > 0 && (this.goal.left -= dt) <= 0) this.goal = { l: REST, r: REST, left: 0 };
    this.waving = Math.max(0, this.waving - dt);
    for (const a of this.arms) {
      const now = a.side === 1 ? this.pose.l : this.pose.r, to = a.side === 1 ? this.goal.l : this.goal.r;
      for (let i = 0; i < 4; i++) now[i] = ease(now[i], to[i], dt, 0.16);
      const w = a.side === -1 && this.waving > 0 ? Math.sin(t * 9) * 0.35 : 0;
      a.shoulder.rotation.set(-now[1] + drift(t, a.side) * 0.03, 0, a.side * now[0]);
      a.elbow.rotation.set(-now[2], 0, a.side * (now[3] + w));
      a.hand.rotation.set(-0.15, a.side * -0.2, 0);
    }
  }

  cue(name: string): void {
    if (name.startsWith("face:")) { this.smileTo = name === "face:happy" ? 1 : name === "face:sad" ? -0.5 : 0.75; this.smileFor = 3; return; }
    if (name === "nod") { this.nod = 1.1; return; }
    if (name === "shake") { this.shake = 1.1; return; }
    if (name === "beat") {
      if (this.goal.left > 0) return;
      const r = (): ArmPose => [between(0.25, 0.7), between(0.3, 0.8), between(0.9, 1.5), between(-0.2, 0.5)];
      this.last = this.last === "l" ? "r" : "l";
      const both = Math.random() < 0.35 * this.energy + 0.1;
      this.goal = { l: both || this.last === "l" ? r() : REST, r: both || this.last === "r" ? r() : REST, left: between(0.6, 1.1) };
      return;
    }
    const p = POSES[name];
    if (p) { this.goal = { l: p.l ?? REST, r: p.r ?? REST, left: p.hold }; if (name === "wave") this.waving = 1.8; }
  }

  state(s: State): void {
    this.now = s;
    if (s === "thinking") this.cue("think");
    if (s === "hearing") { this.goal = { l: REST, r: REST, left: 0 }; this.nod = 0.5; }
  }
  look(at: Vector3 | null): void { this.gaze = at; }
  signals(out: Float32Array): void {
    this.posture.read(out); out[AT.lidL] = out[AT.lidR] = this.shut; out[AT.smile] = clamp((this.smile - 0.55) / 0.45, -1, 1); out[AT.browL] = out[AT.browR] = this.now === "thinking" ? 0.6 : this.now === "hearing" ? 0.35 : 0;
    out[AT.eyeX] = this.wander.x * 11; out[AT.eyeY] = this.wander.y * 8 + (this.now === "thinking" ? 10 : 0); out[AT.breath] = 0.5 + 0.5 * Math.sin(this.t * 1.7);
  }
  dispose(): void { this.tex.dispose(); this.root.traverse((o) => { if (o instanceof Mesh) { o.geometry.dispose(); (o.material as MeshStandardMaterial).dispose(); } }); }
}
