/** Draws the avatar: on a screen, for hologram pyramids and fans, or in a headset. */
import {
  ACESFilmicToneMapping, CanvasTexture, CircleGeometry, Color, DirectionalLight, Group, HemisphereLight, Mesh, MeshBasicMaterial, MeshStandardMaterial, NoToneMapping,
  PerspectiveCamera, Plane, PlaneGeometry, PMREMGenerator, RingGeometry, Scene, SRGBColorSpace, Vector2, Vector3, WebGLRenderer, type WebGLRenderTarget,
} from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { loadAvatar, type Avatar } from "../avatars";
import { clamp } from "../avatars/types";
import type { Look, StageSettings, State } from "../common/protocol";
import { Eyes } from "./eyes";

export interface Voice { now(): { lips: Float32Array | null; loud: number } }
const FOV = 18;

export class Show {
  readonly canvas: HTMLCanvasElement;
  readonly renderer: WebGLRenderer;
  readonly scene = new Scene();
  readonly camera = new PerspectiveCamera(FOV, 1, 0.05, 60);
  avatar: Avatar | null = null;
  fps = 0;
  private holder = new Group(); private last = 0; private drawn = 0; private env: WebGLRenderTarget; private room: Group | null = null; private board: Board | null = null;
  private look: Look | null = null; private set: StageSettings; private loading = 0; private quality = 1; private slow = 0; private seen = 0; private xrPlace = false; private state: State = "idle"; private eyes = new Eyes(); private card: TestCard | null = null; private far = 3;
  onFrame: (dt: number) => void = () => {};

