// The button that opens the browser's dialog to choose a serial port or a USB device:
// requestPort() and requestDevice() need a click, and a page (not a worker).
(() => {
  const CHANNEL = "pyodide_serial";
  const KINDS = {
    serial: { what: "serial port", api: "serial", request: "requestPort", list: "getPorts" },
    usb: { what: "USB device", api: "usb", request: "requestDevice", list: "getDevices" },
  };

  // Also runs in the page as text (see fromPage), so it must not use anything outside itself.
  async function request(button, kind, filters) {
    const status = button.nextElementSibling;
    button.disabled = true;
    try {
      const api = navigator[kind.api];
      const chosen = await api[kind.request](filters.length ? { filters } : {});
      const all = await api[kind.list]();
      status.textContent = "Chosen";
      const { vendorId, productId, serialNumber } = chosen; // of a USB device
      return { index: all.indexOf(chosen), count: all.length, vendorId, productId, serialNumber, error: null };
    } catch (e) {
      const error = e.name === "NotFoundError" ? "the dialog was closed" : `${e.name}: ${e.message}`;
      status.textContent = error;
      return { error };
    }
  }

  function withTimeout(timeoutMs, start) {
    return new Promise((resolve) => {
      let stop = () => {};
      let timer = null;
      if (timeoutMs >= 0) {
        timer = setTimeout(() => {
          stop();
          resolve({ error: "nobody used the button in time" });
        }, timeoutMs);
      }
      stop = start((answer) => {
        clearTimeout(timer);
        stop();
        resolve(answer);
      }, () => clearTimeout(timer));
    });
  }

  return {
    what: (kind) => KINDS[kind].what,
    requestName: (kind) => `navigator.${KINDS[kind].api}.${KINDS[kind].request}`,

    // Python runs on the page's main thread (PyScript).
    inThisThread(kind, filters, timeoutMs, parent) {
      const p = document.createElement("p");
      const button = document.createElement("button");
      button.textContent = `Choose a ${KINDS[kind].what}`;
      p.append(button, " ", document.createElement("span"));
      parent.append(p);
      return withTimeout(timeoutMs, (done, stopTimer) => {
        button.onclick = async () => {
          stopTimer();
          done(await request(button, KINDS[kind], filters));
        };
        return () => {
          button.disabled = true;
        };
      });
    },

    // Python runs in a worker (JupyterLite): the page runs `onclick` and answers over a channel.
    fromPage(kind, id, filters, timeoutMs) {
      const answer = withTimeout(timeoutMs, (done) => {
        const channel = new BroadcastChannel(CHANNEL);
        channel.onmessage = ({ data }) => {
          if (data && data.id === id) done(data);
        };
        return () => channel.close();
      });
      const onclick = `(async (button) => {
        const answer = await (${request})(button, ${JSON.stringify(KINDS[kind])}, ${JSON.stringify(filters)});
        const channel = new BroadcastChannel(${JSON.stringify(CHANNEL)});
        channel.postMessage({ ...answer, id: ${JSON.stringify(id)} });
        channel.close();
      })(this)`;
      return { onclick, answer };
    },
  };
})();
