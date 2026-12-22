// Writes down how the bones of the built-in characters stand, so that curators' own models can be given the same skeleton.
//   node skeleton.mjs ../../packs/avatars/asha.glb ../../ui/src/avatars/own/skeleton.ts
import { writeFileSync } from "node:fs";
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";

const SIDE = ["Shoulder", "Arm", "ForeArm", "Hand", ...["Thumb", "Index", "Middle", "Ring", "Pinky"].flatMap((f) => [1, 2, 3].map((i) => `Hand${f}${i}`)), "UpLeg", "Leg", "Foot", "ToeBase", "Eye"];
const NAMES = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", ...["Left", "Right"].flatMap((s) => SIDE.map((x) => s + x))];
const doc = await new NodeIO().registerExtensions(ALL_EXTENSIONS).read(process.argv[2]), nodes = new Map(doc.getRoot().listNodes().map((n) => [n.getName(), n]));
const r = (v, d) => +v.toFixed(d), rows = NAMES.map((n) => {
  const m = nodes.get(n).getWorldMatrix(), s = [0, 1, 2].map((c) => Math.hypot(m[c * 4], m[c * 4 + 1], m[c * 4 + 2])), a = (row, col) => m[col * 4 + row] / s[col], t = a(0, 0) + a(1, 1) + a(2, 2);
  let q;
  if (t > 0) { const k = 2 * Math.sqrt(t + 1); q = [(a(2, 1) - a(1, 2)) / k, (a(0, 2) - a(2, 0)) / k, (a(1, 0) - a(0, 1)) / k, k / 4]; }
  else if (a(0, 0) > a(1, 1) && a(0, 0) > a(2, 2)) { const k = 2 * Math.sqrt(1 + a(0, 0) - a(1, 1) - a(2, 2)); q = [k / 4, (a(0, 1) + a(1, 0)) / k, (a(0, 2) + a(2, 0)) / k, (a(2, 1) - a(1, 2)) / k]; }
  else if (a(1, 1) > a(2, 2)) { const k = 2 * Math.sqrt(1 + a(1, 1) - a(0, 0) - a(2, 2)); q = [(a(0, 1) + a(1, 0)) / k, k / 4, (a(1, 2) + a(2, 1)) / k, (a(0, 2) - a(2, 0)) / k]; }
  else { const k = 2 * Math.sqrt(1 + a(2, 2) - a(0, 0) - a(1, 1)); q = [(a(0, 2) + a(2, 0)) / k, (a(1, 2) + a(2, 1)) / k, k / 4, (a(1, 0) - a(0, 1)) / k]; }
  let p = nodes.get(n).getParentNode(); while (p && !NAMES.includes(p.getName())) p = p.getParentNode();
  return `  ${n}: ["${p?.getName() ?? ""}", ${[m[12], m[13], m[14]].map((v) => r(v, 4)).join(", ")}, ${q.map((v) => r(v, 5)).join(", ")}],`;
});
writeFileSync(process.argv[3], `/** How the bones of the built-in characters stand: parent, place in metres and direction. Made by tools/avatars/skeleton.mjs. */\nexport const BONES: Record<string, [parent: string, x: number, y: number, z: number, qx: number, qy: number, qz: number, qw: number]> = {\n${rows.join("\n")}\n};\n`);
console.log(rows.length, "bones");
