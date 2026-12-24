/** The first page: the figure as it moves, whom it copies, and everything for a rehearsal. */
import { useEffect, useRef, useState } from "preact/hooks";
import { AT } from "../avatars/signals";
import { api } from "../common/api";
import { Button, Card, Icon, Slider, Tabs, Tag, useNote, useRun } from "../common/ui";
import { Doll } from "./doll";
import { eachMotor, EXERCISES, motorAt, Practice, type Exercise } from "./make";
import { jointOf } from "./mannequin";
import { player } from "./player";
import { live, useMoment, usePart, useStore } from "./store";

export function LivePage() {
  const { about, figure } = useStore(), [face, setFace] = useState(false), [wish, setWish] = useState<"motors" | "avatar">("motors"), powered = usePart((m) => !!m && Object.keys(m.motors).length > 0);
  return <><Steps />
    <div class="stage-cols"><div class="scene"><Doll figure={figure} face={face} wish={wish === "avatar"} pick={(j) => { const m = figure?.motors.find((x) => x.follows.some(([s]) => jointOf(s) === j)); if (m) location.hash = `#/motors/${m.id}`; }} />
        <div class="corner"><Button onClick={() => setFace(!face)}>{face ? "Whole figure" : "Face"}</Button></div>
        <div class="low"><span>{powered ? wish === "motors" ? "Where the motors are" : "What the avatar does" : "What the avatar does (motors off)"}</span>{powered && <button class="link" style={{ pointerEvents: "auto", fontSize: "12px" }} onClick={() => setWish(wish === "motors" ? "avatar" : "motors")}>Show {wish === "motors" ? "the avatar" : "the motors"}</button>}</div></div>
      <div class="stack"><Following />{about.site.camera.on && <Visitors />}<Rehearsal />{figure && figure.motors.length > 0 && <LipsAndSize />}</div></div></>;
}

/** What is left to do until the figure moves for the first time. */
function Steps() {
  const { about, figure, change, kinds } = useStore(), boards = usePart((m) => Object.fromEntries(Object.entries(m?.boards ?? {}).map(([k, b]) => [k, { on: b.connected, error: b.error }]))), mode = usePart((m) => m?.state), [seen, setSeen] = useState(false);
  const list = figure?.motors.filter((m) => m.on) ?? [], tested = list.filter((m) => m.tested).length, lost = (figure?.boards ?? []).filter((b) => !boards[b.id]?.on), real = figure?.boards.some((b) => b.kind !== "simulated"), follow = about.follow;
  const steps = [
    { done: !!figure, title: "Choose a figure", text: figure ? figure.name : "Sir M. Visvesvaraya and Jonaki are ready to use, each as a table test and as a full figure.", go: "#/figure", act: "Choose" },
    { done: !!figure?.boards.length && !lost.length, title: "Connect the board", text: !figure ? "Arduino, Pico or a ready-made servo controller. For a first look it also works without one." : !lost.length ? figure.boards.map((b) => kinds[b.kind].name).join(", ") : (boards[lost[0].id]?.error || "Looking for the board"), go: "#/boards", act: "Boards", extra: figure && lost.length > 0 && <Button onClick={() => change((f) => ({ ...f, boards: f.boards.map((b) => ({ ...b, kind: "simulated" })) }))}>Try it without a board</Button> },
    { done: list.length > 0 && tested === list.length, title: "Set up the motors", text: list.length ? (tested === list.length ? "All motors are set up" : `${tested} of ${list.length} set up. On a table they already move without that.`) : "This figure has no motors yet.", go: "#/motors", act: "Motors" },
    { done: follow.open, title: "Open the avatar", text: follow.open ? `${follow.about?.avatar?.name} on “${follow.about?.display.name}”` : follow.state === "connected" ? "Its display is closed." : follow.error || "Start OpenAvatar Studio or the Runner on this PC, or give the link of another PC.", go: "#/settings", act: "Which avatar", extra: follow.state === "connected" && !follow.open && <OpenDisplay /> },
  ];
  if (seen || steps.every((s) => s.done) || (mode === "on" && !lost.length && figure)) return null;
  return <Card title="First steps" extra={real || !figure ? undefined : <Button kind="quiet" icon="x" aria-label="Hide" onClick={() => setSeen(true)} />}><div class="checks">{steps.map((s, i) => <div key={s.title}><i class={`dot ${s.done ? "good" : ""}`}>{s.done ? <Icon name="check" size={13} /> : i + 1}</i><div><b>{s.title}</b><p>{s.text}</p></div>{!s.done && <div class="row">{s.extra}<a class="btn" href={s.go}>{s.act}</a></div>}</div>)}</div></Card>;
}

export function OpenDisplay() {
  const [busy, run] = useRun(), { about } = useStore(), inside = "openavatar" in window;
  return <Button icon="screen" busy={busy} onClick={() => { const w = inside ? null : window.open("about:blank"); void run(async () => { const { url } = await api.post<{ url: string }>("/api/display/open"); if (w) w.location.href = url; }); }}>Open {about.follow.about?.avatar?.name ?? "the avatar"}</Button>;
}

