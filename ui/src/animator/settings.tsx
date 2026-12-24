/** Which avatar the figure copies, and how the Animator behaves on this PC. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api, desktop as studio, gb, type Job } from "../common/api";
import { local } from "../common/pin";
import { Bar, Button, Card, Field, Icon, Select, Slider, Tag, Text, Toggle, useLoad, useNote, useRun } from "../common/ui";
import { OpenDisplay } from "./live";
import { player } from "./player";
import { live, useMoment, useStore, type Device } from "./store";

export function Settings() {
  const { about, set } = useStore(), s = about.site;
  return <><header><div><h1>Settings</h1></div></header>
    <Avatar />
    <Card title="Every day"><Toggle label="Start with this PC" hint="The Animator opens in the background when somebody signs in." on={s.autostart} set={(autostart) => void set({ autostart }, autostart ? "The Animator will start with this PC." : "The Animator has to be started by hand.")} />
      <Toggle label="Motors begin by themselves" hint="As soon as the board is connected. After an emergency stop, or after somebody pressed Stop, they always wait for a person." on={s.begin} set={(begin) => void set({ begin }, "Saved.")} />
      <Field label="Remind me to look at a motor" hint="Servos wear out. The motor list shows which ones have worked for longer than this."><div style={{ maxWidth: "260px" }}><Select value={String(s.remind)} set={(v) => void set({ remind: +v }, "Saved.")} options={[["0", "never"], ["50", "after 50 hours of movement"], ["100", "after 100 hours"], ["200", "after 200 hours"], ["500", "after 500 hours"]]} /></div></Field></Card>
    <Contact /><Loudspeaker /><Network /><Folder /><Help /></>;
}

function Avatar() {
  const { about, reload } = useStore(), f = about.follow, s = about.site.follow, [link, setLink] = useState(""), [busy, run] = useRun(); useLoad(() => api.get("/api/displays"), [], 3000);
  const go = (b: object, done: string) => run(async () => { await api.post("/api/follow", b); await reload(); }, done), value = s.mode === "here" ? `${s.app}|${s.display}` : s.mode;
  const all: [string, string][] = [["auto", "Whichever is open on this PC"], ...f.near.map((d) => [`${d.app}|${d.id}`, `${d.avatar} on “${d.name}” (${d.app === "runner" ? "Runner" : "Studio"})`] as [string, string]), ...(s.mode === "here" && !f.near.some((d) => d.id === s.display && d.app === s.app) ? [[value, `${s.name || "The chosen display"}, not running now`] as [string, string]] : []), ...(s.mode === "link" ? [["link", `${s.name}, on another PC`] as [string, string]] : []), ["none", "None, only play shows"]];
  return <Card title="Which avatar" extra={<Tag tone={f.open ? "good" : f.state === "connected" ? "warn" : ""}>{f.open ? "connected" : f.state === "connected" ? "display closed" : f.state === "off" ? "off" : "searching"}</Tag>}>
    <Field label="The figure copies"><Select value={value} set={(v) => { if (v === "link") return; void go(v.includes("|") ? { mode: "here", app: v.split("|")[0], display: v.split("|")[1] } : { mode: v }, "Saved."); }} options={all} /></Field>
    {f.error && <p style={{ color: "var(--amber)" }}>{f.error}</p>}{f.state === "connected" && !f.open && <div class="row"><OpenDisplay /></div>}
    <Field label="An avatar on another PC" hint="In the Studio there, open Displays, or in the Runner Displays, and copy the link of the display. The other PC must be open to the network."><form class="row pair" onSubmit={(e) => { e.preventDefault(); void go({ link }, "Connected.").then((ok) => ok && setLink("")); }}><div class="grow"><Text value={link} set={setLink} placeholder="https://192.168.1.20:8766/stage/…#t=…" spellcheck={false} /></div><Button type="submit" busy={busy} disabled={!link.trim()}>Connect</Button></form></Field></Card>;
}

function useDevices(kind: MediaDeviceKind, want: boolean): [Device[], () => Promise<void>] {
  const [list, set] = useState<Device[]>([]), look = async () => { const l = (await navigator.mediaDevices?.enumerateDevices?.().catch(() => [])) ?? []; set(l.filter((d) => d.kind === kind && d.deviceId && !["default", "communications"].includes(d.deviceId)).map((d) => ({ id: d.deviceId, label: d.label }))); };
  useEffect(() => { if (!want) return; void look(); navigator.mediaDevices?.addEventListener?.("devicechange", look); return () => navigator.mediaDevices?.removeEventListener?.("devicechange", look); }, [want]); return [list, look];
}
const choices = (list: Device[], now: Device | null, first: string): [string, string][] => [["", first], ...list.map((d, i) => [d.id, d.label || `Number ${i + 1}`] as [string, string]), ...(now && !list.some((d) => d.id === now.id || d.label === now.label) ? [[now.id, `${now.label || "The chosen one"}, not connected`] as [string, string]] : [])];

/** Eye contact with visitors. */
function Contact() {
  const { about, set } = useStore(), c = about.site.camera, [list, look] = useDevices("videoinput", local), [, again] = useState(0), box = useRef<HTMLDivElement>(null), people = useMoment(150)?.people ?? [], [draft, setDraft] = useState(c), timer = useRef(0); useEffect(() => player.each(() => { again((n) => n + 1); void look(); }), []);
  useEffect(() => { const v = player.watch?.video; if (!v || !box.current) return; const m = v.cloneNode() as HTMLVideoElement; m.muted = true; m.srcObject = v.srcObject; void m.play().catch(() => {}); box.current.prepend(m); return () => m.remove(); }, [player.watch, player.watch?.video.srcObject]);
  const put = (x: Partial<typeof c>) => { const n = { ...draft, ...x }; setDraft(n); clearTimeout(timer.current); timer.current = window.setTimeout(() => void set({ camera: n }), 350); }, here = player.active;
  return <Card title="Eye contact with visitors"><Toggle label="Look at people in front of the figure" hint="A camera beside the figure sees where faces are. No picture is kept or sent; the figure only turns its eyes and head to them, and motors wake up when somebody comes." on={draft.on} set={(on) => put({ on })} />
    {draft.on && <>{!here ? <p class="dim">{about.player ? "The camera is shown in the Animator on the PC of the figure." : "The camera works as long as the Animator is open on the PC of the figure."}</p> : <><div class="camera" ref={box}>{player.trouble ? <p>{player.trouble}</p> : !player.watch ? <p>Opening the camera…</p> : null}{people.map((p, i) => <i key={i} style={{ left: `${(1 - p.x - p.w / 2) * 100}%`, width: `${p.w * 100}%`, top: `${(p.y - p.w * 0.55) * 100}%`, height: `${p.w * 1.65 * 100}%` }} />)}</div><Field label="Camera"><Select value={draft.device?.id ?? ""} set={(id) => put({ device: list.find((d) => d.id === id) ?? null })} options={choices(list, draft.device, "Standard camera")} /></Field></>}
      <div class="form"><Slider label="Height of the camera" min={-1.5} max={1.5} step={0.05} value={draft.height} set={(height) => put({ height })} show={(v) => (Math.abs(v) < 0.03 ? "at eye level" : `${Math.abs(Math.round(v * 100))} cm ${v > 0 ? "above" : "below"} the eyes`)} /><Slider label="Beside the figure" min={-2} max={2} step={0.05} value={draft.side} set={(side) => put({ side })} show={(v) => (Math.abs(v) < 0.03 ? "in the middle" : `${Math.abs(Math.round(v * 100))} cm to its ${v > 0 ? "left" : "right"}`)} /><Slider label="Angle of view" min={40} max={140} step={5} value={draft.wide} set={(wide) => put({ wide })} show={(v) => `${v}°`} hint="Usual webcams: 60° to 80°" /><Slider label="How firmly it looks" min={0.2} max={1} step={0.05} value={draft.strength} set={(strength) => put({ strength })} show={(v) => `${Math.round(v * 100)} %`} /></div><small>People are seen up to about two metres away.</small></>}</Card>;
}

