// An open Web Serial port, used from Python through run_sync (see _bridge.py).
// A read loop moves what the port receives into a buffer, so that Python can wait for
// "n bytes or timeout" with one call, and nothing is lost while Python does something else.
(() => {
  const MAX_TIMER_MS = 2 ** 31 - 1; // setTimeout() fires at once above this
  const DRAIN_ON_CLOSE_MS = 5000;
  const ABORT_MS = 1000;

  // Resolve to true when the promise is fulfilled, false after ms.
  async function within(promise, ms) {
    let timer;
    const timeout = new Promise((resolve) => {
      timer = setTimeout(() => resolve(false), Math.min(ms, MAX_TIMER_MS));
    });
    try {
      return await Promise.race([promise.then(() => true), timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  async function ignoreErrors(promise) {
    try {
      await promise;
    } catch (e) {
      // e.g. the device is gone
    }
  }

  return class Transport {
    constructor(port) {
      this.port = port;
      this.chunks = [];
      this.size = 0;
      this.waiters = new Set();
      this.reader = null;
      this.cancelling = null;
      this.closing = false;
      this.closed = false;
      this.error = null; // why the port closed by itself
    }

    async open(options, dtr, rts) {
      await this.port.open(options);
      await ignoreErrors(this.setLines(dtr, rts)); // not every port has control lines
      this.loop = this.readLoop();
    }

    async readLoop() {
      // After an error that is not fatal (parity, framing, break, overrun), and after cancel(),
      // the port has a new stream. After a fatal one (the device is gone) it has none.
      let last = null;
      while (!this.closing && this.port.readable && this.port.readable !== last) {
        last = this.port.readable;
        this.reader = last.getReader();
        try {
          for (;;) {
            const { value, done } = await this.reader.read();
            if (done) {
              // cancel() ends read() at once, but the port has its new stream only when the system
              // has discarded its buffer, which is when cancel() resolves.
              await ignoreErrors(this.cancelling);
              break;
            }
            this.chunks.push(value);
            this.size += value.length;
            this.notify();
          }
        } catch (e) {
          this.error = `${e.name}: ${e.message}`;
          if (e.name === "BufferOverrunError") console.warn("pyodide_serial: received data was lost", e);
        } finally {
          this.reader.releaseLock();
        }
      }
      this.error ??= "the browser ended the stream";
      this.closed = true;
      this.notify();
    }

    notify() {
      for (const check of [...this.waiters]) check();
    }

    // Resolve to true when n bytes are there or the port is closed, false after timeoutMs (< 0: never).
    // With 0, it still returns to the event loop once, so that the read loop can catch up.
    wait(n, timeoutMs) {
      return new Promise((resolve) => {
        let timer = null;
        const finish = (result) => {
          clearTimeout(timer);
          this.waiters.delete(check);
          resolve(result);
        };
        const check = () => {
          if (this.size >= n || this.closed) finish(true);
        };
        if (timeoutMs >= 0 && timeoutMs <= MAX_TIMER_MS) timer = setTimeout(() => finish(false), timeoutMs);
        this.waiters.add(check);
        check();
      });
    }

    // Take everything out of the buffer.
    take() {
      const out = new Uint8Array(this.size);
      let pos = 0;
      for (const chunk of this.chunks) {
        out.set(chunk, pos);
        pos += chunk.length;
      }
      this.chunks = [];
      this.size = 0;
      return out;
    }

    async cancelReader() {
      if (!this.reader) return;
      this.cancelling = this.reader.cancel();
      await this.cancelling;
    }

    // Also drops what the browser and the system hold: cancel() discards their buffers,
    // and the read loop goes on with the port's new stream.
    async discardInput() {
      await ignoreErrors(this.cancelReader());
      this.take();
    }

    // Resolve to false after timeoutMs (< 0: never; 0: do not wait, the browser queues the data).
    async write(bytes, timeoutMs) {
      const writer = this.getWriter();
      try {
        const written = writer.write(bytes);
        if (timeoutMs === 0) {
          ignoreErrors(written);
          return true;
        }
        if (timeoutMs < 0) {
          await written;
          return true;
        }
        if (await within(written, timeoutMs)) return true;
        ignoreErrors(written);
        await within(ignoreErrors(writer.abort()), ABORT_MS);
        return false;
      } finally {
        writer.releaseLock();
      }
    }

    getWriter() {
      const writable = this.port.writable;
      if (!writable) throw new DOMException(this.error ?? "The port is closed.", "NetworkError");
      return writable.getWriter();
    }

    // Closing or aborting the stream is the only way to drain or discard the transmit buffer;
    // the port then has a new stream.
    async drain() {
      const writer = this.getWriter();
      try {
        await writer.close();
      } finally {
        writer.releaseLock();
      }
    }

    async discardOutput() {
      const writer = this.getWriter();
      try {
        await within(ignoreErrors(writer.abort()), ABORT_MS);
      } finally {
        writer.releaseLock();
      }
    }

    // Set both lines without passing through "DTR off, RTS on", which resets ESP32 boards.
    // DTR comes last: Windows' usbser.sys sends a change of RTS only with the next write of DTR.
    // With hardware flow control, the driver owns RTS (rts is null).
    async setLines(dtr, rts) {
      if (rts) await this.port.setSignals({ dataTerminalReady: dtr });
      if (rts !== null && rts !== undefined) await this.port.setSignals({ requestToSend: rts });
      await this.port.setSignals({ dataTerminalReady: dtr });
    }

    async setRts(rts, dtr) {
      await this.port.setSignals({ requestToSend: rts });
      await this.port.setSignals({ dataTerminalReady: dtr }); // for usbser.sys, as above
    }

    setSignals(signals) {
      return this.port.setSignals(signals);
    }

    getSignals() {
      return this.port.getSignals();
    }

    async close() {
      this.closing = true;
      // SerialPort.close() discards what is not sent yet, unlike closing a port on a PC.
      if (this.port.writable) await within(ignoreErrors(this.drain()), DRAIN_ON_CLOSE_MS);
      await ignoreErrors(this.cancelReader());
      await this.loop;
      // Closing turns DTR off, and usbser.sys leaves RTS on: turn both off in the safe order first.
      await ignoreErrors(this.setLines(false, false));
      await this.port.close();
    }
  };
})();
