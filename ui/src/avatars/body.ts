/** Reads how a skeleton is held, whatever its bones are called and however they are turned: in angles that a joint with a motor has, too. */
import { Euler, Matrix4, Object3D, Quaternion, Vector3, type SkinnedMesh } from "three";
import { AT } from "./signals";
import { clamp } from "./types";

export const FINGERS = ["thumb", "index", "middle", "ring", "little"] as const;
export interface Limb { arm: Object3D; fore: Object3D; hand: Object3D; fingers: Partial<Record<(typeof FINGERS)[number], Object3D[]>> }
/** Which way a bone looks and where its top is, in its own axes. */
export type Axes = [ahead: Vector3, up: Vector3];
export interface Bones { root: Object3D; chest: Object3D; chestAxes: Axes; head: Object3D; headAxes: Axes; L?: Limb; R?: Limb }

/** The axes of a bone from the pose in which the model was built: there it looks along +z. */
export function boundAxes(root: Object3D, name: string): Axes {
  const out: Axes = [new Vector3(0, 0, 1), new Vector3(0, 1, 0)]; let found = false;
  root.traverse((o) => { const m = o as SkinnedMesh, i = !found && m.isSkinnedMesh ? m.skeleton.bones.findIndex((b) => b.name === name) : -1; if (i >= 0) { found = true; const q = new Quaternion().setFromRotationMatrix(m.skeleton.boneInverses[i]); out.forEach((v) => v.applyQuaternion(q).normalize()); } });
  return out;
}
/** The axes of a bone as it stands now, if the figure looks along +z now. */
export function presentAxes(o: Object3D): Axes { const q = o.getWorldQuaternion(new Quaternion()).invert(); return [new Vector3(0, 0, 1).applyQuaternion(q), new Vector3(0, 1, 0).applyQuaternion(q)]; }

const DEG = 180 / Math.PI, m4 = new Matrix4(), e = new Euler();
export class Posture {
  private last = { L: [0, 0, 0, 0], R: [0, 0, 0, 0] }; // forward, twist, forearm, elbow: kept where an angle has no meaning
  constructor(private b: Bones) {}

  /** Left, up and ahead of a bone in the world. */
  private frame(o: Object3D, [ahead, up]: Axes): [Vector3, Vector3, Vector3] {
    const q = o.getWorldQuaternion(new Quaternion()), z = ahead.clone().applyQuaternion(q), y = up.clone().applyQuaternion(q), x = y.clone().cross(z).normalize();
    return [x, z.clone().cross(x).normalize(), z.normalize()];
  }
  /** One frame as seen from another: turned, bent forward, tilted; in degrees. */
  private static angles(a: Vector3[], from: Vector3[]): [turn: number, down: number, tilt: number] {
    const c = (i: number, k: number) => a[k].dot(from[i]); m4.set(c(0, 0), c(0, 1), c(0, 2), 0, c(1, 0), c(1, 1), c(1, 2), 0, c(2, 0), c(2, 1), c(2, 2), 0, 0, 0, 0, 1);
    e.setFromRotationMatrix(m4, "YXZ"); return [e.y * DEG, e.x * DEG, -e.z * DEG];
  }

  read(out: Float32Array): void {
    const { b } = this, q = (b.root.parent ?? b.root).getWorldQuaternion(new Quaternion()), world = [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)].map((v) => v.applyQuaternion(q)), chest = this.frame(b.chest, b.chestAxes);
    const [turn, lean, tilt] = Posture.angles(chest, world); out[AT.bodyTurn] = turn; out[AT.bodyLean] = lean; out[AT.bodyTilt] = tilt;
    const [ht, hd, hs] = Posture.angles(this.frame(b.head, b.headAxes), chest); out[AT.turn] = ht; out[AT.nod] = -hd; out[AT.tilt] = hs;
    for (const s of ["L", "R"] as const) if (b[s]) this.arm(s, b[s]!, chest, out);
  }

  /** Shoulder: first forward, then to the side; then the upper arm turns, the elbow bends, the forearm turns. Both arms count alike: the right one is mirrored. */
  private arm(s: "L" | "R", l: Limb, chest: Vector3[], out: Float32Array): void {
    const side = s === "L" ? 1 : -1, at = (o: Object3D) => o.getWorldPosition(new Vector3()), here = (v: Vector3) => new Vector3(v.dot(chest[0]) * side, v.dot(chest[1]), v.dot(chest[2])), keep = this.last[s], put = (k: string, v: number) => { out[AT[k + s]] = v; };
    const S = at(l.arm), E = at(l.fore), W = at(l.hand), u = here(E.clone().sub(S)).normalize(), f = here(W.clone().sub(E)).normalize();
    const o = Math.asin(clamp(u.x, -1, 1)), straight = Math.cos(o) < 0.2;
    if (!straight) keep[0] = Math.atan2(u.z, -u.y); if (keep[0] < -1.6) keep[0] += 2 * Math.PI;
    const fwd = keep[0], back = new Quaternion().setFromEuler(new Euler(-fwd, 0, o, "XYZ")), unturn = back.clone().invert(), g = f.clone().applyQuaternion(unturn);
    const bend = Math.acos(clamp(-g.y, -1, 1)), sure = Math.sin(bend);
    if (sure > 0.22) keep[1] = Math.atan2(-g.x, g.z); else keep[1] += (0.17 - keep[1]) * 0.04; // the turn of a straight arm cannot be seen: it goes back to where an arm hangs at rest
    put("forward", fwd * DEG); put("out", o * DEG); put("twist", keep[1] * DEG); put("elbow", bend * DEG);

    const know = l.fingers.index?.[0], small = (l.fingers.little ?? l.fingers.ring)?.[0], mid = (l.fingers.middle ?? l.fingers.index)?.[0];
    if (!know || !small || !mid) { put("fore", 0); put("wrist", 0); put("side", 0); for (const n of FINGERS) put(n, 0.2); return; }
    const hinge = new Vector3(1, 0, 0).applyQuaternion(new Quaternion().setFromAxisAngle(new Vector3(0, -1, 0), keep[1])).applyQuaternion(back); // the axis of the elbow
    const h = here(at(mid).sub(W)).normalize(), across = here(at(know).sub(at(small))), flat = across.clone().addScaledVector(f, -across.dot(f)).normalize(), none = f.clone().cross(hinge).normalize();
    put("fore", Math.atan2(none.clone().cross(flat).dot(f), none.dot(flat)) * DEG);
    const palm = f.clone().cross(flat); put("wrist", Math.atan2(h.dot(palm), h.dot(f)) * DEG); put("side", Math.atan2(h.dot(flat), h.dot(f)) * DEG);
    for (const n of FINGERS) {
      const j = l.fingers[n]; if (!j || j.length < 3) { put(n, 0.2); continue; }
      const p = j.map(at), a = p[1].clone().sub(p[0]).normalize(), c = p[2].clone().sub(p[1]).normalize(), root = n === "thumb" ? a : p[0].clone().sub(W).normalize();
      put(n, clamp((Math.acos(clamp(root.dot(a), -1, 1)) + Math.acos(clamp(a.dot(c), -1, 1)) * (n === "thumb" ? 2 : 1)) / (n === "thumb" ? 1.4 : 2.7)));
    }
  }
}
