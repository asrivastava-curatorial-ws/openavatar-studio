/** An illustrated person, drawn live on a canvas. Colours, hair, clothes and accessories can be chosen freely. */
import { CanvasTexture, Mesh, MeshBasicMaterial, PlaneGeometry, SRGBColorSpace, type Vector3 } from "three";
import type { Look, State } from "../common/protocol";
import { AT } from "./signals";
import { between, Blink, clamp, drift, ease, lerp, mouth, type Avatar, type Frame } from "./types";

const W = 1000, H = 1250;
type P = [number, number];
type HandShape = "relax" | "open" | "index" | "thumb" | "flat" | "join";
interface ArmPose { elbow: P; hand: P; turn: number; shape: HandShape }
const REST: ArmPose = { elbow: [196, 1100], hand: [262, 1345], turn: 0, shape: "relax" };
// given for the arm on the left of the picture; the other arm is mirrored
const POSES: Record<string, { l?: ArmPose; r?: ArmPose; hold: number }> = {
  namaste: { l: { elbow: [232, 1128], hand: [482, 1010], turn: 0.1, shape: "join" }, r: { elbow: [232, 1128], hand: [482, 1010], turn: 0.1, shape: "join" }, hold: 1.9 },
  wave: { l: { elbow: [120, 985], hand: [150, 742], turn: -0.1, shape: "open" }, hold: 1.9 },
  index: { l: { elbow: [150, 1075], hand: [225, 868], turn: 0.1, shape: "index" }, hold: 1.7 },
  thumbs: { l: { elbow: [150, 1085], hand: [240, 905], turn: 0, shape: "thumb" }, hold: 1.7 },
  side: { l: { elbow: [165, 1095], hand: [110, 930], turn: -1.05, shape: "flat" }, hold: 1.7 },
  shrug: { l: { elbow: [190, 1100], hand: [92, 925], turn: -1.15, shape: "flat" }, r: { elbow: [190, 1100], hand: [92, 925], turn: -1.15, shape: "flat" }, hold: 1.9 },
  wide: { l: { elbow: [140, 1040], hand: [72, 862], turn: -0.5, shape: "open" }, r: { elbow: [140, 1040], hand: [72, 862], turn: -0.5, shape: "open" }, hold: 1.6 },
  think: { l: { elbow: [250, 1100], hand: [408, 742], turn: 0.35, shape: "index" }, hold: 2.0 },
};
export const PUPPET_COLOURS = { skin: "#b97a50", hair: "#1d1614", cloth: "#0f766e", trim: "#e0a83a", under: "#f5efe3", lips: "#a8463f", eyes: "#3a2417" };
export const PUPPET_HAIR = ["long", "bun", "short", "curly", "grey-short"] as const;

function shade(hex: string, f: number): string { // f < 0 darker, f > 0 lighter
  const n = parseInt(hex.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(f < 0 ? v * (1 + f) : v + (255 - v) * f));
  return `rgb(${c.join()})`;
}

export class Puppet implements Avatar {
  readonly root: Mesh;
  readonly frames: Record<"head" | "upper" | "mid" | "full", Frame> = { head: { y: 1.62, h: 0.66 }, upper: { y: 1.4, h: 1.2 }, mid: { y: 1.37, h: 1.3 }, full: { y: 1.37, h: 1.34 } };
  readonly flat = true; readonly limbs = false;
  private c = document.createElement("canvas"); private g: CanvasRenderingContext2D; private tex: CanvasTexture;
  private k: typeof PUPPET_COLOURS; private style: string; private marks: string; private f: boolean;
  private t = Math.random() * 30; private blink = new Blink(); private now: State = "idle";
  private m = { open: 0, wide: 0, round: 0 }; private smile = 0.5; private smileTo = 0.5; private smileFor = 0; private brow = 0;
  private head = { x: 0, y: 0, r: 0 }; private eye = { x: 0, y: 0 }; private wander = { x: 0, y: 0, in: 1 }; private gaze: { x: number; y: number } | null = null;
  private nod = 0; private shake = 0; private waving = 0; private last = 0; private shut = 0;
  private arm: { l: ArmPose; r: ArmPose } = { l: copy(REST), r: copy(REST) }; private goal = { l: REST, r: REST, left: 0 };