  constructor(private node: HTMLElement, settings: StageSettings, private voice: Voice) {
    this.set = settings;
    this.renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    this.canvas = this.renderer.domElement;
    this.renderer.toneMapping = ACESFilmicToneMapping; this.renderer.outputColorSpace = SRGBColorSpace; this.renderer.setClearColor(0, 0);
    this.renderer.xr.enabled = true;
    node.append(this.canvas);
    const pm = new PMREMGenerator(this.renderer); this.env = pm.fromScene(new RoomEnvironment(), 0.04); pm.dispose();
    this.scene.environment = this.env.texture;
    this.light();
    this.scene.add(this.holder);
    new ResizeObserver(() => this.resize()).observe(node);
    this.canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); setTimeout(() => location.reload(), 1500); }); // a kiosk must come back by itself
    this.resize();
    this.renderer.setAnimationLoop((t) => this.frame(t));
  }

  private lights: DirectionalLight[] = [];
  private light(): void {
    const key = new DirectionalLight(0xfff0df, 2.3), fill = new DirectionalLight(0xcfe0ff, 0.5), rim = new DirectionalLight(0xbcd6ff, 1.8);
    key.position.set(1.3, 2.6, 2.5); fill.position.set(-2, 1.6, 2); rim.position.set(-1.4, 2.4, -2.2);
    this.scene.add(key, fill, rim, new HemisphereLight(0xffffff, 0x404858, 0.25)); this.lights = [key, fill, rim];
    this.scene.environmentIntensity = 0.5;
  }

  async load(look: Look, energy: number): Promise<void> {
    const turn = ++this.loading, next = await loadAvatar(look, energy, new Scene(), this.camera, this.node);
    if (turn !== this.loading) { next.dispose(); return; }
    this.avatar?.root.removeFromParent(); this.avatar?.dispose();
    this.avatar = next; this.look = look; this.holder.add(next.root); next.state(this.state);
    this.renderer.toneMapping = next.flat ? NoToneMapping : ACESFilmicToneMapping;
    this.place();
  }
  apply(settings: StageSettings): void { this.set = settings; this.resize(); }
  setState(s: State): void {
    this.state = s;
    if (s === "asleep") { this.renderer.setScissorTest(false); this.renderer.clear(); } else this.avatar?.state(s);
  }
  /** Lines and letters instead of the avatar, for setting up holograms and projectors. */
  test(on: boolean): void {
    if (on === !!this.card) return;
    if (this.card) { this.scene.remove(this.card.group); this.card.dispose(); this.card = null; } else { this.card = new TestCard(); this.scene.add(this.card.group); }
    this.holder.visible = !on; if (this.board) this.board.mesh.visible = !on;
    this.place();
  }

  private get views(): number { return this.set.layout === "pyramid" || this.set.layout === "sides" ? 4 : 1; }
  resize(): void {
    const w = this.node.clientWidth || 1, h = this.node.clientHeight || 1;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2) * this.quality);
    this.renderer.setSize(w, h, false);
    this.place();
  }
  /** Point the camera so that the chosen part of the avatar fills the picture. */
  private place(): void {
    if (this.renderer.xr.isPresenting) return;
    const f = this.avatar?.frames[this.look?.framing ?? "upper"] ?? { y: 1.4, h: 0.9 }, w = this.node.clientWidth || 1, h = this.node.clientHeight || 1, solid = this.set.layout === "stereo";
    this.camera.aspect = this.views === 4 ? 1 : w / h; this.camera.fov = FOV;
    const wide = solid && this.set.stereo === "sbs-full" ? this.camera.aspect / 2 : this.camera.aspect; // what one eye sees
    const s = this.set.scale, narrow = Math.max(1, (this.avatar?.flat ? 0.8 : 0.66) / wide); // tall narrow screens step back a little
    const dist = (f.h * narrow) / s / 2 / Math.tan((FOV * Math.PI) / 360), [ox, oy] = this.set.offset;
    this.camera.position.set(-ox * f.h, f.y - oy * f.h, dist); this.camera.rotation.set(0, 0, 0); this.camera.updateProjectionMatrix(); this.far = dist;
    const high = 2 * dist * Math.tan((FOV * Math.PI) / 360), across = high * wide; // the picture at the avatar's distance, in metres
    this.card?.fit(this.camera.position.x, this.camera.position.y, across, high, this.views === 4);
    // a 3D picture has no ordinary captions, so they stand in the scene, a hand's breadth in front of the avatar
    if (solid && !this.board) { this.board = new Board(1536, 300); this.scene.add(this.board.mesh); this.board.mesh.visible = !this.card; } else if (!solid && this.board) this.unboard();
    if (solid && this.board) { const near = (dist - 0.18) / dist, bw = Math.min(across * 0.92, high * 1.5) * near; this.board.mesh.scale.setScalar(bw); this.board.mesh.position.set(this.camera.position.x, this.camera.position.y - (high / 2) * near + (bw * 300) / 1536 / 2 + high * 0.03, 0.18); this.board.mesh.rotation.set(0, 0, 0); }
  }
  private unboard(): void { this.board?.mesh.removeFromParent(); this.board = null; }

  /** For a physical figure the avatar goes on moving when no pictures are drawn: its window is hidden, or the PC is too slow. */
  pump(): void { const ms = performance.now(); if (this.last && ms - this.last > 40 && this.state !== "asleep" && !this.renderer.xr.isPresenting) this.step(ms); }
  private step(ms: number): void {
    const dt = clamp((ms - (this.last || ms - 16)) / 1000, 0, 0.25), v = this.voice.now(); this.last = Math.max(ms, this.last);
    this.avatar?.update(dt, v.lips, v.loud);
  }

  private frame(ms: number): void {
    const dt = Math.min(0.25, this.drawn ? (ms - this.drawn) / 1000 : 0.016); this.drawn = ms;
    if (this.state === "asleep") { this.last = ms; return; } // nothing to see, nothing to compute
    this.onFrame(dt);
    const xr = this.renderer.xr.isPresenting;
    if (xr) this.inHeadset(dt);
    this.step(ms);
    if (!xr && this.set.layout === "stereo") this.eyes.draw(this.renderer, this.scene, this.camera, this.set, this.node.clientWidth, this.node.clientHeight, this.far);
    else if (xr || this.views === 1) { this.renderer.setScissorTest(false); if (!xr) this.renderer.setViewport(0, 0, this.node.clientWidth, this.node.clientHeight); this.renderer.render(this.scene, this.camera); }
    else this.four();
    this.adapt(dt);
  }

  /** Four pictures around the middle, for a pyramid of acrylic glass. "sides" shows the avatar from its real left, back and right. */
  private four(): void {
    const w = this.node.clientWidth, h = this.node.clientHeight, size = Math.min(w, h), gap = this.set.gap * size, a = (size - gap) / 2, r = this.renderer, cx = w / 2, cy = h / 2;
    r.setScissorTest(false); r.setViewport(0, 0, w, h); r.clear();
    r.setScissorTest(true);
    const at: [number, number, number][] = [[cx - a / 2, cy - gap / 2 - a, 0], [cx + gap / 2, cy - a / 2, 1], [cx - a / 2, cy + gap / 2, 2], [cx - gap / 2 - a, cy - a / 2, 3]]; // bottom, right, top, left
    r.autoClear = false;
    for (const [x, y, k] of at) {
      this.camera.rotation.z = Math.PI - (k * Math.PI) / 2 - (this.set.rotate === 180 ? Math.PI : 0); // heads point outwards, or inwards when turned
      if (this.set.layout === "sides" && this.avatar && !this.avatar.flat) this.holder.rotation.y = ((this.set.flip ? k : -k) * Math.PI) / 2;
      this.wedge(k, 1 + gap / a);
      r.setViewport(x, y, a, a); r.setScissor(x, y, a, a); r.render(this.scene, this.camera);
    }
    r.clippingPlanes = []; r.autoClear = true; this.holder.rotation.y = 0; this.camera.rotation.z = 0;
  }

  private cuts = [new Plane(), new Plane()];
  /** Each pane mirrors only the wedge below it: cut every picture along the diagonals, so that no arm reaches into the next one. */
  private wedge(k: number, away: number): void {
    const c = this.camera, u = [[0, -1], [1, 0], [0, 1], [-1, 0]][k], at = (x: number, y: number) => new Vector3(x, y, 0.5).unproject(c), q = Math.SQRT1_2;
    c.updateMatrixWorld();
    const mid = at(0, 0), x = -u[0] * away, y = -u[1] * away; // where the four pictures meet, seen from this one
    this.cuts.forEach((p, i) => { const t = i ? -q : q; p.setFromCoplanarPoints(c.getWorldPosition(new Vector3()), at(x, y), at(x + u[0] * q - u[1] * t, y + u[1] * q + u[0] * t)); if (p.distanceToPoint(mid) < 0) p.negate(); });
    this.renderer.clippingPlanes = this.cuts;
  }

  /** Slower PCs get fewer pixels rather than a jerky picture. */
  private adapt(dt: number): void {
    this.fps = this.fps ? this.fps * 0.95 + (1 / Math.max(dt, 0.001)) * 0.05 : 60;
    if (this.renderer.xr.isPresenting || document.hidden || (this.seen += dt) < 4) return;
    if (this.fps < 24 && this.quality > 0.5) { if ((this.slow += dt) > 2.5) { this.quality = Math.max(0.5, this.quality - 0.2); this.slow = 0; this.resize(); } } else this.slow = 0;
  }

  // ---------------------------------------------------------------- headset
  async enterHeadset(mode: "immersive-vr" | "immersive-ar", onSelect: (down: boolean) => void, onEnd: () => void): Promise<void> {
    const session = await navigator.xr!.requestSession(mode, { requiredFeatures: ["local-floor"], optionalFeatures: ["hand-tracking"] });
    this.renderer.xr.setReferenceSpaceType("local-floor");
    if (mode === "immersive-vr") { this.room = gallery(this.set.accent); this.scene.add(this.room); this.scene.background = new Color("#0b1017"); }
    this.unboard(); this.board = new Board(1024, 768, 0.8); this.scene.add(this.board.mesh);
    this.xrPlace = true;
    session.addEventListener("selectstart", () => onSelect(true)); session.addEventListener("selectend", () => onSelect(false));
    session.addEventListener("end", () => {
      this.room?.removeFromParent(); this.unboard(); this.room = null; this.scene.background = null;
      this.holder.position.set(0, 0, 0); this.holder.rotation.set(0, 0, 0); this.avatar?.look(null); this.resize(); onEnd();
    });
    await this.renderer.xr.setSession(session);
  }
  private inHeadset(dt: number): void {
    const eye = this.renderer.xr.getCamera().getWorldPosition(new Vector3());
    if (this.xrPlace && eye.lengthSq() > 0) { // stand in front of the visitor, a conversation's distance away
      this.xrPlace = false; const f = new Vector3(0, 0, -1).applyQuaternion(this.renderer.xr.getCamera().quaternion).setY(0).normalize();
      this.holder.position.set(eye.x + f.x * 1.45, 0, eye.z + f.z * 1.45); this.holder.rotation.y = Math.atan2(-f.x, -f.z); this.room?.position.set(this.holder.position.x, 0, this.holder.position.z);
    }
    const d = eye.clone().sub(this.holder.position), want = Math.atan2(d.x, d.z); let turn = want - this.holder.rotation.y; turn = Math.atan2(Math.sin(turn), Math.cos(turn));
    if (this.avatar?.flat || Math.abs(turn) > 0.55) this.holder.rotation.y += turn * (1 - Math.exp(-dt / (this.avatar?.flat ? 0.1 : 0.7))); // turn the whole body when the visitor walks around
    this.avatar?.look(this.avatar.flat ? null : eye);
    if (this.board) { const s = this.holder.rotation.y; this.board.mesh.position.set(this.holder.position.x + Math.cos(s) * 0.78, 1.42, this.holder.position.z - Math.sin(s) * 0.78); this.board.mesh.lookAt(eye.x, 1.42, eye.z); }
  }
  /** A still picture of the avatar on the soft studio background, for lists. */
  picture(w: number, h: number): Promise<Blob> {
    const f = this.avatar?.frames.upper ?? { y: 1.4, h: 0.9 }, c = this.camera.clone(), size = this.renderer.getSize(new Vector2()), ratio = this.renderer.getPixelRatio(), out = document.createElement("canvas"), g = out.getContext("2d")!; out.width = w; out.height = h;
    c.aspect = w / h; c.position.set(0, f.y, (f.h * Math.max(1, 0.66 / c.aspect)) / 2 / Math.tan((FOV * Math.PI) / 360)); c.rotation.set(0, 0, 0); c.updateProjectionMatrix();
    this.renderer.setScissorTest(false); this.renderer.clippingPlanes = []; this.renderer.setPixelRatio(1); this.renderer.setSize(w, h, false); this.renderer.setViewport(0, 0, w, h); this.renderer.render(this.scene, c);
    const b = g.createRadialGradient(w / 2, h * 0.34, 0, w / 2, h * 0.34, h * 0.75); b.addColorStop(0, "#313e51"); b.addColorStop(1, "#0d1117"); g.fillStyle = b; g.fillRect(0, 0, w, h); g.drawImage(this.canvas, 0, 0, w, h);
    this.renderer.setPixelRatio(ratio); this.renderer.setSize(size.x, size.y, false); this.place();
    return new Promise((ok, no) => out.toBlob((x) => (x ? ok(x) : no(new Error("The picture could not be made."))), "image/webp", 0.9));
  }
  /** Captions beside the avatar, readable in the headset. */
  caption(question: string, answer: string, hint: string): void { this.board?.write(question, answer, hint, this.set.accent); }

  dispose(): void { this.renderer.setAnimationLoop(null); this.avatar?.dispose(); this.env.dispose(); this.renderer.dispose(); this.canvas.remove(); void this.lights; }
}

