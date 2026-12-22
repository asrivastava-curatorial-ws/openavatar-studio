/** A display: the avatar, its captions, and the few buttons a visitor needs. */
import { render } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import "../common/theme.css";
import "./stage.css";
import type { LanguageInfo, Metrics, Source, StageConfig, State } from "../common/protocol";
import { Speaker } from "./audio";
import { Link } from "./link";
import { Mic } from "./mic";
import { Show } from "./show";

const id = decodeURIComponent(location.pathname.split("/").filter(Boolean)[1] ?? "");
const token = new URLSearchParams(location.hash.slice(1)).get("t") ?? "";
const query = new URLSearchParams(location.search);
const debug = query.has("debug");

function Stage() {
  const [cfg, setCfg] = useState<StageConfig | null>(null);
  const [state, setState] = useState<State>("idle");
  const [lang, setLang] = useState("en");
  const [question, setQuestion] = useState("");
  const [partial, setPartial] = useState("");
  const [answer, setAnswer] = useState<{ id: number; text: string; on: boolean }[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [page, setPage] = useState<string | null>(null);
  const [awake, setAwake] = useState(false); // sound is allowed and the microphone is on
  const [problem, setProblem] = useState("");
  const [online, setOnline] = useState(true);
  const [metrics, setMetrics] = useState<Metrics>({});
  const [xr, setXr] = useState<{ vr: boolean; ar: boolean }>({ vr: false, ar: false });
  const [inXr, setInXr] = useState(false);
  const [held, setHeld] = useState(false);
  const [mute, setMute] = useState(false); // no usable microphone: visitors can type instead
  const node = useRef<HTMLDivElement>(null), meter = useRef<HTMLDivElement>(null), dbg = useRef<HTMLPreElement>(null);
  const it = useRef<{ link: Link; mic: Mic; speaker: Speaker; show: Show | null; lang: string; state: State; cfg: StageConfig | null; turn: string; q: string; a: string; wanted: boolean; deaf: string }>(null!), fade = useRef(0);

  useEffect(() => {
    const link = new Link(id, token), speaker = new Speaker(), mic = new Mic((b) => link.sound(b), query.get("mic") ?? "", () => deaf("lost", "The microphone was disconnected."));
    const me = (it.current = { link, mic, speaker, show: null as Show | null, lang: "en", state: "idle" as State, cfg: null as StageConfig | null, turn: "", q: "", a: "", wanted: false, deaf: "" });
    speaker.onCue = (c) => me.show?.avatar?.cue(c.do);
    speaker.onStart = (h) => { link.send({ type: "played", id: h.id, state: "start" }); if (!h.filler) { setAnswer((a) => a.map((x) => (x.id === h.id ? { ...x, on: true } : x))); me.a = (me.a + " " + h.text).trim().slice(-420); } };
    speaker.onEnd = (h) => link.send({ type: "played", id: h.id, state: "end" });
    link.onStatus = setOnline;
    link.onSpeech = (h, pcm) => { if (h.turn !== me.turn) { me.turn = h.turn; me.a = ""; setAnswer([]); setSources([]); setPage(null); } speaker.play(h, pcm); if (!h.filler && h.text) setAnswer((a) => [...a, { id: h.id, text: h.text, on: false }]); };
    link.onMessage = (m) => {
      switch (m.type) {
        case "ready": void begin(m); break;
        case "state": me.state = m.state; setState(m.state); me.show?.setState(m.state); if (m.state === "hearing") { setPartial(""); setSources([]); setPage(null); } break;
        case "partial": setPartial(m.text); me.q = m.text; break;
        case "final": me.turn = m.turn; me.q = m.text; me.a = ""; setQuestion(m.text); setPartial(""); setAnswer([]); setSources([]); setPage(null); break;
        case "sources": if (me.cfg?.stage.sources && m.turn === me.turn) { setSources(m.items); void showPage(m.items[0]); } break;
        case "stop": speaker.stop(m.fade); break;
        case "duck": speaker.duck(m.on); break;
        case "lang": me.lang = m.lang; setLang(m.lang); setQuestion(""); setAnswer([]); setSources([]); setPage(null); break;
        case "reset": setQuestion(""); setPartial(""); setAnswer([]); setSources([]); setPage(null); me.q = me.a = ""; if (me.cfg?.stage.listen === "tap") me.mic.open = false; break;
        case "wake": void wake().then((ok) => { if (ok && me.cfg?.stage.listen === "tap") listen(true); }); break; // a sensor counts as a tap
        case "reload": location.reload(); break;
        case "metrics": setMetrics(m); break;
        case "error": setProblem(m.message); if (m.code === "maintenance") setTimeout(() => setProblem(""), 20000); break;
      }
    };
    async function showPage(s: Source) {
      if (!/pdf$/i.test(s.title) && !s.document) return;
      try { const r = await fetch(`/api/stage/${encodeURIComponent(id)}/page/${s.document}/${s.page}?h=${encodeURIComponent(s.heading ?? "")}`, { headers: { "x-stage-token": token } }); if (r.ok) setPage(URL.createObjectURL(await r.blob())); } catch { /* the text of the source is enough */ }
    }
    async function begin(c: StageConfig) {
      if (me.deaf) link.send({ type: "mic", why: me.deaf }); // the engine has started again
      const fresh = !me.cfg; me.cfg = c; me.lang = c.language; setLang(c.language); setCfg(c); setProblem("");
      document.documentElement.style.setProperty("--accent", c.stage.accent);
      if (fresh) {
        me.show = new Show(node.current!, c.stage, speaker);
        me.show.onFrame = () => { if (meter.current) meter.current.style.transform = `scaleY(${0.08 + Math.min(1, mic.level * 2.2) * 0.92})`; if (me.show!.renderer.xr.isPresenting) me.show!.caption(me.q, me.a, hint(me.cfg!, me.lang, me.state)); if (dbg.current) dbg.current.textContent = `${me.show!.fps.toFixed(0)} fps`; };
        try { await me.show.load(c.avatar.look, c.avatar.energy); } catch (e) { setProblem(e instanceof Error ? e.message : String(e)); }
        (window as unknown as { ok: boolean }).ok = true;
        if (navigator.xr) { const ask = (k: XRSessionMode) => navigator.xr!.isSessionSupported(k).catch(() => false); const [vr, ar] = await Promise.all([ask("immersive-vr"), ask("immersive-ar")]); setXr({ vr, ar }); }
        if (await speaker.unlock()) void wake(); // a kiosk is allowed to start with sound
      } else if (mic.open) link.send({ type: "listen", on: true }); // after a lost connection
    }
    // a microphone that was unplugged, or was not ready yet when the PC started, is used as soon as it is there
    const again = () => { if (me.cfg && me.wanted && !mic.ready) void wake(); };
    navigator.mediaDevices?.addEventListener?.("devicechange", again);
    link.open();
    if (debug) (window as unknown as { stage: unknown }).stage = me;
    return () => { navigator.mediaDevices?.removeEventListener?.("devicechange", again); link.close(); mic.stop(); me.show?.dispose(); };
  }, []);

  /** Meant for the staff: it leaves the avatar's face after a while, and the Studio goes on showing it. */
  function deaf(why: string, text: string) {
    const me = it.current; me.deaf = why; me.link.send({ type: "mic", why });
    setProblem(text); setMute(true); clearTimeout(fade.current); fade.current = window.setTimeout(() => setProblem((p) => (p === text ? "" : p)), 12000);
  }

  async function wake(): Promise<boolean> {
    const me = it.current; me.wanted = true;
    await me.speaker.unlock();
    try { await me.mic.start(); } catch (e) { deaf(...micProblem(e)); setAwake(me.speaker.running); return false; }
    if (me.deaf) { me.deaf = ""; me.link.send({ type: "mic", why: "" }); }
    setAwake(true); setMute(false); setProblem("");
    if ((me.cfg?.stage.listen ?? "open") === "open") listen(true);
    return true;
  }
  function listen(on: boolean) { const me = it.current; me.mic.open = on; me.link.send({ type: "listen", on }); }

  async function tap() {
    const me = it.current;
    if (!awake || !me.mic.ready) { if (await wake()) { listen(true); me.link.send({ type: "greet" }); } return; }
    if (me.state === "speaking" || me.state === "thinking") me.link.send({ type: "interrupt" });
    else if (me.state === "idle") { listen(true); me.link.send({ type: "greet" }); }
  }
  function hold(on: boolean) {
    const me = it.current;
    if (!awake) { if (on) void wake(); return; }
    if (on && (me.state === "speaking" || me.state === "thinking")) me.link.send({ type: "interrupt" });
    setHeld(on); listen(on);
  }
  // space bar: the big button for keyboards, foot pedals and arcade buttons wired as keyboards
  useEffect(() => {
    const typing = (e: KeyboardEvent) => e.target instanceof HTMLInputElement;
    const down = (e: KeyboardEvent) => { if (e.code !== "Space" || e.repeat || typing(e)) return; e.preventDefault(); if (cfg?.stage.listen === "hold") hold(true); else void tap(); };
    const up = (e: KeyboardEvent) => { if (e.code === "Space" && !typing(e) && cfg?.stage.listen === "hold") hold(false); };
    addEventListener("keydown", down); addEventListener("keyup", up);
    return () => { removeEventListener("keydown", down); removeEventListener("keyup", up); };
  });

  async function headset(mode: "immersive-vr" | "immersive-ar") {
    const me = it.current; await wake();
    const isHold = me.cfg?.stage.listen === "hold";
    try { await me.show!.enterHeadset(mode, (down) => { if (isHold) hold(down); else if (down) void tap(); }, () => setInXr(false)); setInXr(true); } catch (e) { setProblem(`The headset view could not start: ${(e as Error).message}`); }
  }

  const s = cfg?.stage, now = cfg?.languages.find((l) => l.code === lang), layout = s?.layout ?? "screen";
  const plain = layout !== "screen" && layout !== "transparent"; // hologram displays show the avatar alone
  const showQ = s && !plain && (s.captions === "both" || s.captions === "question"), showA = s && !plain && (s.captions === "both" || s.captions === "answer");
  const said = answer.filter((a) => a.on).slice(-3);
  const turned = s && s.rotate % 180 !== 0 && layout !== "pyramid" && layout !== "sides";
  const frame = s && layout !== "pyramid" && layout !== "sides" ? `rotate(${s.rotate}deg)` : "";

  return (
    <div class={`stage ${layout} ${state} bg-${layout === "screen" ? background(cfg) : "black"} ${turned ? "turned" : ""}`} style={{ "--tint": cfg?.avatar.look.tint, "--turn": frame || "none", ...picture(cfg, layout) }}>
      <div class="canvas" ref={node} style={{ transform: s?.flip ? "scaleX(-1)" : "" }} onClick={() => s?.listen !== "hold" && void tap()} />
      {!cfg && !problem && <div class="wait"><i /><span>Getting ready</span></div>}
      {cfg && !plain && (
        <>
          <header>
            {s!.ai_label && <span class="ai" title="This voice and face are made by a computer." lang={lang}>{now?.phrases.label ?? "AI guide"}</span>}
            <span class="grow" />
            {s!.language_buttons && cfg.languages.length > 1 && <nav aria-label="Language">{cfg.languages.map((l) => <button key={l.code} lang={l.code} class={l.code === lang ? "on" : ""} aria-pressed={l.code === lang} onClick={() => { it.current.link.send({ type: "lang", lang: l.code }); if (!awake) void wake(); }}>{l.native}</button>)}</nav>}
          </header>
          {sources.length > 0 && <aside class={page ? "with-page" : ""}>{page && <img src={page} alt="" />}<p><b>{sources[0].title}</b><br />{word(lang, "page")} {sources[0].page}{sources[0].heading ? `, ${sources[0].heading}` : ""}</p></aside>}
          <footer>
            {showQ && (partial || question) && <p class={`q ${partial ? "live" : ""}`} lang={lang} aria-live="polite">{partial || question}</p>}
            {showA && said.length > 0 && <p class="a" lang={lang}>{said.map((a) => a.text).join(" ")}</p>}
            {(state === "idle" || state === "listening") && !partial && said.length === 0 && (now?.quick.length ?? 0) > 0 && <div class="quick" lang={lang}>{now!.quick.map((x) => <button key={x} onClick={() => { void it.current.speaker.unlock(); it.current.link.send({ type: "text", text: x }); if (!awake) void wake(); }}>{x}</button>)}</div>}
            <div class="bar">
              {(s!.type_box || mute) && <TypeBox lang={lang} send={(t) => { void it.current.speaker.unlock(); it.current.link.send({ type: "text", text: t }); }} />}
              {s!.listen === "hold"
                ? <button class={`talk ${held ? "held" : ""}`} onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture?.(e.pointerId); hold(true); }} onPointerUp={() => hold(false)} onPointerCancel={() => hold(false)}><Dot refMeter={meter} state={state} />{held ? now?.phrases.listening : word(lang, "hold")}</button>
                : <button class="talk" disabled={state === "resting"} onClick={() => void tap()}><Dot refMeter={meter} state={awake ? state : "idle"} />{state === "resting" ? now?.phrases.resting : !awake || mute || (s!.listen === "tap" && state === "idle") ? word(lang, "start") : hint(cfg, lang, state)}</button>}
            </div>
          </footer>
        </>
      )}
      {plain && cfg && !awake && <button class="talk corner" onClick={() => void tap()}>{word(lang, "start")}</button>}
      {cfg && (xr.vr || xr.ar) && !inXr && <div class="xr">{xr.vr && <button onClick={() => void headset("immersive-vr")}>Enter VR</button>}{xr.ar && <button onClick={() => void headset("immersive-ar")}>Show in this room</button>}</div>}
      {(problem || !online) && <div class="problem" role="alert">{problem || "Connecting to the engine"}</div>}
      {debug && <div class="debug"><pre ref={dbg} /><pre>{Object.entries(metrics).filter(([k]) => k !== "type" && k !== "turn").map(([k, v]) => `${k.padEnd(10)} ${v}`).join("\n")}</pre></div>}
    </div>
  );
}

