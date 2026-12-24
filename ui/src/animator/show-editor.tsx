/** One show in detail: what is heard and moved, better lips, and single movements that are done over again by hand. */
import { useEffect, useRef, useState } from "preact/hooks";
import { AT, REST } from "../avatars/signals";
import { clamp } from "../avatars/types";
import { api } from "../common/api";
import { Button, Card, Field, Icon, Select, Slider, Sure, Text, useNote, useRun } from "../common/ui";
import { Doll } from "./doll";
import { compose, HERTZ, RATE, relip, unwav, wav, WIDTH } from "./make";
import { clock, LANGUAGES, lipsOf, put } from "./shows";
import { live, usePart, useStore, type ShowInfo } from "./store";

/** What can be done over again: one movement up and down, or two on a square. */
interface Part { id: string; title: string; x?: [string[], number, number]; y: [string[], number, number] }
const fingers = (s: string) => ["thumb", "index", "middle", "ring", "little"].map((f) => f + s);
const PARTS: Part[] = [
  { id: "head", title: "Head", x: [["turn"], -60, 60], y: [["nod"], -30, 30] }, { id: "eyes", title: "Eyes", x: [["eyeX"], -30, 30], y: [["eyeY"], -20, 20] }, { id: "tilt", title: "Head tilts, body turns", x: [["bodyTurn"], -30, 30], y: [["tilt"], -20, 20] },
  { id: "jaw", title: "Jaw", y: [["jaw"], 0, 1] }, { id: "smile", title: "Smile", y: [["smile"], -1, 1] }, { id: "lids", title: "Eyelids", y: [["lidL", "lidR"], 0, 1] }, { id: "brows", title: "Eyebrows", y: [["browL", "browR"], -1, 1] },
  ...[["L", "Left"], ["R", "Right"]].flatMap(([s, n]) => [{ id: `arm${s}`, title: `${n} arm: forward and elbow`, x: [[`elbow${s}`], 5, 130] as Part["x"], y: [[`forward${s}`], -20, 100] as Part["y"] }, { id: `side${s}`, title: `${n} arm: to the side and turned`, x: [[`twist${s}`], -60, 80] as Part["x"], y: [[`out${s}`], 0, 80] as Part["y"] }, { id: `hand${s}`, title: `${n} hand: turned and closed`, x: [[`fore${s}`], -70, 70] as Part["x"], y: [fingers(s), 1, 0] as Part["y"] }]),
  { id: "both", title: "Both arms alike", x: [["elbowL", "elbowR"], 5, 130], y: [["forwardL", "forwardR"], -20, 100] },
];