  constructor(look: Look, private energy: number) {
    this.f = look.gender === "F";
    this.k = { ...PUPPET_COLOURS, ...(look.colours ?? {}) };
    this.style = look.hair || (this.f ? "long" : "short");
    this.marks = look.marks ?? (this.f ? "bindi,earrings" : "");
    this.c.width = W; this.c.height = H;
    this.g = this.c.getContext("2d")!;
    this.tex = new CanvasTexture(this.c); this.tex.colorSpace = SRGBColorSpace; this.tex.anisotropy = 4;
    this.root = new Mesh(new PlaneGeometry(1.2, 1.5), new MeshBasicMaterial({ map: this.tex, transparent: true, toneMapped: false }));
    this.root.position.y = 1.3;
    this.draw(0);
  }

  update(dt: number, lips: Float32Array | null, loud: number): void {
    dt = Math.min(dt, 0.1); this.t += dt; const t = this.t, m = mouth(lips);
    this.m.open = ease(this.m.open, m.open * (0.75 + loud * 0.5), dt, 0.03); this.m.wide = ease(this.m.wide, m.wide, dt, 0.045); this.m.round = ease(this.m.round, m.round, dt, 0.045);
    if (this.smileFor > 0 && (this.smileFor -= dt) <= 0) this.smileTo = 0.5;
    this.smile = ease(this.smile, this.smileTo, dt, 0.25);
    this.brow = ease(this.brow, (this.now === "hearing" ? 0.45 : this.now === "thinking" ? 0.8 : 0) + loud * 0.5, dt, 0.18);
    if ((this.wander.in -= dt) <= 0) { const q = this.now === "idle" ? 1 : 0.3; this.wander = { x: between(-1, 1) * q, y: between(-0.6, 0.5) * q, in: between(0.7, 3.2) }; }
    const to = this.gaze ?? (this.now === "thinking" ? { x: 0.7, y: -0.9 } : this.wander);
    this.eye.x = ease(this.eye.x, to.x, dt, 0.05); this.eye.y = ease(this.eye.y, to.y, dt, 0.05);
    this.nod = Math.max(0, this.nod - dt); this.shake = Math.max(0, this.shake - dt);
    this.head.x = ease(this.head.x, to.x * 0.55 + drift(t, 2) * 0.35 + Math.sin(this.shake * 12) * 0.9 * Math.min(1, this.shake * 3), dt, 0.14);
    this.head.y = ease(this.head.y, to.y * 0.35 + drift(t, 6) * 0.2 + Math.sin(this.nod * 11) * 0.9 * Math.min(1, this.nod * 3) + loud * 0.3 * Math.sin(t * 8), dt, 0.09);
    this.head.r = ease(this.head.r, drift(t, 4) * 0.03 + (this.now === "listening" || this.now === "hearing" ? 0.045 : 0), dt, 0.3);
    if (this.goal.left > 0 && (this.goal.left -= dt) <= 0) this.goal = { l: REST, r: REST, left: 0 };
    this.waving = Math.max(0, this.waving - dt);
    for (const s of ["l", "r"] as const) {
      const a = this.arm[s], b = this.goal[s];
      for (const j of ["elbow", "hand"] as const) for (const i of [0, 1]) a[j][i] = ease(a[j][i], b[j][i], dt, 0.13);
      a.turn = ease(a.turn, b.turn + (s === "l" && this.waving > 0 ? Math.sin(t * 9) * 0.4 : 0), dt, 0.07);
      if (Math.hypot(a.hand[0] - b.hand[0], a.hand[1] - b.hand[1]) < 260 || b.shape !== "relax") a.shape = b.shape;
    }
    this.draw((this.shut = this.blink.update(dt)));
  }

