// A WebUSB device, used from Python through run_sync (see _usb_bridge.py).
// WebUSB has no timeouts and cannot cancel one transfer. A read that times out therefore stays pending, and the
// next read of the endpoint gets its data. A write or a control transfer that times out must not reach the device
// later, so it is aborted in the only way there is: by closing the device, and opening it again.
(() => {
  const MAX_TIMER_MS = 2 ** 31 - 1; // setTimeout() fires at once above this
  const CLOSE_MS = 1000;
  const shared = new WeakMap(); // one Device for each USBDevice, however many handles Python has

  // Resolve to true when the promise is settled, false after ms (0 or too long for a timer: never).
  async function settled(promise, ms) {
    const done = promise.then(() => true, () => true);
    if (ms === 0 || ms > MAX_TIMER_MS) return done;
    let timer;
    const timeout = new Promise((resolve) => {
      timer = setTimeout(() => resolve(false), Math.max(ms, 0));
    });
    try {
      return await Promise.race([done, timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  const bytesOf = (view) => (view ? new Uint8Array(view.buffer, view.byteOffset, view.byteLength) : new Uint8Array());

  class Device {
    constructor(device) {
      this.device = device;
      this.users = 0;
      this.claimed = new Map(); // interface number -> alternate setting
      this.reads = new Map(); // endpoint number -> { promise, length }
      this.closing = null;
    }

    async open() {
      this.users++;
      try {
        await this.closing;
        await this.device.open();
      } catch (e) {
        this.users--;
        throw e;
      }
    }

    // The last user closes the device, which also aborts the pending transfers.
    async close() {
      if (--this.users > 0) return;
      this.claimed.clear();
      this.reads.clear();
      this.closing = settled(this.device.close(), CLOSE_MS);
      await this.closing;
    }

    // Selecting the active configuration again would only reset the interfaces.
    async setConfiguration(value) {
      if (this.device.configuration?.configurationValue === value) return;
      await this.device.selectConfiguration(value);
      this.claimed.clear();
      this.reads.clear();
    }

    async claim(number) {
      await this.device.claimInterface(number);
      this.claimed.set(number, 0);
    }

    async release(number) {
      this.claimed.delete(number);
      await this.device.releaseInterface(number);
    }

    async setAlternate(number, alternate) {
      await this.device.selectAlternateInterface(number, alternate);
      this.claimed.set(number, alternate);
      this.reads.clear(); // selecting it has aborted them
    }

    async abortTransfers() {
      this.reads.clear();
      await settled(this.device.close(), CLOSE_MS);
      await this.device.open();
      for (const [number, alternate] of this.claimed) {
        await this.device.claimInterface(number);
        if (alternate) await this.device.selectAlternateInterface(number, alternate);
      }
    }

    // As libusb: ends when `length` bytes are there, or with a packet that is not full.
    // On timeout, returns what has arrived, with the status "timeout" if that is nothing.
    async read(endpoint, length, timeoutMs) {
      const end = performance.now() + timeoutMs;
      const out = new Uint8Array(length);
      let size = 0;
      let status = "ok";
      do {
        let read = this.reads.get(endpoint);
        if (!read) {
          read = { promise: this.device.transferIn(endpoint, length - size), length: length - size };
          this.reads.set(endpoint, read);
        }
        // At least 1 ms, as 0 means no timeout
        const left = timeoutMs === 0 ? 0 : Math.max(end - performance.now(), 1);
        if (!(await settled(read.promise, left))) {
          if (!size) status = "timeout";
          break;
        }
        if (this.reads.get(endpoint) === read) this.reads.delete(endpoint);
        const result = await read.promise;
        const bytes = bytesOf(result.data);
        const taken = bytes.subarray(0, length - size);
        out.set(taken, size);
        size += taken.length;
        if (taken.length < bytes.length) {
          // The earlier read, which timed out, was longer than this one: keep the rest for the next.
          const data = new DataView(bytes.slice(taken.length).buffer);
          const rest = { status: result.status, data };
          const missing = read.length - bytes.length;
          this.reads.set(endpoint, { promise: Promise.resolve(rest), length: data.byteLength + missing });
          break;
        }
        status = result.status;
        if (status !== "ok" || bytes.length < read.length) break;
      } while (size < length);
      return { status, data: out.subarray(0, size) };
    }

    write(endpoint, bytes, timeoutMs) {
      return this.finish(this.device.transferOut(endpoint, bytes), timeoutMs);
    }

    async controlIn(setup, length, timeoutMs) {
      const result = await this.finish(this.device.controlTransferIn(setup, length), timeoutMs);
      return { status: result.status, data: bytesOf(result.data) };
    }

    controlOut(setup, bytes, timeoutMs) {
      return this.finish(this.device.controlTransferOut(setup, bytes), timeoutMs);
    }

    async finish(transfer, timeoutMs) {
      if (await settled(transfer, timeoutMs)) return transfer;
      await this.abortTransfers();
      return { status: "timeout" };
    }

    clearHalt(direction, endpoint) {
      return this.device.clearHalt(direction, endpoint);
    }

    async reset() {
      this.reads.clear();
      await this.device.reset();
    }
  }

  return {
    of(device) {
      if (!shared.has(device)) shared.set(device, new Device(device));
      return shared.get(device);
    },
  };
})();
