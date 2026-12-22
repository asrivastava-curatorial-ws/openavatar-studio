/** Gives any person-shaped model the skeleton of the built-in characters, so that every gesture works on it. The skin stays as it was. */
import {
  Bone, BufferAttribute, BufferGeometry, Matrix3, Matrix4, Object3D, Quaternion, Skeleton, SkinnedMesh, Vector3, type Material, type Mesh,
} from "three";
import { mergeVertices } from "three/addons/utils/BufferGeometryUtils.js";
import type { Bones } from "./bones";
import { BONES } from "./skeleton";

/** One mesh of the model, in the space of the scene, together with what holds it. */
export interface Piece { name: string; geometry: BufferGeometry; material: Material; owners: Object3D[]; }
type Places = Map<Object3D, Matrix4>;
const V = () => new Vector3();

/** Splits the scene into plain meshes as they are at rest, and notes where the joints are at that moment. */
export function takeApart(scene: Object3D): { pieces: Piece[]; rest: Places } {
  scene.updateMatrixWorld(true);
  const rest: Places = new Map(), pieces: Piece[] = [];
  scene.traverse((o) => { const m = o as SkinnedMesh; if (m.isSkinnedMesh) m.skeleton.bones.forEach((b, i) => { if (b && !rest.has(b)) rest.set(b, m.skeleton.boneInverses[i].clone().invert()); }); });
  scene.traverse((o) => {
    const m = o as SkinnedMesh; if (!(m as Mesh).isMesh || !m.visible || !m.geometry.attributes.position) return;
    let to = m.isSkinnedMesh ? m.bindMatrix.clone() : m.matrixWorld.clone(), owners: Object3D[] = m.isSkinnedMesh ? m.skeleton.bones : [];
    if (!m.isSkinnedMesh) { // glasses, hats and hair often hang on a bone without any weights
      let p: Object3D | null = m; while (p && !rest.has(p)) p = p.parent;
      if (p) { owners = [p]; to = rest.get(p)!.clone().multiply(p.matrixWorld.clone().invert()).multiply(m.matrixWorld); }
    }
    const materials = Array.isArray(m.material) ? m.material : [m.material];
    for (const [k, part] of byMaterial(plain(m.geometry, to, m.isSkinnedMesh))) {
      if (m.morphTargetDictionary) part.userData.shapes = Object.entries(m.morphTargetDictionary).sort((a, b) => a[1] - b[1]).map(([n]) => n);
      pieces.push({ name: m.name || o.parent?.name || "Part", geometry: part, material: materials[k] ?? materials[0], owners });
    }
  });
  return { pieces, rest };
}

const KEEP = ["position", "normal", "uv", "uv1", "color", "skinIndex", "skinWeight"];
/** A copy with ordinary numbers, moved by a matrix. */
function plain(g0: BufferGeometry, to: Matrix4, skinned: boolean): BufferGeometry {
  let g = new BufferGeometry();
  const wide = (a: BufferAttribute) => { const out = new Float32Array(a.count * a.itemSize); for (let i = 0; i < a.count; i++) for (let j = 0; j < a.itemSize; j++) out[i * a.itemSize + j] = a.getComponent(i, j); return new BufferAttribute(out, a.itemSize); };
  for (const k of KEEP) if (g0.attributes[k] && (skinned || !k.startsWith("skin"))) g.setAttribute(k, wide(g0.attributes[k] as BufferAttribute));
  const n = g.attributes.position.count, relative = g0.morphTargetsRelative, p = g.attributes.position;
  const shapes = (g0.morphAttributes.position ?? []).map((a) => { const w = wide(a as BufferAttribute); if (!relative) for (let i = 0; i < w.array.length; i++) w.array[i] -= p.array[i]; return w; });
  if (shapes.length) { g.morphAttributes.position = shapes; g.morphTargetsRelative = true; }
  g.setIndex(g0.index ? Array.from(g0.index.array) : null);
  for (const x of g0.groups) g.addGroup(x.start, x.count, x.materialIndex);
  if (!g.index) { const groups = g.groups; g = mergeVertices(g, 1e-5); g.groups = groups; }
  const v = V(), linear = new Matrix3().setFromMatrix4(to), turn = new Matrix3().getNormalMatrix(to), pos = g.attributes.position;
  for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(to); pos.setXYZ(i, v.x, v.y, v.z); }
  for (const s of g.morphAttributes.position ?? []) for (let i = 0; i < s.count; i++) { v.fromBufferAttribute(s, i).applyMatrix3(linear); s.setXYZ(i, v.x, v.y, v.z); }
  if (g.attributes.normal) for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(g.attributes.normal, i).applyMatrix3(turn).normalize(); g.attributes.normal.setXYZ(i, v.x, v.y, v.z); } else g.computeVertexNormals();
  if (to.determinant() < 0) { const x = g.index!; for (let i = 0; i < x.count; i += 3) { const a = x.getX(i); x.setX(i, x.getX(i + 2)); x.setX(i + 2, a); } } // mirrored parts would be inside out
  void n;
  return g;
}

