import { useEffect, useState } from "preact/hooks";
import { api, gb, LANG, type Avatar, type Collection, type Doc, type Faq } from "../common/api";
import { Bar, Button, Card, DropZone, Empty, Field, Icon, Modal, Select, Sure, Tabs, Tag, Text, useLoad, useNote, useRun } from "../common/ui";
import type { PageProps } from "./main";

const ACCEPT = ".pdf,.docx,.pptx,.xlsx,.csv,.tsv,.html,.htm,.md,.txt";
export function Knowledge({ path, status }: PageProps) {
  const [cols, reload] = useLoad(() => api.get<Collection[]>("/api/collections"), [path.join()], 6000), [make, setMake] = useState(false);
  const cur = cols?.find((c) => c.id === path[0]);
  if (path[0] && cols) return cur ? <Detail c={cur} reload={reload} semantic={status.semantic} /> : <Empty icon="book" title="This collection no longer exists"><a class="btn" href="#/knowledge">Back</a></Empty>;
  return <><header><div><h1>Knowledge</h1><p class="lead">Documents that the avatars answer from. Each avatar can use one or several collections.</p></div><Button kind="main" icon="plus" onClick={() => setMake(true)}>New collection</Button></header>
    {!status.semantic && <div class="alert info"><Icon name="search" /><div><b>Search by meaning is not installed</b><p>Kannada and Hindi questions find English pages much better with the BGE-M3 model (1.2 GB).</p></div><a class="btn" href="#/engines">Get it</a></div>}
    {cols && !cols.length ? <Empty icon="book" title="No collections yet"><p>A collection holds the PDFs, Word files or web pages about one gallery or subject.</p></Empty>
      : <div class="list">{cols?.map((c) => <a key={c.id} href={`#/knowledge/${c.id}`} class="step"><Icon name="book" size={20} /><div class="grow"><b>{c.name}</b><br /><small>{c.description || "No description"}</small></div><Tag>{c.documents} {c.documents === 1 ? "document" : "documents"}</Tag><Tag>{c.faqs} prepared {c.faqs === 1 ? "answer" : "answers"}</Tag></a>)}</div>}
    {make && <Name title="New collection" close={() => setMake(false)} save={async (name, description) => { const r = await api.post<{ id: string }>("/api/collections", { name, description }); location.hash = `#/knowledge/${r.id}`; }} />}</>;
}
function Name({ title, close, save, name = "", description = "" }: { title: string; close: () => void; save: (n: string, d: string) => Promise<unknown>; name?: string; description?: string }) {
  const [n, setN] = useState(name), [d, setD] = useState(description), [busy, run] = useRun();
  return <Modal title={title} close={close}><form onSubmit={async (e) => { e.preventDefault(); if (await run(() => save(n, d))) close(); }} class="form"><Field label="Name" wide><Text value={n} set={setN} autofocus placeholder="Engine Hall" /></Field><Field label="Description" wide><Text value={d} set={setD} placeholder="Only for you; visitors never see it" /></Field><div class="actions full"><Button type="submit" kind="main" busy={busy} disabled={!n.trim()}>Save</Button></div></form></Modal>;
}

function Detail({ c, reload, semantic }: { c: Collection; reload: () => Promise<void>; semantic: boolean }) {
  const [tab, setTab] = useState<"docs" | "faqs" | "try">("docs"), [edit, setEdit] = useState(false), [del, setDel] = useState(false);
  const [avatars, again] = useLoad(() => api.get<Avatar[]>("/api/avatars"), [c.id]), [, run] = useRun(), unused = avatars && !avatars.some((a) => a.answers.knowledge.includes(c.id));
  return <><header><div><a href="#/knowledge" class="small">Knowledge</a><h1>{c.name}</h1><p class="lead">{c.description}</p></div><Button icon="pencil" onClick={() => setEdit(true)}>Rename</Button><Button kind="danger" icon="trash" onClick={() => setDel(true)}>Delete</Button></header>
    {unused && avatars!.length > 0 && <div class="alert"><Icon name="warn" /><div><b>No avatar uses this collection yet</b><p>An avatar answers only from the collections that are switched on for it.</p></div>{avatars!.slice(0, 3).map((a) => <Button key={a.id} onClick={() => run(async () => { await api.put(`/api/avatars/${a.id}`, { answers: { knowledge: [...a.answers.knowledge, c.id] } }); await again(); }, `${a.name} now uses “${c.name}”.`)}>Use for {a.name}</Button>)}</div>}
    <Tabs value={tab} set={setTab} tabs={[["docs", `Documents (${c.documents})`], ["faqs", `Prepared answers (${c.faqs})`], ["try", "Try a question"]]} />
    {tab === "docs" && <Docs c={c} reload={reload} />}{tab === "faqs" && <Faqs cid={c.id} reload={reload} />}{tab === "try" && <Try cid={c.id} semantic={semantic} />}
    {edit && <Name title="Rename collection" name={c.name} description={c.description} close={() => setEdit(false)} save={async (name, description) => { await api.put(`/api/collections/${c.id}`, { name, description }); await reload(); }} />}
    {del && <Sure title={`Delete “${c.name}”?`} text="Its documents and prepared answers are deleted from this PC. Your original files elsewhere are not touched." action="Delete collection" close={() => setDel(false)} run={async () => { await api.del(`/api/collections/${c.id}`); location.hash = "#/knowledge"; await reload(); }} />}</>;
}

