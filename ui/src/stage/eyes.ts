/** Two pictures, one for each eye: for 3D screens, 3D projectors, and red-cyan glasses. */
import { StereoCamera, type Camera, type PerspectiveCamera, type Scene, type WebGLRenderer } from "three";
import type { StageSettings } from "../common/protocol";

export class Eyes {
  private pair = new StereoCamera();

  /** `far` is the distance to the avatar: it stands exactly in the screen, its hands and captions come out of it. */
  draw(r: WebGLRenderer, scene: Scene, camera: PerspectiveCamera, set: StageSettings, w: number, h: number, far: number): void {
    const p = this.pair, kind = set.stereo;
    p.aspect = kind === "sbs-full" ? 0.5 : 1; // "half" formats are squeezed here and stretched again by the screen
    p.eyeSep = 0.064 * set.depth; camera.focus = far;
    camera.updateMatrixWorld(); p.update(camera);
    const [a, b]: Camera[] = set.swap_eyes ? [p.cameraR, p.cameraL] : [p.cameraL, p.cameraR], auto = r.autoClear;
    r.setScissorTest(false); r.setViewport(0, 0, w, h); r.clear(); r.autoClear = false;
    if (kind === "red-cyan") {
      const gl = r.getContext(), mask = r.state.buffers.color, only = (red: boolean, rest: boolean) => { mask.setLocked(false); gl.colorMask(red, rest, rest, true); mask.setLocked(true); };
      only(true, false); r.render(scene, a);
      r.clearDepth();
      only(false, true); r.render(scene, b);
      mask.setLocked(false); gl.colorMask(true, true, true, true);
    } else {
      const parts: [number, number, number, number][] = kind === "tab" ? [[0, h / 2, w, h / 2], [0, 0, w, h / 2]] : [[0, 0, w / 2, h], [w / 2, 0, w / 2, h]];
      r.setScissorTest(true);
      [a, b].forEach((c, i) => { r.setViewport(...parts[i]); r.setScissor(...parts[i]); r.render(scene, c); });
      r.setScissorTest(false);
    }
    r.autoClear = auto;
  }
}
