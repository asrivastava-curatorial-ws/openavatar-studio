/** Which monitor shows what, how each display is adjusted, and the links for headsets and tablets. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api, stageUrl } from "../common/api";
import { Conversation, KindOfDisplay, layoutName, OnTheScreen, Picture } from "../common/display-form";
import type { StageSettings } from "../common/protocol";
import { Button, Card, Empty, Field, Icon, Select, Tag, Toggle, copyText, useNote, useRun } from "../common/ui";
import { nameOf, same, type Display, type Monitor, type Props, type Use } from "./about";

const bare = (m: Monitor): Use["monitor"] => ({ id: m.id, label: m.label, x: m.x, y: m.y, width: m.width, height: m.height });

export function Monitors(p: Props) {
  const { about: a, displays, path, change } = p, [, run] = useRun(), one = displays.find((d) => d.id === path[0]);
  if (path[0]) return one ? <Adjust key={one.id} first={one} {...p} /> : <Empty icon="screen" title="This display is no longer in the project"><a class="btn" href="#/displays">Back</a></Empty>;
  const uses = a.screens, can: [string, string][] = [...displays.map((d) => [d.id, d.name] as [string, string]), ...a.links.map((l) => [`link:${l.id}`, `${l.name} (on ${l.from})`] as [string, string])];
  const put = (next: Use[], text = "Saved.") => void change({ screens: next }, text);
  const spare = uses.filter((u) => u.area !== "all" && !a.monitors.some((m) => same(u.monitor, m)) && (u.monitor || a.monitors.length === 0));
  const whole = uses.find((u) => u.area === "all"), alone = uses.find((u) => !u.monitor && u.area !== "all"); // chosen without a monitor: it goes to the main one
  const of = (m: Monitor) => uses.find((u) => u.area !== "all" && same(u.monitor, m)) ?? (m.primary ? alone : undefined);
  const choose = (m: Monitor, id: string) => { const was = of(m), rest = uses.filter((u) => u !== was && !(id && u.display === id && u.area !== "all")); put(id ? [...rest, { display: id, monitor: bare(m), area: was?.area ?? null }] : rest); };
  return <><header><div><h1>Displays</h1><p class="lead">Choose what each monitor, projector or hologram shows, then adjust the picture on the spot.</p></div>{a.window && <Button icon="search" onClick={() => void run(() => api.post("/api/runner/do/identify"))}>Number the monitors</Button>}</header>
    {a.monitors.length > 1 && <Map monitors={a.monitors} used={(m) => !!of(m) || !!whole} />}
    <div class="cols two">{a.monitors.map((m) => { const u = of(m), d = displays.find((x) => x.id === u?.display); return <Card key={m.id} title={`${a.monitors.length > 1 ? `${m.number}. ` : ""}${m.label || "Monitor"}`} extra={<small>{m.width} × {m.height}{m.primary ? ", main" : ""}</small>}>
      {whole ? <p class="dim">Part of the picture across all monitors.</p> : <Field label="Shows"><Select value={u?.display ?? ""} set={(id) => choose(m, id)} options={[["", "Nothing"], ...can]} /></Field>}
      {u && !whole && <Area m={m} u={u} set={(area) => put(uses.map((x) => (x === u ? { ...x, monitor: bare(m), area } : x)))} />}
      {d && <Row d={d} figure={p.status.figures.includes(d.id)} />}</Card>; })}</div>
    {a.monitors.length === 0 && <Card title="Shown on this PC"><p class="dim">The browser mode shows one display. Several monitors at once need the Runner’s own window.</p>{can.length > 1 && <Field label="Shows"><Select value={uses[0]?.display ?? ""} set={(id) => put([{ display: id, monitor: null, area: null }])} options={can} /></Field>}<div class="list">{displays.map((d) => <Row key={d.id} d={d} name figure={p.status.figures.includes(d.id)} />)}</div></Card>}
    {a.monitors.length > 1 && displays.length > 0 && <Card title="One picture across all monitors"><div class="row"><div class="grow"><p class="dim">For two 3D projectors, a video wall or a very wide screen.</p></div><div style={{ minWidth: "240px" }}><Select aria-label="Display across all monitors" value={whole?.display ?? ""} set={(id) => put(id ? [{ display: id, monitor: null, area: "all" }] : [])} options={[["", "Off"], ...can]} /></div></div>{whole && displays.find((x) => x.id === whole.display) && <Row d={displays.find((x) => x.id === whole.display)!} figure={p.status.figures.includes(whole.display)} />}</Card>}
    {spare.length > 0 && a.monitors.length > 0 && <Card title="Monitors that are not connected"><div class="list">{spare.map((u, i) => <div key={i}><div class="grow"><b>{u.monitor?.label || "Monitor"}</b><br /><small>was to show {nameOf(p, u)}. It does so again as soon as it is switched on.</small></div><Button kind="quiet" onClick={() => put(uses.filter((x) => x !== u))}>Forget</Button></div>)}</div></Card>}
    <Elsewhere {...p} /></>;
}
function Row({ d, name, figure }: { d: Display; name?: boolean; figure: boolean }) {
  return <div class="row"><div class="grow">{name && <><b>{d.name}</b><br /></>}<small>{layoutName(d.layout)}{d.changed.length ? ", adjusted here" : ""}</small></div>{d.open && <Tag tone="good">open</Tag>}{figure && <Tag tone="info">figure follows</Tag>}<a class="btn" href={`#/displays/${d.id}`}><Icon name="gear" />Adjust</a></div>;
}
/** The monitors as they stand on the desk. */
function Map({ monitors, used }: { monitors: Monitor[]; used: (m: Monitor) => boolean }) {
  const x0 = Math.min(...monitors.map((m) => m.x)), y0 = Math.min(...monitors.map((m) => m.y)), w = Math.max(...monitors.map((m) => m.x + m.width)) - x0, h = Math.max(...monitors.map((m) => m.y + m.height)) - y0, pc = (v: number, of: number) => `${(v / of) * 100}%`;
  return <div class="map" style={{ aspectRatio: `${w} / ${h}` }}>{monitors.map((m) => <button key={m.id} class={used(m) ? "used" : ""} style={{ left: pc(m.x - x0, w), top: pc(m.y - y0, h), width: pc(m.width, w), height: pc(m.height, h) }} tabIndex={-1} aria-hidden="true"><b>{m.number}</b></button>)}</div>;
}
function Area({ m, u, set }: { m: Monitor; u: Use; set: (a: Use["area"]) => void }) {
  const part = Array.isArray(u.area) ? u.area : null, [v, setV] = useState(part ?? [m.x, m.y, m.width, m.height]), names = ["Left", "Top", "Width", "Height"], shown = [v[0] - m.x, v[1] - m.y, v[2], v[3]];
  return <><Field label="Fills"><Select value={part ? "part" : "all"} set={(x) => set(x === "part" ? [m.x, m.y, m.width, m.height] : null)} options={[["all", "The whole monitor"], ["part", "A part of it, for LED walls"]]} /></Field>
    {part && <div class="form">{names.map((n, i) => <Field key={n} label={n}><input type="number" value={shown[i]} onChange={(e) => { const x = +(e.target as HTMLInputElement).value, next = v.map((y, k) => (k === i ? (i === 0 ? m.x + x : i === 1 ? m.y + x : Math.max(64, x)) : y)); setV(next); set(next); }} /></Field>)}</div>}</>;
}

