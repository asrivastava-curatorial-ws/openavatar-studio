/** The Animator's pages: a physical figure, its motors, and what they do. */
import { render } from "preact";
import { useCallback, useEffect, useMemo, useState } from "preact/hooks";
import "../common/theme.css";
import "../common/pages.css";
import "../runner/runner.css";
import "./animator.css";
import { api } from "../common/api";
import { local, Pin, useAdmin, useRoute } from "../common/pin";
import { Button, Icon, Inside, NoteProvider, useNote, useRun } from "../common/ui";
import { Boards } from "./boards";
import { FigurePage, PrintPage } from "./figure";
import { LivePage } from "./live";
import { Motors } from "./motors";
import { player } from "./player";
import { Settings } from "./settings";
import { Shows } from "./shows";
import { hand, live, StoreContext, useFigure, usePart, useStore, type About, type Mode, type Store, type Words } from "./store";

const PAGES = [["live", "Live", "play"], ["figure", "Figure", "avatar"], ["motors", "Motors", "gear"], ["boards", "Boards", "engine"], ["shows", "Shows", "voice"], ["settings", "Settings", "pencil"]] as const;
const desktop = "openavatar" in window;

function App() {
  const [admin, setAdmin] = useAdmin("/live");
  if (admin === null) return <div class="center"><p class="dim">One moment…</p></div>;
  return admin ? <Animator /> : <Pin title="OpenAvatar Animator" done={() => setAdmin(true)} where={<><h2>Open the Animator on its own PC</h2><p class="dim">To use it from a tablet or another PC, set a PIN there first, under Settings.</p></>} />;
}

const SAYS: Record<Mode, string> = { off: "The motors are off", starting: "Switching on", on: "Waits for the avatar", dozing: "Rests until somebody comes", resting: "Goes back to its rest", hand: "Moved by hand", halted: "Emergency stop" };
const TONE: Record<Mode, string> = { off: "", starting: "warn", on: "good", dozing: "good", resting: "warn", hand: "warn", halted: "bad" };
/** One line about what the figure is doing. */
export function useSaying(about: About): { mode: Mode; text: string; more: string } {
  const [mode, why, source, id] = usePart((m) => [m?.state ?? "off", m?.why ?? "", m?.source ?? "", m?.playing?.id ?? ""] as [Mode, string, string, string]);
  const show = id === "test" ? "Lips and sound" : about.shows.find((s) => s.id === id)?.name, who = about.follow.about?.avatar?.name;
  const text = mode !== "on" ? SAYS[mode] : source === "show" ? `Plays “${show ?? "a show"}”` : source === "trial" ? "Tries movements" : source === "live" && about.follow.open && who ? `Does what ${who} does` : SAYS.on;
  return { mode, text, more: why === text ? "" : why };
}

