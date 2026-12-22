import { useEffect, useRef, useState } from "preact/hooks";
import { api, LANG, type CloneInfo, type Voice } from "../common/api";
import { unpack } from "../common/protocol";
import { Button, Card, Choice, DropZone, Empty, Field, Icon, Select, Sure, Text, Toggle, useLoad, useNote, useRun } from "../common/ui";
import { Speaker } from "../stage/audio";
import { asWav, PartOfRecording, type Part, type Recording } from "./archive";
import type { PageProps } from "./main";

const READ: Record<string, (n: string) => string> = {
  en: (n) => `My name is ${n || "…"}. I allow this museum to make a computer copy of my voice for its visitors. On a quiet morning, the old engine began to turn, and its great wheel threw long shadows across the floor. Children pressed closer to the glass and asked how it could be so strong and yet so gentle.`,
  hi: (n) => `मेरा नाम ${n || "…"} है। मेरी ओर से इस संग्रहालय को मेरी आवाज़ की कंप्यूटर नकल बनाने की अनुमति है। एक शांत सुबह पुराना इंजन धीरे-धीरे घूमने लगा, और उसके बड़े पहिये की परछाईं फ़र्श पर दूर तक फैल गई। बच्चे काँच के पास आकर पूछने लगे कि यह इतना ताकतवर होकर भी इतना शांत कैसे है।`,
  kn: (n) => `ನನ್ನ ಹೆಸರು ${n || "…"}. ನನ್ನ ಧ್ವನಿಯ ಕಂಪ್ಯೂಟರ್ ಪ್ರತಿಯನ್ನು ಮಾಡಲು ಈ ವಸ್ತುಸಂಗ್ರಹಾಲಯಕ್ಕೆ ಅನುಮತಿ ನೀಡುತ್ತೇನೆ. ಒಂದು ಶಾಂತ ಬೆಳಿಗ್ಗೆ ಹಳೆಯ ಯಂತ್ರವು ನಿಧಾನವಾಗಿ ತಿರುಗಲು ಆರಂಭಿಸಿತು, ಅದರ ದೊಡ್ಡ ಚಕ್ರದ ನೆರಳು ನೆಲದ ಮೇಲೆ ಉದ್ದವಾಗಿ ಹರಡಿತು. ಇಷ್ಟು ಶಕ್ತಿಶಾಲಿಯಾದದ್ದು ಇಷ್ಟು ಮೃದುವಾಗಿ ಹೇಗೆ ಚಲಿಸುತ್ತದೆ ಎಂದು ಮಕ್ಕಳು ಕೇಳಿದರು.`,
};
let speaker: Speaker | null = null;
async function hear(body: object): Promise<void> { speaker ??= new Speaker(); await speaker.unlock(); speaker.stop(50); const { head, pcm } = unpack(await api.bytes("/api/speak", body)); speaker.play(head, pcm); }

export function Voices({ status }: PageProps) {
  const [v, load] = useLoad(() => api.get<{ voices: Voice[]; clones: CloneInfo[]; cloning: Record<string, string | null> }>("/api/voices"), [status.busy]), [make, setMake] = useState(false), [del, setDel] = useState<CloneInfo | null>(null), can = v && Object.values(v.cloning).some(Boolean);
  useEffect(() => () => speaker?.stop(50), []);
  return <><header><div><h1>Voices</h1><p class="lead">Ready-made voices, and copies of real ones made with permission.</p></div><Button kind="main" icon="mic" disabled={!can} onClick={() => setMake(true)}>Clone a voice</Button></header>
    {v && !can && <div class="alert info"><Icon name="voice" /><div><b>No cloning engine is installed</b><p>Pocket TTS copies voices in English. ZONOS3-Mini does it in English, Hindi and Kannada.</p></div><a class="btn" href="#/engines">Get one</a></div>}
    {make && <Clone cloning={v!.cloning} close={() => setMake(false)} saved={load} />}
    <Card title="Cloned voices">{v && !v.clones.length ? <Empty icon="mic" title="No cloned voices yet"><p>Ten to twenty seconds of clear speech are enough.</p></Empty> : <div class="list">{v?.clones.map((c) => <div key={c.id}><div class="grow"><b>{c.name}</b><br /><small>{c.quality.seconds} s of {LANG[c.language]}. {c.consent.given_by ? <>Voice of {c.consent.speaker}. Permission from {c.consent.given_by}{c.consent.reference ? ` (${c.consent.reference})` : ""}</> : <>Permission from {c.consent.speaker}</>} on {c.consent.date}{c.consent.purpose ? `, for ${c.consent.purpose}` : ""}</small>{c.quality.problems.map((p) => <p key={p} class="small" style={{ color: "var(--amber)" }}>{p}</p>)}</div>{c.speaks.map((l) => <Play key={l} label={LANG[l]} body={{ voice: c.id, lang: l, name: c.name }} />)}<Button kind="quiet" icon="trash" aria-label={`Delete ${c.name}`} onClick={() => setDel(c)} /></div>)}</div>}</Card>
    <Card title="Ready-made voices">{v && !v.voices.length && <p class="dim">Download voices under <a href="#/engines">Engines</a>.</p>}<div class="list">{v?.voices.map((x) => <div key={x.id}><div class="grow"><b>{x.name}</b> <span class="dim">{x.gender === "F" ? "woman" : x.gender === "M" ? "man" : ""}</span><br /><small>{{ supertonic: "Supertonic 3", kokoro: "Kokoro", zonos: "ZONOS3-Mini", remote: "Your voice server" }[x.engine] ?? "AI4Bharat Indic-TTS"}</small></div>{x.languages.map((l) => <Play key={l} label={LANG[l]} body={{ voice: x.id, lang: l, name: x.name, gender: x.gender }} />)}</div>)}</div></Card>
    {del && <Sure title={`Delete the voice “${del.name}”?`} text="The recording, the permission record and all speech made with this voice are deleted from this PC. Avatars that use it change to a ready-made voice." action="Delete voice" close={() => setDel(null)} run={async () => { await api.del(`/api/voices/${encodeURIComponent(del.id)}`); await load(); }} />}</>;
}
function Play({ label, body }: { label: string; body: object }) { const [busy, run] = useRun(); return <Button icon="play" busy={busy} onClick={() => void run(() => hear(body))}>{label}</Button>; }

