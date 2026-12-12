// A mock of the development board with the SCPI stub (firmware/scpi_stub/stub.cpp): both ports, the
// auto-program circuit (DTR/RTS of the UART port reset the chip) and the UART's baud rate.
// It is for testing board_checks.py; what a real browser and driver do to DTR/RTS is not known here.
import { pattern } from "./mock_port.mjs";

const enc = new TextEncoder();

class BoardPort {
  constructor(board, name, info) {
    Object.assign(this, { board, name, info, readable: null, writable: null, line: "" });
    this.lines = { dtr: false, rts: false };
  }

  getInfo() {
    return this.info;
  }

  async open(options) {
    if (this.readable) throw new DOMException("The port is already open.", "InvalidStateError");
    this.options = options;
    this.readable = new ReadableStream({ start: (c) => (this.controller = c) });
    this.writable = new WritableStream({ write: (chunk) => this.board.receive(this, chunk) });
    if (this.name === "USB") {
      this.board.log(`CODING,${options.baudRate},${options.dataBits},N,${options.stopBits}`);
    }
    this.hostRts = true;
    this.change({ dtr: true, rts: true });
  }

  async setSignals(s) {
    // One line after the other, DTR first, as Chrome does on Windows.
    // usbser.sys (board.usbser) sends a change of RTS only with the next write of DTR.
    if ("dataTerminalReady" in s) this.change({ dtr: s.dataTerminalReady, rts: this.hostRts });
    if ("requestToSend" in s) {
      this.hostRts = s.requestToSend;
      if (!this.board.usbser) this.change({ rts: this.hostRts });
    }
  }

  change(lines) {
    const before = { ...this.lines };
    Object.assign(this.lines, lines);
    this.board.linesChanged(this, before);
  }

  async getSignals() {
    return { clearToSend: false, dataSetReady: false, ringIndicator: false, dataCarrierDetect: false };
  }

  send(bytes) {
    if (!this.readable) return;
    for (let i = 0; i < bytes.length; i += 512) this.controller.enqueue(bytes.slice(i, i + 512));
  }

  async close() {
    this.change(this.board.usbser ? { dtr: false } : { dtr: false, rts: false });
    try {
      this.controller.close();
    } catch (e) {
      // already closed
    }
    this.readable = this.writable = null;
  }
}

export class MockBoard {
  constructor({ usbser = false } = {}) {
    this.usbser = usbser;
    this.uart = new BoardPort(this, "UART0", { usbVendorId: 0x1a86, usbProductId: 0x55d3 });
    this.usb = new BoardPort(this, "USB", { usbVendorId: 0x303a, usbProductId: 0x1001 });
    this.boots = 1;
    this.start();
  }

  ports() {
    return this.running ? [this.uart, this.usb] : [this.uart];
  }

  start() {
    this.running = true;
    this.baud = 115200;
    this.started = performance.now();
    this.events = [];
  }

  log(text) {
    this.events.push(`${Math.round(performance.now() - this.started)}:${text}`);
  }

  linesChanged(port, before) {
    const { dtr, rts } = port.lines;
    if (before.dtr === dtr && before.rts === rts) return;
    if (port === this.usb) return this.log(`USB,${+dtr},${+rts}`);
    const io0 = (l) => +!(l.dtr && !l.rts);
    if (io0(before) !== io0(port.lines)) this.log(`IO0,${io0(port.lines)}`);
    if (rts && !dtr) {
      this.running = false;
      clearTimeout(this.boot);
      this.held = true;
    } else if (this.held) {
      this.held = false;
      if (dtr && !rts) {
        this.uart.send(enc.encode("rst:0x1 (POWERON),boot:0x0\r\nwaiting for download\r\n"));
        return;
      }
      this.boots++;
      this.uart.send(enc.encode("ESP-ROM:esp32s3-20210327\r\nrst:0x1 (POWERON),boot:0x8\r\n"));
      clearTimeout(this.boot);
      this.boot = setTimeout(() => this.start(), 300);
    }
  }

  receive(port, chunk) {
    if (!this.running) return;
    if (port === this.uart && port.options.baudRate !== this.baud) return;
    for (const b of chunk) {
      if (b !== 0x0a) {
        port.line += String.fromCharCode(b);
        continue;
      }
      const cmd = port.line.trim().toUpperCase();
      port.line = "";
      this.execute(port, cmd);
    }
  }

  execute(port, cmd) {
    const reply = (text) => port.name === "USB" && !port.lines.dtr ? undefined : port.send(enc.encode(text + "\n"));
    const [head, arg] = cmd.split(/\s+/);
    const { dtr, rts } = port.lines;
    if (head === "*IDN?") reply(`PYODIDE_SERIAL,SCPI-STUB,${port.name},mock`);
    else if (head === "FETC:ARR?") reply(new TextDecoder().decode(pattern(Number(arg || 4096))));
    else if (head === "SYST:BAUD" && port === this.uart) this.baud = Number(arg);
    else if (head === "SYST:BOOT?") reply(`${this.boots},POWERON,${Math.round(performance.now() - this.started)}`);
    else if (head === "DIAG:LINE?") reply(port === this.uart ? "1" : `${+dtr},${+rts},${port.options.baudRate},8,0,0`);
    else if (head === "DIAG:LOG?") reply(this.events.splice(0).join(";"));
  }
}
