/** VRM characters, for example from VRoid Studio. Expressions, blinking and gaze come from the file; the body language from here. */
import { VRMLoaderPlugin, VRMUtils, type VRM, type VRMHumanBoneName } from "@pixiv/three-vrm";
import { Euler, Object3D, Quaternion, Vector3 } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import type { State } from "../common/protocol";
import { FINGERS, Posture, presentAxes, type Limb } from "./body";
import { AT } from "./signals";
import { between, Blink, clamp, drift, ease, type Avatar, type Frame } from "./types";

type Pose = Partial<Record<VRMHumanBoneName, [number, number, number]>>;
/** Closed fingers of the right hand, for pointing up and for a raised thumb. */
const curl = (fingers: string[]): Pose => Object.fromEntries(fingers.flatMap((f) => [[`right${f}Proximal`, [0, 0, 1.35]], [`right${f}Intermediate`, [0, 0, 1.7]], [`right${f}Distal`, [0, 0, 0.9]]])) as Pose;
/** Hands at rest are a little curved. */
const loose = Object.fromEntries((["left", "right"] as const).flatMap((s) => ["Index", "Middle", "Ring", "Little"].flatMap((f, i) => ["Proximal", "Intermediate", "Distal"].map((j) => [`${s}${f}${j}`, [0, 0, (s === "left" ? -1 : 1) * (0.14 + i * 0.05)]])))) as Pose;
const REST: Pose = { ...loose, leftUpperArm: [0.04, 0, -1.31], rightUpperArm: [0.04, 0, 1.31], leftLowerArm: [0, -0.22, 0], rightLowerArm: [0, 0.22, 0], leftHand: [0, 0, -0.08], rightHand: [0, 0, 0.08] };
const POSES: Record<string, { p: Pose; hold: number }> = {
  namaste: { hold: 1.9, p: { leftUpperArm: [-0.29, -0.74, -1.01], rightUpperArm: [-0.29, 0.74, 1.01], leftLowerArm: [-0.07, -1.83, -0.19], rightLowerArm: [-0.07, 1.83, 0.19], leftHand: [0.3, -0.4, 1.06], rightHand: [0.3, 0.4, -1.06] } },
  wave: { hold: 1.9, p: { rightUpperArm: [0, 0.2, 0.35], rightLowerArm: [0, 0.4, -1.75], rightHand: [0, 0, 0] } },
  index: { hold: 1.7, p: { rightUpperArm: [-0.21, 0.54, 0.83], rightLowerArm: [-0.1, 1.68, -0.32], rightHand: [0.87, -0.04, -0.79], ...curl(["Middle", "Ring", "Little"]) } },
  thumbs: { hold: 1.7, p: { rightUpperArm: [-0.68, 0.39, 1.26], rightLowerArm: [0.18, 1, -0.13], rightHand: [-0.6, -0.06, 0.28], ...curl(["Index", "Middle", "Ring", "Little"]) } },
  side: { hold: 1.7, p: { rightUpperArm: [0.15, 0.3, 0.98], rightLowerArm: [-0.8, 1.15, 0], rightHand: [-0.35, 0, 0] } },
  shrug: { hold: 1.8, p: { leftUpperArm: [0.1, -0.2, -0.98], rightUpperArm: [0.1, 0.2, 0.98], leftLowerArm: [-1.0, -1.35, 0], rightLowerArm: [-1.0, 1.35, 0], leftHand: [-0.4, 0, 0], rightHand: [-0.4, 0, 0], leftShoulder: [0, 0, 0.18], rightShoulder: [0, 0, -0.18] } },
  wide: { hold: 1.6, p: { leftUpperArm: [0.1, -0.35, -0.8], rightUpperArm: [0.1, 0.35, 0.8], leftLowerArm: [-0.8, -0.8, 0], rightLowerArm: [-0.8, 0.8, 0] } },
  think: { hold: 1.9, p: { rightUpperArm: [0.45, 0.7, 1.12], rightLowerArm: [0, 2.2, -0.55], rightHand: [0, 0, 0.2] } },
};
const BONES = [...new Set([...Object.keys(REST), ...Object.values(POSES).flatMap((x) => Object.keys(x.p))])] as VRMHumanBoneName[];
const MAP: [string, Partial<Record<number, number>>][] = [ // mouth expression from the 15 mouth shapes
  ["aa", { 0: 1, 1: 0.35, 7: 0.25, 8: 0.2, 10: 0.25, 11: 0.15, 12: 0.15 }], ["ih", { 2: 0.95, 6: 0.6, 8: 0.3, 9: 0.25, 11: 0.25 }], ["ee", { 1: 0.7, 7: 0.2, 10: 0.15 }], ["oh", { 3: 1, 12: 0.2 }], ["ou", { 4: 1, 12: 0.4, 13: 0.55 }],
];

