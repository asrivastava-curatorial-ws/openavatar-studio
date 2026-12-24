/** Shows: recorded from the avatar, made from a sound recording, acted before a camera, and when they are played. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api, LANG } from "../common/api";
import { Bar, Button, Card, DropZone, Empty, Field, Icon, Modal, Select, Slider, Sure, Tag, Text, Toggle, useRun } from "../common/ui";
import { Act } from "./act";
import { compose, decode, HERTZ, wav, type Lips } from "./make";
import { ShowEditor } from "./show-editor";
import { usePart, useStore, type Planned, type ShowInfo } from "./store";

export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const MADE: Record<ShowInfo["made"], string> = { live: "recorded from the avatar", sound: "made from a recording", camera: "acted before the camera", hand: "made by hand" };
export const LANGUAGES = Object.entries(LANG) as [string, string][];
/** Sends movements or sound as they are. */
export async function put(path: string, body: Blob | Int16Array): Promise<void> {
  const r = await fetch(path, { method: "PUT", body: body instanceof Blob ? body : new Blob([body.buffer.slice(body.byteOffset, body.byteOffset + body.byteLength) as ArrayBuffer]) }); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `The engine answered with error ${r.status}.`);
}
export async function lipsOf(sound: Blob, text: string, lang: string): Promise<Lips> { const r = await fetch(`/api/shows/lips?text=${encodeURIComponent(text)}&lang=${lang}`, { method: "POST", body: sound }); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The lips could not be worked out."); return (await r.json()).lips; }

export function Shows() {
  const { about, path, reload } = useStore(), [from, setFrom] = useState(false), [busy, run] = useRun(), playing = usePart((m) => m?.playing?.id ?? ""), rec = usePart((m) => (m?.recording === null || m?.recording === undefined ? null : Math.floor(m.recording))), file = useRef<HTMLInputElement>(null);
  const one = about.shows.find((s) => s.id === path[0]); if (one) return <ShowEditor key={one.id} show={one} />; if (path[0] === "act") return <Act />;
  const open = (f: File) => run(async () => { await api.upload("/api/shows/file", f, "raw"); await reload(); }, "The show was added.");
  return <><header><div><h1>Shows</h1><p class="lead">Recorded movements with sound. They run without the Studio: at set times, at the push of a button, or when visitors come.</p></div></header>
    {rec !== null && <div class="alert bad"><i class="rec" style={{ marginTop: "5px" }} /><div><b>Recording {clock(rec)}</b><span>Everything that {about.follow.about?.avatar?.name ?? "the avatar"} says and does is kept, not the questions of visitors.</span><div><Button kind="main" icon="stop" busy={busy} onClick={() => void run(async () => { const s = await api.post<ShowInfo>("/api/show/record", { stop: true }); await reload(); location.hash = `#/shows/${s.id}`; })}>Stop and keep it</Button></div></div></div>}
    <div class="cols three"><New icon="avatar" title="Record the avatar" text="Ask the avatar something. Its answer, with voice, lips and gestures, becomes a show." act="Start recording" busy={busy || rec !== null} off={!about.follow.open && "Its display must be open."} go={() => void run(async () => { await api.post("/api/show/record"); await reload(); })} />
      <New icon="voice" title="From a sound recording" text="For example an original recording of the voice. The lips follow the words, the rest comes by itself." act="Choose a recording" go={() => setFrom(true)} />
      <New icon="mic" title="Act before the camera" text="A webcam reads your face. The figure copies you, live or as a show." act="Open the camera" go={() => { location.hash = "#/shows/act"; }} /></div>
    <Card title="Your shows" extra={<><input ref={file} type="file" hidden accept=".oas" onChange={() => { const f = file.current?.files?.[0]; file.current!.value = ""; if (f) void open(f); }} /><Button icon="up" onClick={() => file.current?.click()}>Open a file</Button></>}>
      {!about.shows.length ? <Empty icon="voice" title="No show yet"><p>Make the first one in one of the three ways above.</p></Empty> : <div class="list">{about.shows.map((s) => <div key={s.id}><Button kind={playing === s.id ? "" : "main"} icon={playing === s.id ? "stop" : "play"} aria-label={playing === s.id ? "Stop" : `Play ${s.name}`} onClick={() => void run(() => api.post(playing === s.id ? "/api/show/stop" : `/api/shows/${s.id}/play`))} /><div class="grow"><b>{s.name}</b><small style={{ display: "block" }}>{clock(s.seconds)}, {MADE[s.made]}{s.sound ? "" : ", without sound"}</small></div><a class="btn" href={`#/shows/${s.id}`}><Icon name="pencil" />Edit</a><a class="btn square" href={`/api/shows/${s.id}/file`} aria-label={`Save ${s.name} as a file`}><Icon name="down" /></a></div>)}</div>}</Card>
    <Plans />
    {from && <FromSound close={() => setFrom(false)} />}</>;
}
const New = ({ icon, title, text, act, go, busy, off }: { icon: string; title: string; text: string; act: string; go: () => void; busy?: boolean; off?: string | false }) => <Card title={<span class="row"><Icon name={icon} />{title}</span>}><p class="dim">{text}</p><div class="row"><Button busy={busy} disabled={!!off} onClick={go}>{act}</Button>{off && <small>{off}</small>}</div></Card>;

function FromSound({ close }: { close: () => void }) {
  const { reload } = useStore(), [pcm, setPcm] = useState<Int16Array | null>(null), [name, setName] = useState(""), [text, setText] = useState(""), [lang, setLang] = useState("en"), [greet, setGreet] = useState(false), [energy, setEnergy] = useState(0.45), [busy, run] = useRun(), [at, setAt] = useState<[number, string] | null>(null);
  const make = () => run(async () => {
    try {
      const sound = wav(pcm!); setAt([0.15, "Fitting the lips to the sound"]); const lips = await lipsOf(sound, text, lang);
      setAt([0.7, "Giving it life"]); await new Promise((r) => setTimeout(r, 30)); const motion = compose(lips, pcm!, HERTZ, { energy, greet });
      const s = await api.post<ShowInfo>("/api/shows", { name: name || "Recording", made: "sound", text, lang }); setAt([0.85, "Saving"]); await put(`/api/shows/${s.id}/sound`, sound); await put(`/api/shows/${s.id}/motion`, motion); await reload(); close(); location.hash = `#/shows/${s.id}`;
    } finally { setAt(null); }
  });
  return <Modal wide title="A show from a sound recording" close={() => { if (!busy) close(); }}>
    {!pcm ? <DropZone accept="audio/*,video/mp4,.wav,.mp3,.m4a,.ogg,.flac,.opus" busy={busy} onFiles={([f]) => void run(async () => { setPcm(await decode(f)); setName(f.name.replace(/\.[^.]+$/, "")); })}><p>Drop a sound file here: MP3, WAV, M4A, OGG or FLAC, up to half an hour.</p></DropZone> : <>
      <div class="row"><Tag tone="good">{clock(pcm.length / HERTZ)}</Tag><Button kind="quiet" onClick={() => setPcm(null)} disabled={busy}>Another file</Button></div>
      <div class="form"><Field label="Name"><Text value={name} set={setName} maxLength={80} /></Field><Field label="Language"><Select value={lang} set={setLang} options={LANGUAGES} /></Field><Field label="The words that are spoken" wide hint="Type or paste exactly what is said. The lips are then much better than from the sound alone."><Text area={5} value={text} set={setText} maxLength={6000} /></Field></div>
      <Slider label="Liveliness" min={0} max={1} step={0.05} value={energy} set={setEnergy} show={(v) => (v < 0.3 ? "calm, dignified" : v < 0.7 ? "natural" : "lively")} /><Toggle label="Greets with folded hands at the beginning" on={greet} set={setGreet} />
      {at && <Bar f={at[0]} text={at[1]} />}<div class="actions"><Button onClick={close} disabled={busy}>Cancel</Button><Button kind="main" busy={busy} onClick={() => void make()}>Make the show</Button></div></>}</Modal>;
}

// ---------------------------------------------------------------- when shows are played
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
function Plans() {
  const { about, set } = useStore(), list = about.site.schedule, shows = about.shows, save = (schedule: Planned[]) => void set({ schedule }), one = (i: number, x: Partial<Planned>) => save(list.map((p, k) => (k === i ? { ...p, ...x } : p))), [gone, setGone] = useState<number | null>(null);
  return <Card title="When they are played" extra={<Button icon="plus" disabled={!shows.length} onClick={() => save([...list, { show: shows[0].id, on: true, when: "time", at: "11:00", days: [0, 1, 2, 3, 4, 5, 6], minutes: 15 }])}>Add a time</Button>}>
    {!list.length && <p class="dim">{shows.length ? "Nothing is planned. Shows can also be started by a push button on the figure, see Boards." : "Make a show first."}</p>}
    {list.map((p, i) => <div class="boxed" key={i}><div class="form"><Field label="Show"><Select value={p.show} set={(show) => one(i, { show })} options={shows.map((s) => [s.id, s.name])} /></Field><Field label="When"><Select value={p.when} set={(when) => one(i, { when: when as Planned["when"] })} options={[["time", "at a certain time"], ["every", "again and again"], ["visitor", "when somebody comes"]]} /></Field>
      {p.when === "time" ? <Field label="Time"><input type="time" value={p.at} onChange={(e) => one(i, { at: (e.target as HTMLInputElement).value })} /></Field> : <Field label={p.when === "every" ? "Every" : "At most every"} hint={p.when === "visitor" ? "Needs the camera, see Settings" : undefined}><Select value={String(p.minutes)} set={(v) => one(i, { minutes: +v })} options={[...new Set([1, 2, 5, 10, 15, 20, 30, 45, 60, 120, p.minutes])].sort((a, b) => a - b).map((m) => [String(m), m === 1 ? "minute" : m === 60 ? "hour" : `${m} minutes`])} /></Field>}
      {p.when === "time" && <div class="field full"><span>Days</span><div class="days">{DAYS.map((d, k) => <button key={d} type="button" class={`chip ${p.days.includes(k) ? "on" : ""}`} aria-pressed={p.days.includes(k)} onClick={() => { const days = p.days.includes(k) ? p.days.filter((x) => x !== k) : [...p.days, k].sort(); if (days.length) one(i, { days }); }}>{d}</button>)}</div></div>}</div>
      <div class="row" style={{ marginTop: "12px" }}><div class="grow"><Toggle label="Active" on={p.on} set={(on) => one(i, { on })} /></div><Button kind="danger" icon="trash" aria-label="Remove" onClick={() => setGone(i)} /></div></div>)}
    {list.length > 0 && <small>A show waits while somebody is talking with the avatar. The motors have to be on, see “Motors begin by themselves” in the Settings.</small>}
    {gone !== null && <Sure title="Remove this time?" text="The show itself stays." action="Remove" close={() => setGone(null)} run={async () => save(list.filter((_, k) => k !== gone))} />}</Card>;
}
export const useKey = (f: (e: KeyboardEvent) => void) => { const now = useRef(f); now.current = f; useEffect(() => { const g = (e: KeyboardEvent) => now.current(e); addEventListener("keydown", g); return () => removeEventListener("keydown", g); }, []); };
