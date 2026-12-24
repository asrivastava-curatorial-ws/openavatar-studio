/** What the pages of the Animator know: the settings from the engine, and twenty times a second where every motor is. */
import { createContext } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";
import { api } from "../common/api";
import type { Figure, Motor, Servo, SignalInfo } from "./types";

export interface BoardInfo { port?: string; program?: string; old?: boolean; kind?: string; name?: string; slots?: number; expanders?: number[]; bad?: number; slips?: number; tripped?: boolean }
export interface BoardNow { connected: boolean; on: boolean; error: string; info: BoardInfo; pressed: boolean; trouble: string; buttons: number }
export interface Feel { pos: number; load: number; volts: number; temp: number; error?: number }
export type Mode = "off" | "starting" | "on" | "dozing" | "resting" | "hand" | "halted";
export interface Moment {
  state: Mode; why: string; source: "" | "live" | "show" | "trial"; lead: number; motors: Record<string, number>; lamps: Record<string, number>; wanted: number[]; shown: number[] | null;
  boards: Record<string, BoardNow>; feel: Record<string, Feel>; people: { yaw: number; pitch: number; far: number; x: number; y: number; w: number }[]; news: number; playing: { id: string; at: number } | null; recording: number | null;
}
export interface Near { id: string; name: string; avatar: string; app: "studio" | "runner"; open: boolean }
export interface ShowInfo { id: string; name: string; made: "live" | "sound" | "camera" | "hand"; text: string; lang: string; seconds: number; sound: boolean; volume: number; updated: number }
export interface Planned { show: string; on: boolean; when: "time" | "every" | "visitor"; at: string; days: number[]; minutes: number }
export interface Device { id: string; label: string }
export interface Site {
  figure: string; follow: { mode: "auto" | "here" | "link" | "none"; app: string; display: string; name: string; url: string }; autostart: boolean; begin: boolean; network: boolean;
  camera: { on: boolean; device: Device | null; wide: number; height: number; side: number; strength: number }; sound: { device: Device | null; volume: number }; schedule: Planned[]; remind: number;
}
export interface About {
  version: string; news: number; site: Site; figure: Figure | null; problems: string[]; figures: { id: string; name: string; about: string; suits: string; motors: number; boards: number; updated: number }[];
  follow: { state: "searching" | "connected" | "off"; error: string; open: boolean; near: Near[]; talk: { question: string; answer: string; state: string }; about: { display: { id: string; name: string }; avatar: { name: string; kind: string; model: string } | null; app: string; version: string } | null };
  shows: ShowInfo[]; care: Record<string, { degrees: number; seconds: number; since: number }>; problems_here: Record<string, string>; unattended: boolean; player: boolean;
  network: { addresses: string[]; ports: { http: number; https: number }; has_pin: boolean }; folder: string; job: { state: "none" | "working" | "done" | "failed"; fraction: number; text: string; error: string };
}
export interface Kind { id: string; name: string; unit: string; via: string; sockets: string[]; buttons: string[]; own: boolean }
export interface Words { signals: SignalInfo[]; servos: Servo[]; kinds: Kind[]; templates: { id: string; name: string; about: string; motors: number }[]; usual: Record<string, [number, number][]>; calm: Record<string, number> }

// ---------------------------------------------------------------- the live connection
type Message = { type: string } & Record<string, unknown>;
class Live {
  now: Moment | null = null; ready = false;
  private ws: WebSocket | null = null; private ears = new Set<() => void>(); private hears = new Map<string, Set<(m: Message) => void>>(); private wait = 300;

