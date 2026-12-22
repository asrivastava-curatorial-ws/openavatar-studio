import { useState } from "preact/hooks";
import { api, LANG, when, type Collection, type Turn } from "../common/api";
import { Button, Card, Empty, Field, Icon, Modal, Select, Sure, Tabs, Tag, Text, useLoad, useRun } from "../common/ui";
import { FaqForm } from "./knowledge";
import type { PageProps } from "./main";

const OUT: Record<string, [string, "" | "good" | "bad" | "warn" | "info"]> = { answered: ["answered", "good"], prepared: ["prepared answer", "good"], unsure: ["not sure", "warn"], unanswered: ["no answer", "warn"], blocked: ["turned away", ""], interrupted: ["interrupted", "info"], failed: ["failed", "bad"] };
type Show = "open" | "all" | "answered" | "interrupted";
interface Insights { questions: number; visitors: number; per_day: Record<string, number>; languages: Record<string, number>; outcomes: Record<string, number>; delay_median: number | null; delay_slow: number | null }

export function Questions(_: PageProps) {
  const [show, setShow] = useState<Show>("open"), [q, setQ] = useState(""), [more, setMore] = useState<Turn[]>([]), [ans, setAns] = useState<Turn | null>(null), [del, setDel] = useState(false);
  const [list, load] = useLoad(() => api.get<Turn[]>(`/api/turns?show=${show}&q=${encodeURIComponent(q)}`), [show, q], 8000), [ins] = useLoad(() => api.get<Insights>("/api/insights"), [], 30000), [busy, run] = useRun();
  const rows = [...(list ?? []), ...more.filter((m) => !list?.some((l) => l.id === m.id))], days = Object.entries(ins?.per_day ?? {}), top = Math.max(1, ...days.map(([, n]) => n));
  return <><header><div><h1>Questions</h1><p class="lead">What visitors asked, and where the avatar needs your help.</p></div><a class="btn" href="/api/turns.csv" download><Icon name="down" />Save as CSV</a></header>
    {ins && ins.questions > 0 && <Card title="Last 30 days"><div class="stats"><div class="stat"><b>{ins.questions}</b><small>questions</small></div><div class="stat"><b>{ins.visitors}</b><small>conversations</small></div><div class="stat"><b>{Math.round((((ins.outcomes.answered ?? 0) + (ins.outcomes.prepared ?? 0) + (ins.outcomes.interrupted ?? 0)) / ins.questions) * 100)} %</b><small>answered</small></div><div class="stat"><b>{ins.delay_median ? `${(ins.delay_median / 1000).toFixed(1)} s` : "-"}</b><small>usual wait{ins.delay_slow ? `, 1 in 10 over ${(ins.delay_slow / 1000).toFixed(1)} s` : ""}</small></div>
      <div class="stat"><b>{Object.entries(ins.languages).sort((a, b) => b[1] - a[1]).map(([l]) => LANG[l])[0]}</b><small>most used language</small></div></div>{days.length > 1 && <div class="bars" role="img" aria-label="Questions per day">{days.map(([d, n]) => <i key={d} title={`${d}: ${n}`} style={{ height: `${(n / top) * 100}%` }} />)}</div>}</Card>}
    <div class="row"><div class="grow"><Tabs value={show} set={(s) => { setShow(s); setMore([]); }} tabs={[["open", "Need an answer"], ["all", "All"], ["answered", "Answered"], ["interrupted", "Interrupted"]]} /></div><div style={{ width: "240px" }}><Text value={q} set={(v) => { setQ(v); setMore([]); }} placeholder="Search" aria-label="Search questions" /></div></div>
    {list && !rows.length ? <Empty icon="chat" title={show === "open" ? "Nothing is waiting for you" : "No questions yet"}><p>{show === "open" ? "Questions the avatar could not answer appear here. Write the answer once, and it knows it from then on." : "Open a display and talk to the avatar."}</p></Empty>
      : <div class="list">{rows.map((t) => <div key={t.id}><div class="grow"><b lang={t.lang}>{t.question || t.heard || "(text not kept)"}</b>{t.heard && t.heard !== t.question && <small><br />Heard: <span lang={t.lang}>{t.heard}</span></small>}{t.answer && <p class="dim" lang={t.lang}>{t.answer}</p>}<small>{when(t.at)}, {LANG[t.lang]}{t.sources.length ? `, from ${t.sources.map((s) => `${s.title} p. ${s.page}`).join("; ")}` : ""}{t.metrics.sound_ms || t.metrics.delay_ms ? `, after ${(Number(t.metrics.sound_ms ?? t.metrics.delay_ms) / 1000).toFixed(1)} s` : ""}{t.metrics.error ? `. ${t.metrics.error}` : ""}</small></div>
        <Tag tone={OUT[t.outcome]?.[1]}>{OUT[t.outcome]?.[0] ?? t.outcome}</Tag>{t.question && <Button icon="pencil" onClick={() => setAns(t)}>Write answer</Button>}{show === "open" && <Button kind="quiet" icon="check" onClick={() => run(async () => { await api.post(`/api/turns/${t.id}/reviewed`); await load(); })}>Done</Button>}</div>)}</div>}
    {rows.length >= 60 && <div class="row"><Button busy={busy} onClick={() => run(async () => { const last = rows[rows.length - 1].at, x = await api.get<Turn[]>(`/api/turns?show=${show}&q=${encodeURIComponent(q)}&before=${last}`); setMore((m) => [...m, ...x]); })}>Show older</Button></div>}
    {show === "all" && rows.length > 0 && <div class="row"><Button kind="danger" icon="trash" onClick={() => setDel(true)}>Delete all records</Button><small>How long records are kept is set under Settings, Privacy.</small></div>}
    {ans && <Answer t={ans} close={() => setAns(null)} saved={load} />}{del && <Sure title="Delete all records?" text="All questions and answers of visitors are deleted for good. Prepared answers stay." action="Delete records" close={() => setDel(false)} run={async () => { await api.del("/api/turns"); await load(); }} />}</>;
}
function Answer({ t, close, saved }: { t: Turn; close: () => void; saved: () => Promise<void> }) {
  const [cols] = useLoad(() => api.get<Collection[]>("/api/collections"), []), [cid, setCid] = useState(""), pick = cid || cols?.[0]?.id;
  if (!cols) return null;
  if (!cols.length) return <Modal title="Make a collection first" close={close}><p>Prepared answers are kept in a collection.</p><div class="actions"><a class="btn main" href="#/knowledge">Go to Knowledge</a></div></Modal>;
  if (cols.length > 1 && !cid) return <Modal title="Where should this answer go?" close={close}><Field label="Collection"><Select value="" set={setCid} options={[["", "Choose"], ...cols.map((c) => [c.id, c.name] as [string, string])]} /></Field></Modal>;
  return <FaqForm cid={pick!} faq={{ lang: t.lang, question: t.question }} turn={t.id} close={close} saved={saved} />;
}