function byMaterial(g: BufferGeometry): [number, BufferGeometry][] {
  if (g.groups.length < 2) return [[g.groups[0]?.materialIndex ?? 0, g]];
  const lists = new Map<number, number[]>(); for (const x of g.groups) { const l = lists.get(x.materialIndex ?? 0) ?? []; for (let i = x.start; i < Math.min(g.index!.count, x.start + x.count); i++) l.push(g.index!.getX(i)); lists.set(x.materialIndex ?? 0, l); }
  return [...lists].map(([k, l]) => { const c = g.clone(); c.clearGroups(); c.setIndex(l); return [k, compact(c)]; });
}

/** Drops vertices that no triangle uses. */
export function compact(g: BufferGeometry): BufferGeometry {
  const index = g.index!, map = new Int32Array(g.attributes.position.count).fill(-1); let n = 0;
  const next = new Uint32Array(index.count); for (let i = 0; i < index.count; i++) { const a = index.getX(i); if (map[a] < 0) map[a] = n++; next[i] = map[a]; }
  const pick = (a: BufferAttribute) => { const out = new Float32Array(n * a.itemSize); for (let i = 0; i < a.count; i++) if (map[i] >= 0) for (let j = 0; j < a.itemSize; j++) out[map[i] * a.itemSize + j] = a.getComponent(i, j); return new BufferAttribute(out, a.itemSize); };
  const out = new BufferGeometry(); for (const k in g.attributes) out.setAttribute(k, pick(g.attributes[k] as BufferAttribute));
  if (g.morphAttributes.position) { out.morphAttributes.position = g.morphAttributes.position.map((a) => pick(a as BufferAttribute)); out.morphTargetsRelative = true; }
  out.setIndex(new BufferAttribute(next, 1)); out.userData = { ...g.userData };
  return out;
}

export function move(pieces: Piece[], m: Matrix4): void {
  for (const p of pieces) p.geometry = Object.assign(plain(p.geometry, m, true), { userData: p.geometry.userData });
}
export function bounds(pieces: Piece[]): { min: Vector3; max: Vector3 } {
  const min = V().setScalar(Infinity), max = V().setScalar(-Infinity);
  for (const { geometry: g } of pieces) { g.computeBoundingBox(); min.min(g.boundingBox!.min); max.max(g.boundingBox!.max); }
  return { min, max };
}

