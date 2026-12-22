/** The microphone: echo and noise are removed by the browser, then 32 ms packets go to the engine. */
import type { Device } from "../common/protocol";

/** The number of a device as it is today: devices get new numbers now and then, but keep their names. Empty: the system's standard one. */
export async function locate(kind: MediaDeviceKind, d: Device | null): Promise<string> {
  if (!d) return "";
  const all = (await navigator.mediaDevices?.enumerateDevices?.().catch(() => [])) ?? [], list = all.filter((x) => x.kind === kind);
  return (list.find((x) => x.deviceId === d.id) ?? list.find((x) => d.label && x.label === d.label))?.deviceId ?? "";
}

export class Mic {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private node: AudioWorkletNode | null = null;
  private starting: Promise<void> | null = null;
  level = 0;
  open = false;
  substitute = false; // the chosen microphone is not there, another one is used
  constructor(private send: (pcm: ArrayBuffer) => void, public device: Device | null = null, private onLost: () => void = () => {}) {}

  start(): Promise<void> { return (this.starting ??= this.begin().catch((e) => { this.starting = null; throw e; })); }

  private async begin(): Promise<void> {
    if (!navigator.mediaDevices) throw new Error("This page needs a secure address (https, or the PC itself) to use the microphone.");
    const wish: MediaTrackConstraints = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 };
    const id = await locate("audioinput", this.device); this.substitute = !!this.device && !id;
    if (id) wish.deviceId = { exact: id };
    try { this.stream = await navigator.mediaDevices.getUserMedia({ audio: wish }); }
    catch (e) {
      if (id && (e as DOMException).name === "OverconstrainedError") { delete wish.deviceId; this.substitute = true; this.stream = await navigator.mediaDevices.getUserMedia({ audio: wish }); }
      else throw e;
    }
    this.stream.getAudioTracks()[0].onended = () => { this.stop(); this.onLost(); }; // unplugged
    try { this.ctx = new AudioContext({ sampleRate: 16000 }); this.ctx.createMediaStreamSource(this.stream).disconnect(); }
    catch { void this.ctx?.close(); this.ctx = new AudioContext(); } // some browsers cannot change the rate; the worklet does it then
    await this.ctx.audioWorklet.addModule("/mic-worklet.js");
    this.node = new AudioWorkletNode(this.ctx, "mic", { numberOfOutputs: 0 });
    this.node.port.onmessage = (m: MessageEvent<{ pcm: ArrayBuffer; peak: number }>) => {
      this.level = Math.max(m.data.peak, this.level * 0.75);
      if (this.open) this.send(m.data.pcm);
    };
    this.ctx.createMediaStreamSource(this.stream).connect(this.node);
    if (this.ctx.state !== "running") await Promise.race([this.ctx.resume(), new Promise((r) => setTimeout(r, 400))]);
  }
  stop(): void {
    this.node?.disconnect(); this.stream?.getTracks().forEach((t) => t.stop()); void this.ctx?.close();
    this.node = null; this.stream = null; this.ctx = null; this.starting = null; this.level = 0;
  }
  get ready(): boolean { return this.node !== null; }
}
