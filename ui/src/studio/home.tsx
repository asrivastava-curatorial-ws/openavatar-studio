import { useState } from "preact/hooks";
import { api, desktop, LANG, stageUrl, type Avatar, type Stage } from "../common/api";
import { Button, Card, Icon, Tag, useLoad, useRun } from "../common/ui";
import type { PageProps } from "./main";

export function Home({ status, refresh }: PageProps) {
  const [stages] = useLoad(() => api.get<Stage[]>("/api/stages"), []), [avatars] = useLoad(() => api.get<Avatar[]>("/api/avatars"), []);
  const [, run] = useRun(), [shown, all] = useState(false);
  const problems = Object.entries(status.problems), g = status.hardware.gpus[0];
  const spoken = new Set(avatars?.flatMap((a) => a.languages) ?? []), missing = Object.entries(status.languages).filter(([c, l]) => spoken.has(c) && (!l.hear || !l.speak.length)); // only languages that an avatar uses
  return <>
    <header><div><h1>{status.answering.ready && !missing.length ? "Ready for visitors" : "Almost there"}</h1><p class="lead">{status.busy ? `${status.busy.replace(/…$/, "")}…` : status.answering.ready ? `Answers come from ${status.answering.model}${status.answering.local ? ", on this PC" : ", over the internet"}.` : "The avatar can greet visitors, but it needs an answering model."}</p></div>
      {!status.answering.ready && <a class="btn main" href="#/engines"><Icon name="down" />Set up answers</a>}</header>
    {problems.map(([k, p]) => <div class="alert bad" key={k}><Icon name="warn" /><div><b>{k.startsWith("mic ") ? "Microphone" : { answering: "Answers", speech: "Speech", echo: "Echo", storage: "Folders", care: "A visitor may need help" }[k] ?? k}</b><p>{p.message}</p></div><Button kind="quiet" onClick={() => run(async () => { await api.post("/api/problems/clear"); await refresh(); })}>Dismiss</Button></div>)}
    <div class="cols two"><div class="stack">
      <Card title="Displays" extra={<a class="btn" href="#/displays">Manage</a>}>
        <div class="list">{(stages ?? []).slice(0, shown ? 99 : 4).map((s) => { const live = status.displays.find((d) => d.stage === s.id), a = avatars?.find((x) => x.id === s.avatar); return <div key={s.id}><div class="grow"><b>{s.name}</b><br /><small>{a?.name ?? "No avatar"}{live ? `, ${live.state}` : ""}</small></div>{live && <Tag tone="good">connected</Tag>}<Button icon="play" kind={live ? "" : "main"} onClick={() => open(s)}>Open</Button></div>; })}</div>
        {(stages?.length ?? 0) > 4 && !shown && <Button kind="quiet" onClick={() => all(true)}>Show all</Button>}
      </Card>
      <Examples />
      <Card title="This PC"><div class="stats"><div class="stat"><b>{g ? `${g.used_gb} / ${g.vram_gb} GB` : "none"}</b><small>{g ? `Graphics memory in use, ${g.name}` : "Graphics card. Answers will be slow without one."}</small></div><div class="stat"><b>{(status.hardware.ram_gb - status.hardware.ram_free_gb).toFixed(0)} / {status.hardware.ram_gb.toFixed(0)} GB</b><small>Memory in use</small></div><div class="stat"><b>{status.hardware.cores} cores</b><small>{status.hardware.cpu}</small></div></div></Card>
    </div><div class="stack">
      <Card title="Languages" extra={<a class="btn" href="#/engines">Engines</a>}>
        <div class="list">{Object.entries(status.languages).map(([c, l]) => <div key={c}><div class="grow"><b>{l.native}</b> <span class="dim">{l.native !== l.name ? l.name : ""}</span></div><Tag tone={l.hear ? "good" : "bad"}>{l.hear ? "hears" : "cannot hear"}</Tag><Tag tone={l.speak.length ? "good" : "bad"}>{l.speak.length ? "speaks" : "no voice"}</Tag><Tag tone={l.clone ? "good" : ""}>{l.clone ? "clones voices" : "no cloning"}</Tag></div>)}</div>
        {missing.length > 0 && <p class="small">Download the missing parts for {missing.map(([c]) => LANG[c]).join(" and ")} under Engines.</p>}
      </Card>
      <Card title="Next steps"><div class="list">
        <a href="#/knowledge" class="step"><Icon name="book" /><span class="grow">Add your own PDFs, so that answers fit your museum</span></a><a href="#/avatars" class="step"><Icon name="avatar" /><span class="grow">Give the avatar its look, voice and character</span></a>
        <a href="#/voices" class="step"><Icon name="voice" /><span class="grow">Clone a voice, with the speaker's permission</span></a><a href="#/questions" class="step"><Icon name="chat" /><span class="grow">Read what visitors asked, and fill the gaps</span></a><a href="#/publish" class="step"><Icon name="up" /><span class="grow">Put it on a kiosk with the small OpenAvatar Runner</span></a></div></Card>
    </div></div></>;
}
interface Example { id: string; title: string; about: string; picture: string; languages: string[]; next: [string, string, string][]; avatar: string | null }
function Examples() {
  const [list, load] = useLoad(() => api.get<Example[]>("/api/examples"), []), [busy, run] = useRun(), [making, setMaking] = useState("");
  const add = (x: Example) => { setMaking(x.id); void run(async () => { const r = await api.post<{ avatar: string }>(`/api/examples/${x.id}`); await load(); location.hash = `#/avatars/${r.avatar}`; }, `${x.title} was added, with a display and notes. Change anything you like.`); };
  return <Card title="Ready-made examples"><div class="list examples">{list?.map((x) => <div key={x.id}><img src={x.picture} alt="" /><div class="grow"><b>{x.title}</b><p class="dim small">{x.about}</p>
    {x.avatar ? <ul>{x.next.map(([t, how, to]) => <li key={t}><a href={to === "avatar" ? `#/avatars/${x.avatar}` : to}>{t}</a><small>{how}</small></li>)}</ul> : <div><Button kind="main" icon="plus" busy={busy && making === x.id} onClick={() => add(x)}>Add</Button></div>}</div></div>)}</div></Card>;
}
export function open(s: Stage): void {
  const url = stageUrl(s);
  if (desktop) void desktop.openStage(url, null, false); else window.open(url, `stage-${s.id}`);
}