function Dot({ refMeter, state }: { refMeter: { current: HTMLDivElement | null }; state: State }) { return <span class={`dot ${state}`} aria-hidden="true"><div ref={refMeter} /></span>; }

function TypeBox({ send, lang }: { send: (t: string) => void; lang: string }) {
  const [t, set] = useState("");
  return <form onSubmit={(e) => { e.preventDefault(); if (t.trim()) send(t); set(""); }}><input value={t} lang={lang} maxLength={400} placeholder={word(lang, "type")} aria-label={word(lang, "type")} onInput={(e) => set((e.target as HTMLInputElement).value)} /></form>;
}

const WORDS: Record<string, Record<string, string>> = {
  en: { start: "Tap to talk", hold: "Hold to talk", type: "Or type a question", page: "page", stop: "Tap to stop", ask: "Ask me something" },
  hi: { start: "बात करने के लिए छुएँ", hold: "बोलते समय दबाए रखें", type: "या सवाल लिखें", page: "पृष्ठ", stop: "रोकने के लिए छुएँ", ask: "मुझसे कुछ पूछिए" },
  as: { start: "কথা পাতিবলৈ স্পৰ্শ কৰক", hold: "কওঁতে হেঁচি ধৰি থাকক", type: "বা প্ৰশ্নটো লিখক", page: "পৃষ্ঠা", stop: "ৰখাবলৈ স্পৰ্শ কৰক", ask: "মোক কিবা এটা সোধক" },
  kn: { start: "ಮಾತನಾಡಲು ಸ್ಪರ್ಶಿಸಿ", hold: "ಮಾತನಾಡುವಾಗ ಒತ್ತಿಹಿಡಿಯಿರಿ", type: "ಅಥವಾ ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ", page: "ಪುಟ", stop: "ನಿಲ್ಲಿಸಲು ಸ್ಪರ್ಶಿಸಿ", ask: "ನನ್ನನ್ನು ಏನಾದರೂ ಕೇಳಿ" },
};
const word = (lang: string, key: string) => (WORDS[lang] ?? WORDS.en)[key];
function hint(c: StageConfig, lang: string, s: State): string {
  const p: LanguageInfo["phrases"] = c.languages.find((l) => l.code === lang)?.phrases ?? {};
  return s === "resting" ? p.resting : s === "listening" || s === "hearing" ? p.listening : s === "thinking" ? p.thinking : s === "speaking" ? word(lang, "stop") : word(lang, "ask");
}
function micProblem(e: unknown): [string, string] {
  const n = (e as DOMException)?.name;
  if (n === "NotAllowedError") return ["blocked", "Please allow the microphone for this page, then tap again."];
  if (n === "NotFoundError") return ["missing", "No microphone was found. Connect one, then tap again."];
  if (n === "NotReadableError") return ["busy", "The microphone is used by another program."];
  return ["failed", e instanceof Error ? e.message : "The microphone could not be started."];
}
const background = (c: StageConfig | null) => { const b = c?.avatar.look.background ?? "studio"; return b.startsWith("asset:") ? "picture" : b; };
const picture = (c: StageConfig | null, layout: string) => { const b = c?.avatar.look.background ?? ""; return b.startsWith("asset:") && layout === "screen" ? { backgroundImage: `url(/api/assets/${b.slice(6)})` } : {}; };

document.addEventListener("contextmenu", (e) => { if (!debug) e.preventDefault(); });
render(<Stage />, document.getElementById("app")!);
