/** Figures: choosing a ready one, one's own collection, files for other PCs, and the wiring plan for the workshop. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../common/api";
import { Button, Card, Empty, Field, Icon, Modal, Sure, Tag, Text, useRun } from "../common/ui";
import { Plan, supplyFor } from "./plan";
import { useStore } from "./store";
import type { Figure } from "./types";

export const ORDER = ["sir-table", "jonaki-table", "sir-full", "jonaki-full", "head", "jaw"];

export function FigurePage() {
  const { about, figure, change, settled, reload, kinds, servos } = useStore(), [add, setAdd] = useState(!about.figures.length), [gone, setGone] = useState<{ id: string; name: string } | null>(null), [busy, run] = useRun(), file = useRef<HTMLInputElement>(null);
  const take = (f: File) => run(async () => { await api.upload("/api/figures/file", f, "raw"); await reload(); setAdd(false); }, "The figure was added."), others = about.figures.filter((f) => f.id !== figure?.id), power = figure && supplyFor(figure.motors.filter((m) => m.on), servos);
  return <><header><div><h1>Figure</h1><p class="lead">What your figure is made of. Everything is kept in one small file.</p></div><div class="row"><input ref={file} type="file" hidden accept=".oaf,application/json" onChange={() => { const f = file.current?.files?.[0]; file.current!.value = ""; if (f) void take(f); }} /><Button icon="up" onClick={() => file.current?.click()}>Open a file</Button><Button kind={figure ? "" : "main"} icon="plus" onClick={() => setAdd(true)}>New figure</Button></div></header>
    {!figure ? <Empty icon="avatar" title="No figure yet"><p>Begin with a ready one. For Sir M. Visvesvaraya and Jonaki there is a table test with eight small servos on one Arduino, and a full figure.</p><Button kind="main" icon="plus" onClick={() => setAdd(true)}>Choose a ready figure</Button></Empty>
      : <Card title={figure.name} extra={<Tag tone="info">in use</Tag>}>
        <div class="form"><Field label="Name"><Text value={figure.name} set={(name) => change((f) => ({ ...f, name }))} maxLength={80} /></Field><Field label="Made for" hint="For your own order"><Text value={figure.suits} set={(suits) => change((f) => ({ ...f, suits }))} maxLength={80} placeholder="Name of the avatar" /></Field><Field label="Notes" wide><Text area={2} value={figure.about} set={(text) => change((f) => ({ ...f, about: text }))} maxLength={600} /></Field></div>
        <dl class="facts2"><dt>Motors</dt><dd>{figure.motors.filter((m) => m.on).length}{figure.motors.some((m) => !m.on) && `, ${figure.motors.filter((m) => !m.on).length} switched off`}</dd><dt>Boards</dt><dd>{figure.boards.map((b) => kinds[b.kind].name + (b.expanders ? ` with ${b.expanders} servo board${b.expanders > 1 ? "s" : ""}` : "")).join(", ") || "none"}</dd>{power && power.sum > 0 && <><dt>Motor supply</dt><dd>{power.volts} V, {power.amps} A or stronger</dd></>}</dl>
        <div class="row"><a class="btn main" href="#/print"><Icon name="book" />Wiring plan and parts</a><Button icon="down" busy={busy} onClick={() => void run(async () => { await settled(); location.href = `/api/figures/${figure.id}/file`; })}>Save as a file</Button><Button icon="copy" busy={busy} onClick={() => void run(async () => { await settled(); await api.post("/api/figures", { copy: figure.id }); await reload(); }, "You are now working on the copy.")}>Copy</Button><Button kind="danger" icon="trash" onClick={() => setGone(figure)}>Delete</Button></div></Card>}
    {others.length > 0 && <Card title="Other figures"><div class="list">{others.map((f) => <div key={f.id}><div class="grow"><b>{f.name}</b><small style={{ display: "block" }}>{f.motors} motor{f.motors === 1 ? "" : "s"}{f.about && `. ${f.about}`}</small></div><Button busy={busy} onClick={() => void run(async () => { await settled(); await api.post(`/api/figures/${f.id}/use`); await reload(); }, `${f.name} is in use now.`)}>Use</Button><a class="btn square" href={`/api/figures/${f.id}/file`} aria-label={`Save ${f.name} as a file`}><Icon name="down" /></a><Button kind="danger" icon="trash" aria-label={`Delete ${f.name}`} onClick={() => setGone(f)} /></div>)}</div></Card>}
    {add && <Ready close={() => setAdd(false)} />}
    {gone && <Sure title={`Delete ${gone.name}?`} text="Its motors have to be set up again if you need it later. Save it as a file first if you are not sure." action="Delete" close={() => setGone(null)} run={async () => { await api.del(`/api/figures/${gone.id}`); await reload(); }} />}</>;
}

function Ready({ close }: { close: () => void }) {
  const { words, reload, settled } = useStore(), [busy, run] = useRun(), make = (template: string) => run(async () => { await settled(); await api.post("/api/figures", { template }); await reload(); close(); }), list = ORDER.map((id) => words.templates.find((t) => t.id === id)!).filter(Boolean);
  return <Modal wide title="New figure" close={close}><p class="dim">Every motor is already assigned to its movement and socket. You can change, add or leave out motors afterwards.</p>
    <div class="list">{list.map((t) => <div key={t.id}><div class="grow"><b>{t.name}</b><small style={{ display: "block" }}>{t.about}</small></div><Button kind={t.id.endsWith("table") ? "main" : ""} busy={busy} onClick={() => void make(t.id)}>Use</Button></div>)}<div><div class="grow"><b>Empty</b><small style={{ display: "block" }}>One Arduino, no motors yet. For figures of another kind.</small></div><Button busy={busy} onClick={() => void make("")}>Use</Button></div></div></Modal>;
}

/** The figure as sheets of paper: one set for every board with a program of ours, and one list for the rest. */
export function PrintPage() {
  const { figure, servos, signals, kinds, about } = useStore(), pdf = (window as unknown as { openavatar?: { savePdf?: (name: string) => Promise<string | null> } }).openavatar?.savePdf, [busy, run] = useRun();
  useEffect(() => { document.title = figure ? `${figure.name}, wiring plan` : "Wiring plan"; return () => { document.title = "OpenAvatar Animator"; }; }, [figure?.name]);
  if (!figure) return <div class="center"><p>There is no figure yet.</p><a class="btn" href="#/figure">Back</a></div>;
  const own = figure.boards.filter((b) => kinds[b.kind].own || b.kind === "simulated"), rest = figure.motors.filter((m) => !own.some((b) => b.id === m.board));
  const part = (id: string): Figure => { const b = own.find((x) => x.id === id)!; return { ...figure, name: own.length > 1 ? `${figure.name}, ${b.name}` : figure.name, boards: [b.kind === "simulated" ? { ...b, kind: "arduino" } : b], motors: figure.motors.filter((m) => m.board === id && m.port), lamps: figure.lamps.filter((l) => l.board === id && l.port), buttons: figure.buttons.filter((x) => x.board === id && x.port) }; };
  return <div class="paper"><div class="tools"><a class="btn" href="#/figure"><Icon name="back" />Back</a>{pdf ? <Button kind="main" icon="down" busy={busy} onClick={() => void run(async () => { await pdf(`${figure.name}, wiring plan`); })}>Save as PDF</Button> : null}<Button kind={pdf ? "" : "main"} icon="book" onClick={() => print()}>Print</Button>{rest.length > 0 && <small>{rest.length} motor{rest.length === 1 ? "" : "s"} on other controllers are not drawn here; connect them as their makers describe.</small>}</div>
    <div class="plan">{own.filter((b) => figure.motors.some((m) => m.board === b.id)).map((b) => <Plan key={b.id} figure={part(b.id)} servos={servos} signals={signals} note={`version ${about.version}`} />)}</div></div>;
}
