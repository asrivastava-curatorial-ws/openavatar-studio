/** Finds the 468 face points of a photo with MediaPipe Face Mesh. The program is part of the app; the photo never leaves this PC. */
import type { FaceMarks } from "../avatars/photo";

interface Finder { setOptions(o: object): void; onResults(f: (r: { multiFaceLandmarks?: { x: number; y: number; z: number }[][] }) => void): void; send(i: { image: HTMLCanvasElement }): Promise<void>; close(): Promise<void> }

function script(src: string): Promise<void> {
  return new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = () => ok(); s.onerror = () => no(new Error("The face finder could not be loaded.")); document.head.append(s); });
}

/** The finder reports a failed start only to the console, so do not wait for it for ever. */
const late = () => new Promise<never>((_, no) => setTimeout(() => no(new Error("The face finder did not answer. Please reload the page and try again.")), 60000));

export async function findFace(url: string): Promise<FaceMarks> {
  const w = window as unknown as { FaceMesh?: new (o: object) => Finder };
  if (!w.FaceMesh) await script("/face/face_mesh.js");
  const img = new Image(); img.src = url; await img.decode();
  const finder = new w.FaceMesh!({ locateFile: (f: string) => `/face/${f}` });
  finder.setOptions({ maxNumFaces: 2, refineLandmarks: false, minDetectionConfidence: 0.4, staticImageMode: true });
  let faces: { x: number; y: number; z: number }[][] = [];
  finder.onResults((r) => { faces = r.multiFaceLandmarks ?? []; });
  try {
    // the finder likes faces that fill a fair part of the picture, so try the whole photo first, then a closer look
    for (const cut of [1, 0.6]) {
      const c = document.createElement("canvas"), iw = img.naturalWidth, ih = img.naturalHeight, side = Math.min(iw, ih) * cut, k = Math.min(1, 1024 / Math.max(iw, ih));
      const [sx, sy, sw, sh] = cut === 1 ? [0, 0, iw, ih] : [(iw - side) / 2, Math.max(0, ih * 0.05), side, side];
      c.width = Math.round(sw * (cut === 1 ? k : 1024 / side)); c.height = Math.round(sh * (cut === 1 ? k : 1024 / side));
      const g = c.getContext("2d")!; g.fillStyle = "#888"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
      await Promise.race([finder.send({ image: c }), late()]);
      if (faces.length > 1) throw new Error("There are several faces in this photo. Use a picture of one person.");
      if (faces.length === 1) return { width: iw, height: ih, points: faces[0].slice(0, 468).map((p) => [(sx + p.x * sw) / iw, (sy + p.y * sh) / ih, (p.z * sw) / iw]) };
    }
  } finally { await finder.close().catch(() => {}); }
  throw new Error("No face was found. Use a sharp photo of one person looking into the camera, with the mouth closed.");
}
