/** Microphone, speaker and loudness of each display. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../common/api";
import type { Device, Sound } from "../common/protocol";
import { Button, Card, Empty, Field, Select, Slider, useRun } from "../common/ui";
import { locate } from "../stage/mic";
import { local, type Display, type Props } from "./about";

const EMPTY: Sound = { mic: null, speaker: null, volume: 1 };

/** The names of the devices are given out only after the microphone has been allowed once. */
function useDevices(): MediaDeviceInfo[] {
  const [list, set] = useState<MediaDeviceInfo[]>([]);
  useEffect(() => {
    if (!local || !navigator.mediaDevices) return;
    const read = async () => set((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.deviceId !== "default" && d.deviceId !== "communications"));
    void (async () => { try { (await navigator.mediaDevices.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop()); } catch { /* none is there */ } await read(); })();
    navigator.mediaDevices.addEventListener("devicechange", read); return () => navigator.mediaDevices.removeEventListener("devicechange", read);
  }, []);
  return list;
}

export function SoundPage(p: Props) {
  const list = useDevices(), used = p.displays.filter((d) => p.about.screens.some((u) => u.display === d.id)), show = used.length ? used : p.displays;
  return <><header><div><h1>Sound</h1><p class="lead">This decides more about good answers than any other setting: a microphone close to the visitor, and a speaker that points away from it.</p></div></header>
    {!local && <div class="alert info"><div>Microphones and speakers can be chosen only on the kiosk itself. Loudness can be changed from here.</div></div>}
    {show.length ? show.map((d) => <One key={d.id} d={d} list={list} {...p} />) : <Empty icon="voice" title="No display yet"><p>Open a project first.</p></Empty>}</>;
}

function One({ d, list, about, reload }: { d: Display; list: MediaDeviceInfo[] } & Props) {
  const s = about.sound[d.id] ?? EMPTY, [busy, run] = useRun(), [vol, setVol] = useState(s.volume), t = useRef(0);
  const put = (x: Partial<Sound>) => run(async () => { await api.put("/api/runner", { sound: { ...about.sound, [d.id]: { ...s, ...x } } }); await reload(); });
  const pick = (kind: MediaDeviceKind, now: Device | null): [string, string][] => { const all = list.filter((x) => x.kind === kind).map((x) => [x.deviceId, x.label || "Unnamed"] as [string, string]); return [["", "The standard one of this PC"], ...all, ...(now && !all.some(([id, l]) => id === now.id || l === now.label) ? [[now.id || "?", `${now.label || "Chosen before"} (not connected)`] as [string, string]] : [])]; };
  const value = (kind: MediaDeviceKind, now: Device | null) => (!now ? "" : list.find((x) => x.kind === kind && x.deviceId === now.id)?.deviceId ?? list.find((x) => x.kind === kind && x.label === now.label)?.deviceId ?? (now.id || "?"));
  const chosen = (kind: MediaDeviceKind, id: string): Device | null => { const x = list.find((y) => y.kind === kind && y.deviceId === id); return x ? { id: x.deviceId, label: x.label } : null; };
  return <Card title={d.name}>{local && <><div class="form"><Field label="Microphone"><Select value={value("audioinput", s.mic)} set={(id) => void put({ mic: chosen("audioinput", id) })} options={pick("audioinput", s.mic)} /></Field><Field label="Speaker" hint="The standard one is best: the avatar’s own voice is removed from the microphone most reliably there."><Select value={value("audiooutput", s.speaker)} set={(id) => void put({ speaker: chosen("audiooutput", id) })} options={pick("audiooutput", s.speaker)} /></Field></div><Level mic={s.mic} /></>}
    <Slider label="Loudness" value={vol} set={(v) => { setVol(v); clearTimeout(t.current); t.current = window.setTimeout(() => void put({ volume: v }), 200); }} min={0} max={1.5} step={0.05} show={(v) => `${Math.round(v * 100)} %`} hint="Set the PC's own volume first, then fine-tune here." />
    <div class="row"><Button icon="play" busy={busy} disabled={!d.open} onClick={() => void run(() => api.post(`/api/stages/${d.id}/greet`))}>Let the avatar greet</Button><small class="grow">{d.open ? "You should hear it from the speaker you chose." : "Press Start first; then the display can speak."}</small></div></Card>;
}

function Level({ mic }: { mic: Device | null }) {
  const bar = useRef<HTMLElement>(null), [why, setWhy] = useState("");
  useEffect(() => {
    let on = true, stream: MediaStream | null = null, ctx: AudioContext | null = null;
    void (async () => {
      try {
        const id = await locate("audioinput", mic); stream = await navigator.mediaDevices.getUserMedia({ audio: id ? { deviceId: { exact: id } } : true });
        if (!on) { stream.getTracks().forEach((t) => t.stop()); return; }
        setWhy(""); ctx = new AudioContext(); const a = ctx.createAnalyser(), x = new Float32Array(1024); a.fftSize = 1024; ctx.createMediaStreamSource(stream).connect(a); let v = 0;
        const draw = () => { if (!on) return; a.getFloatTimeDomainData(x); let m = 0; for (const y of x) m = Math.max(m, Math.abs(y)); v = Math.max(m, v * 0.9); if (bar.current) { bar.current.style.width = `${Math.min(100, Math.sqrt(v) * 100)}%`; bar.current.style.background = v > 0.95 ? "var(--red)" : ""; } requestAnimationFrame(draw); }; draw();
      } catch (e) { if (on) setWhy((e as DOMException).name === "NotFoundError" ? "No microphone is connected." : "This microphone cannot be used."); }
    })();
    return () => { on = false; stream?.getTracks().forEach((t) => t.stop()); void ctx?.close(); };
  }, [mic?.id, mic?.label]);
  return <div>{why ? <p class="small" style={{ color: "var(--red)" }}>{why}</p> : <><div class="meter" role="img" aria-label="Level of the microphone"><i ref={bar as never} /></div><small>Speak as a visitor would. Normal speech should reach about two thirds.</small></>}</div>;
}