function Clone({ cloning, close, saved }: { cloning: Record<string, string | null>; close: () => void; saved: () => Promise<void> }) {
  const [f, set] = useState({ speaker: "", name: "", language: Object.keys(cloning).find((c) => cloning[c]) ?? "en", purpose: "", agreed: false, given_by: "", reference: "" }), [who, setWho] = useState<"self" | "estate">("self"), [wav, setWav] = useState<{ blob: Blob; url: string; seconds: number; text: string } | null>(null), [busy, run] = useRun(), [reading, runFile] = useRun(), note = useNote(), rec = useRef<Recorder | null>(null), [live, setLive] = useState(0), bar = useRef<HTMLElement>(null), up = (p: Partial<typeof f>) => set({ ...f, ...p });
  const [old, setOld] = useState<Recording | null>(null), [part, setPart] = useState<Part | null>(null), text = (READ[f.language] ?? READ.en)(f.speaker), estate = who === "estate";
  useEffect(() => () => rec.current?.cancel(), []);
  async function record() {
    if (rec.current) { const x = await rec.current.stop(); rec.current = null; setLive(0); const blob = toWav(x.samples, x.rate); if (wav) URL.revokeObjectURL(wav.url); setWav({ blob, url: URL.createObjectURL(blob), seconds: x.samples.length / x.rate, text }); setOld(null); setPart(null); return; }
    try { rec.current = await Recorder.start((level, s) => { setLive(s); if (bar.current) bar.current.style.width = `${Math.min(100, level * 130)}%`; if (s > 30) void record(); }); setLive(0.1); } catch (e) { note((e as DOMException).name === "NotAllowedError" ? "Please allow the microphone for this page." : "The microphone could not be started.", true); }
  }
  const file = (x: File) => runFile(async () => {
    let w: File; try { w = await asWav(x, toWav); } catch { throw new Error("This sound file cannot be read. Use WAV, MP3, M4A, FLAC or OGG."); }
    const r = await api.upload<Recording>("/api/voices/recordings", w); setOld(r); setPart({ recording: r.id, start: r.start, end: r.end, amount: r.amount, transcript: "" }); setWav(null);
  });
  const create = async () => {
    const said = { name: f.name || f.speaker, language: f.language, speaker: f.speaker, agreed: f.agreed ? "yes" : "no", purpose: f.purpose, ...(estate ? { given_by: f.given_by, reference: f.reference } : {}) };
    if (await run(async () => {
      const r = part ? await api.form<{ problems: string[] }>("/api/voices/clone", { ...said, recording: part.recording, start: String(part.start), end: String(part.end), amount: String(part.amount), transcript: part.transcript })
        : await api.upload<{ problems: string[] }>("/api/voices/clone", new File([wav!.blob], "voice.wav"), { ...said, transcript: wav!.text, statement: wav!.text.slice(0, 200) });
      r.problems.forEach((p) => note(p, true));
    }, "The voice is ready. Listen to it below.")) { await saved(); close(); }
  };
  return <Card title="Clone a voice" extra={<Button kind="quiet" icon="x" aria-label="Close" onClick={close} />}>
    <Choice label="Who gives permission?" value={who} set={(v) => { setWho(v); up({ agreed: false }); if (v === "estate") setWav(null); }} options={[{ id: "self", title: "The speaker", text: "Reads a text aloud, or sent a recording", icon: "mic" }, { id: "estate", title: "The speaker has died", text: "The family, a trust or an archive allows it", icon: "book" }]} />
    <div class="form"><Field label="Whose voice is it?"><Text value={f.speaker} set={(speaker) => up({ speaker })} placeholder="Full name of the speaker" autofocus /></Field><Field label="Name of the voice"><Text value={f.name} set={(name) => up({ name })} placeholder={f.speaker || "Shown in lists"} /></Field><Field label="Language of the recording"><Select value={f.language} set={(language) => up({ language })} options={Object.entries(LANG)} /></Field><Field label="Used for"><Text value={f.purpose} set={(purpose) => up({ purpose })} placeholder="Guide in the Engine Hall" /></Field>
      {estate && <><Field label="Who gave permission?"><Text value={f.given_by} set={(given_by) => up({ given_by })} placeholder="Family, trust or archive" /></Field><Field label="Letter or file number"><Text value={f.reference} set={(reference) => up({ reference })} placeholder="Letter of 12 January 2026" /></Field></>}</div>
    {!estate && !part && <><p class="dim small">Read this aloud in a quiet room, about a hand's width from the microphone. The first sentences are also the spoken permission.</p><p class="quote" lang={f.language} style={{ color: "var(--text)", fontSize: "15px" }}>{text}</p>
      <div class="row"><Button kind={live ? "danger" : "main"} icon={live ? "stop" : "mic"} disabled={!f.speaker.trim()} onClick={() => void record()}>{live ? `Stop (${live.toFixed(0)} s)` : wav ? "Record again" : "Record"}</Button>{live > 0 ? <div class="grow meter"><i ref={bar as never} /></div> : wav && <><audio controls src={wav.url} style={{ height: "36px" }} /><small>{wav.seconds.toFixed(1)} s</small></>}</div></>}
    {old && part && <PartOfRecording r={old} part={part} set={setPart} lang={f.language} />}
    {!live && <DropZone accept="audio/*" busy={reading} onFiles={(x) => void file(x[0])}><p>{reading ? "Listening to the recording" : old ? "Choose another recording" : estate ? "A radio talk, a tape or a film sound track, up to ten minutes" : "Or use a recording you already have"}</p></DropZone>}
    <Toggle label={estate ? `${f.given_by.trim() || "The family, trust or archive"} has allowed this use of the voice` : `${f.speaker.trim() || "The speaker"} has agreed to this use of the voice`} hint="Names and today's date are kept with the voice. Copying a voice without permission harms people and can be illegal." on={f.agreed} set={(agreed) => up({ agreed })} />
    <div class="actions"><Button onClick={close}>Cancel</Button><Button kind="main" icon="check" busy={busy} disabled={!(wav || part) || !f.agreed || !f.speaker.trim() || (estate && !f.given_by.trim())} onClick={() => void create()}>Create voice</Button></div></Card>;
}

