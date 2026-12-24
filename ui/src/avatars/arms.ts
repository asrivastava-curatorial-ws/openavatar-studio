/** Arms for avatars that have none (photos, busts) or only drawn ones, so that a figure with arms still has something to do. The angles were read off the 3D characters. */
import type { State } from "../common/protocol";
import { AT } from "./signals";
import { between, drift, ease } from "./types";

const JOINTS = ["forward", "out", "twist", "elbow", "fore", "wrist", "side", "thumb", "index", "middle", "ring", "little"] as const;
type Hold = readonly number[]; // in the order of JOINTS
const LOOSE: Hold = [1, 9, 4, 20, 6, 0, -4, 0.4, 0.2, 0.28, 0.32, 0.4], WIDE: Hold = [28, 34, -14, 74, -52, -10, 2, 0.3, 0.12, 0.1, 0.15, 0.2], JOIN: Hold = [41, 13, 45, 104, 0, -37, 0, 0.23, 0.08, 0.05, 0.1, 0.17];
const POSES: Record<string, { l?: Hold; r?: Hold; for: number }> = {
  namaste: { l: JOIN, r: JOIN, for: 1.9 }, wave: { r: [52, 26, 0, 98, 44, -12, 0, 0.25, 0.12, 0.1, 0.12, 0.18], for: 1.9 }, index: { r: [55, 22, 0, 95, 28, -17, -11, 0.94, 0.12, 1, 1, 1], for: 1.7 }, thumbs: { r: [55, 26, 19, 86, 8, -17, -13, 0.1, 1, 1, 1, 1], for: 1.7 },
  side: { r: [43, 57, -21, 46, -60, -11, 2, 0.45, 0.14, 0.22, 0.3, 0.32], for: 1.7 }, shrug: { l: [-8, 22, -20, 100, -66, -8, 0, 0.4, 0.18, 0.1, 0.18, 0.24], r: [-8, 22, -20, 100, -66, -8, 0, 0.4, 0.18, 0.1, 0.18, 0.24], for: 1.8 }, wide: { l: WIDE, r: WIDE, for: 1.6 },
  think: { r: [58, 8, 46, 128, -12, 6, 0, 0.5, 0.25, 0.75, 0.85, 0.9], for: 1.9 },
};

export class Arms {
  private now = { l: [...LOOSE], r: [...LOOSE] }; private goal: { l: Hold; r: Hold; left: number } = { l: LOOSE, r: LOOSE, left: 0 }; private waving = 0; private last = "l"; private t = Math.random() * 40;
  constructor(private energy: number) {}
  update(dt: number): void {
    this.t += dt; this.waving = Math.max(0, this.waving - dt); if (this.goal.left > 0 && (this.goal.left -= dt) <= 0) this.goal = { l: LOOSE, r: LOOSE, left: 0 };
    for (const s of ["l", "r"] as const) this.now[s].forEach((x, i) => { this.now[s][i] = ease(x, this.goal[s][i], dt, i > 6 ? 0.12 : 0.19); });
  }
  cue(name: string): void {
    if (name === "beat") {
      if (this.goal.left > 0) return; this.last = this.last === "l" ? "r" : "l"; const both = Math.random() < 0.2 + this.energy * 0.3;
      const some = (): Hold => [between(18, 42), between(10, 24), between(-4, 26), between(58, 94), between(-38, 14), between(-16, 6), 0, 0.35, 0.16, 0.2, 0.26, 0.3];
      this.goal = { l: both || this.last === "l" ? some() : LOOSE, r: both || this.last === "r" ? some() : LOOSE, left: between(0.7, 1.2) }; return;
    }
    const p = POSES[name]; if (p) { this.goal = { l: p.l ?? LOOSE, r: p.r ?? LOOSE, left: p.for }; if (name === "wave") this.waving = 1.8; }
  }
  state(s: State): void { if (s === "thinking") this.cue("think"); if (s === "hearing") this.goal = { l: LOOSE, r: LOOSE, left: 0 }; }
  signals(out: Float32Array): void {
    for (const [s, n, k] of [["l", "L", 0], ["r", "R", 1]] as const) JOINTS.forEach((j, i) => { out[AT[j + n]] = this.now[s][i] + (i < 4 ? drift(this.t, 3 * k + i) * 1.4 : 0) + (k && this.waving > 0 && j === "twist" ? Math.sin(this.t * 8.5) * 17 : 0); });
  }
}