function Docs({ c, reload }: { c: Collection; reload: () => Promise<void> }) {
  const [docs, load] = useLoad(() => api.get<Doc[]>(`/api/collections/${c.id}/documents`), [c.id], 1500), [up, setUp] = useState<Record<string, number>>({}), note = useNote(), [, run] = useRun(), [see, setSee] = useState<Doc | null>(null);
  async function add(files: File[]) {
    for (const f of files) { setUp((u) => ({ ...u, [f.name]: 0 })); try { await api.upload(`/api/collections/${c.id}/documents`, f, {}, (p) => setUp((u) => ({ ...u, [f.name]: p }))); } catch (e) { note(`${f.name}: ${(e as Error).message}`, true); } setUp((u) => { const { [f.name]: _, ...rest } = u; return rest; }); await load(); }
    await reload();
  }
  return <><DropZone accept={ACCEPT} multiple onFiles={(f) => void add(f)} busy={Object.keys(up).length > 0}><p>Drop PDF, Word, PowerPoint, Excel, web or text files here</p></DropZone>
    {Object.entries(up).map(([n, p]) => <Bar key={n} f={p} text={`Copying ${n}`} />)}
    {docs && docs.length > 0 && <div class="list">{docs.map((d) => <div key={d.id}><div class="grow"><b>{d.title}</b><br /><small>{d.pages ? `${d.pages} ${d.pages === 1 ? "page" : "pages"}, ` : ""}{gb(d.size)}{d.detail && d.status === "ready" ? `. ${d.detail}` : ""}</small>{d.status === "failed" && <p class="small" style={{ color: "var(--red)" }}>{d.detail}</p>}</div>
      <Tag tone={d.status === "ready" ? "good" : d.status === "failed" ? "bad" : "info"}>{{ ready: "ready", failed: "not read", queued: "waiting", reading: "reading", indexing: "indexing" }[d.status] ?? d.status}</Tag>
      {d.status === "ready" && <Button kind="quiet" icon="search" aria-label={`Show what was read from ${d.title}`} title="Show what was read" onClick={() => setSee(d)} />}{d.status === "failed" && <Button onClick={() => run(async () => { await api.post(`/api/documents/${d.id}/retry`); await load(); })}>Try again</Button>}
      <Button kind="quiet" icon="trash" aria-label={`Delete ${d.title}`} onClick={() => run(async () => { await api.del(`/api/documents/${d.id}`); await load(); await reload(); }, `${d.title} was deleted.`)} />{d.progress && <Bar f={d.progress.fraction} text={d.progress.text} />}</div>)}</div>}
    {see && <Passages d={see} close={() => setSee(null)} />}</>;
}
function Passages({ d, close }: { d: Doc; close: () => void }) {
  const [p] = useLoad(() => api.get<{ page: number; heading: string; text: string }[]>(`/api/documents/${d.id}/passages`), [d.id]);
  return <Modal wide title={d.title} close={close}><p class="dim small">This is the text the avatar can use. If it looks garbled, save the document again as a PDF with real text.</p><div class="list" style={{ maxHeight: "60vh", overflowY: "auto" }}>{p?.map((x, i) => <div key={i} style={{ display: "block" }}><small>Page {x.page}{x.heading ? `, ${x.heading}` : ""}</small><p>{x.text}</p></div>)}</div></Modal>;
}

