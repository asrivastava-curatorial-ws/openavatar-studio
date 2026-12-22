/** What still has to be done before visitors come, in the order in which it is done. */
import type { ComponentChildren } from "preact";
import { api, gb, when } from "../common/api";
import { Button, Card, Icon, useRun } from "../common/ui";
import { nameOf, type Props } from "./about";

type Tone = "good" | "bad" | "warn" | "";
function Check({ tone, title, text, children }: { tone: Tone; title: string; text: ComponentChildren; children?: ComponentChildren }) {
  return <div><span class={`dot ${tone}`}><Icon name={tone === "good" ? "check" : tone ? "warn" : "more"} size={14} /></span><div><b>{title}</b><p>{text}</p></div><div class="row">{children}</div></div>;
}

export function Overview(p: Props) {
  const { about: a, status: s, displays, reload, change } = p, [busy, run] = useRun(), ans = s.answering, size = a.missing.reduce((n, m) => n + m.bytes, 0), loading = a.missing.some((m) => !m.carried), problems = Object.entries(s.problems);
  const deaf = displays.filter((d) => s.problems[`mic ${d.id}`]), used = a.screens.length, thin = !a.project && a.links.length > 0;
  const ok = (a.project ? !a.missing.length && ans.ready : thin) && used > 0;
  return <><header><div><h1>{a.asleep ? "Closed until the next opening" : ok ? "Ready for visitors" : a.project || thin ? "Almost ready" : "Welcome"}</h1><p class="lead">{a.asleep ? "The displays are dark and the microphones are off." : s.busy ? `${s.busy.replace(/…$/, "")}…` : a.project || thin ? `${displays.some((d) => d.open) ? "The displays are open." : "Press Start to hand the screen over to visitors."} F10, or a finger held in the top left corner, brings you back here.` : "This Runner plays projects that were made in OpenAvatar Studio."}</p></div>{a.asleep && <Button icon="play" busy={busy} onClick={() => void run(async () => { await api.post("/api/runner/wake"); await reload(); }, "Awake for one hour.")}>Wake for an hour</Button>}</header>
    {problems.filter(([k]) => k !== "answering" || ans.ready).map(([k, x]) => <div class="alert bad" key={k}><Icon name="warn" /><div><b>{k.startsWith("mic ") ? "Microphone" : { answering: "Answers", speech: "Speech", echo: "Echo", storage: "Folders", care: "A visitor may need help" }[k] ?? k}</b><p>{x.message}</p></div><Button kind="quiet" onClick={() => void run(async () => { await api.post("/api/problems/clear"); await reload(); })}>Dismiss</Button></div>)}
    <Card><div class="checks">
      <Check tone={a.project || thin ? "good" : "bad"} title="Project" text={a.project ? `${a.project.name}, version ${a.project.version}, saved ${when(a.project.made)}` : thin ? `Shows ${a.links.map((l) => `“${l.name}”`).join(" and ")} from ${a.links[0].from}` : "Open a project file, or let the Studio send one."}><a class={`btn ${a.project || thin ? "" : "main"}`} href="#/project">{a.project ? "Change" : "Open a project"}</a></Check>
      {a.project && <><Check tone={a.missing.length ? "bad" : "good"} title="Models" text={a.missing.length ? `Missing: ${a.missing.map((m) => m.title).join("; ")}${loading ? ` (${gb(size)})` : ""}` : "Everything this project needs is here."}>{a.missing.length > 0 && <a class="btn main" href="#/answers/get">Get them</a>}</Check>
        <Check tone={ans.ready ? (s.problems.answering ? "warn" : "good") : "warn"} title="Answers" text={ans.ready ? s.problems.answering?.message ?? `${ans.model}, ${ans.local ? "on this PC or in your network" : "over the internet"}` : "No answering model yet. Prepared answers work without one; for everything else the avatar has to apologise."}><a class="btn" href="#/answers">{ans.ready ? "Check" : "Set up"}</a></Check></>}
      <Check tone={used ? "good" : "bad"} title="Displays" text={used ? a.screens.map((u) => `${nameOf(p, u)}${u.area === "all" ? " on all monitors" : u.monitor ? ` on ${u.monitor.label || "a monitor"}` : ""}`).join("; ") : "Choose which monitor shows what."}><a class={`btn ${used || !(a.project || thin) ? "" : "main"}`} href="#/displays">{used ? "Change" : "Choose"}</a></Check>
      {a.project && <Check tone={deaf.length ? "bad" : displays.some((d) => d.open) ? "good" : ""} title="Microphone and speaker" text={deaf.length ? "A display cannot hear. See above." : displays.some((d) => d.open) ? "The open displays can hear." : "Tried as soon as a display is open."}><a class="btn" href="#/sound">Choose and test</a></Check>}
      <Check tone={a.has_pin ? "good" : "warn"} title="PIN" text={a.has_pin ? "This page is locked." : "Anyone at this PC can open this page."}><a class="btn" href="#/pc">{a.has_pin ? "Change" : "Set a PIN"}</a></Check>
      <Check tone={a.autostart ? "good" : "warn"} title="After switching on" text={a.autostart ? "The Runner starts by itself, straight into the displays." : "Somebody has to start the Runner by hand."}>{!a.autostart && <Button onClick={() => void change({ autostart: true }, "The Runner will start with this PC.")}>Start with the PC</Button>}</Check>
    </div></Card></>;
}
