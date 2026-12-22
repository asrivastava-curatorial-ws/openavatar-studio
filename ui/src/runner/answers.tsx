/** The models on this PC, and who answers. */
import { useEffect, useState } from "preact/hooks";
import { api } from "../common/api";
import { Button, Card, Tabs, useRun } from "../common/ui";
import { Answers, Downloads } from "../studio/engines";
import type { Props } from "./about";
import { OpenFile } from "./project";

export function Answering({ status, reload, about, path }: Props) {
  const [tab, setTab] = useState<"who" | "get">(path[0] === "get" || about.missing.length ? "get" : "who"), [said, setSaid] = useState(""), [busy, run] = useRun();
  useEffect(() => { if (path[0] === "get" || path[0] === "who") setTab(path[0]); }, [path[0]]);
  return <><header><div><h1>Engines</h1><p class="lead">What this PC needs to listen, think and speak.</p></div></header><Tabs value={tab} set={setTab} tabs={[["get", "Downloads"], ["who", "Who answers"]]} />
    {tab === "get" ? <Downloads refresh={reload} status={status} folders="#/pc"><Card title="Without internet"><p class="dim">Save a models file in the Studio, under Publish, and bring it here on a USB stick.</p><OpenFile compact /></Card></Downloads>
      : <><Card title="Try it"><div class="row"><Button icon="play" busy={busy} disabled={!status.answering.ready} onClick={() => { setSaid(""); void run(async () => setSaid((await api.post<{ answer: string }>("/api/answering/try")).answer)); }}>Ask the model to say hello</Button>{said && <span class="grow quote">{said}</span>}</div></Card><Answers status={status} refresh={reload} /></>}</>;
}