const FONT = '"Noto Sans Kannada","Noto Sans Bengali","Noto Sans Devanagari","JetBrains Mono",sans-serif';
class Board {
  readonly mesh: Mesh; private c = document.createElement("canvas"); private tex: CanvasTexture; private last = "";
  constructor(private w: number, private h: number, size = 1) { this.c.width = w; this.c.height = h; this.tex = new CanvasTexture(this.c); this.tex.colorSpace = SRGBColorSpace; this.mesh = new Mesh(new PlaneGeometry(size, (size * h) / w), new MeshBasicMaterial({ map: this.tex, transparent: true, toneMapped: false, depthWrite: false })); this.mesh.renderOrder = 9; this.write("", "", "", "#58a6ff"); }
  write(q: string, a: string, hint: string, accent: string): void {
    const key = q + "|" + a + "|" + hint; if (key === this.last) return; this.last = key;
    const g = this.c.getContext("2d")!, { w, h } = this; g.clearRect(0, 0, w, h);
    if (!q && !a && !hint) { this.tex.needsUpdate = true; return; }
    if (h < 500) { this.strip(g, a || q || hint, !!(a || q)); this.tex.needsUpdate = true; return; }
    g.fillStyle = "rgba(13,17,23,.88)"; g.beginPath(); g.roundRect(8, 8, 1008, 752, 44); g.fill(); g.strokeStyle = accent; g.lineWidth = 3; g.stroke();
    let y = 92; const font = FONT;
    const put = (t: string, size: number, col: string, max: number) => { g.font = `${size}px ${font}`; g.fillStyle = col; let line = "", n = 0; for (const w of t.split(" ")) { if (g.measureText(line + w).width > 900 && line) { if (++n > max) return; g.fillText(line, 60, y); y += size * 1.45; line = ""; } line += w + " "; } if (line.trim()) { g.fillText(line, 60, y); y += size * 1.45; } };
    if (q) { put(q, 38, "#8b949e", 3); y += 22; }
    put(a || hint, 48, a ? "#e6edf3" : "#8b949e", 9);
    this.tex.needsUpdate = true;
  }
  /** Up to three centred lines, the newest words if there are more. */
  private strip(g: CanvasRenderingContext2D, text: string, bright: boolean): void {
    const { w, h } = this, size = 62, lines: string[] = []; let line = ""; g.font = `600 ${size}px ${FONT}`;
    for (const x of text.split(" ")) { if (line && g.measureText(line + x).width > w - 110) { lines.push(line.trim()); line = ""; } line += x + " "; }
    if (line.trim()) lines.push(line.trim());
    const show = lines.slice(-3), top = h / 2 - ((show.length - 1) * size * 1.35) / 2; g.textAlign = "center"; g.textBaseline = "middle";
    const wide = Math.max(...show.map((l) => g.measureText(l).width)) + 90, high = show.length * size * 1.35 + 34;
    g.fillStyle = "rgba(13,17,23,.72)"; g.beginPath(); g.roundRect((w - wide) / 2, (h - high) / 2, wide, high, 34); g.fill();
    g.fillStyle = bright ? "#ffffff" : "#b9c4d0"; show.forEach((l, i) => g.fillText(l, w / 2, top + i * size * 1.35));
  }
}