const STATES: Record<string, [string, "" | "good" | "warn" | "info"]> = { idle: ["waits for visitors", ""], listening: ["listens", "good"], hearing: ["hears somebody", "good"], thinking: ["thinks", "info"], speaking: ["speaks", "info"], asleep: ["sleeps", ""], resting: ["rests", ""] };
function Following() {
  const { about } = useStore(), f = about.follow, a = f.about, [say, tone] = STATES[f.talk.state] ?? ["", ""], [busy, run] = useRun();
  return <Card title={a?.avatar?.name ?? "The avatar"} extra={f.open && say ? <Tag tone={tone}>{say}</Tag> : <Tag tone={f.state === "connected" ? "warn" : ""}>{f.state === "connected" ? "display closed" : f.state === "off" ? "not followed" : "not found"}</Tag>}>
    {a ? <p class="dim">Display “{a.display.name}” of the {a.app === "runner" ? "Runner" : "Studio"}.{!f.open && " As soon as it is open, the figure does what the avatar does."}</p> : <p class="dim">{f.state === "off" ? "The figure follows no avatar and only plays shows." : f.error || "Start OpenAvatar Studio or OpenAvatar Runner on this PC. The connection comes by itself."}</p>}
    {(f.talk.question || f.talk.answer) && <div class="talk" aria-live="polite">{f.talk.question && <p class="dim">{f.talk.question}</p>}{f.talk.answer && <p class="a">{f.talk.answer}</p>}</div>}
    <div class="row">{f.state === "connected" && !f.open && <OpenDisplay />}{f.open && <Button icon="chat" busy={busy} onClick={() => void run(() => api.post("/api/greet"))}>Let {a?.avatar?.name} greet</Button>}<a class="btn quiet" href="#/settings">Another avatar</a></div></Card>;
}

function Visitors() {
  const m = useMoment(250), { about } = useStore(), [, again] = useState(0); useEffect(() => player.each(() => again((n) => n + 1)), []); const p = m?.people ?? [];
  return <Card title="Visitors in view" extra={<Tag tone={p.length ? "good" : ""}>{p.length ? `${p.length} seen` : "nobody"}</Tag>}><p class="dim">{player.trouble || (!about.player ? "The camera works while the Animator is open on the PC of the figure." : p.length ? `The nearest one is about ${Math.min(...p.map((x) => x.far)).toFixed(1)} m away. The figure looks at them.` : "The figure looks at whoever comes in front of its camera.")}</p></Card>;
}

function Rehearsal() {
  const { figure, signals } = useStore(), [, again] = useState(0), p = useRef<Practice | undefined>(undefined), mode = usePart((m) => m?.state ?? "off"), busy = usePart((m) => m?.playing !== null || m?.source === "live"), note = useNote();
  p.current ??= new Practice((m) => live.send(m), () => again((n) => n + 1)); useEffect(() => () => p.current!.stop(), []);
  const list: Exercise[] = [...EXERCISES, ...(figure?.motors.length ? [eachMotor(figure, signals)] : [])], now = p.current.running, talks = usePart((m) => m?.source === "live" && m.wanted[AT.speaking] > 0.5);
  useEffect(() => { if (!now) return; const t = setInterval(() => again((n) => n + 1), 300); return () => clearInterval(t); }, [now]);
  return <Card title="Try movements"><p class="dim">{mode === "on" ? "The motors do this for a few seconds. An avatar has to wait for that long." : "The motors are off, so only the picture moves."}</p>
    <div class="exercises">{list.map((e) => <Button key={e.id} class={now?.id === e.id ? "on" : ""} onClick={() => { if (now?.id === e.id) p.current!.stop(); else { if (busy && talks) note("The avatar is speaking just now."); p.current!.start(e); } }}>{now?.id === e.id ? (e.id === "each" && figure ? motorAt(figure, p.current!.at)?.name ?? "Stop" : "Stop") : e.title}</Button>)}</div></Card>;
}

/** Fine adjustment during a rehearsal. */
function LipsAndSize() {
  const { figure, change, signals } = useStore(), [busy, run] = useRun(), testing = usePart((m) => m?.playing?.id === "test"), lead = usePart((m) => m?.lead ?? 0), mouth = figure!.motors.some((m) => m.on && m.follows.some(([s]) => signals[s]?.group === "Mouth" && s !== "smile")), [tab, setTab] = useState<"lips" | "size">("lips");
  const f = figure!;
  return <Card title="Fine adjustment"><Tabs value={tab} set={setTab} tabs={[["lips", "Lips and sound"], ["size", "Liveliness"]]} />
    {tab === "lips" ? !mouth ? <p class="dim">This figure has no motor for its mouth.</p> : <><p class="dim">Play the tones. The jaw must open exactly when a tone begins. If it opens too late, move the slider to the right.</p>
      <div class="row"><Button icon={testing ? "stop" : "play"} kind={testing ? "" : "main"} busy={busy} onClick={() => void run(() => api.post(testing ? "/api/show/stop" : "/api/shows/test/play"))}>{testing ? "Stop" : "Play the tones"}</Button><small>Speech starts {lead} ms later than without a figure, so that the motors are in time.</small></div>
      <Slider label="The lips move" min={-200} max={300} step={10} value={f.early} set={(early) => change((x) => ({ ...x, early }))} show={(v) => (v === 0 ? "as calculated" : v > 0 ? `${v} ms earlier` : `${-v} ms later`)} /></>
      : <><Slider label="Size of the movements" min={0.3} max={1.5} step={0.05} value={f.strength} set={(strength) => change((x) => ({ ...x, strength }))} show={(v) => `${Math.round(v * 100)} %`} hint="Of head, body and arms. The mouth is not changed. The ends of the motors are kept in any case." />
        <Slider label="Motors rest when nobody is there" min={0} max={1200} step={30} value={f.rest_after} set={(rest_after) => change((x) => ({ ...x, rest_after }))} show={(v) => (v ? `after ${v < 90 ? `${v} seconds` : `${+(v / 60).toFixed(1)} minutes`}` : "never")} hint="Motors that hold still for hours become warm and wear out. They wake up by themselves when somebody speaks to the avatar." /></>}</Card>;
}
