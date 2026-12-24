/** Makes movements: life for a head and arms that speak, lips for a recording, and exercises for trying the motors. */
import { Arms } from "../avatars/arms";
import { AT, REST, SIGNALS } from "../avatars/signals";
import { between, Blink, clamp, drift, ease } from "../avatars/types";
import { envelope, lipsAt } from "../stage/audio";
import { mouthSignals } from "../stage/motion";
import type { Figure, SignalInfo } from "./types";

export const RATE = 50, WIDTH = SIGNALS.length;
export type Lips = [number, number, number][];

/** Everything about a living figure except its mouth: it blinks, looks about, nods with what it says, and speaks with its hands. */
export class Life {
  readonly arms: Arms; private blink = new Blink(); private t = Math.random() * 30; private shut = 0; private look = { x: 0, y: 0, left: 0 }; private eye = [0, 0]; private head = [0, 0, 0]; private goal = [0, 0, 0]; private brow = 0; private beat = 0; private before = 0; private breath = 0; private smile = 0;
  constructor(private energy = 0.5) { this.arms = new Arms(energy); }
  step(dt: number, loud: number, talks: boolean, v: Float32Array): void {
    this.t += dt; const e = 0.4 + this.energy; this.shut = this.blink.update(dt);
    if ((this.look.left -= dt) <= 0) { const away = Math.random() < (talks ? 0.3 : 0.45); this.look = { x: away ? between(-14, 14) : between(-2, 2), y: away ? between(-7, 5) : between(-1, 1), left: away ? between(0.5, 1.4) : between(1.6, 4) }; }
    this.beat -= dt; if (talks && loud > 0.32 && loud > this.before * 1.5 && this.beat <= 0) { this.beat = between(0.5, 1.3); this.goal = [between(-7, 7) * e, between(-7, -2.5) * e, between(-4, 4) * e]; this.brow = Math.random() < 0.45 ? between(0.25, 0.8) : 0; if (Math.random() < 0.55) this.arms.cue("beat"); }
    if (!talks) this.goal = [0, 0, 0]; this.before = this.before * 0.8 + loud * 0.2; this.goal[1] = ease(this.goal[1], 0, dt, 0.35); this.brow = ease(this.brow, 0, dt, 0.6);
    this.head = this.head.map((x, i) => ease(x, this.goal[i], dt, 0.22)); this.eye = [ease(this.eye[0], this.look.x, dt, 0.05), ease(this.eye[1], this.look.y, dt, 0.05)]; this.breath += dt * (talks ? 0.3 : 0.22); this.smile = ease(this.smile, talks ? 0.12 : 0.22, dt, 0.8);
    v[AT.turn] = this.head[0] + drift(this.t, 1) * 4 * e + this.look.x * 0.35; v[AT.nod] = this.head[1] + drift(this.t, 4) * 2 + this.look.y * 0.3; v[AT.tilt] = this.head[2] + drift(this.t, 7) * 2.2;
    v[AT.eyeX] = this.eye[0]; v[AT.eyeY] = this.eye[1]; v[AT.lidL] = v[AT.lidR] = clamp(this.shut); v[AT.browL] = v[AT.browR] = clamp(this.brow + drift(this.t, 9) * 0.08, -1, 1); v[AT.smile] = this.smile;
    v[AT.bodyTurn] = drift(this.t, 12) * 2.5 + this.head[0] * 0.2; v[AT.bodyLean] = drift(this.t, 15) * 1.2 - this.head[1] * 0.15; v[AT.bodyTilt] = drift(this.t, 18) * 1.4; v[AT.breath] = 0.5 - 0.5 * Math.cos(this.breath * 2 * Math.PI);
    this.arms.update(dt); this.arms.signals(v);
  }
}

const put = (v: Float32Array, out: Int16Array, row: number) => { for (let i = 0; i < WIDTH; i++) out[row * WIDTH + i] = Math.max(-32768, Math.min(32767, Math.round(v[i] * 100))); };