class Recorder {
  private parts: Float32Array[] = []; private n = 0;
  private constructor(private ctx: AudioContext, private stream: MediaStream) {}
  static async start(tell: (level: number, seconds: number) => void): Promise<Recorder> {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } }), ctx = new AudioContext(), r = new Recorder(ctx, stream);
    await ctx.audioWorklet.addModule("/recorder-worklet.js"); const node = new AudioWorkletNode(ctx, "recorder", { numberOfOutputs: 0 }); let level = 0, last = 0;
    node.port.onmessage = (e: MessageEvent<Float32Array>) => { r.parts.push(e.data); r.n += e.data.length; for (const v of e.data) level = Math.max(level * 0.9997, Math.abs(v)); const s = r.n / ctx.sampleRate; if (s - last > 0.1) { last = s; tell(level, s); } };
    ctx.createMediaStreamSource(stream).connect(node); return r;
  }
  async stop(): Promise<{ samples: Float32Array; rate: number }> { const out = new Float32Array(this.n); let i = 0; for (const p of this.parts) { out.set(p, i); i += p.length; } const rate = this.ctx.sampleRate; this.cancel(); return { samples: out, rate }; }
  cancel(): void { this.stream.getTracks().forEach((t) => t.stop()); if (this.ctx.state !== "closed") void this.ctx.close(); }
}
function toWav(x: Float32Array, rate: number): Blob {
  const b = new DataView(new ArrayBuffer(44 + x.length * 2)), s = (o: number, t: string) => [...t].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
  s(0, "RIFF"); b.setUint32(4, 36 + x.length * 2, true); s(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, rate, true); b.setUint32(28, rate * 2, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, "data"); b.setUint32(40, x.length * 2, true);
  for (let i = 0; i < x.length; i++) b.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x[i])) * 32767, true);
  return new Blob([b.buffer as ArrayBuffer], { type: "audio/wav" });
}