function Animator() {
  const route = useRoute(), page = route[0] || "live", [about, setAbout] = useState<About | null>(null), [words, setWords] = useState<Words | null>(null), note = useNote(), [, run] = useRun(), ready = usePart((m) => m !== null);
  const reload = useCallback(async () => { try { setAbout(await api.get<About>("/api/animator")); } catch { /* tried again */ } }, []);
  useEffect(() => {
    live.start(); player.begin(desktop); void reload(); void (async () => { for (;;) { try { setWords(await api.get<Words>("/api/animator/words")); return; } catch { await new Promise((r) => setTimeout(r, 1000)); } } })();
    let news = -1, t = 0; const off = live.each(() => { if (live.now && live.now.news !== news && !t) t = window.setTimeout(() => { t = 0; news = live.now?.news ?? -1; void reload(); }, 90); }), slow = setInterval(() => void reload(), 4000), no = live.on("no", (m) => { hand.end(); note(String(m.why), true); });
    return () => { off(); no(); clearInterval(slow); clearTimeout(t); };
  }, []);
  const [figure, change, settled] = useFigure(about, reload, (e) => note(e, true));
  useEffect(() => { if (about) player.apply(about.site); }, [about && JSON.stringify([about.site.camera, about.site.sound])]);
  useEffect(() => { document.querySelector(".side a.on")?.scrollIntoView({ inline: "center", block: "nearest" }); hand.end(); }, [page]);
  useEffect(() => { // the space bar stops everything, wherever the focus is, except while somebody types
    const f = (e: KeyboardEvent) => { const t = e.target as HTMLElement; if (e.code !== "Space" || e.repeat || (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && !["range", "checkbox", "radio"].includes((t as HTMLInputElement).type))) return; const m = live.now?.state; if (!m || m === "off" || m === "halted") return; e.preventDefault(); e.stopPropagation(); live.send({ type: "halt" }); };
    addEventListener("keydown", f, true); return () => removeEventListener("keydown", f, true);
  }, []);
  const store = useMemo<Store | null>(() => about && words && {
    about, words, figure, change, settled, reload, path: route.slice(1), signals: Object.fromEntries(words.signals.map((s) => [s.id, s])), servos: Object.fromEntries(words.servos.map((s) => [s.id, s])), kinds: Object.fromEntries(words.kinds.map((k) => [k.id, k])),
    set: (s, done) => run(async () => { setAbout(await api.put<About>("/api/animator", s)); }, done),
  }, [about, words, figure, route]);
  if (!store || !about) return <div class="center"><p class="dim">One moment…</p></div>;
  if (page === "print") return <StoreContext.Provider value={store}><PrintPage /></StoreContext.Provider>;
  return <StoreContext.Provider value={store}><Inside.Provider value={<Halt />}><div class="shell runner animator"><nav class="side" aria-label="Pages"><div class="brand"><img src="/icon.svg" alt="" /><span>OpenAvatar<br />Animator</span></div>
    {PAGES.map(([id, title, icon]) => <a key={id} href={`#/${id}`} class={page === id ? "on" : ""} aria-current={page === id ? "page" : undefined}><Icon name={icon} />{title}{id === "motors" && about.problems.length > 0 && <em>{about.problems.length}</em>}</a>)}
    <footer><p>Version {about.version}</p></footer></nav>
    <main key={page + route.length}><div class="page">
      <Top ready={ready} />
      {{ figure: <FigurePage />, motors: <Motors />, boards: <Boards />, shows: <Shows />, settings: <Settings /> }[page] ?? <LivePage />}</div></main>
    <Halt /></div></Inside.Provider></StoreContext.Provider>;
}

function Top({ ready }: { ready: boolean }) {
  return <div class="top">{ready ? <State /> : <span class="grow"><b>The engine does not answer</b> <small>It may be starting again.</small></span>}</div>;
}
function State() {
  const { about } = useStore(), { mode, text, more } = useSaying(about), [busy, run] = useRun(), go = (what: string) => run(() => api.post(`/api/motors/${what}`)), powered = mode !== "off" && mode !== "halted";
  return <><i class={`lamp ${TONE[mode]}`} /><span class="grow"><b>{text}</b>{more && <small>{more}</small>}</span>
    {mode === "halted" ? <Button icon="check" busy={busy} onClick={() => void go("release")}>Release<span class="long"> the emergency stop</span></Button> : powered ? <Button icon="stop" busy={busy} onClick={() => { hand.end(); void go("stop"); }}>Stop</Button> : <Button kind="main" icon="play" disabled={!about.figure?.motors.length} busy={busy} onClick={() => void go("start")}>Start<span class="long"> the motors</span></Button>}</>;
}

/** Always in reach, on every page. */
function Halt() {
  const mode = usePart((m) => m?.state ?? "off"), idle = mode === "off" || mode === "halted";
  return <button class={`halt ${idle ? "idle" : ""}`} aria-label="Emergency stop: let go of all motors" onClick={() => { hand.end(); live.send({ type: "halt" }); if (!live.ready) void api.post("/api/motors/halt").catch(() => {}); }}><b>{mode === "halted" ? "Stopped" : "Emergency stop"}</b><small>{mode === "halted" ? "All motors are let go" : local ? "or the space bar" : "lets go of all motors"}</small></button>;
}

render(<NoteProvider><App /></NoteProvider>, document.getElementById("app")!);