/** What an installer needs to see: where the picture ends, what is up, whether it is mirrored, and which eye sees which picture. */
class TestCard {
  readonly group = new Group(); private faces: Mesh[] = [];
  constructor() { for (const [layer, eye] of [[0, ""], [1, "LEFT EYE"], [2, "RIGHT EYE"]] as const) { const m = new Mesh(new PlaneGeometry(1, 1), new MeshBasicMaterial({ toneMapped: false, transparent: layer > 0 })); m.layers.set(layer); m.renderOrder = layer ? 2 : 1; m.name = eye; this.faces.push(m); this.group.add(m); } }
  fit(x: number, y: number, w: number, h: number, wedge: boolean): void {
    this.group.position.set(x, y, 0); this.group.scale.set(w, h, 1);
    this.faces.forEach((m, i) => { const t = new CanvasTexture(i ? this.eye(m.name, w / h) : this.lines(w / h, wedge)), old = m.material as MeshBasicMaterial; t.colorSpace = SRGBColorSpace; old.map?.dispose(); old.map = t; old.needsUpdate = true; });
  }
  private sheet(ratio: number): [HTMLCanvasElement, CanvasRenderingContext2D, number, number] { const c = document.createElement("canvas"), h = ratio > 1 ? 1080 : Math.round(1080 / Math.max(ratio, 0.4)), w = Math.round(h * ratio); c.width = w; c.height = h; const g = c.getContext("2d")!; g.textAlign = "center"; g.textBaseline = "middle"; return [c, g, w, h]; }
  private lines(ratio: number, wedge: boolean): HTMLCanvasElement {
    const [c, g, w, h] = this.sheet(ratio), m = Math.min(w, h), line = (...p: number[]) => { g.beginPath(); g.moveTo(p[0], p[1]); for (let i = 2; i < p.length; i += 2) g.lineTo(p[i], p[i + 1]); g.stroke(); };
    g.strokeStyle = "#30465f"; g.lineWidth = 2; for (let i = 1; i < 16; i++) line((w / 16) * i, 0, (w / 16) * i, h); for (let i = 1; i < 9; i++) line(0, (h / 9) * i, w, (h / 9) * i);
    g.strokeStyle = "#ffffff"; g.lineWidth = 8; g.strokeRect(6, 6, w - 12, h - 12); g.lineWidth = 4; line(0, 0, w, h); line(w, 0, 0, h); line(w / 2, 0, w / 2, h); line(0, h / 2, w, h / 2);
    g.strokeStyle = "#58a6ff"; g.beginPath(); g.arc(w / 2, h / 2, m * 0.3, 0, 7); g.stroke();
    const say = (t: string, x: number, y: number, size: number, col = "#ffffff") => { g.font = `700 ${size}px "JetBrains Mono", monospace`; const l = g.measureText(t).width; g.fillStyle = "#000"; g.fillRect(x - l / 2 - 14, y - size * 0.7, l + 28, size * 1.4); g.fillStyle = col; g.fillText(t, x, y); };
    say("▲ TOP", w / 2, h * 0.1, m * 0.075); say("ABC 123", w / 2, h / 2, m * 0.11, "#3fb950"); if (!wedge) { say("LEFT", w * 0.1, h / 2, m * 0.045); say("RIGHT", w * 0.9, h / 2, m * 0.045); }
    return c;
  }
  private eye(name: string, ratio: number): HTMLCanvasElement { const [c, g, w, h] = this.sheet(ratio); g.font = `700 ${Math.min(w, h) * 0.07}px "JetBrains Mono", monospace`; g.fillStyle = name[0] === "L" ? "#d29922" : "#a371f7"; g.fillText(name, w * (name[0] === "L" ? 0.28 : 0.72), h * 0.74); return c; }
  dispose(): void { for (const m of this.faces) { (m.material as MeshBasicMaterial).map?.dispose(); (m.material as MeshBasicMaterial).dispose(); m.geometry.dispose(); } }
}

