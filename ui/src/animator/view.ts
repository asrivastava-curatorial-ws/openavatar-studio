/** Shows the jointed doll in a page: lit like a workshop, turned with the mouse or a finger. */
import { ACESFilmicToneMapping, Color, DirectionalLight, GridHelper, HemisphereLight, PerspectiveCamera, PMREMGenerator, Raycaster, Scene, SRGBColorSpace, Vector2, Vector3, WebGLRenderer } from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { AT, REST } from "../avatars/signals";
import { Mannequin } from "./mannequin";

export class View {
  readonly doll = new Mannequin();
  readonly renderer = new WebGLRenderer({ antialias: true, alpha: true });
  readonly scene = new Scene(); readonly camera = new PerspectiveCamera(24, 1, 0.05, 30);
  private now = Float32Array.from(REST); private goal: ArrayLike<number> = REST; private turn = 0.28; private tip = 0.06; private near = 1; private last = 0; private see: ResizeObserver; private still = 0; private closer = false; private zoom = 0; private far = 0;
  onPick: (joint: string) => void = () => {};

  constructor(private node: HTMLElement) {
    const r = this.renderer; r.toneMapping = ACESFilmicToneMapping; r.outputColorSpace = SRGBColorSpace; r.setClearColor(0, 0); node.append(r.domElement); r.domElement.style.cssText = "width:100%;height:100%;display:block;touch-action:pan-y;cursor:grab";
    const pm = new PMREMGenerator(r); this.scene.environment = pm.fromScene(new RoomEnvironment(), 0.05).texture; pm.dispose(); this.scene.environmentIntensity = 0.42;
    const key = new DirectionalLight("#fff3e4", 2.1), rim = new DirectionalLight("#8fc1ff", 1.3); key.position.set(1.4, 2.8, 2.6); rim.position.set(-1.8, 2.2, -1.6); this.scene.add(key, rim, new HemisphereLight("#dfe9f5", "#20262e", 0.35), this.doll.root);
    const grid = new GridHelper(2.4, 16, new Color("#30363d"), new Color("#21262d")); grid.position.y = 0.76; this.scene.add(grid);
    this.see = new ResizeObserver(() => this.size()); this.see.observe(node); this.size(); this.pointer(); r.setAnimationLoop((t) => this.frame(t));
  }
  show(v: ArrayLike<number>): void { this.goal = v; this.still = 0; }
  face(on: boolean): void { this.closer = on; this.still = 0; }
  /** Something else has changed, such as a colour: draw again. */
  touch(): void { this.still = 0; }
  private size(): void { const w = this.node.clientWidth || 1, h = this.node.clientHeight || 1; this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.still = 0; }

  private pointer(): void {
    const c = this.renderer.domElement; let from: { x: number; y: number; turn: number; tip: number; far: boolean } | null = null;
    c.addEventListener("pointerdown", (e) => { from = { x: e.clientX, y: e.clientY, turn: this.turn, tip: this.tip, far: false }; c.setPointerCapture(e.pointerId); });
    c.addEventListener("pointermove", (e) => { if (!from) return; const dx = e.clientX - from.x, dy = e.clientY - from.y; if (Math.hypot(dx, dy) > 5) from.far = true; if (from.far) { this.turn = from.turn - dx * 0.008; this.tip = Math.max(-0.5, Math.min(1.1, from.tip + (e.pointerType === "mouse" ? dy * 0.006 : 0))); this.still = 0; } });
    const up = (e: PointerEvent) => { if (from && !from.far) this.click(e); from = null; }; c.addEventListener("pointerup", up); c.addEventListener("pointercancel", () => { from = null; });
    c.addEventListener("wheel", (e) => { if (!e.ctrlKey && !e.shiftKey) return; e.preventDefault(); this.near = Math.max(0.35, Math.min(1.6, this.near * (1 + e.deltaY * 0.001))); this.still = 0; }, { passive: false });
  }
  private click(e: PointerEvent): void {
    const b = this.renderer.domElement.getBoundingClientRect(), ray = new Raycaster(); ray.setFromCamera(new Vector2(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2), this.camera);
    const hit = ray.intersectObject(this.doll.root, true)[0]?.object, joint = hit && this.doll.pick(hit); if (joint) this.onPick(joint);
  }
  frame(ms: number): void {
    const dt = Math.min(0.1, (ms - this.last) / 1000); this.last = ms; if (this.still > 1.5) return; // nothing moves: nothing is drawn
    let moved = 0; const k = 1 - Math.exp(-dt / 0.035); for (let i = 0; i < this.now.length; i++) { const d = this.goal[i] - this.now[i]; if (Math.abs(d) > 0.002) moved = 1; this.now[i] += d * k; }
    this.zoom += ((this.closer ? 1 : 0) - this.zoom) * (1 - Math.exp(-dt / 0.18)); if (Math.abs((this.closer ? 1 : 0) - this.zoom) > 0.002) moved = 1;
    this.still = moved ? 0 : this.still + dt; this.draw(1 - Math.exp(-dt / 0.25));
  }
  draw(follow = 1): void {
    this.doll.pose(this.now); const z = this.zoom, at = new Vector3(0, 1.235 + 0.4 * z, 0), half = Math.tan((this.camera.fov * Math.PI) / 360), tall = 0.53 - 0.36 * z, wide = (1 - z) * Math.max(0.47, this.doll.reach(this.turn) + 0.05) + z * 0.135, want = (this.near / half) * Math.max(tall, wide / this.camera.aspect);
    const d = (this.far = this.far ? this.far + (want - this.far) * follow : want); if (Math.abs(want - d) > 0.004) this.still = 0;
    this.camera.position.set(at.x + d * Math.sin(this.turn) * Math.cos(this.tip), at.y + d * Math.sin(this.tip), at.z + d * Math.cos(this.turn) * Math.cos(this.tip)); this.camera.lookAt(at); this.camera.updateProjectionMatrix(); this.renderer.render(this.scene, this.camera);
  }
  jump(v: ArrayLike<number>): void { this.goal = v; this.now = Float32Array.from(v); this.still = 0; this.far = 0; }
  dispose(): void { this.renderer.setAnimationLoop(null); this.see.disconnect(); this.doll.dispose(); this.renderer.dispose(); this.renderer.domElement.remove(); }
}
export { AT };
