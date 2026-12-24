import type { Object3D, Vector3 } from "three";
import type { State } from "../common/protocol";

export interface Frame { y: number; h: number } // centre and height of the visible part, in metres

/** Every kind of avatar behaves the same way towards the stage. */
export interface Avatar {
  readonly root: Object3D;
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame>;
  readonly flat: boolean; // pictures: always seen from the front
  /** `lips` holds 15 mouth weights (or null when silent), `loud` the present loudness 0..1. */
  update(dt: number, lips: Float32Array | null, loud: number): void;
  cue(name: string): void;
  state(s: State): void;
  look(at: Vector3 | null): void;
  readonly limbs: boolean; // it has arms that can be copied
  /** How it is held at this moment, in the terms of signals.ts, for a figure that copies it. The mouth is left out: it is sent ahead of the sound. */
  signals(out: Float32Array): void;
  dispose(): void;
}

export const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
/** Moves `a` towards `b`, reaching about 63 % of the way after `tau` seconds whatever the frame rate. */
export const ease = (a: number, b: number, dt: number, tau: number) => a + (b - a) * (1 - Math.exp(-dt / tau));
export const between = (a: number, b: number) => a + Math.random() * (b - a);
/** Slow, never repeating drift for breathing and swaying, -1..1. */
export const drift = (t: number, seed = 0) => (Math.sin(t * 0.61 + seed) + Math.sin(t * 1.07 + seed * 2.3) * 0.6 + Math.sin(t * 0.23 + seed * 4.1) * 0.8) / 2.4;

/** Three numbers are enough for drawn and simple mouths. */
export function mouth(lips: Float32Array | null): { open: number; wide: number; round: number } {
  if (!lips) return { open: 0, wide: 0, round: 0 };
  const [aa, E, I, O, U, PP, SS, TH, DD, FF, kk, nn, RR, CH] = lips;
  return {
    open: clamp(aa + E * 0.6 + I * 0.32 + O * 0.75 + U * 0.38 + TH * 0.25 + DD * 0.25 + kk * 0.3 + nn * 0.2 + RR * 0.28 + CH * 0.22 + SS * 0.12 + FF * 0.1 - PP * 0.9),
    wide: clamp(E * 0.7 + I * 1.0 + SS * 0.7 + aa * 0.2 + DD * 0.3 + nn * 0.3 + TH * 0.2),
    round: clamp(O * 0.9 + U * 1.15 + CH * 0.7 + RR * 0.45),
  };
}

/** Blinks at natural, irregular intervals. Returns how far the eyes are closed. */
export class Blink {
  private next = between(1, 4);
  private t = -1;
  update(dt: number): number {
    if (this.t >= 0) {
      this.t += dt;
      if (this.t > 0.24) { this.t = -1; this.next = Math.random() < 0.12 ? 0.18 : between(2, 6); return 0; }
      return this.t < 0.08 ? this.t / 0.08 : this.t < 0.12 ? 1 : 1 - (this.t - 0.12) / 0.12;
    }
    this.next -= dt;
    if (this.next <= 0) this.t = 0;
    return 0;
  }
}