/** Upright, facing the visitor, feet on the floor, in metres. */
export function straighten(pieces: Piece[], rest: Places, bones: Bones): void {
  const at = (n: string) => V().setFromMatrixPosition(rest.get(bones.get(n)!) ?? bones.get(n)!.matrixWorld), up = at("Head").sub(at("Hips")).normalize(), left = at("LeftArm").sub(at("RightArm"));
  left.addScaledVector(up, -left.dot(up)).normalize();
  const axis = (v: Vector3) => { const a = [v.x, v.y, v.z], k = a.reduce((b, x, i) => (Math.abs(x) > Math.abs(a[b]) ? i : b), 0); return Math.abs(a[k]) > 0.94 ? V().setComponent(k, Math.sign(a[k])) : v; }; // keep a natural lean
  const U = axis(up), L = axis(left), F = V().crossVectors(L, U).normalize(), m = new Matrix4().makeBasis(V().crossVectors(U, F).normalize(), U, F).invert();
  const go = (x: Matrix4) => { move(pieces, x); for (const b of rest.values()) b.premultiply(x); };
  for (const b of bones.values()) if (!rest.has(b)) rest.set(b, b.matrixWorld.clone());
  go(m);
  const b = bounds(pieces), tall = b.max.y - b.min.y, legs = bones.has("LeftFoot") && bones.has("RightFoot"), reach = at("Head").y - at("Hips").y, h = legs ? tall : (reach / 0.62) * 1.7, s = h > 1.2 && h < 2.3 ? 1 : 1.7 / h;
  const hips = at("Hips");
  go(new Matrix4().makeScale(s, s, s).multiply(new Matrix4().makeTranslation(-hips.x, legs ? -b.min.y : 1 / s - hips.y, -hips.z)));
}

const NEXT: Record<string, string> = { Spine: "Spine1", Spine1: "Spine2", Spine2: "Neck", Neck: "Head" };
for (const s of ["Left", "Right"]) {
  Object.assign(NEXT, { [`${s}Shoulder`]: `${s}Arm`, [`${s}Arm`]: `${s}ForeArm`, [`${s}ForeArm`]: `${s}Hand`, [`${s}Hand`]: `${s}HandMiddle1`, [`${s}UpLeg`]: `${s}Leg`, [`${s}Leg`]: `${s}Foot`, [`${s}Foot`]: `${s}ToeBase` });
  for (const f of ["Thumb", "Index", "Middle", "Ring", "Pinky"]) for (const i of [1, 2]) NEXT[`${s}Hand${f}${i}`] = `${s}Hand${f}${i + 1}`;
}
const refAt = (n: string) => new Vector3(...(BONES[n].slice(1, 4) as [number, number, number])), refTurn = (n: string) => new Quaternion(...(BONES[n].slice(4) as [number, number, number, number]));

/** Where each of the standard joints is in this model. Missing ones are placed as on the built-in characters. */
function joints(rest: Places, bones: Bones): { at: Map<string, Vector3>; turn: Map<string, Quaternion> } {
  const at = new Map<string, Vector3>(), turn = new Map<string, Quaternion>(), have = (n: string) => bones.has(n) && rest.has(bones.get(n)!);
  for (const n in BONES) if (have(n)) at.set(n, V().setFromMatrixPosition(rest.get(bones.get(n)!)!));
  const hips = at.get("Hips")!, head = at.get("Head")!, k = head.distanceTo(hips) / refAt("Head").distanceTo(refAt("Hips"));
  const share = (n: string) => (refAt(n).y - refAt("Hips").y) / (refAt("Head").y - refAt("Hips").y);
  for (const n of ["Spine", "Spine1", "Spine2", "Neck"]) if (!at.has(n)) at.set(n, hips.clone().lerp(head, share(n)));
  const order = ["Spine", "Spine1", "Spine2", "Neck"]; // the back must go upwards, one joint after the other
  for (let i = 1; i < 4; i++) if (at.get(order[i])!.y <= at.get(order[i - 1])!.y + 0.015) at.set(order[i], at.get(order[i - 1])!.clone().lerp(head, 1 / (5 - i)));
  for (const n in BONES) {
    const p = BONES[n][0], q = refTurn(n), to = NEXT[n];
    if (!at.has(n)) at.set(n, refAt(n).sub(refAt(p)).multiplyScalar(k).applyQuaternion((turn.get(p) ?? refTurn(p)).clone().multiply(refTurn(p).invert())).add(at.get(p)!));
    const from = to && at.has(to) ? refAt(to).sub(refAt(n)).normalize() : null, dir = from && at.get(to)!.clone().sub(at.get(n)!).normalize();
    turn.set(n, from && dir!.lengthSq() > 0.5 ? new Quaternion().setFromUnitVectors(from, dir!).multiply(q) : p && !to && n !== "Head" && !n.endsWith("Eye") ? turn.get(p)!.clone().multiply(refTurn(p).invert()).multiply(q) : q);
  }
  return { at, turn };
}

