// The button that opens the browser's port dialog: requestPort() needs a click, and a page (not a worker).
(() => {
  const CHANNEL = "pyodide_serial";

  // Also runs in the page as text (see fromPage), so it must not use anything outside itself.
  async function request(button, filters) {
    const status = button.nextElementSibling;
    button.disabled = true;
    try {
      const port = await navigator.serial.requestPort(filters.length ? { filters } : {});
      const ports = await navigator.serial.getPorts();
      status.textContent = "Chosen";
      return { index: ports.indexOf(port), count: ports.length, error: null };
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
    // Python runs on the page's main thread (PyScript).
    inThisThread(filters, timeoutMs, parent) {
      const p = document.createElement("p");
      const button = document.createElement("button");
      button.textContent = "Choose a serial port";
      p.append(button, " ", document.createElement("span"));
      parent.append(p);
      return withTimeout(timeoutMs, (done, stopTimer) => {
        button.onclick = async () => {
          stopTimer();
          done(await request(button, filters));
        };
        return () => {
          button.disabled = true;
        };
      });
    },

    // Python runs in a worker (JupyterLite): the page runs `onclick` and answers over a channel.
    fromPage(id, filters, timeoutMs) {
      const answer = withTimeout(timeoutMs, (done) => {
        const channel = new BroadcastChannel(CHANNEL);
        channel.onmessage = ({ data }) => {
          if (data && data.id === id) done(data);
        };
        return () => channel.close();
      });
      const onclick = `(async (button) => {
        const answer = await (${request})(button, ${JSON.stringify(filters)});
        const channel = new BroadcastChannel(${JSON.stringify(CHANNEL)});
        channel.postMessage({ ...answer, id: ${JSON.stringify(id)} });
        channel.close();
      })(this)`;
      return { onclick, answer };
    },
  };
})();