export function ShowEditor({ show }: { show: ShowInfo }) {
  const { reload, figure } = useStore(), [motion, setMotion] = useState<Int16Array | null>(null), [pcm, setPcm] = useState<Int16Array | null>(null), [at, setAt] = useState(0), [busy, run] = useRun(), playing = usePart((m) => m?.playing?.id === show.id), [text, setText] = useState(show.text), [lang, setLang] = useState(show.lang), [name, setName] = useState(show.name), [gone, setGone] = useState(false), [energy, setEnergy] = useState(0.45), [undo, setUndo] = useState<Int16Array[]>([]), [part, setPart] = useState(PARTS[0]), [armed, setArmed] = useState(false), pose = useRef(Float32Array.from(REST)), note = useNote();
  const take = useRef<{ from: number; rows: Map<number, [number | undefined, number]> } | null>(null), pad = useRef<[number | undefined, number] | null>(null), head = useRef(0), seconds = motion ? motion.length / WIDTH / RATE : show.seconds;
  useEffect(() => { void run(async () => { setMotion(new Int16Array(await (await fetch(`/api/shows/${show.id}/motion`)).arrayBuffer())); if (show.sound) setPcm(unwav(await (await fetch(`/api/shows/${show.id}/sound`)).arrayBuffer()).pcm); }); }, [show.id, show.updated]);
  // the place in the show: the engine tells it twenty times a second, in between it runs on by itself
  useEffect(() => { let seen = { at: 0, when: 0 }, id = 0; const off = live.each(() => { const p = live.now?.playing; if (p?.id === show.id) seen = { at: p.at, when: performance.now() }; });
    const tick = () => { id = requestAnimationFrame(tick); if (live.now?.playing?.id !== show.id || !seen.when) return; const t = seen.at + Math.min(0.2, (performance.now() - seen.when) / 1000); head.current = t; setAt(t); const row = Math.round(t * RATE); if (pad.current) { take.current ??= { from: row, rows: new Map() }; for (let r = Math.max(take.current.from, row - 3); r <= row; r++) take.current.rows.set(r, pad.current); } }; tick(); return () => { off(); cancelAnimationFrame(id); }; }, [show.id]);
  const save = (m: Int16Array, done?: string) => run(async () => { if (motion) setUndo((u) => [...u.slice(-9), motion]); setMotion(m); await put(`/api/shows/${show.id}/motion`, m); await reload(); }, done);
  const finish = () => { const t = take.current; pad.current = null; take.current = null; if (t && t.rows.size > 4 && motion) void save(merge(motion, t.rows, part)); };
  useEffect(() => { if (!playing) finish(); }, [playing]);
  const play = (from = head.current >= seconds - 0.2 ? 0 : head.current) => run(() => api.post(playing ? "/api/show/stop" : `/api/shows/${show.id}/play`, playing ? {} : { from: Math.max(0, from) }));
  const jump = (t: number) => { head.current = t; setAt(t); if (playing) void run(() => api.post(`/api/shows/${show.id}/play`, { from: t })); };
  if (motion) { const r = clamp(Math.round(at * RATE), 0, motion.length / WIDTH - 1); const v = (pose.current = new Float32Array(WIDTH)); for (let i = 0; i < WIDTH; i++) v[i] = motion[r * WIDTH + i] / 100; if (pad.current && playing) apply(v, part, pad.current); }
  const cut = (a: number, b: number) => run(async () => { if (!motion || b - a < 0.5) throw new Error("There would be almost nothing left."); const m = motion.slice(Math.round(a * RATE) * WIDTH, Math.round(b * RATE) * WIDTH), s = pcm?.slice(Math.round(a * HERTZ), Math.round(b * HERTZ)); if (playing) await api.post("/api/show/stop"); if (s) await put(`/api/shows/${show.id}/sound`, wav(s)); await put(`/api/shows/${show.id}/motion`, m); setUndo([]); head.current = 0; setAt(0); await reload(); }, "Cut.");
  const words = () => run(async () => { const lips = await lipsOf(wav(pcm!), text, lang); await api.put(`/api/shows/${show.id}`, { text, lang }); await save(relip(motion!, lips, pcm!, HERTZ)); }, "The lips are new.");
  return <><header><div><a class="link" href="#/shows"><Icon name="back" size={13} /> Shows</a><h1>{show.name}</h1></div><div class="row"><Button icon="back" disabled={!undo.length || busy} onClick={() => void run(async () => { const m = undo[undo.length - 1]; setUndo(undo.slice(0, -1)); setMotion(m); await put(`/api/shows/${show.id}/motion`, m); await reload(); })}>Undo</Button><a class="btn" href={`/api/shows/${show.id}/file`}><Icon name="down" />Save as a file</a><Button kind="danger" icon="trash" aria-label="Delete this show" onClick={() => setGone(true)} /></div></header>
    <div class="editor2"><div class="stack"><Card><div class="row"><Button kind={playing ? "" : "main"} icon={playing ? "stop" : "play"} disabled={!motion} onClick={() => void play()}>{playing ? "Stop" : "Play"}</Button><b>{clock(at)}</b><small>of {clock(seconds)}</small><span class="grow" />{!playing && at > 0 && <><Button kind="quiet" onClick={() => jump(0)}>To the beginning</Button></>}</div>
      <div><Lane seconds={seconds} at={at} jump={jump} wave={pcm} label="Sound" /><Lane seconds={seconds} at={at} jump={jump} motion={motion} tracks={[part.y, ...(part.x ? [part.x] : [])]} label={part.title} /></div><small>Click into a line to go there.</small>
      {!playing && at > 0.5 && at < seconds - 0.5 && <div class="row"><Button onClick={() => void cut(at, seconds)} disabled={busy}>Cut away what is before</Button><Button onClick={() => void cut(0, at)} disabled={busy}>Cut away what is after</Button></div>}</Card>
      <Card title="Do a movement over again"><p class="dim">Choose a movement and switch recording on. Then play the show, and move your finger or the mouse on the field while it runs. Only what you touch is changed.</p><div class="row pair"><div class="grow"><Select value={part.id} set={(id) => setPart(PARTS.find((p) => p.id === id)!)} options={PARTS.map((p) => [p.id, p.title])} aria-label="Movement" /></div><Button kind={armed ? "danger" : ""} onClick={() => setArmed(!armed)}>{armed ? <><i class="rec" />Recording is on</> : "Recording is off"}</Button></div>
        <Pad part={part} live={armed && playing} now={pose.current} move={(p) => { if (armed && playing) pad.current = p; else if (p && !armed) note("Switch recording on first."); if (!p) finish(); }} /></Card></div>
      <div class="stack"><div class="scene"><Doll figure={figure} pose={pose.current} /></div>
        <Card title="Name and loudness"><Field label="Name"><form class="row pair" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api.put(`/api/shows/${show.id}`, { name }); await reload(); }, "Saved."); }}><div class="grow"><Text value={name} set={setName} maxLength={80} /></div>{name !== show.name && <Button type="submit">Save</Button>}</form></Field>{show.sound && <Volume show={show} />}</Card></div></div>
    {show.sound && <div class="cols two"><Card title="Words and lips"><Field label="The words that are spoken"><Text area={5} value={text} set={setText} maxLength={6000} /></Field><div class="row"><div style={{ width: "150px" }}><Select value={lang} set={setLang} options={LANGUAGES} aria-label="Language" /></div><Button busy={busy} disabled={!motion || !pcm} onClick={() => void words()}>Make the lips again</Button></div><small>{text.trim() ? "The lips are fitted to these words." : "Without the words the lips follow the sound alone, which is only roughly right."}</small></Card>
      <Card title="Head, eyes and arms"><p class="dim">Blinking, glances, nods and gestures can be made anew by themselves. The lips stay.</p><Slider label="Liveliness" min={0} max={1} step={0.05} value={energy} set={setEnergy} show={(v) => (v < 0.3 ? "calm, dignified" : v < 0.7 ? "natural" : "lively")} /><div class="row"><Button busy={busy} disabled={!motion || !pcm} onClick={() => { const fresh = compose([], pcm!, HERTZ, { energy, greet: false }), out = fresh.slice(0, motion!.length), n = Math.min(fresh.length, motion!.length) / WIDTH; for (const k of ["jaw", "wide", "round", "upper", "lower", "press", "voice", "speaking"]) for (let i = 0; i < n; i++) out[i * WIDTH + AT[k]] = motion![i * WIDTH + AT[k]]; void save(out, "Made anew."); }}>Make them anew</Button></div></Card></div>}
    {gone && <Sure title={`Delete ${show.name}?`} text="Save it as a file first if you may need it again." action="Delete" close={() => setGone(false)} run={async () => { await api.del(`/api/shows/${show.id}`); location.hash = "#/shows"; await reload(); }} />}</>;
}
function Volume({ show }: { show: ShowInfo }) { const { reload } = useStore(), [v, set] = useState(show.volume), t = useRef(0); return <Slider label="Loudness" min={0} max={2} step={0.05} value={v} set={(x) => { set(x); clearTimeout(t.current); t.current = window.setTimeout(() => void api.put(`/api/shows/${show.id}`, { volume: x }).then(reload), 400); }} show={(x) => `${Math.round(x * 100)} %`} />; }

