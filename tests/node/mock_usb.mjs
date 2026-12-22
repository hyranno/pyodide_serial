// A WebUSB device in memory: a USBTMC instrument with an SCPI stub behind it.
//   *IDN?           -> "MOCK,WebUSBStub,0,1.0\n"
//   FETC:ARR? <n>   -> n bytes of a fixed pattern (as in mock_port.mjs), then "\n"
//   SLOW?           -> "slow\n", once lateAnswer() is called
// As the specification says: a transfer cannot be cancelled, only aborted by close() (and by selecting an alternate
// setting), and transfers need a claimed interface.

const MAX_PACKET = 512;
const TMC_INTERFACE = 1;
const domError = (name, message) => new DOMException(message, name);
const usbCall = () => new Promise((resolve) => setTimeout(resolve, 0));

export class MockUsbDevice {
  constructor(vendorId, productId, serialNumber) {
    Object.assign(this, { vendorId, productId, serialNumber });
    Object.assign(this, { usbVersionMajor: 2, usbVersionMinor: 0, usbVersionSubminor: 0 });
    Object.assign(this, { deviceClass: 0, deviceSubclass: 0, deviceProtocol: 0 });
    Object.assign(this, { deviceVersionMajor: 1, deviceVersionMinor: 0, deviceVersionSubminor: 0 });
    this.manufacturerName = "MOCK";
    this.productName = "WebUSB stub";
    const bulk = (endpointNumber, direction) => ({ endpointNumber, direction, type: "bulk", packetSize: MAX_PACKET });
    const intf = (interfaceNumber, interfaceClass, interfaceSubclass, interfaceProtocol, endpoints) => ({
      interfaceNumber,
      alternates: [{ alternateSetting: 0, interfaceClass, interfaceSubclass, interfaceProtocol, endpoints }],
    });
    this.configuration = {
      configurationValue: 1,
      interfaces: [intf(0, 0xff, 0, 0, []), intf(TMC_INTERFACE, 0xfe, 3, 1, [bulk(1, "in"), bulk(2, "out")])],
    };
    this.configurations = [this.configuration];
    this.opened = false;
    this.log = []; // open, close, claimInterface and releaseInterface calls
    this.sent = []; // commands that reached the instrument
    this.busy = false; // accepts no data (NAK)
    this.driver = false; // held by a driver of the operating system
    this.resetState();
  }

  resetState() {
    this.claimed = new Set();
    this.waiting = []; // transferIn() calls: { length, parts, size, resolve, reject }
    this.packets = []; // sent by the instrument, not asked for yet
    this.blocked = []; // transferOut() calls while busy
  }

  async open() {
    await usbCall();
    if (this.opened) return;
    this.log.push("open");
    this.opened = true;
  }

  async close() {
    if (!this.opened) return;
    this.opened = false;
    const pending = [...this.waiting, ...this.blocked];
    const { packets } = this;
    this.resetState();
    this.packets = packets;
    for (const { reject } of pending) reject(domError("AbortError", "The transfer was cancelled."));
    await usbCall();
    this.log.push("close");
  }

  check(claimed = true) {
    if (!this.opened) throw domError("InvalidStateError", "The device must be opened first.");
    if (claimed && !this.claimed.has(TMC_INTERFACE)) throw domError("NotFoundError", "Interface is not claimed.");
  }

  async claimInterface(number) {
    this.check(false);
    await usbCall();
    if (this.driver) throw domError("NetworkError", "Unable to claim interface.");
    this.log.push(`claim ${number}`);
    this.claimed.add(number);
  }

  async releaseInterface(number) {
    this.check(false);
    await usbCall();
    this.log.push(`release ${number}`);
    this.claimed.delete(number);
  }

  async controlTransferIn({ requestType, recipient, request, index }, length) {
    this.check(recipient !== "device");
    if (requestType !== "class" || recipient === "device") return { status: "stall" };
    if (recipient === "interface" && index !== TMC_INTERFACE) throw domError("NotFoundError", "No such interface.");
    await usbCall();
    const answer = new Uint8Array(length);
    answer[0] = 1;
    if (request === 3) answer[0] = 0x81; // INITIATE_ABORT_BULK_IN: no transfer in progress
    if (request === 7) answer[14] = 0b110; // GET_CAPABILITIES: USB488, REN_CONTROL
    return { status: "ok", data: new DataView(answer.buffer) };
  }

  async transferOut(endpointNumber, data) {
    this.check();
    if (endpointNumber !== 2) throw domError("NotFoundError", "No such endpoint.");
    const bytes = data.slice(); // a copy, as the caller may reuse its buffer
    if (this.busy) await new Promise((resolve, reject) => this.blocked.push({ resolve, reject }));
    await usbCall();
    this.receive(bytes);
    return { status: "ok", bytesWritten: bytes.length };
  }

  transferIn(endpointNumber, length) {
    return new Promise((resolve, reject) => {
      this.check();
      if (endpointNumber !== 1) throw domError("NotFoundError", "No such endpoint.");
      this.waiting.push({ length, parts: [], size: 0, resolve, reject });
      this.pump();
    });
  }

  // Each transfer ends when it is full, or with a packet that is not full.
  pump() {
    while (this.waiting.length && this.packets.length) {
      const transfer = this.waiting[0];
      const packet = this.packets.shift();
      transfer.parts.push(...packet);
      transfer.size += packet.length;
      if (transfer.size < transfer.length && packet.length === MAX_PACKET) continue;
      this.waiting.shift();
      const status = transfer.size > transfer.length ? "babble" : "ok";
      const data = new DataView(Uint8Array.from(transfer.parts.slice(0, transfer.length)).buffer);
      setTimeout(() => transfer.resolve({ status, data }), 0);
    }
  }

  receive(bytes) {
    const header = new DataView(bytes.buffer, bytes.byteOffset);
    const size = header.getUint32(4, true);
    if (bytes[0] === 1) {
      this.command = (this.command ?? "") + String.fromCharCode(...bytes.subarray(12, 12 + size));
      if (!(bytes[8] & 1)) return;
      const command = this.command.trim();
      this.command = "";
      this.sent.push(command);
      this.execute(command);
    } else {
      this.request = { tag: bytes[1], size };
      this.answerRequest();
    }
  }

  execute(command) {
    this.answer = null;
    if (command === "*IDN?") this.answer = new TextEncoder().encode("MOCK,WebUSBStub,0,1.0\n");
    if (command.startsWith("FETC:ARR? ")) {
      const n = parseInt(command.slice(10), 10);
      this.answer = new Uint8Array(n + 1);
      for (let i = 0; i < n; i++) this.answer[i] = 0x41 + ((i * 7 + (i >> 8)) % 26);
      this.answer[n] = 0x0a;
    }
  }

  lateAnswer() {
    this.answer = new TextEncoder().encode("slow\n");
    this.answerRequest();
  }

  answerRequest() {
    if (!this.answer || !this.request) return;
    const { tag, size } = this.request;
    this.request = null;
    const part = this.answer.subarray(0, size);
    this.answer = this.answer.length > size ? this.answer.subarray(size) : null;
    const message = new Uint8Array(12 + Math.ceil(part.length / 4) * 4);
    const header = new DataView(message.buffer);
    message.set([2, tag, ~tag & 0xff]);
    header.setUint32(4, part.length, true);
    message[8] = this.answer ? 0 : 1;
    message.set(part, 12);
    for (let i = 0; i <= message.length; i += MAX_PACKET) this.packets.push(message.subarray(i, i + MAX_PACKET));
    this.pump();
  }
}
