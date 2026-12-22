import type { ComponentChildren } from "preact";
import { useEffect, useState } from "preact/hooks";
import { api, gb, LANG, type Item, type Status } from "../common/api";
import { Bar, Button, Card, Choice, DropZone, Field, Icon, Modal, Select, Tabs, Tag, Text, useLoad, useRun } from "../common/ui";
import type { PageProps } from "./main";

interface Shelf { items: Item[]; recommended: string[]; free_gb: number; folder: string; ollama_ready: boolean }
interface Settings {
  answering: { use: string; model: string; context: number; cloud: { service: string; base: string; model: string } }; ollama: { mode: string; url: string };
  hearing: Record<string, string> & { remote: { url: string; model: string; languages: string[] } }; speaking: { steps: number; zonos_on: string; remote: { url: string; model: string; voices: string[]; languages: string[] } }; meaning: { use: string }; secrets: Record<string, boolean>;
}
const KIND: Record<string, string> = { hear: "Listening", speak: "Voices", clone: "Voice cloning", program: "Program for local models", answer: "Answering", meaning: "Search by meaning" };

export function Engines({ status, refresh, path }: PageProps) {
  const [tab, setTab] = useState<"get" | "answers" | "speech" | "speed">((path[0] as "get") || "get");
  return <><header><div><h1>Engines</h1><p class="lead">The programs and models that listen, think and speak.</p></div></header><Tabs value={tab} set={setTab} tabs={[["get", "Downloads"], ["answers", "Answers"], ["speech", "Listening and voices"], ["speed", "Speed test"]]} />
    {tab === "get" && <Downloads refresh={refresh} status={status} />}{tab === "answers" && <Answers status={status} refresh={refresh} />}{tab === "speech" && <Speech />}{tab === "speed" && <Speed />}</>;
}

