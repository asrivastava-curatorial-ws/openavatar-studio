/** Turns a curator's own 3D model into a character that works like the built-in ones: skeleton, gestures, speaking lips, blinking eyes. */
import { Bone, BufferAttribute, Matrix4, Object3D, Quaternion, Skeleton, SkinnedMesh, Vector3, WebGLRenderer, type BufferGeometry, type MeshStandardMaterial } from "three";
import type { BustFacts } from "../bust";
import { findBones, jointsOf, missing } from "./bones";
import { Looker, mark, type Marks } from "./marks";
import { ACCEPT, openModel } from "./open";
import { bounds, compact, move, rig, straighten, takeApart, type Piece } from "./rig";
import { complete, Face, ownShapes, store, type Made, type Skin } from "./shapes";
import { BONES } from "./skeleton";

export { ACCEPT };
export interface Report { kind: "3d" | "vrm" | "bust"; triangles: number; hands: boolean; gaze: boolean; made: Made | null; notes: string[]; size: number }
export interface Prepared { blob: Blob; ext: "glb" | "vrm"; report: Report }
export interface Options { /** quarter turns given by hand: about x, y and z */ turn?: [number, number, number]; stone?: boolean; /** treat it as a scan even if it has a skeleton */ still?: boolean; /** moves the opening of the mouth up or down, in heights of the face */ lips?: number }
const MOST = 160000; // triangles; more only costs time

export async function prepare(files: File[], options: Options, step: (text: string) => void): Promise<Prepared> {
  step("Opening the model");
  const gl = new WebGLRenderer(), { scene, vrm, file, lost } = await openModel(files, gl).finally(() => gl.dispose()), notes = lost.length ? [`${lost.length === 1 ? "A picture is" : "Pictures are"} missing: ${lost.slice(0, 4).join(", ")}${lost.length > 4 ? " and more" : ""}. Choose ${lost.length === 1 ? "it" : "them"} together with the model.`] : [];
  if (vrm) return { blob: file, ext: "vrm", report: { kind: "vrm", triangles: count(scene), hands: true, gaze: true, made: null, notes, size: file.size } };
  const bones = findBones(scene), person = !options.still && !options.turn && jointsOf(scene).size > 5 && !missing(bones).length;
  const look = await Looker.open();
  try { return await (person ? asPerson(scene, bones, file, look, options, step, notes) : asBust(scene, look, options, step, notes)); } finally { await look.close(); }
}
const count = (o: Object3D) => { let n = 0; o.traverse((x) => { const m = x as SkinnedMesh; if (m.isMesh) n += (m.geometry.index?.count ?? m.geometry.attributes.position.count) / 3; }); return Math.round(n); };
const triangles = (p: { geometry: BufferGeometry }[]) => p.reduce((n, x) => n + x.geometry.index!.count / 3, 0);

async function lighter(pieces: Piece[], step: (t: string) => void): Promise<void> {
  const all = triangles(pieces); if (all <= MOST) return;
  step(`Making it lighter: ${Math.round(all / 1000)} thousand triangles`);
  const { MeshoptSimplifier: S } = await import("meshoptimizer"); await S.ready;
  for (const p of pieces) { const n = p.geometry.index!.count, want = Math.floor((n * MOST) / all / 3) * 3; if (n < 3000) continue; const [ix] = S.simplify(Uint32Array.from(p.geometry.index!.array), Float32Array.from(p.geometry.attributes.position.array), 3, want, 0.02); p.geometry.setIndex(new BufferAttribute(ix, 1)); p.geometry = compact(p.geometry); await new Promise((ok) => setTimeout(ok)); }
}
const skins = (pieces: Piece[]): Skin[] => pieces.map((p) => ({ name: p.name, geometry: p.geometry, material: p.material, shapes: ownShapes(p.geometry) }));
const has = (s: Skin[], n: string) => s.some((x) => x.shapes[n]);

