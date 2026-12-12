// A Web Serial port in memory, with an SCPI stub behind it:
//   *IDN?           -> "MOCK,WebSerialStub,0,1.0\n"
//   FETC:ARR? <n>   -> n bytes of a fixed pattern, then "\n" (see pattern())
// Responses are paced by the baud rate (10 bits per byte). As the specification says, the port gets
// a new stream after the old one is cancelled, closed, aborted or has an error. After cancel(), reads end
// at once, but the new stream comes only when the system has discarded its buffer.

export function pattern(n) {
  const out = new Uint8Array(n);
  for (let i = 0; i < n; i++) out[i] = 0x41 + ((i * 7 + (i >> 8)) % 26);
  return out;
}

const systemCall = () => new Promise((resolve) => setTimeout(resolve, 5));

export class MockSerialPort {
  constructor(usbVendorId, usbProductId) {
    this.info = { usbVendorId, usbProductId };
    this.log = []; // open, close and setSignals calls
    this.sent = []; // commands that reached the device
    this.isOpen = false;
    this.writeMs = 0; // how long the device takes to accept a write
  }

  getInfo() {
    return this.info;
  }

  async open(options) {
    if (this.isOpen) throw new DOMException("The port is already open.", "InvalidStateError");
    this.log.push(`open ${options.baudRate}`);
    this.options = options;
    this.isOpen = true;
    this.queue = [];
    this.sendTime = 0;
    this.line = "";
    this.input = null;
    this.output = null;
  }

  get readable() {
    if (!this.isOpen) return null;
    if (!this.input) {
      const input = { controller: null };
      input.stream = new ReadableStream({
        start: (controller) => (input.controller = controller),
        cancel: async () => {
          input.cancelled = true;
          await systemCall();
          this.queue.length = 0;
          this.input = null;
        },
      });
      this.input = input;
    }
    return this.input.stream;
  }

  get writable() {
    if (!this.isOpen) return null;
    if (!this.output) {
      const drop = async () => {
        await systemCall();
        this.output = null;
      };
      this.output = new WritableStream({
        write: async (chunk, controller) => {
          await new Promise((resolve) => {
            if (!this.writeMs) return resolve();
            const timer = setTimeout(resolve, this.writeMs);
            controller.signal.addEventListener("abort", () => {
              clearTimeout(timer);
              chunk = [];
              resolve();
            });
          });
          this.receive(chunk);
        },
        close: drop,
        abort: drop,
      });
    }
    return this.output;
  }

  receive(bytes) {
    for (const b of bytes) {
      if (b !== 0x0a) {
        this.line += String.fromCharCode(b);
        continue;
      }
      const command = this.line;
      this.line = "";
      this.sent.push(command);
      if (command === "*IDN?") {
        this.send(new TextEncoder().encode("MOCK,WebSerialStub,0,1.0\n"));
      } else if (command.startsWith("FETC:ARR? ")) {
        const body = pattern(parseInt(command.slice(10), 10));
        this.send(body);
        this.send(Uint8Array.of(0x0a));
      }
    }
  }

  // One queue and one timer: separate timers per chunk may fire out of order.
  send(bytes) {
    const bytesPerMs = this.options.baudRate / 10 / 1000;
    for (let i = 0; i < bytes.length; i += 64) {
      const part = bytes.slice(i, i + 64);
      this.sendTime = Math.max(this.sendTime, performance.now()) + part.length / bytesPerMs;
      this.queue.push({ part, due: this.sendTime });
    }
    if (!this.timer) this.pump();
  }

  pump() {
    this.timer = null;
    const now = performance.now();
    while (this.isOpen && this.queue.length && this.queue[0].due <= now) {
      const { part } = this.queue.shift();
      void this.readable; // a port without a reader buffers
      if (!this.input.cancelled) this.input.controller.enqueue(part);
    }
    if (this.isOpen && this.queue.length) {
      this.timer = setTimeout(() => this.pump(), this.queue[0].due - now);
    }
  }

  // An error that is not fatal, such as a wrong baud rate causes: the port goes on with a new stream.
  framingError() {
    const { controller } = this.input;
    this.input = null;
    controller.error(new DOMException("Framing error", "FramingError"));
  }

  // The device is unplugged.
  lose() {
    const { controller } = this.input;
    this.isOpen = false;
    controller.error(new DOMException("The device has been lost.", "NetworkError"));
  }

  async setSignals(signals) {
    if (!this.isOpen) throw new DOMException("The port is closed.", "InvalidStateError");
    for (const [name, value] of Object.entries(signals)) {
      const short = { dataTerminalReady: "DTR", requestToSend: "RTS", break: "BREAK" }[name];
      this.log.push(`${short} ${value ? "on" : "off"}`);
    }
  }

  async getSignals() {
    return { clearToSend: true, dataSetReady: false, ringIndicator: false, dataCarrierDetect: false };
  }

  // Discards what is not sent yet, as the specification says.
  async close() {
    if (!this.isOpen) throw new DOMException("The port is already closed.", "InvalidStateError");
    if (this.input?.stream.locked || this.output?.locked) throw new TypeError("a stream is locked");
    await this.output?.abort();
    this.log.push("close");
    this.isOpen = false;
  }
}
