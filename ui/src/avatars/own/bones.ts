/** Finds the bones of a person in a 3D model, whatever the program called them. Names are tried first, then the shape of the skeleton. */
import { Bone, Vector3, type Object3D, type SkinnedMesh } from "three";

export type Bones = Map<string, Object3D>;
const FINGERS: [RegExp, string][] = [[/thumb/, "Thumb"], [/index|pointer/, "Index"], [/mid/, "Middle"], [/ring/, "Ring"], [/pink|little/, "Pinky"]];
const NEEDED = ["Hips", "Head", "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand", "RightHand"];

/** "mixamorig:LeftForeArm", "CC_Base_L_Forearm", "lowerarm_l" and "DEF-forearm.L" all become { side: "Left", part: "forearm" }. */
function read(name: string): { side: "" | "Left" | "Right"; part: string } {
  let n = name.replace(/^.*[:|]/, "").replace(/^mixamorig\d*/i, "").replace(/^(CC_Base|DEF|ORG|Bip\d+|Bip|Bone|rig|Armature|J_Bip|J_Sec|J_Adj|b|jnt|joint|sk|SKEL)[\s_\-.]+/i, "").replace(/^(CC_Base|DEF)[\s_\-.]+/i, "");
  let side: "" | "Left" | "Right" = "";
  const m = /(^|[\s_\-.])(l|r|left|right)(?=$|[\s_\-.])/i.exec(n) ?? /^(left|right)(?=[A-Z_\s.\-]|$)/i.exec(n) ?? /(?<=[a-z\d_])(Left|Right)(?=$|[_\-.\d])/.exec(n) ?? /^([lr])(?=[A-Z])/.exec(n);
  if (m) { side = /l/i.test(m[0].replace(/right/i, "r")) ? "Left" : "Right"; n = n.slice(0, m.index) + " " + n.slice(m.index + m[0].length); }
  return { side, part: n.toLowerCase().replace(/[\s_\-.]+/g, " ").trim() };
}

export function jointsOf(root: Object3D): Set<Object3D> {
  const all = new Set<Object3D>();
  root.traverse((o) => { if ((o as Bone).isBone) all.add(o); if ((o as SkinnedMesh).isSkinnedMesh) for (const b of (o as SkinnedMesh).skeleton.bones) if (b) all.add(b); });
  return all;
}
const parents = (o: Object3D): Object3D[] => { const out = []; for (let p = o.parent; p; p = p.parent) out.push(p); return out; };

export function findBones(root: Object3D): Bones {
  const joints = jointsOf(root), found: Bones = new Map(), spine: Object3D[] = [], maybe = new Map<string, Object3D>();
  const set = (k: string, b: Object3D) => { if (!found.has(k)) found.set(k, b); };
  root.updateMatrixWorld(true);
  for (const b of joints) {
    const { side: s, part: p } = read(b.name), flat = p.replace(/ /g, "");
    if (!flat || /twist|roll|_end|end$|nub|helper|ik|pole|target|socket|weapon|cape|skirt|hair|cloth|breast|butt|pec|carpal(?!.*\d.*\d)/.test(p) && !/^(index|middle|ring|pinky|thumb)/.test(p)) continue;
    const eye = /^eye(ball)?s?\d*$/.test(flat), finger = FINGERS.find(([r]) => r.test(flat));
    if (s && eye) { set(`${s}Eye`, b); continue; }
    if (s && finger && !/metacarpal|carpal/.test(flat)) {
      const d = /proximal/.test(flat) ? 1 : /intermediate|middlephal/.test(flat) ? 2 : /distal/.test(flat) ? 3 : +(/(\d+)\D*$/.exec(flat)?.[1] ?? 1);
      if (d <= 3) set(`${s}Hand${finger[1]}${Math.max(1, d)}`, b);
      continue;
    }
    const bip = s && /^finger ?(\d)(\d)?$/.exec(p); // 3ds Max Biped: Finger0 is the thumb, Finger01 its next joint
    if (bip && +bip[1] < 5) { set(`${s}Hand${FINGERS[+bip[1]][1]}${bip[2] ? +bip[2] + 1 : 1}`, b); continue; }
    if (!s) {
      if (/^(hips?|pelvis|hip ?root)$/.test(p)) set("Hips", b);
      else if (/spine|chest|torso|abdomen|waist|ribcage/.test(p)) spine.push(b);
      else if (/^neck/.test(p)) set("Neck", b);
      else if (/^head ?0*1?$/.test(p)) set("Head", b);
      else if (/jaw/.test(p)) set("Jaw", b);
      continue;
    }
    if (/^(hand|wrist)/.test(flat)) set(`${s}Hand`, b);
    else if (/^(forearm|lowerarm|lowarm|elbow)/.test(flat)) set(`${s}ForeArm`, b);
    else if (/^(upperarm|uparm|arm|shldrbend|shldr|bicep)/.test(flat)) set(`${s}Arm`, b);
    else if (/^(clavicle|collar)/.test(flat)) set(`${s}Shoulder`, b);
    else if (/^shoulder/.test(flat)) maybe.set(s, b);
    else if (/^(thigh|upleg|upperleg|hip)/.test(flat)) set(`${s}UpLeg`, b);
    else if (/^(calf|shin|knee|lowerleg|lowleg|leg)/.test(flat)) set(`${s}Leg`, b);
    else if (/^(foot|ankle)/.test(flat)) set(`${s}Foot`, b);
    else if (/toe|ball/.test(flat)) set(`${s}ToeBase`, b);
  }
  for (const [s, b] of maybe) set(found.has(`${s}Arm`) ? `${s}Shoulder` : `${s}Arm`, b); // some rigs call the upper arm "shoulder"
  if (NEEDED.some((k) => !found.has(k))) { const g = byShape(joints); if (g) for (const [k, b] of g) set(k, b); }
  // the back runs from the hips to the arms: the last bone carries the shoulders
  const top = found.get("LeftArm") && parents(found.get("LeftArm")!), chain = spine.filter((b) => !top || top.includes(b)).sort((a, b) => parents(a).length - parents(b).length);
  if (chain.length && !found.has("Spine")) { set("Spine", chain[0]); if (chain.length > 1) set("Spine2", chain[chain.length - 1]); if (chain.length > 2) set("Spine1", chain[Math.floor(chain.length / 2)]); }
  if (!found.has("Hips") && found.has("Spine")) { const p = found.get("Spine")!.parent; if (p && joints.has(p)) set("Hips", p); }
  return found;
}
export const missing = (b: Bones): string[] => NEEDED.filter((k) => !b.has(k));

