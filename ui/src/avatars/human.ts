/** Realistic full-body characters. TalkingHead (Mika Suominen, MIT) moves the body and hands; eye contact and smile are done here. */
import { TalkingHead } from "@met4citizen/talkinghead";
import { Object3D, PerspectiveCamera, Quaternion, Scene, SkinnedMesh, Vector3 } from "three";
import { VISEMES, type State } from "../common/protocol";
import { boundAxes, FINGERS, Posture, type Limb } from "./body";
import { ARKIT } from "./own/names";
import { AT } from "./signals";
import { between, clamp, ease, type Avatar, type Frame } from "./types";

const GESTURES: Record<string, [string, number]> = {
  namaste: ["namaste", 2.0], wave: ["handup", 1.8], index: ["index", 1.8], thumbs: ["thumbup", 1.8], side: ["side", 1.8], shrug: ["shrug", 2.2],
};
// how much of its attention the avatar gives the visitor
const ATTENTION: Record<State, number> = { idle: 0.7, listening: 0.95, hearing: 1, thinking: 0.12, speaking: 0.88, resting: 0.1, asleep: 0 };
// The round and open mouth shapes of most models are too shy to be seen across a gallery. These face shapes help: [shape, [[mouth shape, share], ...]]
const at = (v: (typeof VISEMES)[number]) => VISEMES.indexOf(v);
const ROUNDER: [string, [number, number][]][] = [["mouthFunnel", [[at("O"), 0.34], [at("CH"), 0.26], [at("U"), 0.1]]], ["mouthPucker", [[at("U"), 0.42], [at("O"), 0.22]]], ["jawOpen", [[at("aa"), 0.12], [at("O"), 0.2], [at("E"), 0.05]]]];
const UP = new Vector3(0, 1, 0), BROW = 0.4, REST = 0.55; // a friendly face at rest, tuned by eye on the built-in characters

export class Human implements Avatar {
  readonly root: Object3D;
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame>;
  readonly flat = false; readonly limbs = true;
  private lips: Float32Array | null = null;
  private wasTalking = false;
  private now: State = "idle";
  private nextNod = 3;
  private volume = 0;
  private lastSide = false;
  private smile = REST; private smileTo = REST; private smileFor = 0;
  private heed = 0.7; private glance = { x: 0, y: 0, left: 0, next: 4 }; private dart = { x: 0, y: 0, next: 0.5 };
  private target: Vector3 | null = null;
  private ahead = new Vector3(0, 0, 1); // which way the face points, in the head bone's own axes
  private crown = new Vector3(0, 1, 0); // and which way its top points
  private turn = { yaw: 0, pitch: 0, roll: 0 };
  private age = 0;
  private gaze = { x: 0, y: 0 }; private posture: Posture;

  private constructor(private head: any, private energy: number) {
    this.root = head.armature;
    const eye = new Vector3();
    head.objectLeftEye.getWorldPosition(eye);
    const top = eye.y + 0.13, tall = top + 0.03;
    this.frames = {
      head: { y: eye.y - 0.03, h: 0.44 }, upper: { y: eye.y - 0.17, h: 0.78 }, mid: { y: eye.y - 0.36, h: 1.18 }, full: { y: tall / 2 - 0.01, h: tall * 1.1 },
    };
    this.root.traverse((o) => { // in the pose the model was built in, the face looks along +z
      const m = o as SkinnedMesh, i = m.isSkinnedMesh ? m.skeleton.bones.findIndex((b) => b.name === "Head") : -1;
      if (i >= 0) { const q = new Quaternion().setFromRotationMatrix(m.skeleton.boneInverses[i]); this.ahead.set(0, 0, 1).applyQuaternion(q).normalize(); this.crown.set(0, 1, 0).applyQuaternion(q).normalize(); }
    });
    const bone = (n: string) => this.root.getObjectByName(n), limb = (s: string): Limb | undefined => {
      const [arm, fore, hand] = ["Arm", "ForeArm", "Hand"].map((n) => bone(s + n)); if (!arm || !fore || !hand) return undefined;
      return { arm, fore, hand, fingers: Object.fromEntries(FINGERS.map((f) => [f, [1, 2, 3].map((i) => bone(`${s}Hand${f === "little" ? "Pinky" : f[0].toUpperCase() + f.slice(1)}${i}`))]).filter(([, l]) => (l as unknown[]).every(Boolean))) as Limb["fingers"] };
    };
    const chest = bone("Spine2") ?? bone("Spine1") ?? bone("Spine") ?? this.root;
    this.posture = new Posture({ root: this.root, chest, chestAxes: boundAxes(this.root, chest.name), head: head.objectHead, headAxes: [this.ahead, this.crown], L: limb("Left"), R: limb("Right") });
  }

