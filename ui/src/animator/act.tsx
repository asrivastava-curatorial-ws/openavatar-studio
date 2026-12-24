/** Acting: a webcam reads head, eyes and mouth of a person. The figure does the same at once, and it can be kept as a show. */
import { useEffect, useRef, useState } from "preact/hooks";
import { Arms } from "../avatars/arms";
import { AT, REST } from "../avatars/signals";
import { drift } from "../avatars/types";
import { api } from "../common/api";
import { Button, Card, Icon, Select, Toggle, useRun } from "../common/ui";
import { Actor, Camera } from "./camera";
import { Doll } from "./doll";
import { decode, RATE, wav, WIDTH } from "./make";
import { clock, put, useKey } from "./shows";
import { live, useStore, type Device, type ShowInfo } from "./store";

const GESTURES: [string, string][] = [["namaste", "Folded hands"], ["wave", "Wave"], ["side", "Point the way"], ["index", "Raise a finger"], ["wide", "Open arms"], ["beat", "Speaking gesture"], ["shrug", "Shrug"], ["think", "Think"]];
const EARLIER = 0.09; // seconds by which a movement is seen later than it is heard

export function Act() {
  const { figure, reload } = useStore(), [on, setOn] = useState(false), [devices, setDevices] = useState<Device[]>([]), [device, setDevice] = useState<Device | null>(null), [ready, setReady] = useState(0), [send, setSend] = useState(true), [sound, setSound] = useState(true), [rec, setRec] = useState<number | null>(null), [count, setCount] = useState(0), [busy, run] = useRun(), [pose, setPose] = useState<Float32Array | null>(null);
  const actor = useRef(new Actor()), arms = useRef(new Arms(0.5)), box = useRef<HTMLDivElement>(null), take = useRef<{ t0: number; rows: Float32Array[]; tape: MediaRecorder | null; parts: Blob[]; mic: MediaStream | null } | null>(null), want = useRef({ send: true }); want.current.send = send;
  useEffect(() => {
    if (!on) return; const cam = new Camera((f, r) => actor.current.see(f, r), { faces: 1, every: 33, fine: true }); let gone = false, last = performance.now(), n = 0; actor.current.measure(); cam.video.setAttribute("aria-label", "Your picture"); box.current!.prepend(cam.video);
    void run(async () => { await cam.start(device); setDevices((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput").map((d) => ({ id: d.deviceId, label: d.label }))); }).then((ok) => { if (!ok && !gone) setOn(false); });
    const t = setInterval(() => {
      const now = performance.now(), dt = Math.min(0.1, (now - last) / 1000), v = Float32Array.from(REST), a = actor.current; last = now; arms.current.update(dt); arms.current.signals(v); v[AT.breath] = 0.5 + 0.5 * drift(now / 1000, 3); a.write(v); v[AT.awake] = 1; v[AT.speaking] = v[AT.jaw] > 0.12 ? 1 : 0;
      if (want.current.send && a.ready) live.send({ type: "motion", t: now / 1000, v: Array.from(v, (x) => Math.round(x * 100) / 100) });
      const k = take.current; if (k && k.t0) { const want = Math.floor((now / 1000 - k.t0) * RATE); while (k.rows.length < want) k.rows.push(v); }
      if (++n % 3 === 0) { setPose(v); setReady(!a.seen && !a.ready ? 0 : !a.ready ? 1 : a.seen ? 2 : 3); if (k?.t0) setRec(k.rows.length / RATE); }
    }, 20);
    return () => { gone = true; clearInterval(t); cam.stop(); cam.video.remove(); take.current?.mic?.getTracks().forEach((x) => x.stop()); take.current = null; setRec(null); };
  }, [on, device?.id]);
  const begin = () => run(async () => {
    const mic = sound ? await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: false } }).catch(() => { throw new Error("The microphone could not be opened. Switch the sound off, or allow it for this page."); }) : null;
    for (let i = 3; i > 0; i--) { setCount(i); await new Promise((r) => setTimeout(r, 900)); } setCount(0);
    const k = (take.current = { t0: 0, rows: [] as Float32Array[], tape: null as MediaRecorder | null, parts: [] as Blob[], mic });
    if (mic) { const m = (k.tape = new MediaRecorder(mic, { audioBitsPerSecond: 160000 })); m.ondataavailable = (e) => k.parts.push(e.data); await new Promise<void>((r) => { m.onstart = () => { k.t0 = performance.now() / 1000 + EARLIER; r(); }; m.start(); }); } else k.t0 = performance.now() / 1000;
  });
  const end = (keep: boolean) => run(async () => {
    const k = take.current; take.current = null; setRec(null); if (!k) return; if (k.tape) await new Promise<void>((r) => { k.tape!.onstop = () => r(); k.tape!.stop(); }); k.mic?.getTracks().forEach((t) => t.stop()); if (!keep || k.rows.length < RATE / 2) return;
    const m = new Int16Array(k.rows.length * WIDTH); k.rows.forEach((v, r) => { for (let i = 0; i < WIDTH; i++) m[r * WIDTH + i] = Math.round(v[i] * 100); });
    const s = await api.post<ShowInfo>("/api/shows", { name: `Acted ${new Date().toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`, made: "camera" }); if (k.parts.length) await put(`/api/shows/${s.id}/sound`, wav(await decode(new Blob(k.parts)))); await put(`/api/shows/${s.id}/motion`, m); await reload(); location.hash = `#/shows/${s.id}`;
  });
  useKey((e) => { const i = +e.key - 1; if (i >= 0 && i < GESTURES.length && !/^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement).tagName)) arms.current.cue(GESTURES[i][0]); });
  return <><header><div><a class="link" href="#/shows"><Icon name="back" size={13} /> Shows</a><h1>Act before the camera</h1><p class="lead">The figure does what you do. Your picture is not kept and does not leave this device.</p></div></header>
    <div class="editor2"><div class="stack"><Card title="You" extra={on && <Button onClick={() => setOn(false)} disabled={rec !== null}>Close the camera</Button>}>
      <div class="row" style={{ alignItems: "flex-start" }}><div class="camera grow" ref={box}>{!on ? <p>The camera is closed.</p> : ready === 0 ? <p>Look into the camera.</p> : ready === 1 ? <p>Look straight ahead for a moment, with the mouth closed.</p> : null}{count > 0 && <p style={{ fontSize: "72px", color: "#fff", fontWeight: 600 }}>{count}</p>}</div></div>
      {!on ? <div class="row"><Button kind="main" icon="play" busy={busy} onClick={() => setOn(true)}>Open the camera</Button></div> : <><div class="row">{devices.length > 1 && <div style={{ width: "240px" }}><Select aria-label="Camera" value={device?.id ?? devices[0].id} set={(id) => setDevice(devices.find((d) => d.id === id)!)} options={devices.map((d, i) => [d.id, d.label || `Camera ${i + 1}`])} /></div>}<Button onClick={() => actor.current.measure()} disabled={rec !== null}>Measure again</Button>{ready === 3 && <small>Your face is not in view.</small>}</div>
        <Toggle label="The motors do it at once" hint="An avatar that is speaking has to wait meanwhile." on={send} set={setSend} /><Toggle label="Record the sound of the microphone as well" on={sound} set={setSound} fixed={rec !== null} />
        <div class="row">{rec === null ? <Button kind="main" busy={busy || count > 0} disabled={ready !== 2} onClick={() => void begin()}><i class="rec" style={{ animation: "none" }} />Record a show</Button> : <><Button kind="main" icon="stop" onClick={() => void end(true)}>Stop and keep it</Button><Button onClick={() => void end(false)}>Throw it away</Button><b>{clock(rec)}</b></>}</div></>}</Card>
      <Card title="Arms"><p class="dim">The camera sees only your face. Give gestures with these buttons or the keys 1 to {GESTURES.length}.</p><div class="exercises">{GESTURES.map(([id, t], i) => <Button key={id} disabled={!on} onClick={() => arms.current.cue(id)}>{i + 1}. {t}</Button>)}</div></Card></div>
      <div class="scene" style={{ height: "460px" }}><Doll figure={figure} pose={on ? pose : null} /></div></div></>;
}