export function Downloads({ refresh, status, first, folders = "#/settings/storage", children }: { refresh: () => Promise<void>; status: Status; first?: boolean; folders?: string; children?: ComponentChildren }) {
  const [s, load] = useLoad(() => api.get<Shelf>("/api/catalog"), [], 1500), [busy, run] = useRun(), [file, setFile] = useState<Item | null>(null);
  if (!s) return <p class="dim">Loading…</p>;
  const want = s.items.filter((i) => s.recommended.includes(i.id) && (i.ollama || i.urls.length) && !(i.id === "program-ollama" && s.ollama_ready)), left = want.filter((i) => !i.installed), size = left.reduce((n, i) => n + i.bytes, 0), going = s.items.some((i) => i.job && ["waiting", "working"].includes(i.job.state)), g = status.hardware.gpus[0];
  const start = (ids: string[]) => run(async () => { for (const id of ids) await api.post(`/api/catalog/${id}/install`); await load(); });
  return <><Card title={left.length ? "Recommended for this PC" : "Everything recommended is installed"} extra={left.length > 0 && <Button kind="main" icon="down" busy={busy || going} onClick={() => void start(left.map((i) => i.id))}>{going ? "Downloading" : `Download all (${gb(size)})`}</Button>}>
      <p class="dim">{g ? `${g.name} with ${g.vram_gb} GB and ${status.hardware.ram_gb.toFixed(0)} GB of memory` : `No graphics card found, ${status.hardware.ram_gb.toFixed(0)} GB of memory`}. {s.free_gb.toFixed(0)} GB free in <span class="mono">{s.folder}</span>{!first && <>, <a href={folders}>change folder</a></>}.</p>
      {left.length > 0 && size / 1e9 > s.free_gb && <div class="alert bad"><Icon name="warn" /><div>There is not enough room in this folder. Choose <a href={folders}>another one</a>.</div></div>}</Card>
    {children}
    {Object.entries(KIND).map(([k, t]) => { const list = s.items.filter((i) => i.kind === k && (!first || s.recommended.includes(i.id))); return list.length > 0 && <Card key={k} title={t}><div class="list">{list.map((i) => <Row key={i.id} i={i} rec={s.recommended.includes(i.id)} shelf={s} go={() => void start([i.id])} reload={async () => { await load(); await refresh(); }} byFile={() => setFile(i)} />)}</div></Card>; })}
    {file && <FromFile i={file} close={() => setFile(null)} done={load} />}</>;
}
function Row({ i, rec, shelf, go, reload, byFile }: { i: Item; rec: boolean; shelf: Shelf; go: () => void; reload: () => Promise<void>; byFile: () => void }) {
  const [busy, run] = useRun(), j = i.job, active = j && ["waiting", "working"].includes(j.state), here = i.installed || (i.id === "program-ollama" && shelf.ollama_ready);
  return <div><div class="grow"><b>{i.title}</b> {rec && !here && <Tag tone="info">recommended</Tag>}<br /><small>{i.about}</small><br /><small>{gb(i.bytes)}{i.gpu_gb ? `, ${i.gpu_gb} GB of graphics memory` : ""}. Licence: {i.license}. <a href={i.source} target="_blank" rel="noreferrer">About</a>{i.note ? ` ${i.note}` : ""}</small>{j?.error && <p class="small" style={{ color: "var(--red)" }}>{j.error}</p>}{j?.state === "cancelled" && <p class="small">{j.text}</p>}</div>
    {here ? <><Tag tone="good">{i.installed ? "installed" : "already on this PC"}</Tag>{i.installed && <Button kind="quiet" icon="trash" aria-label={`Remove ${i.title}`} busy={busy} onClick={() => run(async () => { await api.del(`/api/catalog/${i.id}`); await reload(); }, `${i.title} was removed.`)} />}</> : active ? <Button onClick={() => void run(() => api.post(`/api/catalog/${i.id}/cancel`))}>Pause</Button> : !i.ollama && !i.urls.length ? <Tag tone="warn">comes with the project file</Tag> : <>{!i.ollama && i.kind !== "clone" && <Button kind="quiet" onClick={byFile} title="For PCs without internet">From file</Button>}<Button icon="down" onClick={go}>{j?.state === "cancelled" || j?.state === "failed" ? "Continue" : "Download"}</Button></>}
    {active && <Bar f={j.fraction} text={j.text} />}</div>;
}
function FromFile({ i, close, done }: { i: Item; close: () => void; done: () => Promise<void> }) {
  const [f, setF] = useState(-1), [, run] = useRun();
  return <Modal title={`Install “${i.title}” from a file`} close={close}><p>On a PC with internet, download this file and bring it here on a USB stick:</p><pre class="log">{i.urls.map((u) => `wget -c ${u}`).join("\n")}</pre>{f >= 0 ? <Bar f={f} text={f < 1 ? "Copying" : "Checking and unpacking"} /> : <DropZone accept=".bz2,.zst,.gz,.xz" onFiles={(x) => void run(async () => { setF(0); try { await api.upload(`/api/catalog/${i.id}/file`, x[0], "raw", setF); await done(); close(); } finally { setF(-1); } }, `${i.title} is installed.`)}><p>Drop the downloaded file here</p></DropZone>}</Modal>;
}

function useSettings(): [Settings | null, (p: object, done?: string) => Promise<boolean>, boolean, () => Promise<void>] { const [s, load] = useLoad(() => api.get<Settings>("/api/settings"), []), [busy, run] = useRun(); return [s, (p, done = "Saved.") => run(async () => { await api.put("/api/settings", p); await load(); }, done), busy, load]; }

