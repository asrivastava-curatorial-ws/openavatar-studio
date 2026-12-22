/** The connection to the engine. It comes back by itself after a restart or a lost network. */
import { unpack, type ServerMessage, type SpeechHead } from "../common/protocol";

export class Link {
  private ws: WebSocket | null = null; private tries = 0; private closed = false; private timer = 0; private beat = 0; private heard = 0;
  onMessage: (m: ServerMessage) => void = () => {};
  onSpeech: (h: SpeechHead, pcm: Int16Array) => void = () => {};
  onStatus: (online: boolean) => void = () => {};
  constructor(private stage: string, private token: string) {}

  open(): void {
    if (this.closed) return;
    clearTimeout(this.timer);
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/stage/${encodeURIComponent(this.stage)}`);
    ws.binaryType = "arraybuffer"; this.ws = ws; this.heard = performance.now();
    ws.onopen = () => { ws.send(JSON.stringify({ type: "hello", token: this.token })); };
    ws.onmessage = (e) => {
      this.heard = performance.now();
      if (typeof e.data === "string") { const m = JSON.parse(e.data) as ServerMessage; if (m.type === "ready") { this.tries = 0; this.onStatus(true); } this.onMessage(m); }
      else { try { const { head, pcm } = unpack(e.data as ArrayBuffer); this.onSpeech(head, pcm); } catch (err) { console.error(err); } }
    };
    ws.onclose = (e) => {
      if (this.ws !== ws) return;
      clearInterval(this.beat); this.onStatus(false);
      if (e.code === 4401 || this.closed) return; // the link has been replaced; trying again is pointless
      this.timer = window.setTimeout(() => this.open(), Math.min(8000, 400 * 1.7 ** this.tries++));
    };
    clearInterval(this.beat);
    this.beat = window.setInterval(() => { this.send({ type: "ping", t: Math.round(performance.now()) }); if (performance.now() - this.heard > 15000) ws.close(); }, 5000);
  }
  send(m: object): void { if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(m)); }
  sound(pcm: ArrayBuffer): void { if (this.ws?.readyState === WebSocket.OPEN && this.ws.bufferedAmount < 200_000) this.ws.send(pcm); }
  get online(): boolean { return this.ws?.readyState === WebSocket.OPEN; }
  close(): void { this.closed = true; clearTimeout(this.timer); clearInterval(this.beat); this.ws?.close(); }
}