/** The movements for a recording: lips from the engine, everything else by itself. */
export function compose(lips: Lips, pcm: Int16Array, rate: number, o: { energy: number; greet: boolean }): Int16Array {
  const seconds = pcm.length / rate, n = Math.max(1, Math.round(seconds * RATE)), out = new Int16Array(n * WIDTH), v = Float32Array.from(REST), w = new Float32Array(15), loud = envelope(pcm, rate), life = new Life(o.energy);
  let quiet = 1; if (o.greet) life.arms.cue("namaste");
  for (let i = 0; i < n; i++) { const l = (loud[Math.min(loud.length - 1, i)] ?? 0) / 255; quiet = l > 0.05 ? 0 : quiet + 1 / RATE; const talks = quiet < 0.7; life.step(1 / RATE, l, talks, v); mouth(lips, i, l, w, v); v[AT.speaking] = talks ? 1 : 0; put(v, out, i); }
  return out;
}
function mouth(lips: Lips, i: number, loud: number, w: Float32Array, v: Float32Array): void { mouthSignals(lipsAt(lips, (i / RATE) * 1000, w), loud, v); v[AT.voice] = loud; }
/** Only the lips are made anew; what the figure does otherwise stays. */
export function relip(old: Int16Array, lips: Lips, pcm: Int16Array, rate: number): Int16Array {
  const out = old.slice(), v = new Float32Array(WIDTH), w = new Float32Array(15), loud = envelope(pcm, rate), use = ["jaw", "wide", "round", "upper", "lower", "press", "voice"].map((k) => AT[k]);
  for (let i = 0; i < old.length / WIDTH; i++) { mouth(lips, i, (loud[Math.min(loud.length - 1, i)] ?? 0) / 255, w, v); for (const k of use) out[i * WIDTH + k] = Math.round(v[k] * 100); }
  return out;
}

// ---------------------------------------------------------------- sound files
export const HERTZ = 24000;
/** Any sound file as one channel at the rate of our voices, brought to a good loudness. */
export async function decode(file: Blob): Promise<Int16Array> {
  const ctx = new OfflineAudioContext(1, 1, HERTZ); let b: AudioBuffer;
  try { b = await ctx.decodeAudioData(await file.arrayBuffer()); } catch { throw new Error("This file cannot be read as sound. Try MP3, WAV, M4A or OGG."); }
  if (b.duration > 1800) throw new Error("This recording is longer than half an hour. Cut it into parts first.");
  const x = new Float32Array(b.length); for (let c = 0; c < b.numberOfChannels; c++) { const y = b.getChannelData(c); for (let i = 0; i < x.length; i++) x[i] += y[i] / b.numberOfChannels; }
  let top = 0; for (const s of x) top = Math.max(top, Math.abs(s)); const k = top > 0.01 ? Math.min(6, 0.9 / top) : 1;
  return Int16Array.from(x, (s) => Math.round(s * k * 32767));
}
export function wav(x: Int16Array, rate = HERTZ): Blob {
  const h = new DataView(new ArrayBuffer(44)), w = (o: number, s: string) => { for (let i = 0; i < s.length; i++) h.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); h.setUint32(4, 36 + x.length * 2, true); w(8, "WAVEfmt "); h.setUint32(16, 16, true); h.setUint16(20, 1, true); h.setUint16(22, 1, true); h.setUint32(24, rate, true); h.setUint32(28, rate * 2, true); h.setUint16(32, 2, true); h.setUint16(34, 16, true); w(36, "data"); h.setUint32(40, x.length * 2, true);
  return new Blob([h.buffer, x.buffer.slice(x.byteOffset, x.byteOffset + x.byteLength) as ArrayBuffer], { type: "audio/wav" });
}
export function unwav(b: ArrayBuffer): { pcm: Int16Array; rate: number } { const h = new DataView(b); return { rate: h.getUint32(24, true), pcm: new Int16Array(b.slice(44, 44 + Math.floor((b.byteLength - 44) / 2) * 2)) }; }

// ---------------------------------------------------------------- exercises
export interface Exercise { id: string; title: string; seconds: number; begin: () => (t: number, dt: number, v: Float32Array) => void }
/** Goes to a value and back again, softly. */
const there = (t: number, a: number, b: number) => { const x = clamp((t - a) / 0.5) * clamp((b - t) / 0.5); return x * x * (3 - 2 * x); };