export function Answers({ status, refresh }: { status: Status; refresh: () => Promise<void> }) {
  const [s, save, busy] = useSettings(), [local, reload] = useLoad(() => api.get<{ mode: string; models: string[]; existing: { running: boolean; models: string[] }; current: string }>("/api/ollama/models"), [s?.ollama.mode], 10000);
  const [cloud, setCloud] = useState({ service: "", base: "", model: "" }), [key, setKey] = useState(""), [models, setModels] = useState<string[]>([]), [testing, run] = useRun(), [result, setResult] = useState("");
  useEffect(() => { if (s) setCloud(s.answering.cloud); }, [s?.answering.cloud.service, s?.answering.cloud.model]);
  if (!s) return null;
  const isCloud = s.answering.use !== "local";
  return <><Card><Choice label="Who answers?" value={s.answering.use as "local"} set={(use) => void save({ answering: { use } }).then(refresh)} options={[{ id: "local", title: "This PC", text: "Free, private, works without internet" }, { id: "local_first" as "local", title: "This PC, cloud as backup", text: "The cloud helps out when the local model fails" }, { id: "cloud_first" as "local", title: "Cloud, this PC as backup", text: "Best answers, still works when the internet is down" }, { id: "cloud" as "local", title: "Cloud only", text: "For PCs without a strong graphics card" }]} />
      {isCloud && <div class="alert"><Icon name="warn" /><div>With a cloud service, the text of each question and matching passages from your documents leave this PC. Sound recordings never do.</div></div>}</Card>
    <Card title="Model on this PC" extra={<Tag tone={status.answering.ready && local?.models.length ? "good" : "warn"}>{local?.current || "none"}</Tag>}><div class="form"><Field label="Model" hint="Automatic takes the best one that is installed."><Select value={s.answering.model} set={(model) => void save({ answering: { model } }).then(refresh)} options={[["", "Automatic"], ...(local?.models.filter((m) => !/bge|embed/.test(m)).map((m) => [m, m] as [string, string]) ?? [])]} /></Field>
      <Field label="Where models are kept" hint={s.ollama.mode === "own" ? `In your models folder: ${status.storage.models}` : "Ollama keeps them in its own folder."}><Select value={s.ollama.mode} set={(mode) => void save({ ollama: { mode } }).then(reload).then(refresh)} options={[["own", "In my models folder"], ["existing", `In the Ollama already on this PC${local?.existing.running ? ` (${local.existing.models.length} models)` : ""}`]]} /></Field>{s.ollama.mode === "existing" && <Field label="Address of Ollama"><Address value={s.ollama.url} save={(url) => void save({ ollama: { url } }).then(reload)} /></Field>}</div>
      {status.programs.ollama?.state === "failed" && <div class="alert bad"><Icon name="warn" /><div>{status.programs.ollama.detail}</div></div>}<p class="small">Get models under Downloads, or with <code>ollama pull</code> if you use your own Ollama.</p></Card>
    <Card title="Cloud service"><div class="form"><Field label="Service"><Select value={cloud.service} set={(service) => { setCloud({ service, base: "", model: "" }); setModels([]); setResult(""); }} options={[["", "None"], ...Object.entries(status.services)]} /></Field>
      {cloud.service === "custom" && <Field label="Address" hint="Any server with the OpenAI protocol, such as vLLM or llama.cpp"><Text value={cloud.base} set={(base) => setCloud({ ...cloud, base })} placeholder="http://192.168.1.20:8000/v1" /></Field>}
      {cloud.service && <><Field label="API key" hint={s.secrets.cloud_key ? "A key is saved. Leave empty to keep it." : "Kept only on this PC."}><Text type="password" value={key} set={setKey} autocomplete="off" placeholder={s.secrets.cloud_key ? "••••••••" : ""} /></Field><Field label="Model"><input list="cloud-models" value={cloud.model} onInput={(e) => setCloud({ ...cloud, model: (e.target as HTMLInputElement).value })} placeholder="Press Check to see the list" /><datalist id="cloud-models">{models.map((m) => <option key={m} value={m} />)}</datalist></Field></>}</div>
      {result && <p class="quote">{result}</p>}<div class="row">{cloud.service && <Button busy={testing} onClick={() => void run(async () => { const r = await api.post<{ models: string[]; answer?: string; first_word_ms?: number }>("/api/answering/test", { cloud, key }); setModels(r.models); setResult(r.answer ? `“${r.answer}” First word after ${r.first_word_ms} ms.` : `Connected. ${r.models.length} models are available; choose one.`); })}>Check</Button>}<Button kind="main" busy={busy} onClick={() => void save({ answering: { cloud }, ...(key ? { secrets: { cloud_key: key } } : {}) }).then(() => { setKey(""); return refresh(); })}>Save</Button></div></Card></>;
}
function Address({ value, save }: { value: string; save: (v: string) => void }) { const [v, set] = useState(value); return <div class="row"><div class="grow"><Text value={v} set={set} /></div>{v !== value && <Button onClick={() => save(v)}>Save</Button>}</div>; }

