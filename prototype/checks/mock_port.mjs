// Mock Web Serial port with an SCPI stub, standing in for the development board.
// Commands (one per line):
//   *IDN?           -> "MOCK,WebSerialStub,0,1.0\n"
//   FETC:ARR? <n>   -> n bytes of a fixed pattern, then "\n" (see pattern())
// Responses are sent in chunks paced by the baud rate (10 bits per byte).

export function pattern(n) {
  const out = new Uint8Array(n);
  for (let i = 0; i < n; i++) out[i] = 0x41 + ((i * 7 + (i >> 8)) % 26);
  return out;
}

export class MockSerialPort {
  constructor({ chunk = 64, info = { usbVendorId: 0x1a86, usbProductId: 0x55d3 } } = {}) {
    this.chunk = chunk;
    this.info = info;
    this.readable = null;
    this.writable = null;
    this.signals = { dataTerminalReady: false, requestToSend: false, break: false };
    this.signalLog = [];
  }

  getInfo() {
    return this.info;
  }

  async open(options) {
    if (this.readable) throw new DOMException("The port is already open.", "InvalidStateError");
    this.options = options;
    const bytesPerMs = options.baudRate / 10 / 1000;
    let controller;
    let sendTime = 0;
    this.readable = new ReadableStream({ start: (c) => (controller = c) });
    const send = (bytes) => {
      for (let i = 0; i < bytes.length; i += this.chunk) {
        const part = bytes.slice(i, i + this.chunk);
        const now = performance.now();
        sendTime = Math.max(sendTime, now) + part.length / bytesPerMs;
        setTimeout(() => {
          try {
            controller.enqueue(part);
          } catch (e) {
            // stream closed
          }
        }, sendTime - now);
      }
    };
    const enc = new TextEncoder();
    let line = "";
    this.writable = new WritableStream({
      write: (chunk) => {
        for (const b of chunk) {
          if (b !== 0x0a) {
            line += String.fromCharCode(b);
            continue;
          }
          const cmd = line.trim();
          line = "";
          if (cmd === "*IDN?") {
            send(enc.encode("MOCK,WebSerialStub,0,1.0\n"));
          } else if (cmd.toUpperCase().startsWith("FETC:ARR?")) {
            const n = parseInt(cmd.split(/\s+/)[1] || "4096", 10);
            const body = pattern(n);
            const out = new Uint8Array(n + 1);
            out.set(body);
            out[n] = 0x0a;
            send(out);
          }
        }
      },
    });
    this.controller = controller;
  }

  async setSignals(signals) {
    Object.assign(this.signals, signals);
    this.signalLog.push({ ...this.signals });
  }

  async getSignals() {
    return { clearToSend: true, dataSetReady: true, ringIndicator: false, dataCarrierDetect: true };
  }

  async close() {
    try {
      this.controller.close();
    } catch (e) {
      // already closed
    }
    this.readable = null;
    this.writable = null;
  }
}