async function asPerson(scene: Object3D, bones: ReturnType<typeof findBones>, file: File, look: Looker, options: Options, step: (t: string) => void, notes: string[]): Promise<Prepared> {
  step("Checking the skeleton");
  const names = new Set<string>(); scene.traverse((o) => names.add(o.name.replace(/^mixamorig\d*:?/, "")));
  const { pieces, rest } = takeApart(scene); straighten(pieces, rest, bones); await lighter(pieces, step);
  const own = skins(pieces), hands = ["Left", "Right"].every((s) => bones.has(`${s}HandIndex1`)), ready = /\.glb$/i.test(file.name) && Object.keys(BONES).every((b) => names.has(b)) && has(own, "viseme_aa") && has(own, "viseme_PP") && has(own, "eyeBlinkLeft") && has(own, "jawOpen");
  if (ready) return { blob: file, ext: "glb", report: { kind: "3d", triangles: Math.round(triangles(pieces)), hands, gaze: true, made: { shapes: "own", cut: false, teeth: false, blink: true, stone: false }, notes, size: file.size } };

  step("Looking for the face");
  const at = (n: string) => new Vector3().setFromMatrixPosition(rest.get(bones.get(n)!)!), head = at("Head"), b = bounds(pieces), eyes = bones.has("LeftEye") && bones.has("RightEye") ? at("LeftEye").add(at("RightEye")).multiplyScalar(0.5) : null, tall = Math.max(0.12, b.max.y - head.y);
  let marks: Marks | null = null;
  for (const [y, size] of eyes ? [[eyes.y - 0.035, 0.19], [eyes.y - 0.05, 0.28]] : [[head.y + tall * 0.42, tall * 0.8], [head.y + tall * 0.35, tall * 0.6], [head.y + tall * 0.3, tall * 1.1]]) if ((marks = await look.marks(pieces, eyes?.x ?? head.x, y, size))) break;
  const face = marks && new Face(marks, options.lips);
  const mute = !face && !has(own, "viseme_aa") && !has(own, "jawOpen");
  if (mute) notes.push("No face was found on this model, so its lips cannot move. Body and hands do.");

  step("Giving it a skeleton and a voice");
  const r = rig(pieces, rest, bones);
  for (const [i, s] of [[0, "Left"], [1, "Right"]] as const) if (face && !bones.has(`${s}Eye`)) { const e = face.eyes[i].clone().add(new Vector3(0, 0, -face.ball * 0.78)), bone = r.root.getObjectByName(`${s}Eye`)!; bone.position.copy(bone.parent!.worldToLocal(e.clone())); r.at.set(`${s}Eye`, e); }
  r.root.updateMatrixWorld(true);
  const made = complete(own, r.loose, (n) => (n === "Jaw" ? (bones.has("Jaw") ? at("Jaw") : null) : bones.has(n) ? r.at.get(n)! : null), face, options);
  const skeleton = r.meshes[0].skeleton, headIndex = skeleton.bones.findIndex((x) => x.name === "Head");
  for (const m of r.meshes) m.removeFromParent();
  if (!own.some((s) => Object.keys(s.shapes).length)) own[0].shapes.jawOpen = Float32Array.from({ length: own[0].geometry.attributes.position.count * 3 }, (_, i) => (i === 1 ? 1e-5 : 0)); // the body library insists on a face shape
  // the skeleton stands in its rest position; rebuild it so that its remembered places include the eyes
  const root = r.root, joints = new Skeleton(skeleton.bones), parts = own.flatMap((s) => { if (s.inside) hold(s.geometry, headIndex); return store(s); });
  for (const s of parts) { const m = skinned(s); root.add(m); m.bind(joints, new Matrix4()); }
  return finish(root, "3d", { hands, gaze: ["eyeLookOutLeft"].some((n) => parts.some((p) => (p.geometry.userData.targetNames as string[] | undefined)?.includes(n))), made: mute ? null : made, notes }, step);
}
function hold(g: BufferGeometry, bone: number): void { const n = g.attributes.position.count, i = new Uint16Array(n * 4), w = new Float32Array(n * 4); for (let k = 0; k < n; k++) { i[k * 4] = bone; w[k * 4] = 1; } g.setAttribute("skinIndex", new BufferAttribute(i, 4)); g.setAttribute("skinWeight", new BufferAttribute(w, 4)); }
function skinned(s: Skin): SkinnedMesh { const m = new SkinnedMesh(s.geometry, s.material); m.name = s.name; const t = s.geometry.userData.targetNames as string[] | undefined; if (t) { m.morphTargetDictionary = Object.fromEntries(t.map((n, i) => [n, i])); m.morphTargetInfluences = t.map(() => 0); } return m; }

