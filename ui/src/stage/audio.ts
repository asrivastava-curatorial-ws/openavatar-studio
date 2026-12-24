/** Plays the avatar's voice without gaps and says, for every moment, what the mouth should do. */
import type { Cue, Sound, SpeechHead } from "../common/protocol";
import { clamp } from "../avatars/types";
import { locate } from "./mic";

interface Piece { head: SpeechHead; at: number; end: number; src: AudioBufferSourceNode; started: boolean; cue: number; loud: Uint8Array }
const SLICE = 0.02; // seconds for which the loudness is kept

export class Speaker {
  readonly ctx: AudioContext;
  private gain: GainNode; private analyser: AnalyserNode; private wave: Float32Array<ArrayBuffer>;
  private pieces: Piece[] = [];
  private weights = new Float32Array(15);
  private loud = 0;
  private ending = ""; // the last words handed over, which decide how long the pause after them is
  volume = 1;
  lead = 0; // seconds by which speech starts later, so that a physical figure can move in time
  onCue: (c: Cue) => void = () => {};
  onStart: (h: SpeechHead, at: number) => void = () => {}; // `at`: when it is heard, by the clock of the page
  onEnd: (h: SpeechHead) => void = () => {};

  constructor() {
    // At the rate of the voices, sound is copied instead of being stretched, and the parts of a sentence join exactly.
    try { this.ctx = new AudioContext({ latencyHint: "interactive", sampleRate: 24000 }); } catch { this.ctx = new AudioContext({ latencyHint: "interactive" }); }
    this.gain = this.ctx.createGain();
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 512;
    this.wave = new Float32Array(this.analyser.fftSize);
    this.gain.connect(this.analyser).connect(this.ctx.destination);
  }

  /** Browsers allow sound only after a touch or a click, unless the kiosk has been set up to allow it. */
  async unlock(): Promise<boolean> {
    if (this.ctx.state !== "running") await Promise.race([this.ctx.resume(), new Promise((r) => setTimeout(r, 400))]);
    return this.ctx.state === "running";
  }
  get running(): boolean { return this.ctx.state === "running"; }

  /** Another loudspeaker and loudness, as set up on this PC. */
  async use(sound: Sound | null): Promise<void> {
    this.volume = sound?.volume ?? 1;
    if (!this.pieces.length) this.gain.gain.value = this.volume;
    const c = this.ctx as AudioContext & { setSinkId?: (id: string) => Promise<void> };
    try { await c.setSinkId?.(await locate("audiooutput", sound?.speaker ?? null)); } catch { /* it is gone: the standard one plays */ }
  }
  get talking(): boolean { return this.pieces.length > 0; }