  start(): void { if (!this.ws) this.open(); }
  private open(): void {
    const ws = (this.ws = new WebSocket(`${location.origin.replace("http", "ws")}/ws/animator`));
    ws.onopen = () => { this.ready = true; this.wait = 300; this.emit({ type: "opened" }); };
    ws.onmessage = (e) => { const m = JSON.parse(e.data) as Message; if (m.type === "view") { this.now = m as unknown as Moment; for (const f of this.ears) f(); } else this.emit(m); };
    ws.onclose = (e) => { this.ready = false; this.now = null; for (const f of this.ears) f(); if (e.code === 4403) { this.ws = null; dispatchEvent(new Event("signed-out")); return; } setTimeout(() => this.open(), (this.wait = Math.min(4000, this.wait * 1.6))); };
  }
  private emit(m: Message): void { for (const f of this.hears.get(m.type) ?? []) f(m); }
  send(m: object): void { if (this.ready) this.ws!.send(JSON.stringify(m)); }
  /** Called with every new picture. */
  each(f: () => void): () => void { this.ears.add(f); return () => void this.ears.delete(f); }
  on(type: string, f: (m: Message) => void): () => void { const s = this.hears.get(type) ?? new Set(); s.add(f); this.hears.set(type, s); return () => void s.delete(f); }
}
export const live = new Live();

/** The present moment, for parts of a page that show it in figures; a few times a second is enough for that. */
export function useMoment(every = 120): Moment | null {
  const [m, set] = useState(live.now), last = useRef(0);
  useEffect(() => { let t = 0; const show = () => { last.current = performance.now(); t = 0; set(live.now); }, off = live.each(() => { if (!t) t = window.setTimeout(show, Math.max(0, every - (performance.now() - last.current))); }); return () => { off(); clearTimeout(t); }; }, [every]);
  return m;
}
/** Only one part of the moment; draws again only when that part changes. */
export function usePart<T>(pick: (m: Moment | null) => T): T {
  const f = useRef(pick), [v, set] = useState(() => pick(live.now)); f.current = pick;
  useEffect(() => { let old = JSON.stringify(f.current(live.now)); return live.each(() => { const x = f.current(live.now), s = JSON.stringify(x); if (s !== old) { old = s; set(() => x); } }); }, []);
  return v;
}

/** Moving motors by hand while they are set up. The engine lets go of them when it hears nothing for a few seconds, so the wish is repeated. */
class Hand {
  private goals: Record<string, number> | null = null; private free: Record<string, [number, number]> = {}; private timer = 0;
  set(goals: Record<string, number>, free: Record<string, [number, number]> = {}): void { this.goals = goals; this.free = free; this.tell(); if (!this.timer) this.timer = window.setInterval(() => this.tell(), 700); }
  end(): void { if (!this.goals) return; clearInterval(this.timer); this.timer = 0; this.goals = null; live.send({ type: "hand", goals: null }); }
  get on(): boolean { return this.goals !== null; }
  private tell(): void { live.send({ type: "hand", goals: this.goals, free: this.free }); }
}
export const hand = new Hand();
/** Before motors are moved by hand, a figure that is at work goes back to its rest. */
export async function standstill(): Promise<void> {
  const still = () => ["off", "hand", "dozing", "halted"].includes(live.now?.state ?? "off"); if (still()) return;
  await api.post("/api/motors/stop"); for (let i = 0; i < 100 && !still(); i++) await new Promise((r) => setTimeout(r, 100));
}

// ---------------------------------------------------------------- for all pages
export interface Store {
  about: About; words: Words; signals: Record<string, SignalInfo>; servos: Record<string, Servo>; kinds: Record<string, Kind>; path: string[]; figure: Figure | null;
  reload: () => Promise<void>;
  /** Changes the figure: at once on the page, a moment later in the engine. */
  change: (f: (old: Figure) => Figure) => void;
  /** Waits until all changes have arrived in the engine. */
  settled: () => Promise<void>;
  set: (s: Partial<Site>, done?: string) => Promise<boolean>;
}
export const StoreContext = createContext<Store>(null as unknown as Store);
export const useStore = () => useContext(StoreContext);