/** Every change is seen at once on the display itself. */
function Adjust({ first, reload, about, people }: { first: Display } & Props) {
  const [s, set] = useState(first), [, run] = useRun(), wait = useRef<Partial<StageSettings>>({}), t = useRef(0), test = first.testing;
  useEffect(() => { if (!Object.keys(wait.current).length) set(first); }, [first]);
  const send = async () => { const p = wait.current; wait.current = {}; await run(async () => { await api.put(`/api/stages/${s.id}`, p); await reload(); }); };
  const up = (p: Partial<StageSettings>) => { set((x) => ({ ...x, ...p })); wait.current = { ...wait.current, ...p }; clearTimeout(t.current); t.current = window.setTimeout(() => void send(), 120); };
  return <><header><div><a href="#/displays" class="small">Displays</a><h1>{s.name}</h1></div>{first.open ? <Tag tone="good">open</Tag> : <Tag tone="warn">not open</Tag>}<Button icon="screen" onClick={() => void run(async () => { await api.post(`/api/stages/${s.id}/test`, { on: !test }); await reload(); })}>{test ? "Show the avatar" : "Test picture"}</Button><Button disabled={!first.changed.length} onClick={() => void run(async () => { set({ ...(await api.post<Display>(`/api/stages/${s.id}/reset`)), testing: test, open: first.open }); await reload(); }, "As in the project again.")}>As in the project</Button></header>
    {!first.open && <div class="alert info"><Icon name="screen" /><div>{about.screens.some((u) => u.display === s.id) ? "Press Start, then open this page on your phone or a second monitor: you see every change on the display while you make it." : "This display is not on any monitor yet."}</div>{!about.screens.some((u) => u.display === s.id) && <a class="btn" href="#/displays">Choose a monitor</a>}</div>}
    <div class="cols two"><div class="stack"><Card><KindOfDisplay s={s} up={up} /></Card><Picture s={s} up={up} /></div><div class="stack"><OnTheScreen s={s} up={up} who={people.find((a) => a.id === s.avatar)?.portrays} /><Conversation s={s} up={up} /></div></div></>;
}

function Elsewhere({ about: a, displays, reload }: Props) {
  const [busy, run] = useRun(), note = useNote(), [id, setId] = useState(""), d = displays.find((x) => x.id === id) ?? displays[0], at = a.addresses[0] ? `https://${a.addresses[0]}:${a.ports.https}` : "";
  if (!d) return null;
  const url = stageUrl(d, at), phone = `${at}/setup`;
  return <Card title="Headsets, tablets and your phone"><Toggle label="Allow devices in this network" hint={a.lan ? "They need the link of a display, or the PIN for this page." : "Off: only this PC can reach the Runner."} on={a.lan} set={(lan) => void run(async () => { await api.put("/api/settings", { network: { lan } }); await reload(); }, lan ? "Other devices can connect now." : "Only this PC can connect now.")} />
    {a.lan && at && <div class="cols two"><div class="stack"><b>Quest, tablet or another PC</b>{displays.length > 1 && <Select value={d.id} set={setId} options={displays.map((x) => [x.id, x.name])} aria-label="Display" />}<img class="qr" alt={`QR code for ${d.name}`} src={`/api/qr?text=${encodeURIComponent(url)}`} /><small>Scan this code. The browser warns once, because this PC made its own certificate: choose Advanced, then Continue. On a Quest, press Enter VR.</small><div class="row"><Button icon="copy" onClick={() => void copyText(url).then(() => note("Copied."))}>Copy link</Button><Button busy={busy} onClick={() => void run(async () => { await api.post(`/api/stages/${d.id}/token`); await reload(); }, "Old links no longer work.")}>Replace link</Button></div></div>
      <div class="stack"><b>This page on your phone</b><img class="qr" alt="QR code for the set-up" src={`/api/qr?text=${encodeURIComponent(phone)}`} /><small>So you can stand in front of a hologram and adjust it. The phone asks for the PIN; set one under This PC first.</small></div></div>}</Card>;
}