export interface Rigged { root: Object3D; meshes: SkinnedMesh[]; at: Map<string, Vector3>; /** per mesh: how much each point belongs to the left eye, right eye and jaw */ loose: Float32Array[] }

export function rig(pieces: Piece[], rest: Places, bones: Bones): Rigged {
  const { at, turn } = joints(rest, bones), names = Object.keys(BONES), list = names.map((n) => { const b = new Bone(); b.name = n; return b; }), one = V().setScalar(1);
  const world = names.map((n) => new Matrix4().compose(at.get(n)!, turn.get(n)!, one)), root = new Object3D(); root.name = "Armature";
  names.forEach((n, i) => {
    const p = names.indexOf(BONES[n][0]), local = p < 0 ? world[i].clone() : world[p].clone().invert().multiply(world[i]);
    local.decompose(list[i].position, list[i].quaternion, list[i].scale); list[i].scale.setScalar(1);
    (p < 0 ? root : list[p]).add(list[i]);
  });
  const skeleton = new Skeleton(list, world.map((m) => m.clone().invert())), known = new Map([...bones].map(([n, b]) => [b, n]));
  const LOOSE = ["LeftEye", "RightEye", "Jaw"], loose: Float32Array[] = [];
  const holder = (o: Object3D): [number, number] => { // the nearest standard joint above this one, and which loose part it is
    let part = -1;
    for (let p: Object3D | null = o; p; p = p.parent) { const n = known.get(p); if (!n) continue; const l = LOOSE.indexOf(n); if (l >= 0) { if (part < 0) part = l; continue; } return [names.indexOf(n), part]; }
    return [0, part];
  };
  const meshes = pieces.map(({ name, geometry: g, material, owners }) => {
    const map = owners.map(holder), n = g.attributes.position.count, si = new Uint16Array(n * 4), sw = new Float32Array(n * 4), free = new Float32Array(n * 3), a = g.attributes.skinIndex, w = g.attributes.skinWeight;
    for (let i = 0; i < n; i++) {
      const sum = new Map<number, number>();
      if (a && w) for (let j = 0; j < 4; j++) { const v = w.getComponent(i, j); if (v <= 0) continue; const [b, l] = map[a.getComponent(i, j)] ?? [0, -1]; sum.set(b, (sum.get(b) ?? 0) + v); if (l >= 0) free[i * 3 + l] += v; }
      else { const [b, l] = map[0] ?? [names.indexOf("Head"), -1]; sum.set(b, 1); if (l >= 0) free[i * 3 + l] = 1; }
      const best = [...sum].sort((x, y) => y[1] - x[1]).slice(0, 4), t = best.reduce((x, y) => x + y[1], 0) || 1;
      best.forEach(([b, v], j) => { si[i * 4 + j] = b; sw[i * 4 + j] = v / t; });
    }
    g.setAttribute("skinIndex", new BufferAttribute(si, 4)); g.setAttribute("skinWeight", new BufferAttribute(sw, 4)); loose.push(free);
    const m = new SkinnedMesh(g, material); m.name = name; m.frustumCulled = false; root.add(m); return m;
  });
  root.updateMatrixWorld(true);
  for (const m of meshes) m.bind(skeleton, new Matrix4());
  return { root, meshes, at, loose };
}