  static async load(url: string, gender: "F" | "M", energy: number, scene: Scene, camera: PerspectiveCamera, node: HTMLElement): Promise<Human> {
    const ref: { me: Human | null } = { me: null };
    // The library normally plays the sound itself. Here the stage does, so it only gets a silent audio graph and our loudness.
    const silent = new OfflineAudioContext(1, 128, 24000);
    silent.suspend = silent.resume = () => Promise.resolve();
    const head = new (TalkingHead as any)(node, {
      avatarOnly: true, avatarOnlyScene: scene, avatarOnlyCamera: camera, lipsyncModules: [], lipsyncLang: "en", audioCtx: silent,
      avatarMood: "neutral", modelFPS: 60, avatarIdleEyeContact: 0, avatarIdleHeadMove: 0.6, avatarSpeakingEyeContact: 0, avatarSpeakingHeadMove: 0.8,
      update: (ms: number) => ref.me?.finish(ms / 1000),
    });
    head.mtCustoms = [...new Set([...head.mtCustoms, ...ARKIT, ...VISEMES.map((v) => `viseme_${v}`)])]; // own models may lack some of them
    await head.showAvatar({ url, body: gender, avatarMood: "neutral", lipsyncLang: "en" });
    head.armature.traverse((o: SkinnedMesh) => { for (const m of [o.material ?? []].flat()) if (m.alphaTest > 0) { m.alphaToCoverage = true; m.needsUpdate = true; } }); // soft instead of jagged edges of the hair
    ref.me = new Human(head, energy);
    // report the stage's loudness wherever the library asks for the spectrum of the voice
    head.audioAnalyzerNode = { disconnect: () => {}, getByteFrequencyData: (a: Uint8Array) => a.fill(ref.me ? ref.me.volume * 255 : 0) };
    return ref.me;
  }

  /** Sets a face shape directly, past the library's own animation. */
  private face(name: string, value: number | null): void {
    const m = this.head.mtAvatar[name];
    if (m && m.realtime !== value) { m.realtime = value; m.needsUpdate = true; }
  }

  /** Runs after the body has been posed and before the face is drawn. */
  private finish(dt: number): void {
    if (this.lips) {
      const l = this.lips;
      for (let i = 0; i < 14; i++) this.face(`viseme_${VISEMES[i]}`, l[i]);
      for (const [shape, from] of ROUNDER) { let v = 0; for (const [i, k] of from) v += l[i] * k; this.face(shape, clamp(v)); }
    } else if (this.wasTalking) { for (const v of VISEMES) this.face(`viseme_${v}`, null); for (const [shape] of ROUNDER) this.face(shape, null); }
    this.wasTalking = this.lips !== null;

    if (this.smileFor > 0 && (this.smileFor -= dt) <= 0) this.smileTo = REST;
    this.smile = ease(this.smile, this.smileTo, dt, 0.3);
    const s = Math.max(0, this.smile) * (this.lips ? 0.5 : 1), sad = Math.max(0, -this.smile);
    for (const e of ["Left", "Right"]) { this.face(`mouthSmile${e}`, s); this.face(`cheekSquint${e}`, s * 0.7); this.face(`mouthFrown${e}`, sad * 0.6); }
    this.face("browInnerUp", clamp(BROW + s * 0.25 + sad * 0.4 + (this.now === "thinking" ? 0.25 : this.now === "hearing" ? 0.15 : 0) + this.volume * 0.15, 0, 1));
    this.eyeContact(dt);
  }