export class Vrm implements Avatar {
  readonly root: Object3D;
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame>;
  readonly flat = false; readonly limbs = true;
  private t = Math.random() * 40;
  private blink = new Blink();
  private now: State = "idle";
  private rot = new Map<VRMHumanBoneName, Vector3>();
  private goal: { p: Pose; left: number } = { p: REST, left: 0 };
  private nod = 0; private shake = 0; private waving = 0; private happy = 0; private happyTo = 0; private sad = 0; private moodFor = 0;
  private target = new Object3D(); private headY: number; private wander = { x: 0, y: 0, in: 1 }; private gaze: Vector3 | null = null; private side = 1;
  private e = new Euler(); private q = new Quaternion(); private posture: Posture;

  private constructor(private vrm: VRM, private energy: number) {
    this.root = vrm.scene;
    const v = new Vector3();
    (vrm.humanoid.getNormalizedBoneNode("leftEye") ?? vrm.humanoid.getNormalizedBoneNode("head"))!.getWorldPosition(v);
    const eye = v.y + (vrm.humanoid.getNormalizedBoneNode("leftEye") ? 0 : 0.07), k = eye / 1.5;
    this.headY = eye;
    this.frames = { head: { y: eye, h: 0.5 * k + 0.06 }, upper: { y: eye - 0.16 * k, h: 0.86 * k }, mid: { y: eye - 0.34 * k, h: 1.22 * k }, full: { y: (eye + 0.2) / 2, h: (eye + 0.24) * 1.08 } };
    this.root.add(this.target);
    if (vrm.lookAt) vrm.lookAt.target = this.target;
    for (const b of BONES) this.rot.set(b, new Vector3(...(REST[b] ?? [0, 0, 0])));
    this.root.updateWorldMatrix(true, true); const h = vrm.humanoid, get = (n: string) => h.getRawBoneNode(n as VRMHumanBoneName), limb = (s: "left" | "right"): Limb | undefined => {
      const [arm, fore, hand] = [get(`${s}UpperArm`), get(`${s}LowerArm`), get(`${s}Hand`)]; if (!arm || !fore || !hand) return undefined;
      return { arm, fore, hand, fingers: Object.fromEntries(FINGERS.map((f) => [f, (f === "thumb" ? ["Metacarpal", "Proximal", "Distal"] : ["Proximal", "Intermediate", "Distal"]).map((j) => get(s + f[0].toUpperCase() + f.slice(1) + j))]).filter(([, l]) => (l as unknown[]).every(Boolean))) as Limb["fingers"] };
    };
    const chest = h.getNormalizedBoneNode("upperChest") ?? h.getNormalizedBoneNode("chest") ?? h.getNormalizedBoneNode("spine")!, head = h.getNormalizedBoneNode("head")!; // still in the pose of the file: arms out, looking ahead
    this.posture = new Posture({ root: this.root, chest, chestAxes: presentAxes(chest), head, headAxes: presentAxes(head), L: limb("left"), R: limb("right") });
  }

  static async load(url: string, energy: number): Promise<Vrm> {
    const loader = new GLTFLoader();
    loader.register((p) => new VRMLoaderPlugin(p));
    const gltf = await loader.loadAsync(url);
    const vrm = gltf.userData.vrm as VRM | undefined;
    if (!vrm?.humanoid) throw new Error("This file is not a VRM character.");
    VRMUtils.removeUnnecessaryVertices(gltf.scene);
    VRMUtils.combineSkeletons(gltf.scene);
    VRMUtils.rotateVRM0(vrm); // old files look the other way
    vrm.scene.traverse((o) => { o.frustumCulled = false; });
    return new Vrm(vrm, energy);
  }

