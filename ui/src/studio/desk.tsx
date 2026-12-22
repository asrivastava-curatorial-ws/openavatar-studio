/** The front desk tab: what a receptionist knows by heart. Empty fields are fine; the avatar then sends visitors to the counter. */
import { LANG, type Avatar } from "../common/api";
import { Button, Card, Field, Select, Text, Toggle } from "../common/ui";

export interface Show { name: string; times: string; where: string; price: string; about: string; days: string[] }
export interface Desk { on: boolean; hours: Record<string, string[]>; last_entry: string; closed: string; tickets: [string, string][]; shows: Show[]; places: [string, string][]; contact: string; notice: string }
const DAYS: [string, string][] = [["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"]];

function Pairs({ rows, set, left, right, add }: { rows: [string, string][]; set: (r: [string, string][]) => void; left: string; right: string; add: string }) {
  const put = (i: number, j: 0 | 1, v: string) => set(rows.map((r, k) => (k === i ? (j ? [r[0], v] : [v, r[1]]) : r) as [string, string]));
  return <>{rows.map(([a, b], i) => <div class="row pair" key={i}><div class="grow"><Text value={a} set={(v) => put(i, 0, v)} placeholder={left} aria-label="What" /></div><div class="grow2"><Text value={b} set={(v) => put(i, 1, v)} placeholder={right} aria-label="Answer" /></div><Button kind="quiet" icon="x" aria-label="Remove" onClick={() => set(rows.filter((_, k) => k !== i))} /></div>)}
    <div><Button icon="plus" onClick={() => set([...rows, ["", ""]])}>{add}</Button></div></>;
}

export function HoursList({ hours: all, set }: { hours: Record<string, string[]>; set: (h: Record<string, string[]>) => void }) {
  const hours = (day: string, v: string[] | null) => { const h = { ...all }; if (v) h[day] = v; else delete h[day]; set(h); };
  return <div class="list hours">{DAYS.map(([k, name]) => { const h = all[k]; return <div key={k}><b>{name}</b><Select aria-label={`${name}: open or closed`} value={h === undefined ? "" : h.length ? "open" : "closed"} set={(v) => hours(k, v === "open" ? ["10:00", "18:00"] : v === "closed" ? [] : null)} options={[["", "Not filled in"], ["open", "Open"], ["closed", "Closed"]]} />
        {h && h.length > 0 && <span class="row"><input type="time" value={h[0]} aria-label={`${name}: opens at`} onChange={(e) => hours(k, [(e.target as HTMLInputElement).value, h[1]])} /><span class="dim">to</span><input type="time" value={h[1]} aria-label={`${name}: closes at`} onChange={(e) => hours(k, [h[0], (e.target as HTMLInputElement).value])} /></span>}</div>; })}</div>;
}

export function DeskFacts({ d, set }: { d: Desk; set: (p: Partial<Desk>) => void }) {
  const show = (i: number, p: Partial<Show>) => set({ shows: d.shows.map((s, k) => (k === i ? { ...s, ...p } : s)) }), first = DAYS.find(([k]) => d.hours[k]?.length)?.[0];
  return <><Card title="Opening hours" extra={first && <Button icon="copy" onClick={() => set({ hours: Object.fromEntries(DAYS.map(([k]) => [k, d.hours[k]?.length === 0 ? [] : d.hours[first]])) })}>Same on all open days</Button>}>
      <HoursList hours={d.hours} set={(hours) => set({ hours })} />
      <div class="form"><Field label="Last entry"><input type="time" value={d.last_entry} onChange={(e) => set({ last_entry: (e.target as HTMLInputElement).value })} /></Field><Field label="Also closed on"><Text value={d.closed} set={(closed) => set({ closed })} placeholder="Holi and Diwali" /></Field></div></Card>
      <Card title="Tickets"><Pairs rows={d.tickets} set={(tickets) => set({ tickets })} left="Adult" right="₹60" add="Add a ticket" /></Card>
      <Card title="Shows">{d.shows.map((s, i) => <div class="form boxed" key={i}><Field label="Show"><Text value={s.name} set={(name) => show(i, { name })} placeholder="Planetarium: The Moon" /></Field><Field label="Starts at" hint="Separate the times with commas"><Text value={s.times} set={(times) => show(i, { times })} placeholder="11:00, 13:00, 15:30" /></Field><Field label="Where"><Text value={s.where} set={(where) => show(i, { where })} placeholder="Dome, first floor" /></Field><Field label="Price"><Text value={s.price} set={(price) => show(i, { price })} placeholder="₹80" /></Field><Field label="What it is about" wide><Text value={s.about} set={(about) => show(i, { about })} placeholder="25 minutes, in Hindi and English, for all ages" /></Field>
        <div class="full row days" role="group" aria-label="Days">{DAYS.map(([k, name]) => { const on = !s.days.length || s.days.includes(k); return <button key={k} type="button" class={`chip ${on ? "on" : ""}`} aria-pressed={on} onClick={() => { const now = s.days.length ? s.days : DAYS.map(([x]) => x), next = on ? now.filter((x) => x !== k) : [...now, k]; show(i, { days: next.length === 7 || !next.length ? [] : next }); }}>{name.slice(0, 3)}</button>; })}<span class="grow" /><Button kind="quiet" icon="trash" onClick={() => set({ shows: d.shows.filter((_, k) => k !== i) })}>Remove show</Button></div></div>)}
        <div><Button icon="plus" onClick={() => set({ shows: [...d.shows, { name: "", times: "", where: "", price: "", about: "", days: [] }] })}>Add a show</Button></div></Card>
      <Card title="Where to find things"><Pairs rows={d.places} set={(places) => set({ places })} left="Toilets" right="Ground floor, left of the lift" add="Add a place" /></Card>
      <Card title="Today, and how to reach you"><div class="form"><Field label="Notice for today" wide hint="Clear it when it is no longer true."><Text area={2} value={d.notice} set={(notice) => set({ notice })} placeholder="The VR theatre is closed today." /></Field><Field label="Contact" wide><Text value={d.contact} set={(contact) => set({ contact })} placeholder="Phone, e-mail or website" /></Field></div></Card></>;
}

export function DeskTab({ a, up }: { a: Avatar; up: (p: Partial<Avatar>) => void }) {
  const d = a.desk, set = (p: Partial<Desk>) => up({ desk: { ...d, ...p } });
  return <><Card><Toggle label="This avatar works at the front desk" hint="It then knows everything on this page by heart, and works out what is open now and which show comes next. Whatever is left empty is answered with “please ask at the ticket counter”." on={d.on} set={(on) => set({ on })} /></Card>
    {d.on && <DeskFacts d={d} set={set} />}
    <Card title="Questions to tap"><p class="dim small">Up to six for each language, one on each line. The display shows them while nobody is talking, which helps shy visitors and loud halls.</p><div class="form">{a.languages.map((l) => <Field key={l} label={LANG[l]}><Text area={4} lang={l} value={(a.quick[l] ?? []).join("\n")} set={(t) => up({ quick: { ...a.quick, [l]: t.split("\n").slice(0, 6) } })} placeholder={l === "en" ? "What can I see here?\nWhere are the toilets?" : ""} /></Field>)}</div></Card></>;
}