  play(head: SpeechHead, pcm: Int16Array): void {
    const n = pcm.length, buf = this.ctx.createBuffer(1, Math.max(1, n), head.rate), x = buf.getChannelData(0);
    for (let i = 0; i < n; i++) x[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf; src.connect(this.gain);
    const last = this.pieces[this.pieces.length - 1];
    // a short breath between sentences, none inside one
    const pause = !last || head.joined ? 0 : /[.!?।…]["')\]]*\s*$/.test(this.ending) ? 0.16 : 0.03;
    if (head.text) this.ending = head.text;
    const soon = this.ctx.currentTime + 0.015, grid = this.ctx.sampleRate;
    const at = Math.round((last && last.end + pause > soon ? last.end + pause : soon + this.lead) * grid) / grid;
    const p: Piece = { head, at, end: at + buf.duration, src, started: false, cue: 0, loud: this.lead ? envelope(pcm, head.rate) : new Uint8Array(0) };
    src.onended = () => { this.begin(p); this.pieces = this.pieces.filter((q) => q !== p); this.onEnd(head); };
    if (!last) { this.gain.gain.cancelScheduledValues(0); this.gain.gain.value = this.volume; }
    src.start(at);
    this.pieces.push(p);
    setTimeout(() => this.begin(p), Math.max(0, (at - this.ctx.currentTime) * 1000)); // also when the window is hidden
  }
  private begin(p: Piece): void { if (!p.started && this.pieces.includes(p)) { p.started = true; this.onStart(p.head, Math.round(this.heardAt(p) * 1000) / 1000); } }

  duck(on: boolean): void { this.gain.gain.setTargetAtTime(on ? this.volume * 0.22 : this.volume, this.ctx.currentTime, on ? 0.04 : 0.12); }

  stop(fade = 90): void {
    const t = this.ctx.currentTime, g = this.gain.gain;
    g.cancelScheduledValues(t); g.setValueAtTime(g.value, t); g.linearRampToValueAtTime(0, t + fade / 1000);
    for (const p of this.pieces) { p.src.onended = null; try { p.src.stop(t + fade / 1000 + 0.01); } catch { /* not started yet */ } }
    this.pieces = [];
    setTimeout(() => { if (!this.pieces.length) { g.cancelScheduledValues(0); g.value = this.volume; } }, fade + 40);
  }

  /** When something that is heard at a moment of the sound's clock is heard by the clock of the page, in seconds. */
  heardAt(p: { at: number }): number { return performance.now() / 1000 + p.at - this.ctx.currentTime + (this.ctx.outputLatency || this.ctx.baseLatency || 0); }
  /** Mouth weights and loudness for what will be heard in `s` seconds. Changes nothing, so it can be asked at any time. */
  ahead(s: number, out: Float32Array): { lips: Float32Array | null; loud: number } {
    const t = this.ctx.currentTime - (this.ctx.outputLatency || this.ctx.baseLatency || 0) + s, p = this.pieces.find((q) => t >= q.at - 0.08 && t < q.end);
    if (!p) return { lips: null, loud: 0 };
    return { lips: lipsAt(p.head.lips, (t - p.at) * 1000, out), loud: (p.loud[Math.max(0, Math.floor((t - p.at) / SLICE))] ?? 0) / 255 };
  }

  /** Mouth weights and loudness for what the visitor hears right now. */
  now(): { lips: Float32Array | null; loud: number } {
    // sound leaves the loudspeaker a little later than it leaves the program
    const t = this.ctx.currentTime - (this.ctx.outputLatency || this.ctx.baseLatency || 0);
    const p = this.pieces.find((q) => t >= q.at - 0.08 && t < q.end);
    if (!p) { this.loud *= 0.8; return { lips: null, loud: this.loud < 0.01 ? 0 : this.loud }; }
    const ms = (t - p.at) * 1000;
    while (p.cue < p.head.cues.length && p.head.cues[p.cue].t <= ms) this.onCue(p.head.cues[p.cue++]);
    this.analyser.getFloatTimeDomainData(this.wave);
    let e = 0; for (const v of this.wave) e += v * v;
    this.loud = clamp(Math.sqrt(e / this.wave.length) * 5.5);
    return { lips: lipsAt(p.head.lips, ms, this.weights), loud: this.loud };
  }
}

/** How loud a piece of speech is, slice by slice, on the same scale as `now()`. */
export function envelope(pcm: Int16Array, rate: number): Uint8Array {
  const n = Math.max(1, Math.round(rate * SLICE)), out = new Uint8Array(Math.ceil(pcm.length / n));
  for (let i = 0; i < out.length; i++) { let e = 0, k = 0; for (let j = i * n; j < Math.min(pcm.length, (i + 1) * n); j++, k++) e += (pcm[j] / 32768) ** 2; out[i] = Math.round(clamp(Math.sqrt(e / Math.max(1, k)) * 5.5) * 255); }
  return out;
}

/** Overlapping mouth shapes: each one grows shortly before its sound and fades into the next, as real lips do. */
export function lipsAt(lips: SpeechHead["lips"], ms: number, out: Float32Array): Float32Array {
  out.fill(0);
  let lo = 0, hi = lips.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (lips[m][0] <= ms + 60) lo = m + 1; else hi = m; }
  let sum = 0;
  for (let i = Math.max(0, lo - 4); i < lo; i++) {
    const [s, v, w] = lips[i], e = lips[i + 1]?.[0] ?? s + 80, rise = Math.min(80, 35 + (e - s) * 0.4);
    const up = clamp((ms - (s - 50)) / rise), down = clamp((e + 45 - ms) / 80);
    const k = w * up * up * (3 - 2 * up) * down * down * (3 - 2 * down);
    if (v < 14 && k > out[v]) { sum += k - out[v]; out[v] = k; }
  }
  if (sum > 1.05) for (let i = 0; i < 14; i++) out[i] *= 1.05 / sum;
  return out;
}
