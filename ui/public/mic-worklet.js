// Collects microphone sound into 32 ms packets of 16-bit samples at 16 kHz.
const OUT = 16000, SIZE = 512;
class Mic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / OUT; // 1 when the browser already resamples for us
    this.buf = new Float32Array(0);
    this.pos = 0;
    this.out = new Int16Array(SIZE);
    this.n = 0;
    this.peak = 0;
    if (this.ratio !== 1) { // low-pass filter, so that high tones do not fold back into the speech
      const half = Math.ceil(12 * this.ratio), k = new Float32Array(half * 2 + 1), fc = 0.46 / this.ratio;
      let sum = 0;
      for (let i = -half; i <= half; i++) {
        const w = 0.42 + 0.5 * Math.cos((Math.PI * i) / half) + 0.08 * Math.cos((2 * Math.PI * i) / half);
        k[i + half] = (i === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * i) / (Math.PI * i)) * w;
        sum += k[i + half];
      }
      for (let i = 0; i < k.length; i++) k[i] /= sum;
      this.k = k; this.half = half;
    }
  }
  put(v) {
    const a = Math.abs(v); if (a > this.peak) this.peak = a;
    this.out[this.n++] = Math.max(-1, Math.min(1, v)) * 32767;
    if (this.n === SIZE) {
      this.port.postMessage({ pcm: this.out.buffer, peak: this.peak }, [this.out.buffer]);
      this.out = new Int16Array(SIZE); this.n = 0; this.peak = 0;
    }
  }
  process(inputs) {
    const x = inputs[0]?.[0];
    if (!x) return true;
    if (this.ratio === 1) { for (let i = 0; i < x.length; i++) this.put(x[i]); return true; }
    const b = new Float32Array(this.buf.length + x.length); b.set(this.buf); b.set(x, this.buf.length); this.buf = b;
    const { k, half } = this;
    while (this.pos + half + 1 < this.buf.length) {
      const c = Math.floor(this.pos);
      if (c >= half) { let s = 0; for (let i = -half; i <= half; i++) s += this.buf[c + i] * k[i + half]; this.put(s); }
      this.pos += this.ratio;
    }
    const drop = Math.max(0, Math.floor(this.pos) - half - 1);
    this.buf = this.buf.slice(drop); this.pos -= drop;
    return true;
  }
}
registerProcessor("mic", Mic);