  // ---------------------------------------------------------------- drawing
  private draw(closed: number): void {
    const { g, k } = this, breathe = Math.sin(this.t * 1.7) * 4;
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H); g.lineJoin = g.lineCap = "round";
    const hx = this.head.x * 16, hy = this.head.y * 12;
    g.save(); this.pivot(hx, hy); this.backHair(); g.restore();
    this.torso(breathe);
    g.save(); this.pivot(hx, hy); this.face(closed); g.restore();
    this.drawArm(this.arm.l, false, breathe); this.drawArm(this.arm.r, true, breathe);
    void k; this.tex.needsUpdate = true;
  }
  private pivot(x: number, y: number): void { this.g.translate(500 + x, 690 + y); this.g.rotate(this.head.r); this.g.translate(-500, -690); }
  private path(d: string, fill: string | CanvasGradient): void { this.g.fillStyle = fill; this.g.fill(new Path2D(d)); }

  private backHair(): void {
    const { g, k, style } = this;
    const c = style === "grey-short" ? "#8d8a88" : k.hair, dark = shade(c, -0.25);
    if (style === "long") this.path("M318 380 C290 180 420 118 505 118 C600 118 712 190 684 390 C700 560 742 700 700 868 C640 900 590 880 560 850 L440 850 C410 884 356 900 300 866 C262 700 300 560 318 380Z", dark);
    if (style === "bun") { g.fillStyle = dark; g.beginPath(); g.ellipse(500, 142, 84, 70, 0, 0, 7); g.fill(); this.path("M326 420 C300 210 410 150 500 150 C590 150 700 210 674 420 L664 560 L336 560Z", dark); }
    if (style === "curly") { g.fillStyle = dark; for (let i = 0; i < 16; i++) { const a = Math.PI * (0.93 + (1.14 * i) / 15); g.beginPath(); g.arc(500 + Math.cos(a) * 196, 372 + Math.sin(a) * 210, 70, 0, 7); g.fill(); } }
  }

  private torso(b: number): void {
    const { g, k } = this, d = this.f ? 0 : 26;
    const cloth = g.createLinearGradient(150, 700, 850, 1250); cloth.addColorStop(0, shade(k.cloth, 0.12)); cloth.addColorStop(0.55, k.cloth); cloth.addColorStop(1, shade(k.cloth, -0.28));
    // neck
    const neck = g.createLinearGradient(0, 600, 0, 800); neck.addColorStop(0, shade(k.skin, -0.3)); neck.addColorStop(1, shade(k.skin, -0.08));
    this.path(`M${430 - d / 3} 600 L${570 + d / 3} 600 C${572 + d / 3} 700 590 735 640 752 L500 ${850} L360 752 C410 735 ${428 - d / 3} 700 ${430 - d / 3} 600Z`, neck);
    this.path(`M${392 - d} ${742 - b} C300 ${768 - b} ${212 - d} ${790 - b} ${176 - d} ${872 - b} C${150 - d} 960 ${150 - d} 1120 ${158 - d} 1260 L${842 + d} 1260 C${850 + d} 1120 ${850 + d} 960 ${824 + d} ${872 - b} C${788 + d} ${790 - b} 700 ${768 - b} ${608 + d} ${742 - b} C586 ${800 - b} 540 ${838 - b} 500 ${846 - b} C460 ${838 - b} 414 ${800 - b} ${392 - d} ${742 - b}Z`, cloth);
    // neckline with woven border, and a placket
    g.strokeStyle = k.trim; g.lineWidth = 15; g.stroke(new Path2D(`M${396 - d} ${746 - b} C420 ${800 - b} 460 ${838 - b} 500 ${846 - b} C540 ${838 - b} 580 ${800 - b} ${604 + d} ${746 - b}`));
    g.lineWidth = 13; g.stroke(new Path2D(`M500 ${846 - b} L500 ${1030 - b}`));
    g.fillStyle = shade(k.trim, 0.45); for (let i = 0; i < 4; i++) { g.beginPath(); g.arc(500, 880 + i * 42 - b, 5.5, 0, 7); g.fill(); }
    g.strokeStyle = shade(k.cloth, -0.35); g.globalAlpha = 0.45; g.lineWidth = 5;
    g.stroke(new Path2D("M262 905 C282 980 284 1080 270 1250")); g.stroke(new Path2D("M738 905 C718 980 716 1080 730 1250")); g.globalAlpha = 1;
    // the head's shadow on the neck
    g.save(); g.globalAlpha = 0.22; g.fillStyle = "#1a0d08"; g.beginPath(); g.ellipse(500 + this.head.x * 10, 652, 92, 46, 0, 0, 7); g.fill(); g.restore();
  }

  private face(closed: number): void {
    const { g, k, style, m, smile } = this, px = this.head.x * 15 + this.eye.x * 1.5, py = this.head.y * 11, jaw = m.open * 26, wide = this.f ? 0 : 9;
    // ears move the other way when the head turns
    for (const s of [-1, 1]) { g.fillStyle = shade(k.skin, -0.12); g.beginPath(); g.ellipse(500 + s * (170 + wide) - px * 0.35, 432 - py * 0.3, 27, 45, s * 0.12, 0, 7); g.fill(); g.fillStyle = shade(k.skin, -0.28); g.beginPath(); g.ellipse(500 + s * (170 + wide) - px * 0.35, 434 - py * 0.3, 13, 25, s * 0.12, 0, 7); g.fill(); }
    if (this.marks.includes("earrings")) for (const s of [-1, 1]) { g.fillStyle = k.trim; g.beginPath(); g.arc(500 + s * 176 - px * 0.35, 488 - py * 0.3, 10, 0, 7); g.fill(); }
    const skin = g.createRadialGradient(470, 360, 40, 500, 430, 330); skin.addColorStop(0, shade(k.skin, 0.2)); skin.addColorStop(0.6, k.skin); skin.addColorStop(1, shade(k.skin, -0.2));
    const cw = this.f ? 58 : 82; // chin
    this.path(`M${328 - wide} 370 C${322 - wide} 230 410 186 500 186 C590 186 ${678 + wide} 230 ${672 + wide} 370 C${676 + wide} 470 660 ${545 + jaw * 0.5} ${500 + cw + 38} ${606 + jaw} C${500 + cw * 0.6} ${636 + jaw} 520 ${642 + jaw} 500 ${642 + jaw} C480 ${642 + jaw} ${500 - cw * 0.6} ${636 + jaw} ${500 - cw - 38} ${606 + jaw} C340 ${545 + jaw * 0.5} ${324 - wide} 470 ${328 - wide} 370Z`, skin);
    // cheeks
    g.save(); g.globalAlpha = 0.16 + 0.12 * Math.max(0, smile); for (const s of [-1, 1]) { const r = g.createRadialGradient(500 + s * 98 + px, 500 + py, 4, 500 + s * 98 + px, 500 + py, 52); r.addColorStop(0, "#d8433a"); r.addColorStop(1, "rgba(216,67,58,0)"); g.fillStyle = r; g.beginPath(); g.arc(500 + s * 98 + px, 500 + py, 52, 0, 7); g.fill(); } g.restore();
    if (this.marks.includes("beard")) { g.save(); g.globalAlpha = 0.92; const h = style === "grey-short" ? "#a9a6a3" : k.hair; this.path(`M${330 - wide} 430 C${336 - wide} 560 370 ${640 + jaw} 500 ${668 + jaw} C630 ${640 + jaw} ${664 + wide} 560 ${670 + wide} 430 C640 540 610 520 ${590 + px} ${512 + py} C560 488 440 488 ${410 + px} ${512 + py} C390 520 360 540 ${330 - wide} 430Z`, h); g.restore(); }
    this.eyes(closed, px, py);
    // nose
    g.strokeStyle = shade(k.skin, -0.32); g.lineWidth = 6; g.globalAlpha = 0.75; g.stroke(new Path2D(`M${486 + px * 1.35} ${492 + py} C${478 + px * 1.35} ${508 + py} ${492 + px * 1.35} ${514 + py} ${503 + px * 1.35} ${512 + py} C${514 + px * 1.35} ${514 + py} ${526 + px * 1.35} ${506 + py} ${519 + px * 1.35} ${494 + py}`)); g.globalAlpha = 1;
    this.lips(px, py);
    if (this.marks.includes("moustache")) { const h = style === "grey-short" ? "#a9a6a3" : k.hair; this.path(`M${500 + px} ${530 + py} C${460 + px} ${518 + py} ${432 + px} ${534 + py} ${414 + px} ${560 + py} C${446 + px} ${552 + py} ${478 + px} ${552 + py} ${500 + px} ${545 + py} C${522 + px} ${552 + py} ${554 + px} ${552 + py} ${586 + px} ${560 + py} C${568 + px} ${534 + py} ${540 + px} ${518 + py} ${500 + px} ${530 + py}Z`, h); }
    if (this.marks.includes("bindi")) { g.fillStyle = "#c81e2b"; g.beginPath(); g.arc(500 + px * 1.1, 346 + py, 9.5, 0, 7); g.fill(); }
    this.frontHair(px * 0.35, py * 0.35);
    if (this.marks.includes("glasses")) {
      g.strokeStyle = "#20242b"; g.lineWidth = 9; g.fillStyle = "rgba(190,220,255,.13)";
      for (const s of [-1, 1]) { g.beginPath(); g.roundRect(500 + s * 78 - 56 + px, 384 + py, 112, 84, 34); g.fill(); g.stroke(); }
      g.beginPath(); g.moveTo(478 + px, 414 + py); g.quadraticCurveTo(500 + px, 402 + py, 522 + px, 414 + py); g.stroke();
      for (const s of [-1, 1]) { g.beginPath(); g.moveTo(500 + s * 134 + px, 412 + py); g.lineTo(500 + s * (172 + wide) - px * 0.35, 420); g.stroke(); }
    }
  }

  private eyes(closed: number, px: number, py: number): void {
    const { g, k } = this, hair = this.style === "grey-short" ? "#8d8a88" : k.hair, happy = clamp((this.smile - 0.7) * 2) * (this.m.open > 0.1 ? 0.3 : 0.6);
    for (const s of [-1, 1]) {
      const x = 500 + s * 78 + px, y = 426 + py, a = 38, up = lerp(27, 1, clamp(closed)), lo = 20 - happy * 9;
      const eye = new Path2D(`M${x - a} ${y + 3} C${x - a * 0.5} ${y - up * 1.18} ${x + a * 0.5} ${y - up * 1.18} ${x + a} ${y + 3} C${x + a * 0.55} ${y + lo} ${x - a * 0.55} ${y + lo} ${x - a} ${y + 3}Z`);
      g.save(); g.clip(eye); g.fillStyle = "#fbf7f2"; g.fillRect(x - 60, y - 60, 120, 120);
      const ix = x + this.eye.x * 13, iy = y + 1 + this.eye.y * 9;
      const iris = g.createRadialGradient(ix, iy, 3, ix, iy, 21); iris.addColorStop(0, shade(k.eyes, 0.25)); iris.addColorStop(1, shade(k.eyes, -0.35)); g.fillStyle = iris; g.beginPath(); g.arc(ix, iy, 21, 0, 7); g.fill();
      g.fillStyle = "#0c0705"; g.beginPath(); g.arc(ix, iy, 10.5, 0, 7); g.fill(); g.fillStyle = "#fff"; g.beginPath(); g.arc(ix - 6, iy - 7, 5, 0, 7); g.fill();
      g.fillStyle = "rgba(20,8,4,.22)"; g.fillRect(x - 60, y - 60, 120, 60 - up * 0.55); g.restore();
      g.strokeStyle = "#160d0a"; g.lineWidth = this.f ? 8.5 : 6; g.stroke(new Path2D(`M${x - a - (this.f && s < 0 ? 7 : 0)} ${y + (this.f && s < 0 ? -3 : 3)} C${x - a * 0.5} ${y - up * 1.22} ${x + a * 0.5} ${y - up * 1.22} ${x + a + (this.f && s > 0 ? 7 : 0)} ${y + (this.f && s > 0 ? -3 : 3)}`));
      const by = y - 58 - this.brow * 13; g.strokeStyle = hair; g.lineWidth = this.f ? 11 : 16;
      g.stroke(new Path2D(`M${x - s * 40} ${by + 8 - this.brow * 3} Q${x + s * 6} ${by - 13} ${x + s * 46} ${by + 9}`));
    }
  }

  private lips(px: number, py: number): void {
    const { g, k, m, smile } = this, x = 500 + px * 1.15, y = 566 + py, w = 56 + m.wide * 15 - m.round * 24 + smile * 10, o = m.open * 58 + m.round * 9, c = smile * 11 * (1 - m.open * 0.5);
    const top = y - 7 - m.round * 5, bottom = y + 9 + o, L = x - w, R = x + w, cy = y - c;
    if (o > 3) {
      const inner = new Path2D(`M${L + 7} ${cy + 2} Q${x} ${top + 6} ${R - 7} ${cy + 2} Q${x + w * 0.6} ${bottom - 3} ${x} ${bottom - 3} Q${x - w * 0.6} ${bottom - 3} ${L + 7} ${cy + 2}Z`);
      g.fillStyle = "#3b0d10"; g.fill(inner); g.save(); g.clip(inner);
      g.fillStyle = "#fdf8f1"; g.beginPath(); g.roundRect(x - w * 0.72, top - 8, w * 1.44, 24, 9); g.fill();
      g.fillStyle = "#c4544f"; g.beginPath(); g.ellipse(x, bottom + 8, w * 0.55, 24, 0, 0, 7); g.fill(); g.restore();
    }
    g.fillStyle = k.lips;
    g.fill(new Path2D(`M${L} ${cy} C${x - w * 0.5} ${top - 9} ${x - 12} ${top - 12} ${x} ${top - 5} C${x + 12} ${top - 12} ${x + w * 0.5} ${top - 9} ${R} ${cy} Q${x} ${o > 3 ? top + 8 : y + 5 + c * 0.55} ${L} ${cy}Z`));
    g.fillStyle = shade(k.lips, 0.14);
    g.fill(new Path2D(`M${L} ${cy} Q${x} ${o > 3 ? bottom * 2 - cy - 14 : y + 5 + c * 0.55} ${R} ${cy} Q${x} ${(o > 3 ? bottom * 2 - cy - 14 : y + 5 + c * 0.55) + 26} ${L} ${cy}Z`));
  }

  private frontHair(px: number, py: number): void {
    const { g, k, style } = this, c = style === "grey-short" ? "#a9a6a3" : k.hair;
    const hair = g.createLinearGradient(330, 130, 690, 420); hair.addColorStop(0, shade(c, 0.2)); hair.addColorStop(0.4, c); hair.addColorStop(1, shade(c, -0.2));
    g.save(); g.translate(px, py);
    if (style === "long") this.path("M314 470 C286 250 380 128 500 124 C622 128 716 250 686 470 C676 400 668 350 628 300 C590 262 540 232 492 214 C470 268 380 300 346 352 C326 392 322 420 314 470Z", hair);
    else if (style === "bun") this.path("M318 430 C300 250 390 146 500 144 C610 146 700 250 682 430 C674 340 640 262 500 232 C360 262 326 340 318 430Z", hair);
    else if (style === "curly") { g.fillStyle = hair; for (const [x, y, r] of [[352, 300, 56], [396, 238, 58], [452, 204, 58], [512, 196, 58], [570, 210, 58], [622, 250, 56], [656, 310, 48]]) { g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); } }
    else this.path("M316 404 C296 240 380 140 512 138 C640 140 706 240 684 404 C676 372 668 340 654 312 C640 290 610 268 560 262 C480 258 430 280 380 262 C352 290 330 340 316 404Z", hair);
    g.restore();
  }

  private drawArm(a: ArmPose, mirror: boolean, b: number): void {
    const { g, k } = this;
    if (a.hand[1] > 1330) return;
    g.save(); if (mirror) { g.translate(W, 0); g.scale(-1, 1); }
    const d = this.f ? 0 : 22, s: P = [232 - d, 878 - b], e = a.elbow, h = a.hand;
    const sleeve = (w: number, col: string) => { g.strokeStyle = col; g.lineWidth = w; g.beginPath(); g.moveTo(...s); g.quadraticCurveTo((s[0] + e[0]) / 2 - 16, (s[1] + e[1]) / 2, ...e); g.stroke(); };
    sleeve(112, shade(k.cloth, -0.24)); sleeve(100, k.cloth);
    const cuff: P = [lerp(e[0], h[0], 0.42), lerp(e[1], h[1], 0.42)];
    g.strokeStyle = shade(k.skin, -0.16); g.lineWidth = 62; g.beginPath(); g.moveTo(...cuff); g.lineTo(...h); g.stroke(); g.strokeStyle = k.skin; g.lineWidth = 54; g.stroke();
    g.strokeStyle = shade(k.cloth, -0.24); g.lineWidth = 98; g.beginPath(); g.moveTo(...e); g.lineTo(...cuff); g.stroke(); g.strokeStyle = k.cloth; g.lineWidth = 86; g.stroke();
    const dir = Math.atan2(h[1] - e[1], h[0] - e[0]); g.save(); g.translate(...cuff); g.rotate(dir); g.fillStyle = k.trim; g.beginPath(); g.roundRect(20, -45, 16, 90, 5); g.fill(); g.restore();
    g.translate(...h); g.rotate(a.shape === "join" ? 0.12 : dir + Math.PI / 2 + a.turn); this.hand(a.shape); g.restore();
  }

  private hand(shape: HandShape): void {
    const { g, k } = this, edge = shade(k.skin, -0.2);
    const finger = (x1: number, y1: number, x2: number, y2: number, w = 21) => { for (const [c, ww] of [[edge, w + 6], [k.skin, w]] as const) { g.strokeStyle = c; g.lineWidth = ww; g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); } };
    const palm = (w: number, h: number, y = -22) => { g.fillStyle = edge; g.beginPath(); g.roundRect(-w / 2 - 3, y - h / 2 - 3, w + 6, h + 6, 24); g.fill(); g.fillStyle = k.skin; g.beginPath(); g.roundRect(-w / 2, y - h / 2, w, h, 22); g.fill(); };
    if (shape === "join") { finger(6, 10, 8, -120, 30); finger(-14, 0, -18, -44, 18); palm(44, 62, 0); return; }
    if (shape === "open" || shape === "relax") { finger(-26, -36, -44, -98); finger(-9, -44, -15, -116); finger(10, -44, 14, -114); finger(27, -38, 40, -96, 18); finger(-28, -4, -66, -34, 20); palm(72, 78); }
    else if (shape === "flat") { finger(-24, -40, -30, -104); finger(-8, -46, -9, -114); finger(9, -46, 12, -110); finger(25, -38, 32, -92, 18); finger(-26, -10, -58, -46, 20); palm(70, 70); }
    else if (shape === "index") { finger(-20, -40, -24, -122, 22); palm(74, 72); for (const x of [2, 20, 33]) finger(x, -52, x, -34, 17); finger(-30, -14, -6, -26, 20); }
    else { finger(-22, -40, -26, -108, 25); palm(72, 74); for (const y of [-48, -30, -12, 4]) finger(12, y, 34, y, 17); }
  }

  // ---------------------------------------------------------------- behaviour
  cue(name: string): void {
    if (name.startsWith("face:")) { this.smileTo = name === "face:happy" ? 1.15 : name === "face:sad" ? -0.7 : 0.8; this.smileFor = 3.2; return; }
    if (name === "nod") { this.nod = 1.1; return; }
    if (name === "shake") { this.shake = 1.1; return; }
    if (name === "beat") {
      if (this.goal.left > 0) return;
      this.last = 1 - this.last;
      const p = (): ArmPose => ({ elbow: [between(140, 185), between(1070, 1105)], hand: [between(110, 250), between(900, 1000)], turn: between(-0.9, 0.1), shape: Math.random() < 0.6 ? "flat" : "open" });
      const both = Math.random() < 0.25 + this.energy * 0.3;
      this.goal = { l: both || this.last ? p() : REST, r: both || !this.last ? p() : REST, left: between(0.7, 1.2) };
      return;
    }
    const g = POSES[name];
    if (g) { this.goal = { l: g.l ?? REST, r: g.r ?? REST, left: g.hold }; if (name === "wave") this.waving = 1.8; }
  }
  state(s: State): void { this.now = s; if (s === "thinking") this.cue("think"); if (s === "hearing") { this.goal = { l: REST, r: REST, left: 0 }; this.nod = 0.5; } }
  signals(out: Float32Array): void {
    out[AT.turn] = this.head.x * 15; out[AT.nod] = -this.head.y * 9; out[AT.tilt] = this.head.r * 57; out[AT.eyeX] = this.eye.x * 18; out[AT.eyeY] = -this.eye.y * 12; out[AT.lidL] = out[AT.lidR] = this.shut;
    out[AT.smile] = clamp((this.smile - 0.5) * 2, -1, 1); out[AT.browL] = out[AT.browR] = clamp(this.brow); out[AT.breath] = 0.5 + 0.5 * Math.sin(this.t * 1.6); out[AT.bodyTurn] = this.head.x * 4;
  }
  look(at: Vector3 | null): void { this.gaze = at ? { x: clamp(at.x / Math.max(0.5, at.z), -1, 1), y: clamp((1.55 - at.y) / Math.max(0.5, at.z), -1, 1) } : null; }
  dispose(): void { this.tex.dispose(); this.root.geometry.dispose(); (this.root.material as MeshBasicMaterial).dispose(); }
}
const copy = (a: ArmPose): ArmPose => ({ elbow: [...a.elbow], hand: [...a.hand], turn: a.turn, shape: a.shape });