/** The figure with changes that the engine does not know yet. */
export function useFigure(about: About | null, reload: () => Promise<void>, fail: (e: string) => void): [Figure | null, Store["change"], () => Promise<void>] {
  const [draft, setDraft] = useState<Figure | null>(null), now = useRef<Figure | null>(null), timer = useRef(0), sending = useRef<Promise<void>>(Promise.resolve()), base = about?.figure ?? null;
  if (!draft) now.current = base;
  const send = () => { clearTimeout(timer.current); timer.current = 0; const f = now.current!; return (sending.current = sending.current.then(async () => { try { await api.put(`/api/figures/${f.id}`, f); await reload(); } catch (e) { fail(e instanceof Error ? e.message : String(e)); await reload(); } finally { if (now.current === f) setDraft(null); } })); };
  return [draft && draft.id === base?.id ? draft : base, (f) => { if (!now.current) return; now.current = f(now.current); setDraft(now.current); clearTimeout(timer.current); timer.current = window.setTimeout(() => void send(), 260); }, () => (timer.current ? send() : sending.current)];
}

// ---------------------------------------------------------------- motors
export const perDegree = (s: Servo) => (s.hi - s.lo) / s.deg;
export const middle = (s: Servo) => (s.lo + s.hi) / 2;
/** The same angle for another kind of servo. */
export const convert = (v: number, a: Servo, b: Servo) => middle(b) + ((v - middle(a)) / perDegree(a)) * perDegree(b);
export const span = (unit: string): [number, number] => (unit === "°" ? [0, 360] : unit === "%" ? [0, 100] : [400, 2600]);
export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, "0")).join("");
export const outline = (p: [number, number][]): [number, number] => [Math.min(...p.map((x) => x[1])), Math.max(...p.map((x) => x[1]))];
export const GROUPS = ["Mouth", "Eyes", "Head", "Body", "Left arm", "Right arm"];

export function newMotor(w: Words, signal: string, servo: string, board: string, port: string): Motor {
  const s = w.servos.find((x) => x.id === servo)!, info = w.signals.find((x) => x.id === signal)!, points = (w.usual[signal] ?? [[info.lo, -45], [info.hi, 45]]).map(([x, deg]) => [x, Math.round(middle(s) + deg * perDegree(s))] as [number, number]);
  return { id: newId(), name: info.name, on: true, board, port, servo, follows: [[signal, 1]], points, ends: outline(points), speed: w.calm[signal] ?? 200, ease: ["jaw", "lidL", "lidR", "eyeX", "eyeY", "wide", "round"].includes(signal) ? 0.15 : 0.45, strength: 1, lag: s.lag, tested: false };
}
/** Sockets of a board that nothing is connected to yet. */
export function freeSockets(f: Figure, board: string, kinds: Record<string, Kind>, but = ""): string[] {
  const b = f.boards.find((x) => x.id === board); if (!b) return [];
  const own = kinds[b.kind]?.sockets ?? [], all = [...Array.from({ length: b.expanders * 16 }, (_, i) => `${Math.floor(i / 16) + 1}.${i % 16}`), ...own], used = new Set([...f.motors.filter((m) => m.board === board && m.id !== but), ...f.lamps.filter((l) => l.board === board && l.id !== but)].map((x) => x.port));
  return all.filter((p) => !used.has(p));
}
/** Boards whose sockets are numbers that the user types. */
export const typed = (kind: string) => ["maestro", "feetech", "dynamixel", "dmxpro", "artnet", "osc", "simulated"].includes(kind);
export const PLACE: Record<string, string> = { maestro: "Channel (0 to 23)", feetech: "Number of the motor (ID)", dynamixel: "Number of the motor (ID)", dmxpro: "DMX channel, or two for a fine movement: 10/11", artnet: "DMX channel, or two for a fine movement: 10/11", osc: "Address, for example /figure/jaw", simulated: "Any name" };
/** What a movement looks like at a certain value. */
export function says(s: SignalInfo, x: number): string {
  if (!s.unit) return x <= s.lo + 0.02 ? s.low : x >= s.hi - 0.02 ? s.high : s.lo < 0 && Math.abs(x) < 0.02 ? "neither the one nor the other" : `${Math.round(x * 100)} % of the way`;
  return Math.abs(x) < 0.5 ? (s.lo < 0 && s.hi > 0 ? "straight ahead, in the middle" : s.low) : `${Math.abs(Math.round(x))}°: ${x < 0 ? s.low : s.high}`.replace(" 40° backwards", " backwards").replace(", above the head", "");
}
