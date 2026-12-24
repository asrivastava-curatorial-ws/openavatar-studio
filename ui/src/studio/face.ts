/** Finds the 468 face points of a picture with MediaPipe Face Mesh. The program is part of the app; the picture never leaves this PC. */
import type { FaceMarks } from "../avatars/photo";

export type Point = { x: number; y: number; z: number };
export interface Mesh { setOptions(o: object): void; onResults(f: (r: { multiFaceLandmarks?: Point[][] }) => void): void; send(i: { image: HTMLCanvasElement }): Promise<void>; close(): Promise<void> }

export function script(src: string): Promise<void> {
  return new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = () => ok(); s.onerror = () => no(new Error("The face finder could not be loaded.")); document.head.append(s); });
}

/** The finder reports a failed start only to the console, so do not wait for it for ever. */
const late = () => new Promise<never>((_, no) => setTimeout(() => no(new Error("The face finder did not answer. Please reload the page and try again.")), 60000));

export class FaceFinder {
  private faces: Point[][] = [];
  private constructor(private mesh: Mesh) { mesh.onResults((r) => { this.faces = r.multiFaceLandmarks ?? []; }); }
  static async open(faces = 2): Promise<FaceFinder> {
    const w = window as unknown as { FaceMesh?: new (o: object) => Mesh };
    if (!w.FaceMesh) await script("/face/face_mesh.js");
    const m = new w.FaceMesh!({ locateFile: (f: string) => `/face/${f}` });
    m.setOptions({ maxNumFaces: faces, refineLandmarks: false, minDetectionConfidence: 0.4, staticImageMode: true });
    return new FaceFinder(m);
  }
  /** Every face in the picture: x and y from 0 to 1, depth in units of the picture's width. */
  async find(image: HTMLCanvasElement): Promise<Point[][]> { this.faces = []; await Promise.race([this.mesh.send({ image }), late()]); return this.faces.map((f) => f.slice(0, 468)); }
  async close(): Promise<void> { await this.mesh.close().catch(() => {}); }
}

export async function findFace(url: string): Promise<FaceMarks> {
  const img = new Image(); img.src = url; await img.decode();
  const finder = await FaceFinder.open();
  try {
    // the finder likes faces that fill a fair part of the picture, so try the whole photo first, then a closer look
    for (const cut of [1, 0.6]) {
      const c = document.createElement("canvas"), iw = img.naturalWidth, ih = img.naturalHeight, side = Math.min(iw, ih) * cut, k = Math.min(1, 1024 / Math.max(iw, ih));
      const [sx, sy, sw, sh] = cut === 1 ? [0, 0, iw, ih] : [(iw - side) / 2, Math.max(0, ih * 0.05), side, side];
      c.width = Math.round(sw * (cut === 1 ? k : 1024 / side)); c.height = Math.round(sh * (cut === 1 ? k : 1024 / side));
      const g = c.getContext("2d")!; g.fillStyle = "#888"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
      const faces = await finder.find(c);
      if (faces.length > 1) throw new Error("There are several faces in this photo. Use a picture of one person.");
      if (faces.length === 1) return { width: iw, height: ih, points: faces[0].map((p) => [(sx + p.x * sw) / iw, (sy + p.y * sh) / ih, (p.z * sw) / iw]) };
    }
  } finally { await finder.close(); }
  throw new Error("No face was found. Use a sharp photo of one person looking into the camera, with the mouth closed.");
}
