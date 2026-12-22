// Passes the untouched microphone signal on, for voice samples.
registerProcessor("recorder", class extends AudioWorkletProcessor { process(i) { const x = i[0]?.[0]; if (x) this.port.postMessage(x.slice(0)); return true; } });
