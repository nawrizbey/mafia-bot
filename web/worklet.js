// Mikrofon ovozini 16 kHz ga tushirib, 40 ms li bo'laklarda asosiy oqimga uzatadi.
class Cap extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000; this.acc = 0; this.cnt = 0; this.pos = 0;
    this.buf = new Float32Array(640); this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i]; this.cnt++; this.pos++;
      if (this.pos >= this.step) {
        this.pos -= this.step;
        this.buf[this.n++] = this.acc / this.cnt; this.acc = 0; this.cnt = 0;
        if (this.n === 640) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
      }
    }
    return true;
  }
}
registerProcessor('cap', Cap);