  private eyeContact(dt: number): void {
    const h = this.head, neck: Object3D = h.objectNeck, skull: Object3D = h.objectHead, g = this.glance;
    // now and then it looks away for a moment, as people do; much less while it listens
    if (g.left > 0) g.left -= dt; else if ((g.next -= dt) <= 0) { const calm = this.now === "idle" ? 1 : 0.5; g.x = between(-0.5, 0.5) * calm; g.y = between(-0.2, 0.12) * calm; g.left = this.now === "hearing" ? 0 : between(0.6, 1.8); g.next = between(3, 8) / calm; }
    if ((this.dart.next -= dt) <= 0) this.dart = { x: between(-0.035, 0.035), y: between(-0.022, 0.022), next: between(0.4, 1.9) };
    this.heed = ease(this.heed, ATTENTION[this.now], dt, 0.3);

    skull.updateWorldMatrix(true, false);
    const eye = new Vector3().setFromMatrixPosition(skull.matrixWorld).add(new Vector3(0, 0.08, 0)), q = new Quaternion();
    const spin = Math.atan2(...(new Vector3(0, 0, 1).applyQuaternion(this.root.getWorldQuaternion(q)).toArray().filter((_, i) => i !== 1) as [number, number]));
    const to = (this.target ?? this.root.localToWorld(new Vector3(0, this.frames.head.y + 0.03, 2.4))).clone().sub(eye).normalize();
    const face = this.ahead.clone().applyQuaternion(skull.getWorldQuaternion(q)), wrap = (a: number) => Math.atan2(Math.sin(a), Math.cos(a));
    const away = g.left > 0 ? 1 : 0, thinking = this.now === "thinking" ? 1 : 0;
    const wantYaw = clamp(wrap(Math.atan2(to.x, to.z) - spin), -1, 1) + g.x * away + thinking * 0.35, wantPitch = clamp(Math.asin(clamp(to.y, -1, 1)), -0.5, 0.5) + g.y * away + thinking * 0.28;
    const isYaw = wrap(Math.atan2(face.x, face.z) - spin), isPitch = Math.asin(clamp(face.y, -1, 1));
    const part = 0.72 * Math.max(this.heed, thinking * 0.8); // the head does most of the work, the eyes the rest
    this.turn.yaw = ease(this.turn.yaw, clamp(wantYaw - isYaw, -0.9, 0.9) * part, dt, 0.16); this.turn.pitch = ease(this.turn.pitch, clamp(wantPitch - isPitch, -0.5, 0.5) * part, dt, 0.16);
    const side = new Vector3().crossVectors(UP, face).setY(0).normalize();
    // the body leans now and then; the head stays nearly upright, with only a hint of a tilt
    const top = this.crown.clone().applyQuaternion(q), right = new Vector3().crossVectors(face, UP).normalize(), lean = Math.atan2(top.dot(right), top.dot(new Vector3().crossVectors(right, face)));
    this.turn.roll = ease(this.turn.roll, clamp(-lean, -0.5, 0.5) * 0.72, dt, 0.25);
    const twist = (o: Object3D, share: number) => {
      const r = new Quaternion().setFromAxisAngle(UP, this.turn.yaw * share).multiply(new Quaternion().setFromAxisAngle(side, -this.turn.pitch * share)).multiply(new Quaternion().setFromAxisAngle(face, this.turn.roll * share)), p = o.parent!.getWorldQuaternion(new Quaternion());
      o.quaternion.premultiply(p.clone().invert().multiply(r).multiply(p)); o.updateWorldMatrix(false, true);
    };
    twist(neck, 0.45); twist(skull, 0.55);

    // what is left is for the eyes
    const x = clamp((wantYaw - isYaw - this.turn.yaw) * Math.max(0.35, this.heed) + this.dart.x, -0.6, 0.6) / 0.62, y = clamp((wantPitch - isPitch - this.turn.pitch) * Math.max(0.35, this.heed) + this.dart.y, -0.4, 0.4) / 0.5;
    this.gaze = { x: x * 0.62, y: y * 0.5 };
    this.face("eyeLookOutLeft", Math.max(0, x)); this.face("eyeLookInRight", Math.max(0, x)); this.face("eyeLookInLeft", Math.max(0, -x)); this.face("eyeLookOutRight", Math.max(0, -x));
    this.face("eyesLookUp", Math.max(0, y)); this.face("eyesLookDown", Math.max(0, -y));
  }