export const EXERCISES: Exercise[] = [
  { id: "speak", title: "Speak, without sound", seconds: 6, begin: () => {
    const lips: Lips = []; for (let ms = 300; ms < 5300; ) { const pause = Math.random() < 0.09; if (pause) { lips.push([ms, 14, 0]); ms += between(250, 450); } else { lips.push([ms, [5, 8, 11, 6, 10, 9, 12, 13][Math.floor(Math.random() * 8)], 0.8]); ms += between(50, 90); lips.push([ms, Math.floor(Math.random() * 5), between(0.7, 1)]); ms += between(90, 190); } } lips.push([5300, 14, 0]);
    const life = new Life(0.6), w = new Float32Array(15);
    return (t, dt, v) => { const l = lipsAt(lips, t * 1000, w), loud = clamp(l[0] + l[1] + l[2] + l[3] + l[4]) * 0.8; life.step(dt, loud, t > 0.2 && t < 5.4, v); mouthSignals(l, loud, v); v[AT.voice] = loud; v[AT.speaking] = 1; };
  } },
  { id: "greet", title: "Greet with folded hands", seconds: 4, begin: () => { const life = new Life(0.4); life.arms.cue("namaste"); return (t, dt, v) => { life.step(dt, 0, false, v); v[AT.nod] = -14 * there(t, 0.7, 2.2); v[AT.smile] = 0.6 * there(t, 0.2, 3.6); v[AT.turn] *= 0.3; }; } },
  { id: "point", title: "Point the way", seconds: 4, begin: () => { const life = new Life(0.4); let done = false; return (t, dt, v) => { if (!done && t > 0.4) { done = true; life.arms.cue("side"); } life.step(dt, 0, false, v); v[AT.turn] = -28 * there(t, 0.5, 3.2); v[AT.eyeX] = -14 * there(t, 0.3, 3); }; } },
  { id: "look", title: "Look around", seconds: 7, begin: () => (t, _dt, v) => { const a = there(t, 0.2, 2.4), b = there(t, 2.2, 4.6), c = there(t, 4.6, 5.8), d = there(t, 5.6, 6.8); v[AT.eyeX] = 26 * a - 26 * b; v[AT.turn] = 42 * there(t, 0.5, 2.6) - 42 * there(t, 2.6, 4.8); v[AT.bodyTurn] = 14 * there(t, 0.8, 2.7) - 14 * there(t, 2.8, 4.9); v[AT.eyeY] = 14 * c - 14 * d; v[AT.nod] = 16 * c - 18 * d; } },
  { id: "face", title: "Face", seconds: 7, begin: () => (t, _dt, v) => { v[AT.jaw] = there(t, 0, 1.2); v[AT.wide] = there(t, 1, 2); v[AT.round] = there(t, 1.9, 2.9); v[AT.upper] = v[AT.lower] = there(t, 1, 2); v[AT.press] = there(t, 2.8, 3.5); v[AT.smile] = there(t, 3.4, 4.6) - 0.8 * there(t, 6, 7); v[AT.browL] = v[AT.browR] = there(t, 4.4, 5.4) - there(t, 5.3, 6.2); v[AT.lidL] = Math.max(there(t, 4.6, 5.5), there(t, 6.2, 7)); v[AT.lidR] = Math.max(there(t, 5.2, 6.1), there(t, 6.2, 7)); } },
];
/** Every motor of a figure, one after the other, over its whole way. */
export function eachMotor(f: Figure, signals: Record<string, SignalInfo>): Exercise {
  const list = f.motors.filter((m) => m.on && m.follows.length), one = 2.2;
  return { id: "each", title: "Every motor in turn", seconds: list.length * one, begin: () => (t, _dt, v) => {
    const i = Math.min(list.length - 1, Math.floor(t / one)), m = list[i], u = t - i * one, [sig, share] = m.follows[0], s = signals[sig], lo = m.points[0][0], hi = m.points[m.points.length - 1][0];
    const x = lo * there(u, 0, 1.15) + hi * there(u, 1.05, 2.2), calm = lo >= s.rest ? hi * there(u, 0, 2) + s.rest * (1 - there(u, 0, 2)) : x; v[AT[sig]] = clamp((lo >= s.rest ? calm : x) / (share || 1), s.lo, s.hi);
  } };
}
export const motorAt = (f: Figure, t: number) => f.motors.filter((m) => m.on && m.follows.length)[Math.floor(t / 2.2)];

/** Sends an exercise to the motors as if an avatar did it. */
export class Practice {
  running: Exercise | null = null; at = 0; private timer = 0;
  constructor(private send: (m: object) => void, private changed: () => void) {}
  start(e: Exercise): void {
    this.stop(); this.running = e; this.at = 0; const go = e.begin(), v = Float32Array.from(REST), t0 = performance.now(); let last = t0;
    this.timer = window.setInterval(() => { const now = performance.now(), dt = Math.min(0.1, (now - last) / 1000); last = now; this.at = (now - t0) / 1000; if (this.at > e.seconds) { this.stop(); return; } v.set(REST); go(this.at, dt, v); this.send({ type: "motion", t: now / 1000, v: Array.from(v, (x) => Math.round(x * 100) / 100) }); }, 20);
    this.changed();
  }
  stop(): void { clearInterval(this.timer); if (this.running) { this.running = null; this.changed(); } }
}
