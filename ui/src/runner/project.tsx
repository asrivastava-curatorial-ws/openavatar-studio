/** Opening a project, going back to an earlier one, and letting a Studio send new versions. */
import { useEffect, useState } from "preact/hooks";
import { api, LANG, when, type Job } from "../common/api";
import { Bar, Button, Card, DropZone, Field, Icon, Sure, Tag, useLoad, useNote, useRun } from "../common/ui";
import type { Kept, Props } from "./about";

/** Follows long work until it ends. */
export async function follow(job: Job & { id: string }, show: (j: Job) => void): Promise<Job> {
  for (let j = job, lost = 0; ; ) {
    show(j); if (j.state === "failed") throw new Error(j.error); if (j.state !== "working") return j;
    await new Promise((r) => setTimeout(r, 350));
    try { j = await api.get<Job & { id: string }>(`/api/jobs/${job.id}`); lost = 0; } catch (e) { if (++lost > 8) throw e; }
  }
}
/** The engine starts afresh with a new project; come back when it is there again. */
export async function afterRestart(): Promise<void> {
  await new Promise((r) => setTimeout(r, 1200));
  for (let i = 0; i < 60; i++) { try { if ((await fetch("/api/health")).ok) break; } catch { /* not yet */ } await new Promise((r) => setTimeout(r, 500)); }
  location.hash = "#/overview"; location.reload();
}
const picture = (k: Kept["avatars"][number]) => (k.look.kind === "3d" && k.look.model.startsWith("builtin:") ? `/avatars/${k.look.model.slice(8)}.webp` : "/icon.svg");

/** `file` is the path of a file that was opened with a double click. */
export function OpenFile({ compact, file }: { compact?: boolean; file?: string }) {
  const [job, setJob] = useState<Job | null>(null), [sent, setSent] = useState(-1), [busy, run] = useRun(), note = useNote();
  const open = (f: File | string) => run(async () => {
    const name = typeof f === "string" ? f : f.name, models = /\.oam$/i.test(name), to = models ? "/api/runner/models" : "/api/runner/projects";
    if (!/\.(oav|oam)$/i.test(name)) throw new Error("Choose a project (.oav) or models (.oam) file from OpenAvatar Studio.");
    try {
      const first = typeof f === "string" ? await api.post<Job & { id: string }>(to, { path: f }) : await api.upload<Job & { id: string }>(to, f, "raw", setSent);
      setSent(-1); if (first.id) await follow(first, setJob);
      if (models) note("The models are installed."); else await afterRestart();
    } finally { setSent(-1); setJob(null); }
  });
  useEffect(() => { if (file) { history.replaceState(null, "", "#/project"); void open(file); } }, [file]);
  if (busy) return <Bar f={sent >= 0 ? sent * 0.5 : 0.5 + (job?.fraction ?? 0) * 0.5} text={sent >= 0 && sent < 1 ? "Copying" : job?.text || "Checking"} />;
  return <DropZone accept=".oav,.oam" onFiles={(x) => void open(x[0])}><p>{compact ? "Drop a models file (.oam) here" : "Drop a project file (.oav) here"}</p></DropZone>;
}

export function Projects({ about, reload, path }: Props) {
  const [list, load] = useLoad(() => api.get<Kept[]>("/api/runner/projects"), [about.project?.version]), [busy, run] = useRun(), [del, setDel] = useState<Kept | null>(null), now = list?.find((x) => x.playing), rest = list?.filter((x) => !x.playing) ?? [];
  return <><header><div><h1>Project</h1><p class="lead">Made in the Studio, under Publish. What you set up on this PC stays when a new version comes.</p></div></header>
    {now && <Card title="Now playing"><Shown k={now} /></Card>}
    <Card title={now ? "Open another file" : "Open a project"}><OpenFile key={path.join()} file={path[0] === "open" ? path[1] : undefined} /><p class="small">Projects end in .oav. A models file (.oam) from the Studio works here too, for PCs without internet.</p></Card>
    <Pairing about={about} reload={reload} />
    {rest.length > 0 && <Card title="Earlier versions and other projects"><div class="list">{rest.map((k) => <div key={k.key}><div class="grow"><b>{k.name}</b>, version {k.version}<br /><small>Saved {when(k.made)}, opened here {when(k.opened / 1000)}</small></div><Button icon="play" busy={busy} onClick={() => void run(async () => { await api.post("/api/runner/play", { key: k.key }); await afterRestart(); })}>Play this one</Button>{k.id !== now?.id && k.newest && <Button kind="quiet" icon="trash" aria-label={`Delete ${k.name}`} onClick={() => setDel(k)} />}</div>)}</div></Card>}
    {del && <Sure title={`Delete “${del.name}”?`} text="The project and what visitors asked it are deleted from this PC. The project in the Studio stays." action="Delete" close={() => setDel(null)} run={async () => { await api.del(`/api/runner/projects/${del.id}`); await load(); }} />}</>;
}
function Shown({ k }: { k: Kept }) {
  return <div class="kept"><div class="faces">{k.avatars.slice(0, 4).map((a, i) => <img key={i} src={picture(a)} alt="" />)}</div><div><b>{k.name}</b> <Tag tone="good">version {k.version}</Tag><p class="dim">{k.avatars.map((a) => `${a.name} (${a.languages.map((l) => LANG[l]).join(", ")})`).join("; ")}</p><small>Saved {when(k.made)}. {k.displays.length === 1 ? "One display" : `${k.displays.length} displays`}: {k.displays.map((d) => d.name).join(", ")}</small></div></div>;
}

function Pairing({ about, reload }: { about: Props["about"]; reload: () => Promise<void> }) {
  const [busy, run] = useRun(), [left, setLeft] = useState(0), open = about.pairing;
  useEffect(() => { if (!open) return; setLeft(open.left); const t = setInterval(() => setLeft((x) => Math.max(0, x - 1)), 1000); return () => clearInterval(t); }, [open?.code, open?.left]);
  const address = about.addresses.map((a) => (about.ports.https === 8776 ? a : `${a}:${about.ports.https}`));
  return <Card title="Let the Studio send projects"><p class="dim">When this PC and the Studio are in the same network, new versions can be sent from the Studio, and it can fetch what visitors asked.</p>
    {open && left > 0 ? <><p>In the Studio, open <b>Publish, Add a Runner</b>, and type:</p><div class="form"><Field label="Address"><span class="address">{address[0] ?? "This PC is not in a network"}</span></Field><Field label="Code"><span class="code">{open.code}</span></Field></div>{address.length > 1 && <p class="small">Other addresses of this PC: {address.slice(1).join(", ")}</p>}<div class="row"><small class="grow">Valid for {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} minutes</small><Button onClick={() => void run(async () => { await api.del("/api/runner/pairing"); await reload(); })}>Stop</Button></div></>
      : <div class="row"><Button icon="link" busy={busy} onClick={() => void run(async () => { await api.post("/api/runner/pairing"); await reload(); })}>Show a code</Button>{!about.lan && <small class="grow">This also allows other devices in the network to reach this Runner.</small>}</div>}
    {about.pairs.length > 0 && <div class="list">{about.pairs.map((p) => <div key={p.id}><Icon name="check" /><div class="grow"><b>{p.name}</b><br /><small>Paired {when(p.since)}, last seen {when(p.seen)}</small></div><Button kind="quiet" onClick={() => void run(async () => { await api.del(`/api/runner/pairs/${p.id}`); await reload(); }, "This Studio can no longer send anything here.")}>Remove</Button></div>)}</div>}</Card>;
}
