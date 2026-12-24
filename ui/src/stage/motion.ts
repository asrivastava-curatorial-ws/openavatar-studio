/**
 * Tells a physical figure what the avatar does, fifty times a second (see engine/openavatar/animator).
 * Motors need time to move. The mouth is therefore sent `lead` milliseconds before it is heard, and speech starts so much later.
 */
import type { Avatar } from "../avatars";
import { Arms } from "../avatars/arms";
import { AT, REST } from "../avatars/signals";
import { clamp, ease } from "../avatars/types";
import type { State } from "../common/protocol";
import type { Speaker } from "./audio";

const EVERY = 20;
/** A clock that keeps its pace while the page is hidden: the timers of a hidden page are slowed down to one a second, those of a worker are not. */
function clock(f: () => void): () => void {
  let t = 0, w: Worker | null = null; const plain = () => { t ||= window.setInterval(f, EVERY); };
  try { const url = URL.createObjectURL(new Blob([`setInterval(() => postMessage(0), ${EVERY})`], { type: "text/javascript" })); w = new Worker(url); w.onmessage = f; w.onerror = () => { w?.terminate(); plain(); }; setTimeout(() => URL.revokeObjectURL(url), 5000); } catch { plain(); }
  return () => { w?.terminate(); w = null; clearInterval(t); };
}

/** What a mouth of metal and silicone does for the 15 mouth shapes. */
export function mouthSignals(lips: Float32Array | null, loud: number, out: Float32Array): void {
  if (!lips) { for (const k of ["jaw", "wide", "round", "upper", "lower", "press"]) out[AT[k]] = 0; return; }
  const [aa, E, I, O, U, PP, SS, TH, DD, FF, kk, nn, RR, CH] = lips, open = aa + E * 0.6 + I * 0.32 + O * 0.75 + U * 0.38 + TH * 0.25 + DD * 0.25 + kk * 0.3 + nn * 0.2 + RR * 0.28 + CH * 0.22 + SS * 0.12 + FF * 0.1 - PP * 0.9;
  out[AT.jaw] = clamp(open * (0.72 + loud * 0.45));
  out[AT.wide] = clamp(E * 0.7 + I + SS * 0.7 + aa * 0.2 + DD * 0.3 + nn * 0.3 + TH * 0.2); out[AT.round] = clamp(O * 0.9 + U * 1.15 + CH * 0.7 + RR * 0.45);
  out[AT.upper] = clamp(aa * 0.25 + E * 0.45 + I * 0.45 + SS * 0.5 + FF * 0.75 + CH * 0.6 + TH * 0.35 + DD * 0.3 + nn * 0.3 + RR * 0.3 + O * 0.2); out[AT.lower] = clamp(aa * 0.6 + E * 0.65 + I * 0.55 + SS * 0.6 + CH * 0.6 + TH * 0.5 + DD * 0.45 + nn * 0.4 + kk * 0.45 + O * 0.4 + RR * 0.3);
  out[AT.press] = clamp(PP + FF * 0.35);
}

export class Motion {
  private stop: (() => void) | null = null; private lead = 0; private arms: Arms | null = null; private v = Float32Array.from(REST); private lips = new Float32Array(15); private last = 0; private slow = 0;
  /** `pump` lets the avatar move on if no picture has been drawn for a while. */
  constructor(private send: (m: object) => void, private speaker: Speaker, private avatar: () => Avatar | null | undefined, private state: () => State, private energy: () => number, private pump: () => void) {}
  get on(): boolean { return this.stop !== null; }

  set(on: boolean, lead: number): void {
    this.lead = on ? lead / 1000 : 0; this.speaker.lead = this.lead;
    if (on && !this.stop) { this.last = performance.now(); this.stop = clock(() => this.tick()); } else if (!on) { this.stop?.(); this.stop = null; }
  }
  cue(name: string): void { this.arms?.cue(name); }
  changed(s: State): void { this.arms?.state(s); }

  private tick(): void {
    const now = performance.now(); if (!this.stop || now - this.last < EVERY / 2) return; // several at once after a pause count as one
    const dt = Math.min(0.1, (now - this.last) / 1000), a = this.avatar(), s = this.state(), v = this.v; this.last = now;
    if (s === "asleep" && (this.slow = (this.slow + 1) % 10)) return; // at night a word now and then is enough
    if (s === "asleep" || !a) { v.set(REST); v[AT.lidL] = v[AT.lidR] = s === "asleep" ? 1 : 0; v[AT.awake] = s === "asleep" ? 0 : 1; }
    else {
      this.pump(); a.signals(v); if (!a.limbs) { this.arms ??= new Arms(this.energy()); this.arms.update(dt); this.arms.signals(v); } else this.arms = null;
      v[AT.awake] = 1;
    }
    const m = this.speaker.ahead(this.lead, this.lips), talks = m.lips !== null; mouthSignals(m.lips, m.loud, v); v[AT.voice] = ease(v[AT.voice], m.loud, dt, 0.03);
    v[AT.listening] = s === "listening" || s === "hearing" ? 1 : 0; v[AT.thinking] = s === "thinking" ? 1 : 0; v[AT.speaking] = talks || s === "speaking" ? 1 : 0; v[AT.visitor] = s === "listening" || s === "hearing" || s === "thinking" || s === "speaking" ? 1 : 0;
    this.send({ type: "motion", t: Math.round(now) / 1000, v: Array.from(v, (x) => Math.round(x * 100) / 100) });
  }
}