function Speech() {
  const [s, save, busy] = useSettings(), [h, setH] = useState<Settings["hearing"]["remote"] | null>(null), [v, setV] = useState<(Omit<Settings["speaking"]["remote"], "voices"> & { voices: string }) | null>(null), [hk, setHk] = useState(""), [vk, setVk] = useState("");
  useEffect(() => { if (s && !h) { setH(s.hearing.remote); setV({ ...s.speaking.remote, voices: s.speaking.remote.voices.join(", ") }); } }, [s]);
  if (!s || !h || !v) return null;
  return <><Card title="Listening"><div class="form">{Object.keys(LANG).map((l) => <Field key={l} label={LANG[l]}><Select value={s.hearing[l] as string} set={(x) => void save({ hearing: { [l]: x } })} options={[...(l === "en" || l === "hi" ? [["nemotron", "Nemotron, live"] as [string, string]] : []), ["omnilingual", "Omnilingual"], ["remote", "My server"]]} /></Field>)}</div></Card>
    <Card title="Voices"><div class="form"><Field label="Quality of the fast voices" hint="More steps sound smoother and take a little longer."><Select value={String(s.speaking.steps)} set={(x) => void save({ speaking: { steps: +x } })} options={[["3", "Fastest"], ["5", "Balanced"], ["8", "Smoothest"]]} /></Field><Field label="ZONOS3 runs on" hint="The processor is slower, but leaves graphics memory for answers."><Select value={s.speaking.zonos_on} set={(x) => void save({ speaking: { zonos_on: x } })} options={[["auto", "Graphics card if there is one"], ["cpu", "Processor"]]} /></Field></div></Card>
    <Card title="Your own servers"><p class="dim">For models on another computer, such as Maya 2 or Whisper. They need the OpenAI protocol.</p><div class="form"><Field label="Listening: address"><Text value={h.url} set={(url) => setH({ ...h, url })} placeholder="http://192.168.1.20:9000/v1" /></Field><Field label="Model"><Text value={h.model} set={(model) => setH({ ...h, model })} /></Field><Field label="API key"><Text type="password" value={hk} set={setHk} placeholder={s.secrets.stt_key ? "••••••••" : "Only if needed"} autocomplete="off" /></Field>
      <Field label="Voices: address"><Text value={v.url} set={(url) => setV({ ...v, url })} placeholder="http://192.168.1.20:8000/v1" /></Field><Field label="Model"><Text value={v.model} set={(model) => setV({ ...v, model })} /></Field><Field label="Voice names" hint="Separated by commas"><Text value={v.voices} set={(voices) => setV({ ...v, voices })} /></Field><Field label="API key"><Text type="password" value={vk} set={setVk} placeholder={s.secrets.tts_key ? "••••••••" : "Only if needed"} autocomplete="off" /></Field></div>
      <div><Button kind="main" busy={busy} onClick={() => void save({ hearing: { remote: h }, speaking: { remote: { ...v, voices: v.voices.split(",").map((x) => x.trim()).filter(Boolean) } }, secrets: { ...(hk ? { stt_key: hk } : {}), ...(vk ? { tts_key: vk } : {}) } })}>Save</Button></div></Card></>;
}

interface Bench { languages: Record<string, { name: string; problem?: string; heard?: string; hear_ms?: number; think_ms?: number | null; voice_ms?: number; delay_ms?: number }> }
function Speed() {
  const [r, set] = useState<Bench | null>(null), [busy, run] = useRun();
  return <Card title="How long would a visitor wait?" extra={<Button kind="main" icon="play" busy={busy} onClick={() => void run(async () => set(await api.post("/api/benchmark", { languages: Object.keys(LANG) })))}>{busy ? "Measuring" : "Measure"}</Button>}><p class="dim">The avatar asks itself a question in each language. The time runs from the last word of the question to the first sound of the answer.</p>
    {r && <div class="list">{Object.entries(r.languages).map(([l, x]) => <div key={l}><div class="grow"><b>{x.name}</b><br /><small>{x.problem ?? `Listening ${x.hear_ms} ms, thinking ${x.think_ms ?? "?"} ms, voice ${x.voice_ms} ms. Understood: “${x.heard}”`}</small></div>{x.delay_ms ? <Tag tone={x.delay_ms < 1600 ? "good" : x.delay_ms < 3000 ? "warn" : "bad"}>{(x.delay_ms / 1000).toFixed(1)} s</Tag> : <Tag tone="bad">{x.problem ? "not ready" : "no answer"}</Tag>}</div>)}</div>}</Card>;
}
