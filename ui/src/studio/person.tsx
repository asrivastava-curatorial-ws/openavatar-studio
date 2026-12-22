/** Two cards of the Character tab: avatars that show a real person, and what an avatar does not talk about. */
import { useState } from "preact/hooks";
import { api, LANG, type Avatar, type Doc } from "../common/api";
import { Button, Card, Choice, Field, Select, Tag, Text, Toggle, useLoad, useRun } from "../common/ui";

export interface Portrays { name: string; speaks: "as" | "about"; until: string; permission: string; own: string[] }
export interface Topics { also: string; pause_after: number; strict: boolean; [topic: string]: boolean | string | number }
type P = { a: Avatar; up: (p: Partial<Avatar>) => void };

export function PersonCard({ a, up }: P) {
  const p = a.portrays, set = (x: Partial<Portrays>) => up({ portrays: { ...p, ...x } }), [open, setOpen] = useState(Boolean(p.name));
  const [docs] = useLoad(async () => (await Promise.all(a.answers.knowledge.map((c) => api.get<Doc[]>(`/api/collections/${c}/documents`).catch(() => [])))).flat(), [a.answers.knowledge.join()]);
  return <Card title="A real person"><Toggle label="This avatar shows a real person" hint="From history, or somebody who agreed to it" on={open} set={(on) => { setOpen(on); if (on) { if (!p.name) set({ name: a.name }); } else set({ name: "" }); }} />
    {open && <><div class="form"><Field label="Full name"><Text value={p.name} set={(name) => set({ name })} placeholder="Sir M. Visvesvaraya" maxLength={80} /></Field><Field label="Lived until" hint="The year. For later things the avatar says that they came after its time."><Text value={p.until} set={(until) => set({ until })} placeholder="1962" maxLength={20} /></Field>
      <Choice label="Speaks" value={p.speaks} set={(speaks) => set({ speaks })} options={[{ id: "as", title: "As this person", text: "“I built the dam”" }, { id: "about", title: "About this person", text: "“He built the dam”" }]} />
      <Field label="Who gave permission" wide hint="For your records: the person, the family, a trust or an archive, and where the letter is kept."><Text area={2} value={p.permission} set={(permission) => set({ permission })} placeholder="Letter of the family trust, 12 January 2026, file 14/3" /></Field></div>
      <div class="stack" style={{ gap: "8px" }}><b>Written by this person</b><p class="dim small">Tick the books, letters and speeches in which “I” means this person.</p>{docs?.length ? <div class="list">{docs.map((d) => <div key={d.id}><Toggle label={d.title} hint={`${d.pages} pages`} on={p.own.includes(d.id)} set={(on) => set({ own: on ? [...p.own, d.id] : p.own.filter((x) => x !== d.id) })} /></div>)}</div> : <p class="small">No documents yet. Add them under <a href="#/knowledge">Knowledge</a>, then choose the collection in the Answers tab.</p>}</div>
      <p class="small">Two things stay as they are. The display always says that this is an AI portrayal of {p.name || "this person"}. What the avatar tells about this person's life, work and views comes only from your documents.</p></>}</Card>;
}

interface Tried { topic: string; by: string; says: string; note?: string }
export function TopicsCard({ a, up }: P) {
  const g = a.guard, set = (x: Partial<Topics>) => up({ guard: { ...g, ...x } as Topics }), [info] = useLoad(() => api.get<{ topics: Record<string, string>; judge: boolean }>("/api/guard"), []);
  const [q, setQ] = useState(""), [lang, setLang] = useState(a.default_language), [r, setR] = useState<Tried | null>(null), [busy, run] = useRun(), topics = info?.topics ?? {};
  const name = (t: string) => topics[t] ?? ({ care: "Someone may need help", other: "Your own list", model: "The model declined" } as Record<string, string>)[t] ?? t;
  return <Card title="What it does not talk about"><p class="dim small">Such questions are stopped before anything is answered, in all four languages. The avatar says one polite line and moves on. Honest questions about science, medicine, the human body and history stay welcome.</p>
    <div class="topics">{Object.keys(topics).map((t) => <Toggle key={t} label={topics[t]} on={g[t] !== false} set={(on) => set({ [t]: on })} />)}</div>
    <div class="form"><Field label="Also decline" wide hint="In your own words. The answering model judges it."><Text area={2} value={g.also} set={(also) => set({ also })} placeholder="Complaints about staff, the price of the new building" /></Field>
      <Field label="More words to turn away" wide hint="One on each line. Common rude words in all four languages are covered, also when they are spelled in disguise."><Text area={3} value={a.blocked.join("\n")} set={(t) => up({ blocked: t.split("\n") })} /></Field>
      <Field label="Take a break after"><Select value={String(g.pause_after)} set={(v) => set({ pause_after: +v })} options={[["0", "Never"], ["2", "2 such questions in a row"], ["3", "3 such questions in a row"], ["5", "5 such questions in a row"]]} /></Field>
      <div class="full"><Toggle label="Always wait for the second check" hint={info?.judge ? "The model already judges every question while it writes the answer. With this on, a question that could not be judged in time is not answered." : "The model judges every question before it is answered. On this PC that adds a moment to each answer."} on={g.strict} set={(strict) => set({ strict })} /></div></div>
    <form class="row try" onSubmit={(e) => { e.preventDefault(); void run(async () => setR(await api.post<Tried>("/api/guard/try", { text: q, lang, avatar: a }))); }}><div class="grow"><Text value={q} set={(x) => { setQ(x); setR(null); }} placeholder="Try a question" aria-label="Try a question" /></div><div style={{ width: "130px" }}><Select value={lang} set={setLang} options={a.languages.map((l) => [l, LANG[l]])} aria-label="Language" /></div><Button busy={busy} disabled={!q.trim()}>Try</Button></form>
    {r && <p class="small">{r.topic ? <><Tag tone={r.topic === "care" ? "info" : "warn"}>{name(r.topic)}</Tag> It says: <span lang={lang}>“{r.says}”</span></> : <><Tag tone="good">would be answered</Tag> {r.note ?? ""}</>}</p>}</Card>;
}
