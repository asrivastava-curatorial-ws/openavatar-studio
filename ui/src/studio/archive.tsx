/** A recording that already exists: choose its clearest part, clean it, listen to both, and write down what is said. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api, LANG } from "../common/api";
import { Button, Field, Slider, Tag, Text, useRun } from "../common/ui";

export interface Recording { id: string; seconds: number; speech_seconds: number; snr_db: number; top_hz: number; start: number; end: number; amount: number; wave: number[] }
export interface Part { recording: string; start: number; end: number; amount: number; transcript: string }

export function PartOfRecording({ r, part, set, lang }: { r: Recording; part: Part; set: (p: Part) => void; lang: string }) {
  const canvas = useRef<HTMLCanvasElement>(null), player = useRef<HTMLAudioElement | null>(null), [playing, setPlaying] = useState(""), [busy, run] = useRun(), [writing, runText] = useRun(), drag = useRef<"start" | "end" | null>(null);
  const up = (p: Partial<Part>) => set({ ...part, ...p }), stop = () => { player.current?.pause(); setPlaying(""); };
  useEffect(() => {
    const c = canvas.current!, w = (c.width = c.clientWidth * devicePixelRatio), h = (c.height = c.clientHeight * devicePixelRatio), g = c.getContext("2d")!, top = Math.max(0.05, ...r.wave), n = r.wave.length;
    g.clearRect(0, 0, w, h); const a = (part.start / r.seconds) * w, b = (part.end / r.seconds) * w; g.fillStyle = "#1f6feb33"; g.fillRect(a, 0, b - a, h);
    r.wave.forEach((v, i) => { const x = (i / n) * w, on = x >= a && x <= b, y = Math.max(1, (v / top) * h * 0.46); g.fillStyle = on ? "#58a6ff" : "#484f58"; g.fillRect(x, h / 2 - y, Math.max(1, w / n - 0.5), y * 2); });
    g.fillStyle = "#e6edf3"; g.fillRect(a - 1, 0, 3, h); g.fillRect(b - 2, 0, 3, h);
  }, [r, part.start, part.end]);
  useEffect(() => stop, []);
  const move = (e: PointerEvent) => {
    const box = canvas.current!.getBoundingClientRect(), t = Math.min(r.seconds, Math.max(0, ((e.clientX - box.left) / box.width) * r.seconds));
    if (e.type === "pointerdown") { drag.current = Math.abs(t - part.start) < Math.abs(t - part.end) ? "start" : "end"; canvas.current!.setPointerCapture(e.pointerId); }
    if (!drag.current) return;
    if (drag.current === "start") up({ start: +Math.max(part.end - 30, Math.min(t, part.end - 1)).toFixed(2) }); else up({ end: +Math.min(part.start + 30, Math.max(t, part.start + 1)).toFixed(2) });
  };
  const listen = (cleaned: boolean) => run(async () => {
    if (playing) { const same = playing === (cleaned ? "clean" : "old"); stop(); if (same) return; }
    const raw = await api.bytes(`/api/voices/recordings/${r.id}/sound`, { start: part.start, end: part.end, amount: cleaned ? part.amount : 0 }), url = URL.createObjectURL(new Blob([raw], { type: "audio/wav" })), a = (player.current = new Audio(url));
    a.onended = () => { setPlaying(""); URL.revokeObjectURL(url); }; setPlaying(cleaned ? "clean" : "old"); await a.play();
  });
  const long = part.end - part.start;
  return <div class="stack" style={{ gap: "14px" }}>
    <div><div class="row"><b class="grow">Which part?</b><small>{part.start.toFixed(1)} to {part.end.toFixed(1)} s of {r.seconds} s</small><Tag tone={long >= 8 ? "good" : "warn"}>{long.toFixed(0)} s</Tag></div>
      <canvas ref={canvas} class="wave" role="img" aria-label="The recording. Drag the two edges to choose a part." onPointerDown={move} onPointerMove={(e) => drag.current && move(e)} onPointerUp={() => (drag.current = null)} onPointerCancel={() => (drag.current = null)} />
      <p class="small">The clearest part is marked already. Drag its edges if somebody else is speaking there, or if there is music. 10 to 20 seconds are best.</p></div>
    <Slider label="Cleaning" value={part.amount} set={(amount) => up({ amount })} min={0} max={1} step={0.1} show={(v) => (v < 0.05 ? "off" : v < 0.45 ? "light" : v < 0.8 ? "medium" : "strong")} hint="Takes out hum, crackle and hiss. Use as little as sounds good: strong cleaning also takes a little of the voice." />
    <div class="row"><Button icon={playing === "old" ? "stop" : "play"} busy={busy && !playing} onClick={() => void listen(false)}>As it is</Button><Button icon={playing === "clean" ? "stop" : "play"} busy={busy && !playing} disabled={part.amount < 0.05} onClick={() => void listen(true)}>Cleaned</Button>
      <small class="grow">{r.top_hz < 5500 ? `This recording holds tones up to ${(r.top_hz / 1000).toFixed(1)} kHz, about like a telephone. The copy will sound like it.` : ""}</small></div>
    <Field label="What is said in this part" hint="Word for word. It helps some cloning engines. Leave it empty if you are not sure."><Text area={3} lang={lang} value={part.transcript} set={(transcript) => up({ transcript })} /></Field>
    <div><Button icon="pencil" busy={writing} onClick={() => void runText(async () => { const { text } = await api.post<{ text: string }>(`/api/voices/recordings/${r.id}/text`, { ...part, lang }); up({ transcript: text }); })}>Write it down for me, in {LANG[lang]}</Button></div>
  </div>;
}

/** Any sound file as one track, not longer than ten minutes. */
export async function asWav(file: File, toWav: (x: Float32Array, rate: number) => Blob): Promise<File> {
  const ctx = new AudioContext();
  try {
    const b = await ctx.decodeAudioData(await file.arrayBuffer()), long = b.duration > 60, rate = long ? 24000 : b.sampleRate, seconds = Math.min(b.duration, 600), off = new OfflineAudioContext(1, Math.ceil(seconds * rate), rate), s = off.createBufferSource();
    s.buffer = b; s.connect(off.destination); s.start(); return new File([toWav((await off.startRendering()).getChannelData(0), rate)], "recording.wav");
  } finally { void ctx.close(); }
}
