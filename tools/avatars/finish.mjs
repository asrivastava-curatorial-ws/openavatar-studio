// Turns Blender's raw export into a small, correct model: right transparency per part, small pictures, sparse face shapes.
//   node finish.mjs raw.glb out.glb
import { NodeIO, PropertyType } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup, prune, sparse, textureCompress, weld } from "@gltf-transform/functions";
import sharp from "sharp";
import { statSync } from "node:fs";
import { mouth } from "./mouth.mjs";

const [src, dst] = process.argv.slice(2);
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
const doc = await io.read(src);
const root = doc.getRoot();

const RULES = [ // part, transparency, cutoff, roughness, both sides
  [/_Body_/, "OPAQUE", 0, 0.62, false],
  [/_Teeth_/, "OPAQUE", 0, 0.35, false],
  [/_Tongue_/, "OPAQUE", 0, 0.4, false],
  [/_Eyes_/, "MASK", 0.5, 0.12, false],
  [/_Eyebrows_/, "BLEND", 0, 0.9, true],
  [/_Eyelashes_/, "BLEND", 0, 0.9, true],
  [/_Hair_/, "MASK", 0.42, 0.55, true],
  [/_Moustache/, "MASK", 0.4, 0.75, false],
  [/_spectacles/, "OPAQUE", 0, 0.3, false],
  [/_jewel/, "OPAQUE", 0, 0.28, true],
  [/_Clothes_/, "OPAQUE", 0, 0.88, true],
];
for (const m of root.listMaterials()) {
  const r = RULES.find(([rx]) => rx.test(m.getName()));
  if (!r) { console.log("no rule for", m.getName()); continue; }
  m.setAlphaMode(r[1]).setRoughnessFactor(r[3]).setMetallicFactor(0).setDoubleSided(r[4]).setMetallicRoughnessTexture(null).setBaseColorFactor([1, 1, 1, 1]).setEmissiveFactor([0, 0, 0]);
  if (r[1] === "MASK") m.setAlphaCutoff(r[2]);
  for (const e of m.listExtensions()) e.dispose();
}
// Clothes and shoes do not move with the face, and shapes without any movement only cost memory.
for (const mesh of root.listMeshes()) for (const p of mesh.listPrimitives()) {
  p.setAttribute("COLOR_0", null).setAttribute("TANGENT", null).setAttribute("TEXCOORD_1", null);
}
await doc.transform(
  dedup({ propertyTypes: [PropertyType.TEXTURE, PropertyType.MATERIAL, PropertyType.ACCESSOR] }),
  weld(), prune({ keepAttributes: false }), sparse({ ratio: 1 / 2.2 }),
);
for (const t of root.listTextures()) {
  const uses = root.listMaterials().filter((m) => m.getBaseColorTexture() === t || m.getNormalTexture() === t).map((m) => m.getName()).join();
  const normal = root.listMaterials().some((m) => m.getNormalTexture() === t);
  const size = /Body/.test(uses) ? 2048 : /Clothes|Hair|Moustache/.test(uses) ? (normal ? 1024 : 1536) : 512;
  const img = sharp(Buffer.from(t.getImage()));
  const meta = await img.metadata();
  const out = await img.resize(Math.min(size, meta.width), Math.min(size, meta.height), { fit: "inside", kernel: "lanczos3" }).webp({ quality: normal ? 82 : 86, alphaQuality: 90, smartSubsample: true, effort: 5 }).toBuffer();
  t.setImage(out).setMimeType("image/webp").setURI("");
}
const { EXTTextureWebP } = await import("@gltf-transform/extensions");
doc.createExtension(EXTTextureWebP).setRequired(true);
console.log("triangles inside the mouth:", await mouth(doc));
await io.write(dst, doc);
const names = new Set();
for (const m of root.listMeshes()) for (const n of m.getExtras().targetNames ?? []) names.add(n);
console.log(dst, (statSync(dst).size / 1e6).toFixed(1), "MB,", names.size, "face shapes,", root.listSkins()[0]?.listJoints().length, "bones");
for (const m of root.listMaterials()) console.log("  ", m.getName(), m.getAlphaMode());