function Faqs({ cid, reload }: { cid: string; reload: () => Promise<void> }) {
  const [list, load] = useLoad(() => api.get<Faq[]>(`/api/collections/${cid}/faqs`), [cid]), [edit, setEdit] = useState<Partial<Faq> | null>(null), [, run] = useRun();
  return <><div class="row"><p class="dim grow">Word-for-word answers to questions you expect. They come at once and never change.</p><Button kind="main" icon="plus" onClick={() => setEdit({ lang: "en" })}>Add answer</Button></div>
    {list && !list.length ? <Empty icon="chat" title="No prepared answers yet"><p>Good candidates: opening times, tickets, toilets, photography, and the question everyone asks about your star exhibit.</p></Empty>
      : <div class="list">{list?.map((f) => <div key={f.id}><div class="grow"><b lang={f.lang}>{f.question}</b><p class="dim" lang={f.lang}>{f.answer}</p>{f.variants.length > 0 && <small>Also asked as: {f.variants.join("; ")}</small>}</div><Tag>{LANG[f.lang]}</Tag><Button kind="quiet" icon="pencil" aria-label="Edit" onClick={() => setEdit(f)} /><Button kind="quiet" icon="trash" aria-label="Delete" onClick={() => run(async () => { await api.del(`/api/faqs/${f.id}`); await load(); await reload(); }, "The prepared answer was deleted.")} /></div>)}</div>}
    {edit && <FaqForm cid={cid} faq={edit} close={() => setEdit(null)} saved={async () => { await load(); await reload(); }} />}</>;
}
export function FaqForm({ cid, faq, close, saved, turn }: { cid: string; faq: Partial<Faq>; close: () => void; saved: () => Promise<unknown>; turn?: number }) {
  const [f, set] = useState({ lang: "en", question: "", answer: "", variants: [] as string[], ...faq }), [v, setV] = useState((faq.variants ?? []).join("\n")), [busy, run] = useRun();
  return <Modal title={faq.id ? "Edit prepared answer" : "Prepared answer"} close={close}><form class="form" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.put(`/api/collections/${cid}/faqs`, { ...f, variants: v.split("\n"), turn }), "Saved. The avatar uses it from now on.")) { await saved(); close(); } }}>
    <Field label="Language"><Select value={f.lang} set={(lang) => set({ ...f, lang })} options={Object.entries(LANG)} /></Field><Field label="Question" wide><Text value={f.question} set={(question) => set({ ...f, question })} lang={f.lang} placeholder="When does the museum close?" /></Field>
    <Field label="Answer" wide hint="Write it the way it should be spoken."><Text area={4} value={f.answer} set={(answer) => set({ ...f, answer })} lang={f.lang} /></Field><Field label="Other ways to ask it" wide hint="One on each line."><Text area={3} value={v} set={setV} lang={f.lang} /></Field>
    <div class="actions full"><Button type="submit" kind="main" busy={busy} disabled={!f.question.trim() || !f.answer.trim()}>Save</Button></div></form></Modal>;
}

function Try({ cid, semantic }: { cid: string; semantic: boolean }) {
  const [q, setQ] = useState(""), [r, setR] = useState<{ question: string; confidence: number; ms: number; hits: { title: string; page: number; heading: string; text: string }[] } | null>(null), [busy, run] = useRun();
  useEffect(() => setR(null), [cid]);
  return <><form class="row" onSubmit={(e) => { e.preventDefault(); void run(async () => setR(await api.post("/api/search", { collections: [cid], question: q }))); }}><div class="grow"><Text value={q} set={setQ} placeholder="Type a question the way a visitor would ask it" aria-label="Question" /></div><Button type="submit" kind="main" icon="search" busy={busy} disabled={!q.trim()}>Search</Button></form>
    {r && <Card title={r.confidence >= 0.3 ? "The avatar would read these passages" : r.hits.length ? "Only a weak match" : "Nothing fits"} extra={<Tag tone={r.confidence >= 0.3 ? "good" : "warn"}>{Math.round(r.confidence * 100)} % sure, {r.ms} ms</Tag>}>{r.question !== q && <p class="small">Understood as: {r.question}</p>}
      {!r.hits.length && <p class="dim">Add a document that covers this, or a prepared answer.{!semantic ? " Installing search by meaning (Engines) also helps." : ""}</p>}{r.hits.map((h, i) => <div key={i} class="quote"><small>{h.title}, page {h.page}{h.heading ? `, ${h.heading}` : ""}</small><p>{h.text}</p></div>)}</Card>}</>;
}
