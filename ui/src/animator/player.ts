/** On the PC of the figure one page makes the sound of the shows and watches for visitors with a camera. The engine says which page that is. */
import { locate } from "../stage/mic";
import { Camera, places } from "./camera";
import { live, type Site } from "./store";

class Player {
  active = false; trouble = ""; watch: Camera | null = null;
  private ctx: AudioContext | null = null; private gain: GainNode | null = null; private src: AudioBufferSourceNode | null = null; private site: Site | null = null; private turn = 0; private ears = new Set<() => void>(); private camera = "";

  begin(desktop: boolean): void {
    const offer = () => live.send({ type: "player", desktop }); live.on("opened", offer); if (live.ready) offer();
    live.on("player", (m) => { this.active = !!m.on; if (!this.active) this.hush(); this.apply(this.site); this.tell(); });
    live.on("play", (m) => void this.play(String(m.show), Number(m.from) || 0, Number(m.volume) || 1)); live.on("hush", () => this.hush());
    addEventListener("pointerdown", () => { if (this.ctx?.state === "suspended") void this.ctx.resume(); }, true);
  }
  each(f: () => void): () => void { this.ears.add(f); return () => void this.ears.delete(f); }
  private tell(): void { for (const f of this.ears) f(); }

  // ------------------------------------------------------------ sound
  private async out(): Promise<AudioContext> {
    const c = (this.ctx ??= new AudioContext({ latencyHint: "interactive" })); if (!this.gain) { this.gain = c.createGain(); this.gain.connect(c.destination); }
    const s = c as AudioContext & { setSinkId?: (id: string) => Promise<void> }; try { await s.setSinkId?.(await locate("audiooutput", this.site?.sound.device ?? null)); } catch { /* it is gone: the standard one plays */ }
    if (c.state !== "running") await Promise.race([c.resume(), new Promise((r) => setTimeout(r, 500))]); return c;
  }
  private async play(show: string, from: number, volume: number): Promise<void> {
    this.hush(); const turn = ++this.turn;
    try {
      const [c, raw] = await Promise.all([this.out(), fetch(`/api/shows/${show}/sound`, { cache: "no-store" }).then((r) => { if (!r.ok) throw new Error("The sound of this show is missing."); return r.arrayBuffer(); })]);
      if (c.state !== "running") throw new Error("Click once in this page, then sound is allowed.");
      const b = await c.decodeAudioData(raw); if (turn !== this.turn) return;
      const s = (this.src = c.createBufferSource()), at = c.currentTime + 0.4; s.buffer = b; s.connect(this.gain!); this.gain!.gain.value = volume; s.start(at, Math.min(from, b.duration)); this.trouble = "";
      s.onended = () => { if (this.src === s) { this.src = null; live.send({ type: "ended", show }); } };
      live.send({ type: "playing", in: at - c.currentTime + (c.outputLatency || c.baseLatency || 0) });
    } catch (e) { this.trouble = e instanceof Error ? e.message : String(e); live.send({ type: "playing", in: null }); }
    this.tell();
  }
  private hush(): void { this.turn++; const s = this.src; this.src = null; if (s) { try { s.stop(); } catch { /* not started yet */ } } }

  // ------------------------------------------------------------ camera
  /** Called whenever the settings have changed. */
  apply(site: Site | null): void {
    this.site = site; const c = site?.camera, want = this.active && c?.on ? JSON.stringify(c.device) : ""; if (want === this.camera) return; this.camera = want; this.watch?.stop(); this.watch = null; this.trouble = ""; this.tell(); if (!want) return;
    const w = (this.watch = new Camera((f, ratio) => { if (f.length || live.now?.people.length) live.send({ type: "faces", list: places(f, ratio) }); }, { faces: 4, every: 110, fine: false }));
    void w.start(c!.device).then(() => this.tell(), (e: Error) => { if (this.watch !== w) return; this.trouble = e.message; w.stop(); this.watch = null; this.tell(); setTimeout(() => { if (this.camera === want) { this.camera = ""; this.apply(this.site); } }, 15000); });
  }
}
export const player = new Player();