/** No useful names ("joint_12"): the hips are where two legs and the back meet, the chest where two arms and the neck meet. */
function byShape(joints: Set<Object3D>): Bones | null {
  const at = new Map([...joints].map((b) => [b, b.getWorldPosition(new Vector3())])), kids = (b: Object3D) => b.children.filter((c) => joints.has(c));
  const chain = (b: Object3D): Object3D[] => { const out = [b]; for (let k = kids(b); k.length; k = kids(k[0])) { const long = k.reduce((x, y) => (count(y) > count(x) ? y : x)); out.push(long); if (k.length > 2) break; k[0] = long; } return out; };
  const count = (b: Object3D): number => 1 + kids(b).reduce((n, c) => n + count(c), 0), high = (b: Object3D): number => Math.max(at.get(b)!.y, ...kids(b).map(high));
  const far = (b: Object3D, sign: number): number => Math.max(sign * at.get(b)!.x, ...kids(b).map((c) => far(c, sign)));
  for (const hips of [...joints].sort((a, b) => count(b) - count(a))) {
    const k = kids(hips), y = at.get(hips)!.y, legs = k.filter((c) => high(c) < y + 0.02 * Math.abs(y) && count(c) >= 3), up = k.find((c) => !legs.includes(c) && high(c) > y && count(c) >= 6);
    if (legs.length < 2 || !up) continue;
    const back = [up]; let chest = up;
    while (kids(chest).length && kids(chest).filter((c) => count(c) >= 3).length < 2) { chest = kids(chest).reduce((x, z) => (count(z) > count(x) ? z : x)); back.push(chest); }
    const arms = kids(chest).filter((c) => count(c) >= 3).sort((a, b) => far(b, 1) - far(a, 1)), out: Bones = new Map([["Hips", hips], ["Spine", back[0]], ["Spine2", chest]]);
    if (arms.length < 2) return null;
    const neck = kids(chest).find((c) => c !== arms[0] && c !== arms[arms.length - 1] && high(c) > at.get(chest)!.y); if (!neck) return null;
    const head = chain(neck); out.set("Neck", neck); out.set("Head", head.length > 1 ? head[1] : neck);
    for (const [s, a] of [["Left", arms[0]], ["Right", arms[arms.length - 1]]] as const) {
      const c = chain(a), hand = c.findIndex((b) => kids(b).length > 2), n = hand >= 2 ? hand : Math.min(c.length - 1, 3); if (n < 2) return null;
      out.set(`${s}Hand`, c[n]); out.set(`${s}ForeArm`, c[n - 1]); out.set(`${s}Arm`, c[n - 2]); if (n > 2) out.set(`${s}Shoulder`, c[0]);
    }
    legs.sort((a, b) => far(b, 1) - far(a, 1)).slice(0, 2).forEach((l, i) => { const s = i ? "Right" : "Left", c = chain(l); ["UpLeg", "Leg", "Foot", "ToeBase"].forEach((n, j) => { if (c[j]) out.set(s + n, c[j]); }); });
    const toes = (["Left", "Right"] as const).reduce((z, x) => z + (out.has(`${x}ToeBase`) ? at.get(out.get(`${x}ToeBase`)!)!.z - at.get(out.get(`${x}Foot`)!)!.z : 0), 0);
    return toes < 0 ? new Map([...out].map(([k, b]) => [k.replace(/^(Left|Right)/, (x) => (x === "Left" ? "Right" : "Left")), b])) : out; // it looks the other way
  }
  return null;
}
