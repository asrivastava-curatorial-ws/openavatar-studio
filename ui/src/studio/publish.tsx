/** Publishing: projects for the Runner, as files or over the network. */
import { useEffect, useState } from "preact/hooks";
import { api, desktop, gb, LANG, when, type Job, type Stage } from "../common/api";
import { layoutName } from "../common/display-form";
import type { Look, StageSettings } from "../common/protocol";
import { Bar, Button, Card, Empty, Field, Icon, Modal, Select, Sure, Tag, Text, Toggle, useLoad, useNote, useRun } from "../common/ui";
import type { PageProps } from "./main";

interface Bit { id: string; title: string; bytes: number; here?: boolean }
interface Project {
  id: string; name: string; displays: string[]; voices: boolean; documents: boolean; version: number; saved: number; changed: boolean; bytes: number; documents_count: number; pages: number; faqs: number; ready: boolean; look: string[];
  clones: { name: string; speaker: string; given_by: string }[]; carried: Bit[]; stages: { id: string; name: string; layout: StageSettings["layout"]; avatar: string }[]; avatars: { id: string; name: string; languages: string[]; look: Look; portrays: string }[];
}
interface Runner { id: string; name: string; address: string; fetched: number; last: { at: number; project: { id: string; name: string; version: number } | null; version: string } | null; sent: { project: string; name: string; version: number; at: number } | null }
interface State { name: string; version: string; project: { id: string; name: string; version: number } | null; missing: Bit[]; from_here: Bit[]; answering: { ready: boolean; model: string }; busy: string; asleep: boolean; problems: string[]; free_gb: number; gpu: string; questions: number; displays: { name: string; state: string }[]; links: { id: string; name: string }[]; setup: string }

async function follow(first: Job & { id: string }, show: (j: Job & { id: string }) => void): Promise<Job & { result: Record<string, unknown> }> {
  for (let j = first; ; ) { show(j); if (j.state === "failed") throw new Error(j.error); if (j.state !== "working") return j as never; await new Promise((r) => setTimeout(r, 350)); j = await api.get(`/api/jobs/${first.id}`); }
}
const picture = (l: Look) => (l.kind === "3d" && l.model.startsWith("builtin:") ? `/avatars/${l.model.slice(8)}.webp` : "/icon.svg");

export function Publish({ path }: PageProps) {
  const [list, load] = useLoad(() => api.get<Project[]>("/api/projects"), [], 6000), [stages] = useLoad(() => api.get<Stage[]>("/api/stages"), []), [runners, loadRunners] = useLoad(() => api.get<Runner[]>("/api/runners"), [], 15000), [busy, run] = useRun(), one = list?.find((p) => p.id === path[0]);
  if (!list || !stages || !runners) return null;
  const make = () => run(async () => { const p = await api.post<Project>("/api/projects", { name: stages.length === 1 ? stages[0].name : "My project", displays: stages.length === 1 ? [stages[0].id] : [] }); await load(); location.hash = `#/publish/${p.id}`; });
  if (path[0]) return one ? <Editor key={one.id} p={one} stages={stages} runners={runners} reload={async () => { await load(); await loadRunners(); }} /> : <Empty icon="up" title="This project no longer exists"><a class="btn" href="#/publish">Back</a></Empty>;
  return <><header><div><h1>Publish</h1><p class="lead">A project holds one or more displays with their avatars, voices and documents. The small OpenAvatar Runner plays it on a kiosk, a hologram, a 3D screen or for headsets.</p></div><Button kind="main" icon="plus" busy={busy} onClick={() => void make()}>New project</Button></header>
    {list.length ? <div class="list">{list.map((p) => <div key={p.id}><div class="faces">{p.avatars.slice(0, 3).map((a) => <img key={a.id} src={picture(a.look)} alt="" />)}</div><a class="grow step-link" href={`#/publish/${p.id}`}><b>{p.name}</b><br /><small>{p.stages.map((s) => s.name).join(", ") || "No display chosen yet"}</small></a>{p.version > 0 ? <Tag tone={p.changed ? "warn" : "good"}>{p.changed ? `changed since version ${p.version}` : `version ${p.version}`}</Tag> : <Tag>not published yet</Tag>}<a class="btn" href={`#/publish/${p.id}`}><Icon name="up" />Open</a></div>)}</div>
      : <Empty icon="up" title="Nothing has been published yet"><p>Make a project, choose its displays, and save it as one file for the kiosk.</p><Button kind="main" icon="plus" busy={busy} onClick={() => void make()}>New project</Button></Empty>}
    <Runners list={runners} projects={list} stages={stages} reload={loadRunners} />
    <Card title="Setting up a kiosk"><ol class="small dim" style={{ margin: 0, paddingLeft: "20px", display: "grid", gap: "6px" }}><li>Install the Runner on that PC. On Ubuntu: <code>sudo apt install ./OpenAvatar-Runner-*-amd64.deb</code>. On Windows and macOS, open its set-up file.</li><li>Open the project file there, or pair the Runner here and send it.</li><li>In its set-up (F10), choose the monitors, get the models, set a PIN, and press Start.</li></ol></Card></>;
}