  update(dt: number, lips: Float32Array | null, loud: number): void {
    dt = Math.min(dt, 0.1); this.t += dt;
    const { vrm, t } = this, ex = vrm.expressionManager;
    if (this.moodFor > 0 && (this.moodFor -= dt) <= 0) { this.happyTo = 0; this.sad = 0; }
    this.happy = ease(this.happy, this.happyTo, dt, 0.3);
    if (ex) {
      for (const [name, from] of MAP) { let v = 0; if (lips) for (const i in from) v += lips[+i] * from[+i]!; ex.setValue(name, clamp(v)); }
      ex.setValue("happy", this.happy * (lips ? 0.35 : 0.6)); ex.setValue("sad", this.sad * 0.5); ex.setValue("blink", this.happy > 0.9 && !lips ? 0 : this.blink.update(dt));
    }
    if ((this.wander.in -= dt) <= 0) this.wander = { x: between(-0.5, 0.5) * (this.now === "idle" ? 1 : 0.15), y: between(-0.25, 0.2) * (this.now === "idle" ? 1 : 0.2), in: between(0.7, 3) };
    if (this.gaze) this.target.position.copy(this.root.worldToLocal(this.gaze.clone()));
    else this.target.position.lerp(new Vector3(this.wander.x + (this.now === "thinking" ? 0.5 : 0), this.headY + this.wander.y + (this.now === "thinking" ? 0.6 : 0), 1.8), 1 - Math.exp(-dt / 0.08));

    if (this.goal.left > 0 && (this.goal.left -= dt) <= 0) this.goal = { p: REST, left: 0 };
    this.waving = Math.max(0, this.waving - dt); this.nod = Math.max(0, this.nod - dt); this.shake = Math.max(0, this.shake - dt);
    const flip = vrm.meta?.metaVersion === "0" ? -1 : 1; // the two file versions turn their arms the opposite way
    for (const [b, now] of this.rot) {
      const to = this.goal.p[b] ?? REST[b] ?? [0, 0, 0];
      now.x = ease(now.x, to[0], dt, 0.17); now.y = ease(now.y, to[1], dt, 0.17); now.z = ease(now.z, to[2], dt, 0.17);
      const wave = b === "rightLowerArm" && this.waving > 0 ? Math.sin(t * 9) * 0.3 : 0;
      vrm.humanoid.getNormalizedBoneNode(b)?.quaternion.setFromEuler(this.e.set(now.x * flip, now.y * (flip === 1 ? 1 : 1), (now.z + wave) * flip, "XYZ"));
    }
    const bone = (n: VRMHumanBoneName, x: number, y: number, z: number) => vrm.humanoid.getNormalizedBoneNode(n)?.quaternion.copy(this.q.setFromEuler(this.e.set(x * flip, y, z * flip)));
    const breathe = Math.sin(t * 1.6), turn = this.target.position.x * 0.12, listen = this.now === "listening" || this.now === "hearing" ? 0.06 : 0;
    bone("spine", 0.01 * breathe, drift(t, 2) * 0.04, drift(t, 5) * 0.02); bone("chest", 0.016 * breathe, turn * 0.4, 0);
    bone("neck", -0.02 + (this.now === "thinking" ? -0.08 : 0), turn, listen);
    bone("head", Math.sin(this.nod * 11) * 0.12 * Math.min(1, this.nod * 3) + loud * 0.05 * Math.sin(t * 8), turn + Math.sin(this.shake * 12) * 0.18 * Math.min(1, this.shake * 3), drift(t, 9) * 0.04 + listen);
    const hips = vrm.humanoid.getNormalizedBoneNode("hips"); if (hips) hips.rotation.y = drift(t, 4) * 0.05;
    vrm.update(dt);
  }

  cue(name: string): void {
    if (name.startsWith("face:")) { this.happyTo = name === "face:happy" ? 1 : name === "face:warm" ? 0.5 : 0; this.sad = name === "face:sad" ? 1 : 0; this.moodFor = 3.5; return; }
    if (name === "nod") { this.nod = 1.1; return; }
    if (name === "shake") { this.shake = 1.1; return; }
    if (name === "beat") {
      if (this.goal.left > 0) return;
      this.side = -this.side;
      const s = this.side, both = Math.random() < 0.3 + this.energy * 0.3, p: Pose = {};
      for (const k of both ? [1, -1] : [s]) {
        const L = k === 1 ? "left" : "right";
        p[`${L}UpperArm`] = [between(0.1, 0.3), -k * between(0.25, 0.6), -k * between(0.95, 1.15)]; p[`${L}LowerArm`] = [between(-0.7, 0), -k * between(1.0, 1.6), 0]; p[`${L}Hand`] = [between(-0.3, 0.1), 0, 0];
      }
      this.goal = { p, left: between(0.6, 1.1) };
      return;
    }
    const g = POSES[name];
    if (g) { this.goal = { p: g.p, left: g.hold }; if (name === "wave") this.waving = 1.8; }
  }
  state(s: State): void { this.now = s; if (s === "hearing") { this.goal = { p: REST, left: 0 }; this.nod = 0.6; } }
  look(at: Vector3 | null): void { this.gaze = at; }
  signals(out: Float32Array): void {
    this.posture.read(out); const ex = this.vrm.expressionManager, shut = clamp(ex?.getValue("blink") ?? 0), p = this.target.position, deg = 180 / Math.PI;
    out[AT.lidL] = out[AT.lidR] = shut; out[AT.smile] = clamp(this.happy - this.sad, -1, 1); out[AT.browL] = out[AT.browR] = this.now === "thinking" ? 0.6 : this.now === "hearing" ? 0.35 : 0; out[AT.breath] = 0.5 + 0.5 * Math.sin(this.t * 1.6);
    out[AT.eyeX] = clamp(Math.atan2(p.x, Math.max(0.3, p.z)) * deg - out[AT.turn] - out[AT.bodyTurn], -30, 30); out[AT.eyeY] = clamp(Math.atan2(p.y - this.headY, Math.hypot(p.x, p.z)) * deg - out[AT.nod], -20, 20);
  }
  dispose(): void { VRMUtils.deepDispose(this.root); this.root.removeFromParent(); }
}