const apply = (v: Float32Array, p: Part, [x, y]: [number | undefined, number]) => { for (const s of p.y[0]) v[AT[s]] = p.y[1] + (p.y[2] - p.y[1]) * y; if (p.x && x !== undefined) for (const s of p.x[0]) v[AT[s]] = p.x[1] + (p.x[2] - p.x[1]) * x; };
/** Lays what was done by hand over the old movement and blends both ends. */
function merge(old: Int16Array, rows: Map<number, [number | undefined, number]>, p: Part): Int16Array {
  const out = old.slice(), n = old.length / WIDTH, all = [...rows.keys()].sort((a, b) => a - b), first = all[0], last = all[all.length - 1], v = new Float32Array(WIDTH), use = [...p.y[0], ...(p.x?.[0] ?? [])].map((s) => AT[s]); let now = rows.get(first)!, soft = [now[0] ?? 0, now[1]];
  for (let r = first; r <= Math.min(n - 1, last); r++) { now = rows.get(r) ?? now; soft = [soft[0] + ((now[0] ?? 0) - soft[0]) * 0.35, soft[1] + (now[1] - soft[1]) * 0.35]; apply(v, p, [soft[0], soft[1]]); const k = clamp((r - first + 1) / 10) * clamp((last - r + 1) / 10); for (const i of use) out[r * WIDTH + i] = Math.round(v[i] * 100 * k + old[r * WIDTH + i] * (1 - k)); }
  return out;
}

