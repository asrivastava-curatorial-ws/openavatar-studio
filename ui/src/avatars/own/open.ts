/** Opens a 3D model from any common program: GLB, VRM, FBX, OBJ, PLY and STL, with its pictures if they are separate files. */
import { Color, FrontSide, Group, LoadingManager, Mesh, MeshStandardMaterial, SRGBColorSpace, type BufferGeometry, type Material, type MeshPhongMaterial, type Object3D, type Texture, type WebGLRenderer } from "three";

export const TYPES = [".vrm", ".glb", ".gltf", ".fbx", ".obj", ".ply", ".stl"], EXTRAS = [".mtl", ".bin", ".png", ".jpg", ".jpeg", ".webp", ".tga", ".bmp"];
export const ACCEPT = [...TYPES, ...EXTRAS].join(",");
const ext = (n: string) => /\.[a-z0-9]+$/i.exec(n)?.[0].toLowerCase() ?? "";
export interface Opened { scene: Object3D; vrm: boolean; file: File; lost: string[] }

export async function openModel(files: File[], renderer: WebGLRenderer): Promise<Opened> {
  const file = TYPES.map((t) => files.find((f) => ext(f.name) === t)).find(Boolean), type = file && ext(file.name);
  if (!file) throw new Error(`Choose a 3D model: ${TYPES.map((t) => t.slice(1).toUpperCase()).join(", ")}.`);
  const urls = new Map(files.map((f) => [f.name.toLowerCase(), URL.createObjectURL(f)])), lost = new Set<string>(), manager = new LoadingManager(), url = urls.get(file.name.toLowerCase())!;
  // a model names its pictures by path; look for them among the chosen files
  manager.setURLModifier((u) => { if (/^(blob:|data:)/.test(u) && !/[\\/][^\\/]+\.(png|jpe?g|tga|bmp|webp|bin)$/i.test(u)) return u; if (u.startsWith("/decoders/")) return u; const name = decodeURIComponent(u.replace(/^.*[\\/]/, "")), hit = urls.get(name.toLowerCase()); if (hit) return hit; lost.add(name); return "data:image/gif;base64,R0lGODlhAQABAIAAAP///wAAACH5BAAAAAAALAAAAAABAAEAAAICRAEAOw=="; });
  const calm = () => new Promise<void>((ok) => { manager.onLoad = ok; manager.itemStart("last"); setTimeout(() => manager.itemEnd("last"), 0); }); // waits for the pictures too
  const one = (g: BufferGeometry) => { if (!g.attributes.normal) g.computeVertexNormals(); const s = new Group(); s.add(new Mesh(g, new MeshStandardMaterial({ color: g.attributes.color ? 0xffffff : 0xb9b4ab, vertexColors: !!g.attributes.color, roughness: 0.75 }))); return s; };
  try {
    let scene: Object3D, vrm = false;
    if (type === ".glb" || type === ".vrm" || type === ".gltf") {
      const [{ GLTFLoader }, { DRACOLoader }, { KTX2Loader }, { MeshoptDecoder }] = await Promise.all([import("three/addons/loaders/GLTFLoader.js"), import("three/addons/loaders/DRACOLoader.js"), import("three/addons/loaders/KTX2Loader.js"), import("three/addons/libs/meshopt_decoder.module.js")]);
      const draco = new DRACOLoader(manager).setDecoderPath("/decoders/draco/"), ktx = new KTX2Loader(manager).setTranscoderPath("/decoders/basis/").detectSupport(renderer), g = new GLTFLoader(manager);
      g.setDRACOLoader(draco); g.setKTX2Loader(ktx); g.setMeshoptDecoder(MeshoptDecoder);
      const r = await g.loadAsync(url); draco.dispose(); ktx.dispose(); scene = r.scene;
      const used = Object.keys((r.parser.json as { extensions?: object }).extensions ?? {}); vrm = used.includes("VRM") || used.includes("VRMC_vrm");
    } else if (type === ".fbx") { const { FBXLoader } = await import("three/addons/loaders/FBXLoader.js"); scene = await new FBXLoader(manager).loadAsync(url); await calm(); }
    else if (type === ".obj") {
      const [{ OBJLoader }, { MTLLoader }] = await Promise.all([import("three/addons/loaders/OBJLoader.js"), import("three/addons/loaders/MTLLoader.js")]), o = new OBJLoader(manager), m = files.find((f) => ext(f.name) === ".mtl");
      if (m) { const lib = new MTLLoader(manager).parse(await m.text(), ""); lib.preload(); o.setMaterials(lib); }
      scene = o.parse(await file.text()); await calm();
      const pictures = files.filter((f) => /\.(png|jpe?g|webp|bmp)$/i.test(f.name));
      if (!m && pictures.length === 1) { const { TextureLoader } = await import("three"), t = await new TextureLoader().loadAsync(urls.get(pictures[0].name.toLowerCase())!); t.colorSpace = SRGBColorSpace; scene.traverse((x) => { if ((x as Mesh).isMesh) (x as Mesh).material = new MeshStandardMaterial({ map: t, roughness: 0.75 }); }); }
    } else if (type === ".ply") { const { PLYLoader } = await import("three/addons/loaders/PLYLoader.js"); scene = one(await new PLYLoader(manager).loadAsync(url)); }
    else { const { STLLoader } = await import("three/addons/loaders/STLLoader.js"); scene = one(await new STLLoader(manager).loadAsync(url)); }
    let meshes = 0; scene.traverse((o) => { const m = o as Mesh; if (m.isMesh) { meshes++; m.material = Array.isArray(m.material) ? m.material.map(even) : even(m.material); } });
    if (!meshes) throw new Error("This file holds no surface, only points or lines. Export it as a mesh.");
    return { scene, vrm, file, lost: [...lost] };
  } catch (e) {
    if (e instanceof Error && /^(This file|Choose)/.test(e.message)) throw e;
    throw new Error(`${file.name} could not be opened${e instanceof Error && e.message ? `: ${e.message}` : "."}`);
  } finally { setTimeout(() => { for (const u of urls.values()) URL.revokeObjectURL(u); }, 60000); }
}

