// A believable inside of the mouth. Real-time light reaches everywhere, so without this, teeth and tongue shine like lamps.
// The tongue is lowered, teeth and tongue get darker towards the throat, and the skin inside the mouth is painted dark red and
// kept free of reflections by an occlusion picture.
//   node mouth.mjs in.glb out.glb        (finish.mjs does this as its last step)
import { pathToFileURL } from "node:url";
import sharp from "sharp";

const part = (doc, rx) => doc.getRoot().listMeshes().flatMap((m) => m.listPrimitives()).find((p) => rx.test(p.getMaterial()?.getName() ?? ""));

export async function mouth(doc) {
  const body = part(doc, /_Body_/), teeth = part(doc, /_Teeth_/), tongue = part(doc, /_Tongue_/);
  if (!body || !teeth || !tongue || tongue.getMaterial().getExtras().done) return false;
  teeth.getMaterial().setBaseColorFactor([0.62, 0.58, 0.52, 1]);
  tongue.getMaterial().setBaseColorFactor([0.42, 0.2, 0.19, 1]).setRoughnessFactor(0.55).setExtras({ done: true });

  // the tongue rests on the floor of the mouth
  const pos = tongue.getAttribute("POSITION"), lo = pos.getMin([]), hi = pos.getMax([]), v = [];
  for (let i = 0; i < pos.getCount(); i++) { pos.getElement(i, v); pos.setElement(i, [v[0], lo[1] + (v[1] - lo[1]) * 0.36, v[2] - 0.008 * ((v[2] - lo[2]) / (hi[2] - lo[2]))]); }

  // less light reaches the back of the mouth, and only half of the room's light gets in at all
  const buffer = doc.getRoot().listBuffers()[0], front = teeth.getAttribute("POSITION").getMax([])[2], back = teeth.getAttribute("POSITION").getMin([])[2];
  for (const p of [teeth, tongue]) {
    const a = p.getAttribute("POSITION"), c = new Uint8Array(a.getCount() * 4).fill(255);
    for (let i = 0; i < a.getCount(); i++) { a.getElement(i, v); const near = Math.min(1, Math.max(0, (v[2] - back) / (front - back))); c.fill(Math.round(255 * (0.12 + 0.88 * near ** 1.6)), i * 4, i * 4 + 3); }
    p.setAttribute("COLOR_0", doc.createAccessor().setType("VEC4").setArray(c).setNormalized(true).setBuffer(buffer));
  }
  const half = doc.createTexture("half-light").setImage(await sharp({ create: { width: 8, height: 8, channels: 3, background: { r: 110, g: 110, b: 110 } } }).webp({ lossless: true }).toBuffer()).setMimeType("image/webp");
  teeth.getMaterial().setOcclusionTexture(half); tongue.getMaterial().setOcclusionTexture(half);

  // which skin is inside: everything behind the front of the face, around the teeth
  const P = body.getAttribute("POSITION"), U = body.getAttribute("TEXCOORD_0"), I = body.getIndices(), t0 = teeth.getAttribute("POSITION").getMin([]), t1 = teeth.getAttribute("POSITION").getMax([]);
  const box = { x: 0.045, y0: t0[1] - 0.022, y1: t1[1] + 0.022, z: t0[2] - 0.03 }, STEP = 0.0005, W = Math.ceil((2 * box.x) / STEP), H = Math.ceil((box.y1 - box.y0) / STEP), depth = new Float32Array(W * H).fill(-9);
  const at = (i) => P.getElement(i, []), tris = [];
  for (let k = 0; k < I.getCount(); k += 3) {
    const ids = [I.getScalar(k), I.getScalar(k + 1), I.getScalar(k + 2)], q = ids.map(at);
    if (q.some((a) => Math.abs(a[0]) > box.x || a[1] < box.y0 || a[1] > box.y1 || a[2] < (a[1] > t0[1] + 0.004 ? box.z - 0.025 : box.z))) continue; // the back wall lies deeper than the neck
    tris.push([ids, q]);
    fill(q.map((a) => [(a[0] + box.x) / STEP, (a[1] - box.y0) / STEP]), W, H, (x, y, w) => { const z = q[0][2] * w[0] + q[1][2] * w[1] + q[2][2] * w[2]; if (z > depth[y * W + x]) depth[y * W + x] = z; });
  }
  // the lips do not close perfectly: through a small gap the back wall would count as the front, so look around it as well
  const inside = (a) => {
    const x = Math.min(W - 1, Math.max(0, Math.round((a[0] + box.x) / STEP))), y = Math.min(H - 1, Math.max(0, Math.round((a[1] - box.y0) / STEP))), d = depth[y * W + x] - a[2];
    let near = d; for (let j = -8; j <= 8; j += 2) for (let i = -8; i <= 8; i += 2) near = Math.max(near, (depth[(y + j) * W + x + i] ?? -9) - a[2]);
    return near > 0.02 ? near : d;
  };

  // paint it, darker with depth
  const tex = body.getMaterial().getBaseColorTexture(), { data, info } = await sharp(Buffer.from(tex.getImage())).removeAlpha().raw().toBuffer({ resolveWithObject: true }), S = info.width, R = info.height, shade = Buffer.alloc(S * R);
  let n = 0;
  const level = t0[1] + 0.15 * (t1[1] - t0[1]); // below it, skin that faces down is the underside of the chin, not the floor of the mouth
  for (const [ids, q] of tris) {
    const d = q.map(inside); if (Math.min(...d) < 0.003) continue;
    const e = q[1].map((x, i) => x - q[0][i]), f = q[2].map((x, i) => x - q[0][i]), nx = e[1] * f[2] - e[2] * f[1], ny = e[2] * f[0] - e[0] * f[2], nz = e[0] * f[1] - e[1] * f[0];
    if (ny < -0.15 * Math.hypot(nx, ny, nz) && (q[0][1] + q[1][1] + q[2][1]) / 3 < level) continue;
    n++;
    fill(ids.map((i) => { const u = U.getElement(i, []); return [u[0] * S, u[1] * R]; }), S, R, (x, y, w) => { const deep = d[0] * w[0] + d[1] * w[1] + d[2] * w[2]; shade[y * S + x] = Math.round(255 * Math.min(1, (deep - 0.002) / 0.012)); });
  }
  if (!n) return false;
  const soft = await sharp(shade, { raw: { width: S, height: R, channels: 1 } }).blur(1.4).raw().toBuffer(), step = soft.length / (S * R), dark = [38, 9, 9];
  for (let i = 0; i < S * R; i++) { const k = soft[i * step] / 255; if (k > 0) for (let c = 0; c < 3; c++) data[i * 3 + c] = Math.round(data[i * 3 + c] * (1 - k) + dark[c] * k); }
  tex.setImage(await sharp(data, { raw: { width: S, height: R, channels: 3 } }).webp({ quality: 88, smartSubsample: true, effort: 5 }).toBuffer()).setMimeType("image/webp");
  const open = Buffer.alloc(S * R); for (let i = 0; i < S * R; i++) open[i] = 255 - soft[i * step];
  const light = await sharp(open, { raw: { width: S, height: R, channels: 1 } }).resize(512, 512, { kernel: "cubic" }).toColourspace("srgb").webp({ quality: 80 }).toBuffer();
  body.getMaterial().setOcclusionTexture(doc.createTexture("inside-the-mouth").setImage(light).setMimeType("image/webp"));
  return n;
}

/** Calls f(x, y, weights) for every pixel of a triangle. */
function fill(p, w, h, f) {
  const [a, b, c] = p, area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]);
  if (Math.abs(area) < 1e-9) return;
  const x0 = Math.max(0, Math.floor(Math.min(a[0], b[0], c[0]))), x1 = Math.min(w - 1, Math.ceil(Math.max(a[0], b[0], c[0]))), y0 = Math.max(0, Math.floor(Math.min(a[1], b[1], c[1]))), y1 = Math.min(h - 1, Math.ceil(Math.max(a[1], b[1], c[1])));
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    const u = ((b[0] - x) * (c[1] - y) - (c[0] - x) * (b[1] - y)) / area, v = ((c[0] - x) * (a[1] - y) - (a[0] - x) * (c[1] - y)) / area, t = 1 - u - v;
    if (u >= -0.01 && v >= -0.01 && t >= -0.01) f(x, y, [u, v, t]);
  }
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { NodeIO } = await import("@gltf-transform/core"), { ALL_EXTENSIONS } = await import("@gltf-transform/extensions");
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS), doc = await io.read(process.argv[2]);
  console.log(process.argv[3], "triangles inside the mouth:", await mouth(doc));
  await io.write(process.argv[3], doc);
}