function Loudspeaker() {
  const { about, set } = useStore(), s = about.site.sound, [list] = useDevices("audiooutput", local), [busy, run] = useRun(), [v, setV] = useState(s.volume), t = useRef(0);
  return <Card title="Sound of the shows"><p class="dim">The avatar's own voice comes from its display. Shows are heard from the PC on which the Animator is open.</p><div class="form">{local && <Field label="Loudspeaker"><Select value={s.device?.id ?? ""} set={(id) => void set({ sound: { ...s, device: list.find((d) => d.id === id) ?? null } }, "Saved.")} options={choices(list, s.device, "Standard loudspeaker")} /></Field>}<Slider label="Loudness" min={0} max={1.5} step={0.05} value={v} set={(x) => { setV(x); clearTimeout(t.current); t.current = window.setTimeout(() => void set({ sound: { ...s, volume: x } }), 350); }} show={(x) => `${Math.round(x * 100)} %`} /></div><div class="row"><Button icon="play" busy={busy} onClick={() => void run(() => api.post("/api/shows/test/play"))}>Play the tones</Button>{!about.player && <small>Open the Animator on the PC of the figure to hear something.</small>}{player.trouble && <small style={{ color: "var(--amber)" }}>{player.trouble}</small>}</div></Card>;
}

function Network() {
  const { about, set, reload } = useStore(), n = about.network, [pin, setPin] = useState(""), [busy, run] = useRun(), good = /^\d{6,12}$/.test(pin);
  return <Card title="From a tablet or another PC"><Field label={n.has_pin ? "New PIN" : "PIN"} hint={n.has_pin ? "A PIN is set. Other devices ask for it." : "6 to 12 digits. Without a PIN these pages open only on this PC."}><form class="row pair" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api.put("/api/pin", { pin }); await api.post("/api/login", { pin }); setPin(""); await reload(); }, "The PIN is set."); }}><div class="grow"><Text type="password" inputMode="numeric" value={pin} set={setPin} autocomplete="new-password" placeholder="6 to 12 digits" /></div><Button type="submit" disabled={!good} busy={busy}>Set PIN</Button>{n.has_pin && <Button onClick={() => void run(async () => { await api.put("/api/pin", { pin: "" }); await reload(); }, "The PIN was removed. Only this PC can open these pages now.")}>Remove</Button>}</form></Field>
    <Toggle label="Open to devices in the same network" hint="For setting up motors with a tablet in your hand, standing in front of the figure. The connection is encrypted; the browser warns once because the certificate was made by this PC." on={about.site.network} set={(network) => void set({ network }, network ? "Open to the network." : "Closed.")} fixed={!n.has_pin} />
    {about.site.network && <p class="mono">{n.addresses.map((a) => `https://${a}:${n.ports.https}/animator`).join("\n") || "This PC is not in a network."}</p>}</Card>;
}