export function Pad({ part, move, now, live: red }: { part: Part; move: (p: [number | undefined, number] | null) => void; now: Float32Array; live: boolean }) {
  const node = useRef<HTMLDivElement>(null), down = useRef(false), [hand, setHand] = useState<[number, number] | null>(null), of = (a: [string[], number, number]) => clamp((now[AT[a[0][0]]] - a[1]) / (a[2] - a[1]));
  const go = (e: PointerEvent) => { const b = node.current!.getBoundingClientRect(), x = clamp((e.clientX - b.left) / b.width), y = 1 - clamp((e.clientY - b.top) / b.height); setHand([x, y]); move([part.x ? x : undefined, y]); }, [x, y] = hand ?? [part.x ? of(part.x) : 0.5, of(part.y)];
  return <div class={`pad ${part.x ? "" : "tall"} ${red ? "live" : ""}`} style={part.x ? { maxWidth: "260px" } : undefined} ref={node} role="application" aria-label={`${part.title}: move here`} onPointerDown={(e) => { down.current = true; node.current!.setPointerCapture(e.pointerId); go(e); }} onPointerMove={(e) => down.current && go(e)} onPointerUp={() => { down.current = false; setHand(null); move(null); }} onPointerCancel={() => { down.current = false; setHand(null); move(null); }}><i style={{ left: `${x * 100}%`, top: `${(1 - y) * 100}%` }} /></div>;
}

/** The sound, or the course of movements, over the whole length. */
function Lane({ seconds, at, jump, wave, motion, tracks, label }: { seconds: number; at: number; jump: (t: number) => void; wave?: Int16Array | null; motion?: Int16Array | null; tracks?: [string[], number, number][]; label: string }) {
  const c = useRef<HTMLCanvasElement>(null), back = useRef<HTMLCanvasElement | null>(null), key = tracks?.map((t) => t[0][0]).join();
  useEffect(() => { // the curves are drawn once and kept
    const w = 1200, h = 92, b = (back.current = document.createElement("canvas")); b.width = w; b.height = h; const g = b.getContext("2d")!; g.fillStyle = "#1f6feb";
    if (wave) for (let x = 0; x < w; x++) { let top = 0; const a = Math.floor((x / w) * wave.length), z = Math.floor(((x + 1) / w) * wave.length), step = Math.max(1, (z - a) >> 5); for (let i = a; i < z; i += step) top = Math.max(top, Math.abs(wave[i])); const y = Math.max(1, (top / 32768) * (h - 14)); g.fillRect(x, (h - y) / 2, 1, y); }
    if (motion && tracks) tracks.forEach(([s, lo, hi], k) => { const n = motion.length / WIDTH, [p, q] = lo < hi ? [lo, hi] : [hi, lo]; g.strokeStyle = k ? "#a371f7" : "#58a6ff"; g.lineWidth = 1.6; g.beginPath(); for (let x = 0; x < w; x++) { const v = motion[Math.min(n - 1, Math.floor((x / w) * n)) * WIDTH + AT[s[0]]] / 100, y = h - 6 - clamp((v - p) / (q - p)) * (h - 12); if (x) g.lineTo(x, y); else g.moveTo(x, y); } g.stroke(); });
    draw();
  }, [wave, motion, key]);
  const draw = () => { const e = c.current, b = back.current; if (!e || !b) return; const w = (e.width = e.clientWidth * devicePixelRatio || 1200), h = (e.height = 92 * devicePixelRatio), g = e.getContext("2d")!; g.drawImage(b, 0, 0, w, h); g.fillStyle = "#6e7681"; g.font = `${11 * devicePixelRatio}px "JetBrains Mono"`; g.fillText(label, 8 * devicePixelRatio, 16 * devicePixelRatio); g.fillStyle = "#f0883e"; g.fillRect((at / Math.max(0.1, seconds)) * w - devicePixelRatio, 0, 2 * devicePixelRatio, h); };
  useEffect(draw, [at, seconds, label]);
  return <canvas ref={c} class="lane" onPointerDown={(e) => { const b = c.current!.getBoundingClientRect(); jump(clamp((e.clientX - b.left) / b.width) * seconds); }} />;
}
