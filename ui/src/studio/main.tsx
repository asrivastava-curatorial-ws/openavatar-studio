import { render } from "preact";
import { useEffect, useState } from "preact/hooks";
import "../common/theme.css";
import "../common/pages.css";
import { api, type Status } from "../common/api";
import { Bar, Button, Icon, NoteProvider, Text, useLoad } from "../common/ui";
import { Avatars } from "./avatars";
import { Displays } from "./displays";
import { Engines } from "./engines";
import { Home } from "./home";
import { Knowledge } from "./knowledge";
import { Publish } from "./publish";
import { Questions } from "./questions";
import { Settings } from "./settings";
import { Voices } from "./voices";
import { Welcome } from "./welcome";

const PAGES = [["home", "Home", "home"], ["avatars", "Avatars", "avatar"], ["voices", "Voices", "voice"], ["knowledge", "Knowledge", "book"], ["displays", "Displays", "screen"], ["publish", "Publish", "up"], ["questions", "Questions", "chat"], ["engines", "Engines", "engine"], ["settings", "Settings", "gear"]] as const;
export interface PageProps { status: Status; refresh: () => Promise<void>; path: string[] }

function useRoute(): string[] {
  const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const [r, set] = useState(read);
  useEffect(() => { const f = () => set(read()); addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  return r;
}

function App() {
  const [admin, setAdmin] = useState<boolean | null>(null);
  useEffect(() => {
    const out = () => setAdmin(false);
    addEventListener("signed-out", out);
    void (async () => {
      const key = new URLSearchParams(location.hash.slice(1)).get("key");
      if (key) { history.replaceState(null, "", location.pathname + "#/home"); await api.post("/api/login", { key }).catch(() => {}); } // the key must not stay in the address bar
      for (let i = 0; ; i++) { try { setAdmin((await api.get<{ admin: boolean }>("/api/me")).admin); break; } catch { if (i > 60) { setAdmin(false); break; } await new Promise((r) => setTimeout(r, 1000)); } }
    })();
    return () => removeEventListener("signed-out", out);
  }, []);
  if (admin === null) return <div class="center"><p class="dim">Connecting to the engine…</p></div>;
  return admin ? <Shell /> : <Login done={() => setAdmin(true)} />;
}

function Login({ done }: { done: () => void }) {
  const [pin, setPin] = useState(""), [busy, setBusy] = useState(false), [wrong, setWrong] = useState(""), [me] = useLoad(() => api.get<{ has_pin: boolean }>("/api/me"), []);
  async function enter(e: Event) { e.preventDefault(); setBusy(true); try { await api.post("/api/login", { pin }); done(); } catch (x) { setWrong(x instanceof Error ? x.message : String(x)); setPin(""); } finally { setBusy(false); } }
  return <div class="center" style={{ maxWidth: "440px" }}><div class="brand" style={{ padding: 0 }}><img src="/icon.svg" alt="" />OpenAvatar Studio</div>
    {me?.has_pin ? <form class="card" onSubmit={(e) => void enter(e)}><h2>Sign in</h2><label class="field"><span>PIN</span><Text type="password" value={pin} set={setPin} autofocus autocomplete="current-password" /></label>{wrong && <p role="alert" style={{ color: "var(--red)" }}>{wrong}</p>}<Button kind="main" type="submit" busy={busy} disabled={!pin}>Sign in</Button></form>
      : <div class="card"><h2>Open the Studio on its own computer</h2><p class="dim">For safety, the Studio opens only from the OpenAvatar Studio app, or from the address that the engine prints when it starts. To sign in from other devices, set a PIN there under Settings, Network.</p></div>}</div>;
}

function Shell() {
  const route = useRoute(), page = route[0] || "home";
  const [status, refresh] = useLoad(() => api.get<Status>("/api/status"), [], 4000);
  const [open] = useLoad(() => api.get<unknown[]>("/api/turns?show=open&limit=99"), [page], 30000);
  const [skipped, skip] = useState(() => sessionStorage.getItem("skip-welcome") === "1"), [welcome, setWelcome] = useState(false);
  // decided once, so that the page does not vanish as soon as the first download is done
  useEffect(() => { if (status && !welcome && (!status.storage.chosen || (Object.values(status.languages).every((l) => !l.hear) && !status.answering.ready))) setWelcome(true); }, [status]);
  if (!status) return <div class="center"><p class="dim">Loading…</p></div>;
  if (status.storage.job && status.storage.job.state !== "failed") return <Moving job={status.storage.job} />;
  if (!skipped && (welcome || !status.storage.chosen || route[0] === "welcome")) return <Welcome status={status} refresh={refresh} done={() => { sessionStorage.setItem("skip-welcome", "1"); skip(true); location.hash = "#/home"; }} />;
  const props: PageProps = { status, refresh, path: route.slice(1) };
  return <div class="shell">
    <nav class="side" aria-label="Pages"><div class="brand"><img src="/icon.svg" alt="" /><span>OpenAvatar<br />Studio</span></div>
      {PAGES.map(([id, title, icon]) => <a key={id} href={`#/${id}`} class={page === id ? "on" : ""} aria-current={page === id ? "page" : undefined}><Icon name={icon} />{title}{id === "questions" && open && open.length > 0 && <em title="Waiting for an answer from you">{open.length}</em>}</a>)}
      <footer><p>{status.busy || (status.answering.ready ? "Ready" : "Not set up yet")}</p><p>Version {status.version}</p></footer></nav>
    <main key={page}><div class="page">{{ home: <Home {...props} />, avatars: <Avatars {...props} />, voices: <Voices {...props} />, knowledge: <Knowledge {...props} />, displays: <Displays {...props} />, publish: <Publish {...props} />, questions: <Questions {...props} />, engines: <Engines {...props} />, settings: <Settings {...props} /> }[page] ?? <Home {...props} />}</div></main>
  </div>;
}

function Moving({ job }: { job: { fraction: number; text: string } }) {
  useEffect(() => { const t = setInterval(async () => { try { const s = await api.get<Status>("/api/status"); if (!s.storage.job) location.reload(); } catch { /* restarting */ } }, 1500); return () => clearInterval(t); }, []);
  return <div class="center"><div class="card"><h2>Moving your files</h2><p class="dim">Every copy is compared with its original before the original is removed. Please leave the PC on.</p><Bar f={job.fraction} text={job.text} /></div></div>;
}

render(<NoteProvider><App /></NoteProvider>, document.getElementById("app")!);