function Folder() {
  const [s, load] = useLoad(() => api.get<{ projects: string; projects_bytes: number; projects_free_gb: number; job: Job | null }>("/api/storage"), []), [to, setTo] = useState(""), [busy, run] = useRun(), pick = (window as unknown as { openavatar?: { pickFolder?: (s?: string) => Promise<string | null> } }).openavatar?.pickFolder ?? studio?.pickFolder;
  useEffect(() => { if (s && !to) setTo(s.projects); }, [s]); if (!s) return null;
  return <Card title="Folder"><Field label="Figures, shows and settings" hint={`${gb(s.projects_bytes)} used, ${s.projects_free_gb} GB free. If you choose another folder, the files are moved along.`}><div class="row pair"><div class="grow"><Text value={to} set={setTo} spellcheck={false} /></div>{pick && <Button icon="folder" onClick={async () => { const p = await pick(to); if (p) setTo(`${p.replace(/\/$/, "")}/OpenAvatar-Animator`); }}>Choose</Button>}</div></Field>
    {to && to !== s.projects && <div class="row"><Button kind="main" busy={busy} onClick={() => void run(async () => { await api.post("/api/storage/move", { projects: to }); setTimeout(() => location.reload(), 2500); }, "Moving the files. This page comes back by itself.")}>Move the files there</Button><Button onClick={() => setTo(s.projects)}>Cancel</Button></div>}{s.job && s.job.state === "failed" && <p style={{ color: "var(--red)" }}>{s.job.error}</p>}{s.job && s.job.state === "working" && <Bar f={s.job.fraction} text={s.job.text} />}<Refresh on={s.job?.state === "working"} load={load} /></Card>;
}
function Refresh({ on, load }: { on: boolean; load: () => Promise<void> }) { useEffect(() => { if (!on) return; const t = setInterval(() => void load(), 400); return () => clearInterval(t); }, [on]); return null; }

function Help() {
  const { about } = useStore(), [log, setLog] = useState<string | null>(null), [, run] = useRun(), note = useNote();
  return <Card title="Help" extra={<><Button onClick={() => void run(async () => setLog((await api.get<{ text: string }>("/api/logs?lines=400")).text))}>Show log</Button><Button onClick={() => void run(async () => { live.send({ type: "hand", goals: null }); await api.post("/api/restart"); note("Starting again."); })}>Restart engine</Button></>}><p class="dim">OpenAvatar Animator {about.version}, free software under the GNU General Public License 3. <a href="/licenses.txt" target="_blank">Licences of all parts</a></p>{Object.values(about.problems_here).map((p) => <div class="alert" key={p}><Icon name="warn" /><div>{p}</div></div>)}{log !== null && <pre class="log">{log || "The log is empty."}</pre>}</Card>;
}