/** A quiet round gallery for virtual reality. */
function gallery(accent: string): Group {
  const g = new Group(), floor = new Mesh(new CircleGeometry(6, 64), new MeshStandardMaterial({ color: "#161c26", roughness: 0.85, metalness: 0.05 })); floor.rotation.x = -Math.PI / 2; g.add(floor);
  for (const [a, b, o] of [[0.62, 0.65, 0.9], [2.9, 2.92, 0.35], [5.9, 5.96, 0.5]] as const) { const r = new Mesh(new RingGeometry(a, b, 96), new MeshBasicMaterial({ color: accent, transparent: true, opacity: o })); r.rotation.x = -Math.PI / 2; r.position.y = 0.004; g.add(r); }
  const wall = new MeshStandardMaterial({ color: "#1b2431", roughness: 0.95 });
  for (let i = 0; i < 12; i++) { const p = new Mesh(new PlaneGeometry(1.7, 3.2), wall), a = (i / 12) * Math.PI * 2; p.position.set(Math.sin(a) * 6, 1.6, Math.cos(a) * 6); p.lookAt(0, 1.6, 0); g.add(p); const s = new Mesh(new PlaneGeometry(0.02, 3.2), new MeshBasicMaterial({ color: accent, transparent: true, opacity: 0.35 })); s.position.set(Math.sin(a + 0.26) * 5.97, 1.6, Math.cos(a + 0.26) * 5.97); s.lookAt(0, 1.6, 0); g.add(s); }
  return g;
}