/** One kind of material for all, so that own models stand in the same light as the built-in ones. */
const done = new WeakMap<Material, MeshStandardMaterial>();
function even(m0: Material): MeshStandardMaterial {
  const old = done.get(m0); if (old) return old;
  const m = m0 as MeshStandardMaterial & MeshPhongMaterial, std = !!m.isMeshStandardMaterial, see = m.transparent && (m.opacity < 1 || !!m.alphaMap || !!m.map), pics = [m.map, m.normalMap, m.emissiveMap, std ? m.roughnessMap : null, std ? m.metalnessMap : null, m.aoMap];
  const c0 = m.color ?? new Color(1, 1, 1), low = Math.min(c0.r, c0.g, c0.b), high = Math.max(c0.r, c0.g, c0.b), bare = !m.map && !m.vertexColors && low > 0.4 && high - low < 0.2; // plain white shows no shape under gallery light: make it plaster
  const out = new MeshStandardMaterial({
    name: m.name, map: m.map ?? null, color: bare ? new Color(0.5, 0.475, 0.43) : c0.clone(), normalMap: m.normalMap ?? null, vertexColors: m.vertexColors, side: m.side ?? FrontSide, transparent: see, opacity: m.opacity, alphaTest: m.alphaTest, depthWrite: see ? m.depthWrite : true,
    roughness: std ? m.roughness : 0.78, metalness: std ? m.metalness : 0, roughnessMap: std ? m.roughnessMap : null, metalnessMap: std ? m.metalnessMap : null, aoMap: m.aoMap ?? null, emissive: m.emissiveMap || std ? m.emissive?.clone() ?? new Color(0, 0, 0) : new Color(0, 0, 0), emissiveMap: m.emissiveMap ?? null,
  });
  if (m.normalScale) out.normalScale.copy(m.normalScale);
  for (const t of pics) if (t) (t as Texture).userData = { mimeType: "image/webp" };
  done.set(m0, out); return out;
}
