import { useEffect, useState } from "preact/hooks";
import { api, desktop, stageUrl, type Avatar, type Stage } from "../common/api";
import { Conversation, KindOfDisplay, layoutName, OnTheScreen, Picture } from "../common/display-form";
import { Button, Card, Empty, Field, Icon, Select, Sure, Tag, Text, Toggle, copyText, useLoad, useNote, useRun } from "../common/ui";
import { open } from "./home";
import type { PageProps } from "./main";

export function Displays({ path, status }: PageProps) {
  const [list, load] = useLoad(() => api.get<Stage[]>("/api/stages"), [path.join()]), [avatars] = useLoad(() => api.get<Avatar[]>("/api/avatars"), []), [busy, run] = useRun();
  if (path[0]) { const s = list?.find((x) => x.id === path[0]); return s ? <Editor key={s.id} first={s} avatars={avatars ?? []} reload={load} live={status.displays.some((d) => d.stage === s.id)} /> : list ? <Empty icon="screen" title="This display no longer exists"><a class="btn" href="#/displays">Back</a></Empty> : null; }
  return <><header><div><h1>Displays</h1><p class="lead">Every screen, hologram or headset has its own settings and its own link.</p></div><Button kind="main" icon="plus" busy={busy} onClick={() => run(async () => { const s = await api.post<Stage>("/api/stages", { name: "New display" }); location.hash = `#/displays/${s.id}`; })}>New display</Button></header>
    <div class="list">{list?.map((s) => <div key={s.id}><Icon name="screen" size={20} /><a class="grow step-link" href={`#/displays/${s.id}`}><b>{s.name}</b><br /><small>{layoutName(s.layout)}, {avatars?.find((a) => a.id === s.avatar)?.name ?? "no avatar"}</small></a>{status.displays.some((d) => d.stage === s.id) && <Tag tone="good">connected</Tag>}{status.figures.includes(s.id) && <Tag tone="info">figure follows</Tag>}<Button icon="play" onClick={() => open(s)}>Open</Button><a class="btn" href={`#/displays/${s.id}`}><Icon name="gear" />Settings</a></div>)}</div></>;
}

function Editor({ first, avatars, reload, live }: { first: Stage; avatars: Avatar[]; reload: () => Promise<void>; live: boolean }) {
  const [s, set] = useState(first), [saved, setSaved] = useState(JSON.stringify(first)), [busy, run] = useRun(), [del, setDel] = useState(false), up = (p: Partial<Stage>) => set((x) => ({ ...x, ...p })), dirty = JSON.stringify(s) !== saved;
  const save = async () => { const r = await api.put<Stage>(`/api/stages/${s.id}`, s); set(r); setSaved(JSON.stringify(r)); await reload(); };
  return <><header><div><a href="#/displays" class="small">Displays</a><h1>{s.name}</h1></div>{live && <Tag tone="good">connected</Tag>}{dirty && <Tag tone="warn">not saved</Tag>}<Button icon="play" onClick={async () => { if (!dirty || (await run(save))) open(s); }}>Open</Button><Button kind="danger" icon="trash" aria-label="Delete display" onClick={() => setDel(true)} /><Button kind="main" icon="check" busy={busy} disabled={!dirty} onClick={() => void run(save, "Saved. The display shows it at once.")}>Save</Button></header>
    <div class="cols two"><div style={{ display: "grid", gap: "20px" }}>
      <Card><div class="form"><Field label="Name"><Text value={s.name} set={(name) => up({ name })} /></Field><Field label="Avatar"><Select value={s.avatar} set={(avatar) => up({ avatar })} options={avatars.map((a) => [a.id, a.name])} /></Field><KindOfDisplay s={s} up={up} /></div></Card>
      <Picture s={s} up={up} /><OnTheScreen s={s} up={up} who={avatars.find((a) => a.id === s.avatar)?.portrays.name} />
    </div><div style={{ display: "grid", gap: "20px" }}>
      <Conversation s={s} up={up} />
      <Links s={s} dirty={dirty} replaced={(x) => { set(x); setSaved(JSON.stringify(x)); }} />{desktop && <Kiosk s={s} />}</div></div>
    {del && <Sure title={`Delete “${s.name}”?`} text="Its link stops working. The avatar stays." action="Delete display" close={() => setDel(false)} run={async () => { await api.del(`/api/stages/${s.id}`); location.hash = "#/displays"; await reload(); }} />}</>;
}

