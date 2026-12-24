/** The set-up page of the Runner: for the people who look after a kiosk, on the kiosk itself or on their phone. */
import { render } from "preact";
import { useCallback, useEffect } from "preact/hooks";
import "../common/theme.css";
import "../common/pages.css";
import "./runner.css";
import { api, type Status } from "../common/api";
import { Pin, useAdmin, useRoute } from "../common/pin";
import { Bar, Button, Icon, NoteProvider, useLoad, useRun } from "../common/ui";
import { local, type About, type Display, type Person, type Props } from "./about";
import { Answering } from "./answers";
import { FrontDesk } from "./desk";
import { Monitors } from "./monitors";
import { Overview } from "./overview";
import { ThisPc } from "./pc";
import { Projects } from "./project";
import { SoundPage } from "./sound";
import { Visitors } from "./visitors";

const PAGES = [["overview", "Overview", "home"], ["project", "Project", "folder"], ["displays", "Displays", "screen"], ["sound", "Sound", "voice"], ["answers", "Engines", "engine"], ["desk", "Front desk", "book"], ["visitors", "Visitors", "chat"], ["pc", "This PC", "gear"]] as const;

function App() {
  const [admin, setAdmin] = useAdmin("/overview", async () => local && (await api.post("/api/login", { here: true }).then(() => true, () => false)));
  if (admin === null) return <div class="center"><p class="dim">One moment…</p></div>;
  return admin ? <Setup /> : <Pin title="OpenAvatar Runner" done={() => setAdmin(true)} where={<><h2>Open the set-up on the kiosk itself</h2><p class="dim">To sign in from a phone or another PC, set a PIN there first, under This PC.</p></>}>{local && <Leave />}</Pin>;
}

/** Back to the visitors. The kiosk's own window closes; a browser goes to the display. */
export async function leave(): Promise<void> {
  const first = local ? (await api.get<{ windows: { url: string }[] }>("/api/runner/shell")).windows[0] : null;
  const r = await api.post<{ window: boolean }>("/api/runner/do/start", { bye: local });
  if (r.window || !local) return;
  if (first) location.href = first.url;
}
interface Shell { openavatar?: { closeSetup?: () => void } }
function Leave() { return <button class="plain" onClick={() => { const w = window as unknown as Shell; if (w.openavatar?.closeSetup) w.openavatar.closeSetup(); else history.back(); }}>Back to the avatar</button>; }

function Setup() {
  const route = useRoute(), page = route[0] || "overview", [about, loadAbout] = useLoad(() => api.get<About>("/api/runner"), [], 3000), [status, loadStatus] = useLoad(() => api.get<Status>("/api/status"), [], 4000), [displays, loadDisplays] = useLoad(() => api.get<Display[]>("/api/stages"), [], 5000), [people, loadPeople] = useLoad(() => api.get<Person[]>("/api/avatars"), []), [, run] = useRun();
  const reload = useCallback(async () => { await Promise.all([loadAbout(), loadStatus(), loadDisplays(), loadPeople()]); }, []);
  useEffect(() => document.querySelector(".side a.on")?.scrollIntoView({ inline: "center", block: "nearest" }), [page]); // on a phone, the pages stand side by side
  // somebody who walks away must not leave the door open: after ten quiet minutes the visitors get their screen back
  const pin = about?.has_pin;
  useEffect(() => { let t = 0; const end = async () => { if (pin) await api.post("/api/logout"); (window as unknown as Shell).openavatar?.closeSetup?.(); if (pin) location.reload(); }, again = () => { clearTimeout(t); t = window.setTimeout(() => void end(), 600_000); }; again(); addEventListener("pointerdown", again); addEventListener("keydown", again); return () => { clearTimeout(t); removeEventListener("pointerdown", again); removeEventListener("keydown", again); }; }, [pin]);
  if (!about || !status || !displays || !people) return <div class="center"><p class="dim">One moment…</p></div>;
  if (status.storage.job && status.storage.job.state !== "failed") return <div class="center"><div class="card"><h2>Moving the files</h2><Bar f={status.storage.job.fraction} text={status.storage.job.text} /></div></div>;
  const p: Props = { about, status, displays, people, path: route.slice(1), reload, change: (x, done) => run(async () => { await api.put("/api/runner", x); await loadAbout(); }, done) };
  const desk = people.some((a) => a.desk.on), empty = !about.project && !about.links.length, ready = about.screens.length > 0;
  return <div class="shell runner"><nav class="side" aria-label="Pages"><div class="brand"><img src="/icon.svg" alt="" /><span>OpenAvatar<br />Runner</span></div>
    {PAGES.filter(([id]) => (id !== "desk" || desk) && (!empty || ["overview", "project", "pc"].includes(id))).map(([id, title, icon]) => <a key={id} href={`#/${id}`} class={page === id ? "on" : ""} aria-current={page === id ? "page" : undefined}><Icon name={icon} />{title}</a>)}
    <footer><p>{about.name}</p><p>{status.busy || (about.asleep ? "Closed, displays are dark" : "Ready")}</p><p>Version {about.version}</p></footer></nav>
    <main key={page + route.length}><div class="page">
      <div class="top"><span class="grow">{about.project ? <><b>{about.project.name}</b> <small>version {about.project.version}</small></> : <b>No project yet</b>}</span><Button kind="main" icon="play" disabled={!ready} onClick={() => void run(leave)}>{displays.some((d) => d.open) ? "Back to the visitors" : "Start"}</Button></div>
      {{ project: <Projects {...p} />, displays: <Monitors {...p} />, sound: <SoundPage {...p} />, answers: <Answering {...p} />, desk: <FrontDesk {...p} />, visitors: <Visitors {...p} />, pc: <ThisPc {...p} /> }[page] ?? <Overview {...p} />}</div></main></div>;
}

render(<NoteProvider><App /></NoteProvider>, document.getElementById("app")!);