async function asBust(scene: Object3D, look: Looker, options: Options, step: (t: string) => void, notes: string[]): Promise<Prepared> {
  const { pieces } = takeApart(scene); for (const p of pieces) for (const k of ["skinIndex", "skinWeight"]) p.geometry.deleteAttribute(k);
  await lighter(pieces, step); step("Looking for the face");
  const q = (x: number, y: number, z: number) => new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), (x * Math.PI) / 2).premultiply(new Quaternion().setFromAxisAngle(new Vector3(0, 0, 1), (z * Math.PI) / 2)).premultiply(new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), (y * Math.PI) / 2));
  if (options.turn) move(pieces, new Matrix4().makeRotationFromQuaternion(q(...options.turn)));
  const d = await look.direction(pieces); if (!d) throw new Error("No face was found on this model. If it lies on its side or looks away, turn it with the buttons. Faces that are hidden, very small or far from human cannot speak.");
  move(pieces, new Matrix4().makeRotationFromQuaternion(d.turn));
  let marks = await look.marks(pieces, d.x, d.y, d.size); if (!marks) throw new Error("The face of this model could not be read clearly. Try a cleaner scan, or one that looks straight ahead.");
  // turn the face exactly to the front, make it life-size, and put it at the height of a standing person
  const p = (i: number) => mark(marks!, i), X = p(454).sub(p(234)).normalize(), up = p(10).sub(p(152)).normalize(), lean = Math.atan2(up.z, up.y), tilt = Math.abs(lean) > 0.3 ? 1 : 0, Y0 = tilt ? up : new Vector3(0, 1, 0), Z = new Vector3().crossVectors(X, Y0).normalize(), Y = new Vector3().crossVectors(Z, X);
  const H = p(10).distanceTo(p(152)), s = 0.185 / H, m = new Matrix4().makeBasis(X, Y, Z).invert(); m.premultiply(new Matrix4().makeScale(s, s, s));
  const put = (x: Matrix4) => { move(pieces, x); const o = new Float32Array(marks!.length); for (let i = 0; i < 468; i++) o.set(mark(marks!, i).applyMatrix4(x).toArray(), i * 3); marks = o; };
  put(m);
  const b = bounds(pieces), tall = b.max.y - b.min.y, eye = (mark(marks, 159).y + mark(marks, 386).y) / 2, stands = tall > 1.25 && tall < 2.4, shift = new Matrix4().makeTranslation(-(mark(marks, 234).x + mark(marks, 454).x) / 2, stands ? -b.min.y : 1.6 - eye, -mark(marks, 234).z);
  put(shift);

  step("Giving it a voice");
  const face = new Face(marks, options.lips), own = skins(pieces), made = complete(own, null, () => null, face, options), box = bounds(pieces), facts: BustFacts = { eye: (face.eyes[0].y + face.eyes[1].y) / 2, face: face.H, top: box.max.y, bottom: box.min.y };
  // three joints: the body stands still, the neck and the head turn
  const chin = face.m[152 * 3 + 1], low = chin - face.H * 0.62, high = chin - face.H * 0.1, zMid = face.hinge.z - face.H * 0.12, base = new Bone(), neck = new Bone(), head = new Bone(); base.name = "OA_Body"; neck.name = "OA_Neck"; head.name = "OA_Head";
  neck.position.set(0, low + (high - low) * 0.25, zMid - face.H * 0.1); head.position.set(0, (high - low) * 0.75, face.H * 0.1); base.add(neck); neck.add(head);
  const root = new Object3D(); root.name = "Bust"; root.userData.bust = facts; root.add(base); root.updateMatrixWorld(true);
  const joints = new Skeleton([base, neck, head]), sm = (a: number, c: number, v: number) => { const t = Math.min(1, Math.max(0, (v - a) / (c - a))); return t * t * (3 - 2 * t); };
  for (const s of own) {
    const g = s.geometry, a = g.attributes.position, n = a.count, i = new Uint16Array(n * 4), w = new Float32Array(n * 4);
    for (let k = 0; k < n; k++) {
      const x = a.getX(k), y = a.getY(k), z = a.getZ(k), r = Math.hypot(x, z - zMid) / face.H, near = y > chin ? 1 - sm(1.9, 2.6, r) : 1 - sm(0.52, 0.95, r), t = s.inside ? 1 : sm(low, high, y) * near, h = t * t, c = t - h;
      i.set([0, 1, 2, 0], k * 4); w.set([1 - t, c, h, 0], k * 4);
    }
    g.setAttribute("skinIndex", new BufferAttribute(i, 4)); g.setAttribute("skinWeight", new BufferAttribute(w, 4));
  }
  for (const s of own.flatMap(store)) { const mesh = skinned(s); root.add(mesh); mesh.bind(joints, new Matrix4()); }
  return finish(root, "bust", { hands: false, gaze: false, made, notes }, step);
}

async function finish(root: Object3D, kind: "3d" | "bust", rest: Pick<Report, "hands" | "gaze" | "made" | "notes">, step: (t: string) => void): Promise<Prepared> {
  step("Saving it in one file");
  const [{ GLTFExporter }, pictures] = await Promise.all([import("three/addons/exporters/GLTFExporter.js"), import("three/addons/utils/WebGLTextureUtils.js")]), scene = new Object3D(); scene.name = "Scene"; scene.add(root); scene.updateMatrixWorld(true);
  root.traverse((o) => { const m = o as SkinnedMesh; if (m.isMesh) { m.userData = {}; m.geometry.userData = {}; const x = m.material as MeshStandardMaterial; x.userData = {}; } });
  const out = (await new GLTFExporter().setTextureUtils(pictures).parseAsync(scene, { binary: true, maxTextureSize: 4096, onlyVisible: false })) as ArrayBuffer, blob = new Blob([out], { type: "model/gltf-binary" });
  return { blob, ext: "glb", report: { kind, triangles: count(root), size: blob.size, ...rest } };
}