function Editor({ p, stages, runners, reload }: { p: Project; stages: Stage[]; runners: Runner[]; reload: () => Promise<void> }) {
  const [name, setName] = useState(p.name), [busy, run] = useRun(), [job, setJob] = useState<(Job & { id: string }) | null>(null), [ask, setAsk] = useState<"models" | "delete" | null>(null), [send, setSend] = useState<Runner | null>(null), note = useNote();
  const put = (x: object) => run(async () => { await api.put(`/api/projects/${p.id}`, x); await reload(); });
  const keep = async () => { if (name.trim() && name !== p.name) await put({ name }); };
  const save = () => run(async () => {
    await keep(); const path = await desktop!.saveAs(`${(name.trim() || p.name).replace(/[^\p{L}\p{M}\p{N}\- .]/gu, "")}.oav`, "Project for the Runner", "oav"); if (!path) return;
    try { const r = await follow(await api.post(`/api/projects/${p.id}/save`, { path }), setJob); if (r.state === "done") note(`Saved: version ${r.result.version}, ${gb(Number(r.result.bytes))}`); } finally { setJob(null); await reload(); }
  });
  return <><header><div><a href="#/publish" class="small">Publish</a><h1>{p.name}</h1></div>{p.version > 0 && <Tag tone={p.changed ? "warn" : "good"}>{p.changed ? `changed since version ${p.version}` : `version ${p.version}, saved ${when(p.saved)}`}</Tag>}<Button kind="danger" icon="trash" aria-label="Delete project" onClick={() => setAsk("delete")} /></header>
    <div class="cols two"><div class="stack">
      <Card><Field label="Name"><Text value={name} set={setName} onBlur={() => void keep()} maxLength={80} /></Field></Card>
      <Card title="Displays"><p class="dim">With their settings: kind of display, captions, listening. On the kiosk, each of them can go to another monitor.</p><div class="list">{stages.map((s) => <div key={s.id}><div class="grow"><Toggle label={s.name} hint={layoutName(s.layout)} on={p.displays.includes(s.id)} set={(on) => void put({ displays: on ? [...p.displays, s.id] : p.displays.filter((x) => x !== s.id) })} /></div><a class="btn quiet" href={`#/displays/${s.id}`}>Settings</a></div>)}</div></Card>
      <Card title="What goes in"><ul class="facts">{p.avatars.map((a) => <li key={a.id}><Icon name="avatar" /><span>{a.name}, {a.languages.map((l) => LANG[l]).join(", ")}</span></li>)}<li><Icon name="book" /><span>{p.documents_count} document{p.documents_count === 1 ? "" : "s"}{p.pages ? ` with ${p.pages} pages` : ""}, already read, and {p.faqs} prepared answers, already spoken</span></li>{p.clones.map((c) => <li key={c.name}><Icon name="voice" /><span>The cloned voice “{c.name}” of {c.speaker}{c.given_by ? `, allowed by ${c.given_by}` : ""}</span></li>)}</ul>
        {p.clones.length > 0 && <div class="alert"><Icon name="warn" /><div>This file contains a recording of a real person's voice. Give it only to those who look after the kiosk.</div></div>}
        {p.carried.map((c) => <Toggle key={c.id} label={`Include ${c.title} (${gb(c.bytes)})`} hint="Needed once on every kiosk. Switch it off for smaller files if the kiosk has these voices already." on={p.voices} set={(voices) => void put({ voices })} />)}
        <Toggle label="Include the PDFs" hint="So that the display can show the page an answer came from" on={p.documents} set={(documents) => void put({ documents })} /><p class="small">API keys, other avatars and what visitors asked stay here.</p></Card>
    </div><div class="stack">
      <Card title="Save as a file">{p.look.map((t) => <div class="alert" key={t}><Icon name="warn" /><div>{t}</div></div>)}{job ? <><Bar f={job.fraction} text={job.text} /><div><Button onClick={() => void api.del(`/api/jobs/${job.id}`)}>Stop</Button></div></> : <><p class="dim">One file, about {gb(p.bytes)}. Carry it to the kiosk on a USB stick and open it in the Runner.</p><div class="row">{desktop ? <Button kind="main" icon="down" busy={busy} disabled={!p.ready} onClick={() => void save()}>Save project file</Button> : <a class={`btn main ${p.ready ? "" : "off"}`} href={p.ready ? `/api/projects/${p.id}/file` : undefined} download onClick={() => setTimeout(() => void reload(), 5000)}><Icon name="down" />Save project file</a>}<Button icon="folder" disabled={!p.stages.length} onClick={() => setAsk("models")}>For a kiosk without internet</Button></div></>}</Card>
      <Card title="Send over the network">{runners.length ? <div class="list">{runners.map((r) => <div key={r.id}><div class="grow"><b>{r.name}</b><br /><small>{r.sent?.project === p.id ? `has version ${r.sent.version}, sent ${when(r.sent.at)}` : r.address}</small></div>{r.sent?.project === p.id && r.sent.version === p.version && !p.changed && <Tag tone="good">up to date</Tag>}<Button icon="up" disabled={!p.ready} onClick={() => setSend(r)}>Send</Button></div>)}</div> : <p class="dim">No Runner is paired yet. <a href="#/publish">Add one</a> under Publish, and new versions reach the kiosk without a USB stick.</p>}</Card>
    </div></div>
    {ask === "models" && <Models p={p} close={() => setAsk(null)} />}{send && <Send r={send} p={p} close={() => setSend(null)} done={reload} />}
    {ask === "delete" && <Sure title={`Delete “${p.name}”?`} text="Only this list for publishing is deleted. Displays, avatars and files that were saved stay." action="Delete project" close={() => setAsk(null)} run={async () => { await api.del(`/api/projects/${p.id}`); location.hash = "#/publish"; await reload(); }} />}</>;
}

interface Shelf { speech: Bit[]; answers: Bit[]; extra: Bit[]; used: string }
function Models({ p, close }: { p: Project; close: () => void }) {
  const [m] = useLoad(() => api.get<Shelf>(`/api/projects/${p.id}/models`), []), [answer, setAnswer] = useState<string | null>(null), [job, setJob] = useState<(Job & { id: string }) | null>(null), [busy, run] = useRun(), note = useNote();
  useEffect(() => { if (m && answer === null) setAnswer(m.answers.some((a) => a.id === m.used) ? m.used : ""); }, [m]);
  if (!m) return <Modal title="Models file" close={close}><p class="dim">Looking…</p></Modal>;
  const all = [...m.speech, ...(answer ? [...m.answers.filter((a) => a.id === answer), ...m.extra] : [])], size = all.reduce((n, x) => n + x.bytes, 0), lack = all.filter((x) => x.here === false);
  const save = () => run(async () => { const path = await desktop!.saveAs(`Models for ${p.name.replace(/[^\p{L}\p{M}\p{N}\- .]/gu, "")}.oam`, "Models for the Runner", "oam"); if (!path) return; try { const r = await follow(await api.post(`/api/projects/${p.id}/models`, { path, answer: answer ?? "" }), setJob); if (r.state === "done") { note(`Saved: ${gb(Number(r.result.bytes))}`); close(); } } finally { setJob(null); } });
  return <Modal title="For a kiosk without internet" close={close}><p>A second file with the programs and models this project needs. The kiosk needs it only once; later versions of the project use what is there.</p>
    <ul class="facts">{all.map((x) => <li key={x.id}><Icon name={x.here === false ? "warn" : "check"} /><span>{x.title}, {gb(x.bytes)}{x.here === false ? ". Not on this PC: download it under Engines first" : ""}</span></li>)}</ul>
    <Field label="Answering model" hint="For kiosks with a graphics card of their own. Without it, the kiosk uses another PC, a cloud service, or only the prepared answers."><Select value={answer ?? ""} set={setAnswer} options={[["", "None"], ...m.answers.map((a) => [a.id, `${a.title} (${gb(a.bytes)})`] as [string, string])]} /></Field>
    {size > 4e9 && <p class="small">USB sticks with the FAT32 format cannot hold files over 4 GB. Use exFAT.</p>}
    {job ? <><Bar f={job.fraction} text={job.text} /><div class="actions"><Button onClick={() => void api.del(`/api/jobs/${job.id}`)}>Stop</Button></div></> : <div class="actions"><Button onClick={close}>Cancel</Button>{desktop ? <Button kind="main" icon="down" busy={busy} disabled={!!lack.length || !all.length} onClick={() => void save()}>Save models file ({gb(size)})</Button> : <a class={`btn main ${lack.length ? "off" : ""}`} href={lack.length ? undefined : `/api/projects/${p.id}/models-file?answer=${answer ?? ""}`} download><Icon name="down" />Save models file ({gb(size)})</a>}</div>}</Modal>;
}

function Send({ r, p, close, done }: { r: Runner; p: Project; close: () => void; done: () => Promise<void> }) {
  const [s, setS] = useState<State | null>(null), [bad, setBad] = useState(""), [models, setModels] = useState(true), [job, setJob] = useState<(Job & { id: string }) | null>(null), [busy, run] = useRun();
  useEffect(() => { api.get<State>(`/api/runners/${r.id}/status`).then(setS, (e: Error) => setBad(e.message)); }, []);
  const go = () => run(async () => { try { const j = await follow(await api.post(`/api/runners/${r.id}/send`, { project: p.id, models }), setJob); if (j.state === "done") { await done(); close(); } } finally { setJob(null); } }, `“${p.name}” is on ${r.name}.`);
  return <Modal title={`Send to ${r.name}`} close={close}>{bad ? <div class="alert bad"><Icon name="warn" /><div>{bad}</div></div> : !s ? <p class="dim">Asking the Runner…</p> : <><ul class="facts"><li><Icon name="folder" /><span>{s.project ? `It plays “${s.project.name}”, version ${s.project.version}. ${s.project.id === p.id ? "This becomes the new version." : "It switches to this project; the other one stays there to go back to."}` : "It has no project yet."}</span></li><li><Icon name="engine" /><span>{s.gpu ? `${s.gpu}, ` : "No graphics card, "}{s.free_gb} GB free</span></li>{s.displays.length > 0 && <li><Icon name="screen" /><span>{s.displays.length === 1 ? "One display is" : `${s.displays.length} displays are`} open. The Runner waits until nobody is talking, then starts afresh in a few seconds.</span></li>}</ul>
      <Toggle label="Send missing models too" hint="Those that the kiosk lacks and this PC has. Otherwise it downloads them from the internet." on={models} set={setModels} />
      {job && <Bar f={job.fraction} text={job.text} />}</>}<div class="actions"><Button onClick={() => { if (job) void api.del(`/api/jobs/${job.id}`); else close(); }}>{job ? "Stop" : "Cancel"}</Button><Button kind="main" icon="up" busy={busy} disabled={!s} onClick={() => void go()}>Send</Button></div></Modal>;
}

function Runners({ list, projects, stages, reload }: { list: Runner[]; projects: Project[]; stages: Stage[]; reload: () => Promise<void> }) {
  const [add, setAdd] = useState(false);
  return <Card title="Runners in your network" extra={<Button icon="plus" onClick={() => setAdd(true)}>Add a Runner</Button>}>
    {list.length ? <div class="list">{list.map((r) => <Row key={r.id} r={r} projects={projects} stages={stages} reload={reload} />)}</div> : <p class="dim">Kiosks in the same network can get new versions from here, and this Studio can fetch what visitors asked.</p>}
    {add && <Add close={() => setAdd(false)} done={reload} />}</Card>;
}
function Add({ close, done }: { close: () => void; done: () => Promise<void> }) {
  const [address, setAddress] = useState(""), [code, setCode] = useState(""), [busy, run] = useRun();
  return <Modal title="Add a Runner" close={close}><p>On the kiosk, open the set-up (F10), go to <b>Project</b>, and press <b>Show a code</b>.</p><form class="form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api.post("/api/runners", { address, code }); await done(); close(); }, "The Runner is paired."); }}><Field label="Address"><Text value={address} set={setAddress} placeholder="192.168.1.61" autofocus /></Field><Field label="Code"><Text value={code} set={(v) => setCode(v.toUpperCase())} placeholder="K7QF-9M2P" autocomplete="off" /></Field><div class="full actions"><Button onClick={close}>Cancel</Button><Button kind="main" type="submit" busy={busy} disabled={!address || code.replace(/[^A-Z0-9]/g, "").length < 8}>Pair</Button></div></form><p class="small">If the kiosk has a firewall: on Ubuntu <code>sudo ufw allow 8776/tcp</code>. Windows and macOS ask by themselves; allow private networks there.</p></Modal>;
}
function Row({ r, projects, stages, reload }: { r: Runner; projects: Project[]; stages: Stage[]; reload: () => Promise<void> }) {
  const [s, setS] = useState<State | null>(null), [bad, setBad] = useState(""), [busy, run] = useRun(), [more, setMore] = useState(false), [gone, setGone] = useState(false), [address, setAddress] = useState(r.address), note = useNote(), p = projects.find((x) => x.id === s?.project?.id);
  const look = () => api.get<State>(`/api/runners/${r.id}/status`).then((x) => { setS(x); setBad(""); }, (e: Error) => { setS(null); setBad(e.message); });
  useEffect(() => { void look(); const t = setInterval(() => !document.hidden && void look(), 20000); return () => clearInterval(t); }, [r.address]);
  const linked = (id: string) => !!s?.links.some((l) => l.id === id);
  return <div class="runner-row"><div class="grow"><b>{r.name}</b> <small>{r.address}</small><br /><small>{s ? <>{s.project ? `Plays “${s.project.name}”, version ${s.project.version}${p && (p.version > s.project.version || p.changed) ? ". Newer here" : ""}` : s.links.length ? `Shows ${s.links.map((l) => l.name).join(", ")}` : "No project yet"}{s.busy ? `. ${s.busy.replace(/…$/, "")}` : s.asleep ? ". Closed now" : ""}</> : bad || "Asking…"}</small>{s?.problems.map((t) => <p class="small" key={t} style={{ color: "var(--red)" }}>{t}</p>)}</div>
    <Tag tone={s ? (s.problems.length || s.missing.length ? "warn" : "good") : bad ? "bad" : ""}>{s ? (s.missing.length ? "models missing" : s.displays.length ? `${s.displays.length} open` : "reachable") : bad ? "not reachable" : "…"}</Tag>
    <Button icon="chat" busy={busy} disabled={!s} onClick={() => void run(async () => { const x = await api.post<{ new: number }>(`/api/runners/${r.id}/questions`); note(x.new ? `${x.new} new question${x.new === 1 ? "" : "s"} from ${r.name}. They are on the Questions page now.` : `${r.name} has no new questions.`); })}>Fetch questions</Button><Button kind="quiet" icon="more" aria-label="More" onClick={() => setMore(!more)} />
    {more && <div class="more"><Field label="Address"><form class="row" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api.put(`/api/runners/${r.id}`, { address }); await reload(); }, "Found it."); }}><div class="grow"><Text value={address} set={setAddress} /></div>{address !== r.address && <Button type="submit" busy={busy}>Try</Button>}</form></Field>
      {s && <div class="stack"><b>Displays that run on this PC</b><small>For a kiosk without a strong graphics card: it only shows the picture and hears the visitor, and this PC does the rest. It has to stay switched on.</small>{stages.map((x) => <Toggle key={x.id} label={x.name} on={linked(x.id)} set={(on) => void run(async () => { const a = await api.post<{ placed: boolean }>(`/api/runners/${r.id}/show`, { display: x.id, on }); await look(); note(!on ? "Saved." : a.placed ? `${r.name} shows “${x.name}” now.` : `${r.name} knows “${x.name}” now, but all its monitors are taken. Choose one in its set-up, under Displays.`); })} />)}</div>}
      <div class="row">{s && <a class="btn" href={s.setup} target="_blank" rel="noreferrer" onClick={(e) => { if (desktop) { e.preventDefault(); desktop.openExternal(s.setup); } }}><Icon name="gear" />Its set-up page</a>}<Button kind="danger" icon="trash" onClick={() => setGone(true)}>Remove</Button></div></div>}
    {gone && <Sure title={`Remove ${r.name}?`} text="The kiosk goes on playing, but this Studio can no longer send anything to it." action="Remove" close={() => setGone(false)} run={async () => { await api.del(`/api/runners/${r.id}`); await reload(); }} />}</div>;
}
