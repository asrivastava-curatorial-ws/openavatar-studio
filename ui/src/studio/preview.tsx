/** The avatar as visitors will see it, live inside the Studio. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api, LANG, type Avatar } from "../common/api";
import { unpack, type StageSettings } from "../common/protocol";
import { Button, Select, Text, useRun } from "../common/ui";
import { Speaker } from "../stage/audio";
import { Show } from "../stage/show";

const SET = { layout: "screen", flip: false, rotate: 0, scale: 1, offset: [0, 0], gap: 0, accent: "#58a6ff" } as unknown as StageSettings;
const GESTURES: [string, string][] = [["namaste", "Namaste"], ["wave", "Wave"], ["index", "Point up"], ["side", "Show"], ["shrug", "Shrug"], ["thumbs", "Thumbs up"], ["nod", "Nod"], ["face:happy", "Smile"]];

export function Preview({ a }: { a: Avatar }) {
  const node = useRef<HTMLDivElement>(null), it = useRef<{ show: Show; speaker: Speaker } | null>(null), [msg, setMsg] = useState("Loading"), [lang, setLang] = useState(a.default_language), [text, setText] = useState(""), [busy, run] = useRun(), [info, setInfo] = useState("");
  const look = JSON.stringify(a.look);
  useEffect(() => { const speaker = new Speaker(), show = new Show(node.current!, SET, speaker); speaker.onCue = (c) => show.avatar?.cue(c.do); speaker.onStart = () => show.setState("speaking"); speaker.onEnd = () => { if (!speaker.talking) show.setState("idle"); }; it.current = { show, speaker }; return () => { speaker.stop(0); show.dispose(); void speaker.ctx.close(); it.current = null; }; }, []);
  useEffect(() => { const t = setTimeout(() => { setMsg("Loading"); it.current?.show.load(a.look, a.energy).then(() => { setMsg(""); (window as unknown as { ok: boolean }).ok = true; }, (e) => setMsg(e instanceof Error ? e.message : String(e))); }, 250); return () => clearTimeout(t); }, [look]);
  useEffect(() => { if (!a.languages.includes(lang)) setLang(a.languages[0]); }, [a.languages.join()]);
  async function speak() {
    const { speaker } = it.current!; await speaker.unlock(); speaker.stop(60);
    const own = a.greetings[lang]?.trim();
    const { head, pcm } = unpack(await api.bytes("/api/speak", { text: text || own, lang, voice: a.voice[lang], speed: a.voice.speed, gender: a.look.gender, name: a.name, names: a.names, pronounce: a.voice.pronounce, energy: a.energy }));
    speaker.play(head, pcm); setInfo(head.made_ms ? `Voice made in ${(head.made_ms / 1000).toFixed(1)} s for ${(head.ms / 1000).toFixed(1)} s of speech` : "Played from memory");
  }
  const bg = a.look.background, style = bg.startsWith("asset:") ? { backgroundImage: `url(/api/assets/${bg.slice(6)})` } : bg === "plain" ? { background: a.look.tint } : bg === "black" ? { background: "#000" } : { background: `radial-gradient(120% 90% at 50% 34%, color-mix(in oklab, ${a.look.tint} 62%, #6b83a6) 0%, ${a.look.tint} 62%)` };
  return <div class="preview"><div class="view" style={style}><div ref={node} style={{ position: "absolute", inset: 0 }} />{msg && <div class="msg">{msg}</div>}</div>
    <div class="row"><div style={{ width: "120px" }}><Select value={lang} set={setLang} options={a.languages.map((l) => [l, LANG[l]])} aria-label="Language" /></div><div class="grow"><Text value={text} set={setText} placeholder="Greeting, or type a sentence" aria-label="Sentence to speak" maxLength={300} /></div><Button kind="main" icon="play" busy={busy} onClick={() => void run(speak)}>Speak</Button></div>
    <div class="row">{GESTURES.filter(([g]) => a.look.kind !== "photo" || g === "nod" || g.startsWith("face:")).map(([g, t]) => <Button key={g} kind="quiet" onClick={() => it.current?.show.avatar?.cue(g)}>{t}</Button>)}</div>{info && <small>{info}</small>}</div>;
}