interface Net { network: { lan: boolean }; addresses: string[]; ports: { http: number; https: number } }
function Links({ s, replaced }: { s: Stage; dirty: boolean; replaced: (s: Stage) => void }) {
  const [net] = useLoad(() => api.get<Net>("/api/settings"), []), note = useNote(), [busy, run] = useRun(), [ip, setIp] = useState(""), addr = ip || net?.addresses[0], far = net?.network.lan && addr ? stageUrl(s, `https://${addr}:${net.ports.https}`) : "";
  const copy = (t: string) => void copyText(t).then(() => note("Copied."));
  return <Card title="Links"><div class="row"><div class="grow"><b>On this PC</b><br /><small class="mono">{stageUrl(s).replace(s.token, "…")}</small></div><Button icon="copy" onClick={() => copy(stageUrl(s))}>Copy</Button></div>
    {far ? <div class="row" style={{ alignItems: "flex-start" }}><img class="qr" alt="QR code for this display" src={`/api/qr?text=${encodeURIComponent(far)}`} /><div class="grow" style={{ display: "grid", gap: "8px" }}><b>Quest, tablets and other PCs</b>{net!.addresses.length > 1 && <Select value={addr!} set={setIp} options={net!.addresses.map((a) => [a, a])} aria-label="Network address" />}<small>Scan the code on the same Wi-Fi. The browser warns once, because the certificate was made on this PC: choose Advanced, then Continue.</small><div><Button icon="copy" onClick={() => copy(far)}>Copy</Button></div></div></div>
      : <div class="alert info"><Icon name="link" /><div><b>Quest, tablets and other PCs</b><p>Allow access from your network first.</p></div><a class="btn" href="#/settings/network">Network settings</a></div>}
    <details><summary>Motion sensor or push button</summary><p class="small" style={{ margin: "8px 0" }}>An ESP32 or any other controller can greet visitors as they arrive. Send this request; Space on a keyboard or foot pedal works as the talk button.</p><pre class="log">{`curl -k -X POST -H "X-Stage-Token: ${s.token}" ${far ? far.split("/stage/")[0] : location.origin}/api/stage/${s.id}/wake`}</pre></details>
    <div class="row"><Button busy={busy} icon="link" onClick={() => run(async () => replaced(await api.post<Stage>(`/api/stages/${s.id}/token`)), "Old links no longer work.")}>Replace links</Button><small class="grow">If a link got into the wrong hands</small></div></Card>;
}

function Kiosk({ s }: { s: Stage }) {
  const [screens, setScreens] = useState<{ id: number; label: string; primary: boolean }[]>([]), [cfg, setCfg] = useState<{ autostart: boolean; stages: { url: string; screen: number | null }[] } | null>(null), [screen, setScreen] = useState(""), [, run] = useRun(), path = `/stage/${s.id}`, mine = cfg?.stages.find((x) => x.url.includes(path));
  useEffect(() => { void desktop!.screens().then(setScreens); void desktop!.startup().then((c) => { setCfg(c); const m = c.stages.find((x) => x.url.includes(path)); if (m?.screen != null) setScreen(String(m.screen)); }); }, []);
  const store = (c: NonNullable<typeof cfg>) => run(async () => { await desktop!.setStartup(c); setCfg(c); }, "Saved."), id = screen ? +screen : null;
  if (!cfg) return null;
  return <Card title="Kiosk"><Field label="Monitor"><Select value={screen} set={(v) => { setScreen(v); if (mine) void store({ ...cfg, stages: cfg.stages.map((x) => (x === mine ? { ...x, screen: v ? +v : null } : x)) }); }} options={[["", "Main monitor"], ...screens.map((x) => [String(x.id), x.label] as [string, string])]} /></Field>
    <Toggle label="Open this display when the app starts" on={!!mine} set={(on) => void store({ ...cfg, stages: on ? [...cfg.stages, { url: `${path}#t=${s.token}`, screen: id }] : cfg.stages.filter((x) => x !== mine) })} /><Toggle label="Start the app when the PC starts" on={cfg.autostart} set={(autostart) => void store({ ...cfg, autostart })} />
    <div class="row"><Button icon="screen" onClick={() => void desktop!.openStage(stageUrl(s), id, true)}>Open in kiosk mode</Button><small class="grow">Fills the monitor. Leave it with Ctrl+Shift+Q.</small></div><p class="small">For a gallery, use the smaller <a href="#/publish">OpenAvatar Runner</a>. It has no editing tools, and visitors cannot leave it.</p></Card>;
}
