// Phase 1 prototype: Web Serial transport used from Python through run_sync.
// A read loop keeps pulling chunks from the port into a buffer, so that no data is lost
// while Python is not reading. Python waits for "n bytes or timeout" with one run_sync call.
(() => {
  class Transport {
    constructor(port) {
      this.port = port;
      this.chunks = [];
      this.size = 0;
      this.waiters = [];
      this.error = null;
      this.closed = false;
      this.reader = null;
      this.loop = null;
    }

    async open(options, signals) {
      await this.port.open(options);
      if (signals) {
        try {
          await this.port.setSignals(signals);
        } catch (e) {
          // Some ports (e.g. mocks) do not support control lines.
        }
      }
      this.reader = this.port.readable.getReader();
      this.loop = this._readLoop();
    }

    async _readLoop() {
      try {
        for (;;) {
          const { value, done } = await this.reader.read();
          if (done) break;
          if (value && value.length) {
            this.chunks.push(value);
            this.size += value.length;
            this._notify();
          }
        }
      } catch (e) {
        this.error = e;
      } finally {
        try {
          this.reader.releaseLock();
        } catch (e) {
          // already released
        }
        this.closed = true;
        this._notify();
      }
    }

    _notify() {
      const waiters = this.waiters;
      this.waiters = [];
      for (const w of waiters) w();
    }

    // Resolve to true when at least n bytes are buffered or the port is closed,
    // false on timeout. timeoutMs < 0 waits forever.
    wait(n, timeoutMs) {
      return new Promise((resolve) => {
        let timer = null;
        const check = () => {
          if (this.size >= n || this.closed) {
            if (timer !== null) clearTimeout(timer);
            resolve(this.size >= n);
            return true;
          }
          return false;
        };
        if (check()) return;
        const waiter = () => {
          if (!check()) this.waiters.push(waiter);
        };
        this.waiters.push(waiter);
        if (timeoutMs >= 0) {
          timer = setTimeout(() => {
            this.waiters = this.waiters.filter((w) => w !== waiter);
            resolve(false);
          }, timeoutMs);
        }
      });
    }

    // Take up to max bytes (all when max < 0) out of the buffer.
    take(max) {
      const n = max < 0 ? this.size : Math.min(max, this.size);
      const out = new Uint8Array(n);
      let pos = 0;
      while (pos < n) {
        const c = this.chunks[0];
        const k = Math.min(c.length, n - pos);
        out.set(c.subarray(0, k), pos);
        pos += k;
        if (k === c.length) this.chunks.shift();
        else this.chunks[0] = c.subarray(k);
      }
      this.size -= n;
      return out;
    }

    clear() {
      this.chunks = [];
      this.size = 0;
    }

    async write(bytes) {
      const writer = this.port.writable.getWriter();
      try {
        await writer.write(bytes);
      } finally {
        writer.releaseLock();
      }
    }

    async setSignals(signals) {
      await this.port.setSignals(signals);
    }

    async getSignals() {
      return await this.port.getSignals();
    }

    async close() {
      if (this.reader) {
        try {
          await this.reader.cancel();
        } catch (e) {
          // ignore
        }
        await this.loop;
      }
      await this.port.close();
    }
  }

  return Transport;
})();
