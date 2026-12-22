/** Facts that change from day to day, corrected on the spot without the Studio. */
import { useEffect, useState } from "preact/hooks";
import { api } from "../common/api";
import { Button, Select, Tag, useRun } from "../common/ui";
import { DeskFacts, type Desk } from "../studio/desk";
import type { Person, Props } from "./about";

export function FrontDesk({ people, reload }: Props) {
  const all = people.filter((a) => a.desk.on), [id, setId] = useState(all[0]?.id ?? ""), a = all.find((x) => x.id === id) ?? all[0];
  if (!a) return null;
  return <>{all.length > 1 && <Select value={a.id} set={setId} options={all.map((x) => [x.id, x.name])} aria-label="Avatar" />}<One key={a.id} a={a} reload={reload} /></>;
}
function One({ a, reload }: { a: Person; reload: () => Promise<void> }) {
  const [d, set] = useState<Desk>(a.desk), [busy, run] = useRun(), dirty = JSON.stringify(d) !== JSON.stringify(a.desk);
  useEffect(() => set(a.desk), [JSON.stringify(a.desk)]);
  const save = (facts: Desk | null, done: string) => run(async () => { await api.put(`/api/avatars/${a.id}/desk`, { facts }); await reload(); }, done);
  return <><header><div><h1>Front desk</h1><p class="lead">{a.name} knows these facts by heart. Changes count at once, until the Studio sends new ones.</p></div>{a.desk_changed && <><Tag tone="info">changed here</Tag><Button onClick={() => void save(null, "As in the project again.")}>As in the project</Button></>}<Button kind="main" icon="check" busy={busy} disabled={!dirty} onClick={() => void save(d, "Saved.")}>Save</Button></header>
    <DeskFacts d={d} set={(p) => set((x) => ({ ...x, ...p }))} /></>;
}