  update(dt: number, lips: Float32Array | null, loud: number): void {
    this.lips = lips;
    this.volume = loud;
    this.head.isSpeaking = lips !== null;
    if (this.now === "hearing" && (this.nextNod -= dt) <= 0) { // small nods show that it is listening
      this.head.playGesture("yes", 0.9);
      this.nextNod = between(2.6, 5.5);
    }
    this.head.animate(Math.min(dt, 0.1) * 1000);
    // It shifts its weight from leg to leg. Follow slowly, so that the figure stays in the middle of the picture and of every pane.
    const hips: Object3D = this.head.objectHips, eyes = this.root.worldToLocal((this.head.objectHead as Object3D).getWorldPosition(new Vector3())), slow = (this.age += dt) < 2 ? 0.12 : 0.8;
    this.root.position.x = ease(this.root.position.x, -(hips.position.x + eyes.x) / 2, dt, slow);
    this.root.position.z = ease(this.root.position.z, -(hips.position.z + eyes.z) / 2, dt, slow);
  }

  cue(name: string): void {
    const h = this.head;
    if (name.startsWith("face:")) { this.smileTo = name === "face:happy" ? 0.95 : name === "face:warm" ? 0.65 : -0.6; this.smileFor = name === "face:sad" ? 3.5 : 4; }
    else if (name === "nod") h.playGesture("yes", 1.1);
    else if (name === "shake") h.playGesture("no", 1.4);
    else if (name === "beat") h.speakWithHands(0, 0.55 + this.energy * 0.45);
    else if (name === "wide") h.speakWithHands(0, 1);
    else if (GESTURES[name]) {
      const [g, seconds] = GESTURES[name];
      const mirror = g === "side" || g === "index" ? (this.lastSide = !this.lastSide) : false; // use both hands in turn
      h.playGesture(g, seconds, mirror, 550);
    }
  }

  state(s: State): void {
    const h = this.head, was = this.now;
    this.now = s;
    if (this.smileFor <= 0) this.smileTo = s === "thinking" ? 0.2 : REST;
    if (s === "hearing" && was !== "hearing") { h.stopGesture(500); this.nextNod = between(1.8, 3); this.glance.left = 0; }
  }

  look(at: Vector3 | null): void { this.target = at ? new Vector3(at.x, at.y, at.z) : null; }

  signals(out: Float32Array): void {
    this.posture.read(out);
    const shape = (n: string): number => this.head.mtAvatar[n]?.applied ?? 0, s = this.smile - REST, brow = (shape("browInnerUp") - BROW) / (1 - BROW), deg = 180 / Math.PI;
    out[AT.smile] = clamp(s > 0 ? s / (1 - REST) : s / (REST + 0.6), -1, 1); out[AT.browL] = out[AT.browR] = clamp(brow, -1, 1);
    for (const [k, n] of [["lidL", "eyeBlinkLeft"], ["lidR", "eyeBlinkRight"]]) out[AT[k]] = clamp(shape(n) + shape("eyesClosed"));
    out[AT.eyeX] = this.gaze.x * deg; out[AT.eyeY] = this.gaze.y * deg;
    out[AT.breath] = clamp(0.5 + 0.5 * Math.sin(this.age * 1.55));
  }
  dispose(): void { this.head.dispose(); }
}
