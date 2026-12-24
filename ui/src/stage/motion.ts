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
  private timer = 0; private lead = 0; private arms: Arms | null = null; private v = Float32Array.from(REST); private lips = new Float32Array(15); private last = 0; private slow = 0;
  constructor(private send: (m: object) => void, private speaker: Speaker, private avatar: () => Avatar | null | undefined, private state: () => State, private energy: () => number) {}
  get on(): boolean { return this.timer !== 0; }

  set(on: boolean, lead: number): void {
    this.lead = on ? lead / 1000 : 0; this.speaker.lead = this.lead;
    if (on && !this.timer) { this.last = performance.now(); this.timer = window.setInterval(() => this.tick(), EVERY); } else if (!on && this.timer) { clearInterval(this.timer); this.timer = 0; }
  }
  cue(name: string): void { this.arms?.cue(name); }
  changed(s: State): void { this.arms?.state(s); }

  private tick(): void {
    const now = performance.now(), dt = Math.min(0.1, (now - this.last) / 1000), a = this.avatar(), s = this.state(), v = this.v; this.last = now;
    if (s === "asleep" && (this.slow = (this.slow + 1) % 10)) return; // at night a word now and then is enough
    if (s === "asleep" || !a) { v.set(REST); v[AT.lidL] = v[AT.lidR] = s === "asleep" ? 1 : 0; v[AT.awake] = s === "asleep" ? 0 : 1; }
    else {
      a.signals(v); if (!a.limbs) { this.arms ??= new Arms(this.energy()); this.arms.update(dt); this.arms.signals(v); } else this.arms = null;
      v[AT.awake] = 1;
    }
    const m = this.speaker.ahead(this.lead, this.lips), talks = m.lips !== null; mouthSignals(m.lips, m.loud, v); v[AT.voice] = ease(v[AT.voice], m.loud, dt, 0.03);
    v[AT.listening] = s === "listening" || s === "hearing" ? 1 : 0; v[AT.thinking] = s === "thinking" ? 1 : 0; v[AT.speaking] = talks || s === "speaking" ? 1 : 0; v[AT.visitor] = s === "listening" || s === "hearing" || s === "thinking" || s === "speaking" ? 1 : 0;
    this.send({ type: "motion", t: Math.round(now) / 1000, v: Array.from(v, (x) => Math.round(x * 100) / 100) });
  }
}
