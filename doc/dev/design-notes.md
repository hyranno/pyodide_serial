# Design notes

Technical facts that constrain the design, found while checking feasibility (phase 1).
Versions: Pyodide 314.0.6, jupyterlite-pyodide-kernel 0.8.7, IPython 9.12, pyvisa 1.16.2,
pyvisa-py 0.8.1, pyserial 3.5.

## pyserial on Pyodide

- `import serial` works: `os.name` is `posix`, so `serial.Serial` is `serialposix.Serial`
  (unusable, but the import succeeds).
- `import serial.tools.list_ports` fails with `ImportError: Sorry: no implementation for your platform`.

## pyvisa-py's ASRL session (`pyvisa_py/serial.py`)

- It imports `serial` and `from serial.tools.list_ports import comports` when `pyvisa_py.highlevel` is imported,
  i.e. at the first `ResourceManager("@py")`. On failure it registers ASRL INSTR as unavailable.
  So `serial.tools.list_ports` must work before then, or the session must be registered again:
  re-importing `pyvisa_py.serial` registers it again (with a warning), and a `ResourceManager`
  created before then can open ASRL resources afterwards.
- It opens ports with `serial.serial_for_url(board, timeout=..., write_timeout=...)`, where `board` is
  the part between `ASRL` and `::INSTR` (`COM` is prepended only on Windows, which Pyodide is not).
  `ASRLwebserial::INSTR`, `ASRLwebserial0::INSTR`, `ASRLCOM3::INSTR` and `ASRL/dev/ttyUSB0::INSTR` all parse,
  with `board` `webserial`, `webserial0`, `COM3` and `/dev/ttyUSB0`.
- `list_resources()` returns `ASRL<device>::INSTR` for each `comports()` entry.
- It sets the baud rate and other settings **after** opening the port (`baud_rate=` of `open_resource`).
  Web Serial cannot change the settings of an open port, so the port is opened at the first I/O
  (and reopened if a setting changes later). Reopening toggles DTR/RTS (see "DTR and RTS").
- It reads **one byte at a time** (`interface.read(1)`). Reads must be served from a Python-side buffer
  without calling into JavaScript; with that, 1 Mbps (about 100 kB/s) is reached with a mock port.

## Choosing a port

- `requestPort()` exists only in the page (Window) and needs a user gesture; the kernel runs in a worker.
- While Python waits in `run_sync`, output sent by the kernel is still shown. A `text/html` output with a
  button whose `onclick` calls `requestPort()` works in JupyterLite (output of the current session is
  trusted), so no extension such as anywidget is needed. Checked with Chrome 158 on Windows.
- The page sends the chosen port's index in its `getPorts()` to the worker over a `BroadcastChannel`;
  the worker's `getPorts()` has the same ports in the same order. The worker must listen before the button
  is shown, and must call `getPorts()` only after the answer, since the chosen port may be new.
- `getInfo()` of a port that is not USB (e.g. a built-in COM1) is `{}`, so the index, not the USB IDs,
  identifies the port.

- The index is only valid at that moment: with the board, the CH343P was `getPorts()[1]` until the board's second
  port was permitted, then `[2]`. So a name such as `webserial1` may mean another port later;
  the checks with the board look ports up by vendor ID each time.

## DTR and RTS

Measured with the [development board](dev-board.md) and Chrome 158 on Windows (2026-12-12), the CH343P with WCH's
driver and with Windows' CDC driver (`usbser.sys`), and the ESP32-S3's own USB with `usbser.sys`.

- On the auto-program circuit of ESP32 boards, "DTR off, RTS on" resets the chip.
- Opening a port turns both lines on in one request. Closing it turns off only DTR with `usbser.sys`:
  the device is left with "DTR off, RTS on".
- `setSignals({ dataTerminalReady, requestToSend })` changes DTR first, then RTS.
- `usbser.sys` sends a change of RTS only with the next write of DTR, even one that does not change DTR
  (esptool works around this too). So with it, turning both off in one `setSignals()` leaves "DTR off, RTS on",
  and turning both on again leaves "DTR on, RTS off".
- Safe order, which avoids "DTR off, RTS on" with both behaviors: to turn both off, RTS then DTR;
  to turn both on, DTR, RTS, then DTR again. Turn both off this way before closing.
  With the board: no reset with either driver, when opening, closing or changing both lines.
- The browser's order is not usable with the CH343P on `usbser.sys`: every close and open reset the chip
  (6 of 6); opening with both lines off held it in reset (no answer); turning both off and on again
  started it in the download mode. Closing the port and opening it in the safe order brought it back.
- With WCH's driver, none of open, close and `setSignals()` (both lines in one call) reset the chip,
  even in the browser's order.
- A TinyUSB device such as the stub sends nothing while DTR is off.

## Throughput with the board

Same setup, 16 KiB responses through pyvisa-py, no byte lost in any run:

| Port | Driver | Responses | Rate |
|---|---|---|---|
| CH343P, 115200 bps | WCH / `usbser.sys` | 10 | 11.5 / 11.4 kB/s |
| CH343P, 1 Mbps | WCH / `usbser.sys` | 100 | 98-99 / 95 kB/s |
| The chip's own USB | `usbser.sys` | 100 | 383-452 kB/s |

## Loading the package at kernel start

- The JupyterLite Pyodide kernel passes `loadPyodideOptions` (site setting of
  `@jupyterlite/pyodide-kernel-extension:kernel`) to `loadPyodide`; its `packages` are installed before
  the kernel starts. A wheel URL is resolved against the kernel worker's location.
- The browser may keep using an old wheel from its HTTP cache after the site is updated: if the server sends only
  `Last-Modified`, as `jupyter lite serve` does by default, the browser guesses how long the copy is fresh, and
  Ctrl+Shift+R does not cover requests from the kernel worker. The wheel's URL must change with its contents (a new
  version), or the server must send `Cache-Control: no-cache`.
- `.pth` files of such wheels are **not** processed.
- Files under the wheel's `<name>.data/data/` are installed relative to `/`, so `etc/ipython/ipython_config.py`
  becomes `/etc/ipython/ipython_config.py`, which IPython reads as a system config directory.
  `pyodide_kernel` starts IPython with `LitePythonShellApp.initialize()`, which runs
  `c.InteractiveShellApp.exec_lines`. This runs code at kernel start without any line in the notebook.
- pyserial may be installed after the kernel starts (`%pip install`), so activation at start installs
  a `sys.meta_path` finder that patches pyserial when it is imported.

## PyScript (main thread)

`prototype/browser/run_pyscript.py` runs the phase 1 checks with PyScript 0.7.31 (Pyodide 314.0.2) on the
main thread, in headless Chromium 159 and Firefox 159, with the mock port (2026-12-08).

- `run_sync` needs Python to be entered through a promising (JSPI) call. PyScript runs a `<script type="py">`
  with `runPythonAsync` (promising) by default, so `run_sync`, pyvisa-py and the 16 KiB responses work at the
  top level as in the kernel worker. With `async="false"` it uses `runPython`, and `run_sync` raises
  `RuntimeError: Cannot stack switch because the Python entrypoint was a synchronous function`.
- Event handlers (`py-click`, `pyscript.when`) are called as plain functions: `run_sync` raises the same error
  in a `def` handler, but works in an `async def` handler (it runs as an asyncio task, whose steps are promising).
  The package must say so in its error message ("make the handler `async def`").
- While Python waits in `run_sync` on the main thread, the page stays responsive (JSPI suspends the
  WebAssembly stack and returns to the event loop): a button added to the DOM by the waiting call can be
  clicked, and its `onclick` can call `requestPort()` directly, with no channel to a worker.
  The prototype adds the button to `#webserial-proto-output`, or to `document.body`.
- A site can activate the package without a line in the user's script: a JS module imports `hooks` from
  PyScript's `core.js` and adds the activation code to `hooks.main.codeBeforeRun` and `codeBeforeRunAsync`.
- A `config` attribute on a `<script type="py">` added to the DOM by a script is ignored: the config must be
  on a script in the page's HTML.
- Packages in the config's `packages` (pyvisa, pyvisa-py, pyserial and a wheel by relative URL) install with
  micropip; PyScript warns that it does not know whether Pyodide 314.0.2 supports them, which is harmless.

## Pyodide in Node.js

- Node.js 26 runs Pyodide with JSPI; `run_sync` works in `runPythonAsync`.
- Node.js's `fetch` ignores `HTTPS_PROXY` unless `NODE_USE_ENV_PROXY=1` is set.

## Headless browsers (Playwright)

`prototype/browser/run.py` runs the phase 1 checks in Playwright's headless Chromium 159 and Firefox 159
on Linux, with the mock port (2026-12-08).

- Both pass steps 1-6 and 8. Firefox 159 has JSPI (`can_run_sync()` is true) and `navigator.serial`
  in the kernel worker; its page-side `requestPort()` (a real dialog) is not checked, since the runner
  puts a fake `navigator.serial` in the page.
- A released Firefox 162 (Linux, headless, driven over WebDriver BiDi as `moz-firefox`) passes the same steps,
  and steps 1-6 and 9 on PyScript (2026-12-08). It has `WebAssembly.Suspending` and `navigator.serial` in the
  page and in workers, with the prefs `dom.webserial.enabled` and `dom.webserial.gated` true and
  `javascript.options.wasm_js_promise_integration` true.
- Firefox's Web Serial is gated by a site permission add-on, as Web MIDI is: by Mozilla's announcement, the first
  `requestPort()` of a site shows the add-on prompt before the port chooser. On `localhost`, a click that calls
  `requestPort()` showed the port chooser at once ("Allow localhost:PORT to access your serial ports?").
  The add-on prompt on a real site and the chooser with a real port still need a check by a person.
- Over WebDriver BiDi, Playwright's `proxy` option does not reach the workers (the kernel worker fails to load
  Pyodide with `NS_ERROR_UNKNOWN_HOST`). The runner also sets the proxy with Firefox prefs; the `proxy`
  option still answers the proxy's authentication.
- A mock that schedules one `setTimeout` per chunk reorders bytes now and then (often in Firefox, at 1 Mbps):
  timers with close deadlines do not always fire in order. The mock port sends from one queue with one timer.
- In headless Chromium only: with Run All (`notebook:run-all-cells`), the page's answer to the button of
  step 3 reaches the kernel worker only after the cell ends, so `open_resource("ASRLwebserial::INSTR")` times out.
  A `BroadcastChannel` listener made earlier in the worker gets the message, but only when the cell has ended,
  while `setTimeout` still fires during `run_sync`. Running the same cells one at a time (as Shift+Enter),
  or through `kernel.requestExecute()` from the page (one request or several queued), works.
  The runner runs cells one at a time; `--run-all` reproduces the problem. In a desktop Chrome 158 on Windows,
  Run All of `phase1-checks.ipynb` works (2026-12-08), so this is taken as a quirk of the headless browser
  or of Playwright, not a problem for users.
- The kernel ignores cells sent before it is ready, without an error: wait until the kernel's status is
  `idle` before running cells.
- Behind an authenticating proxy, Playwright's Firefox fails the fetches of JupyterLite's service worker
  (Pyodide from the CDN). The runner blocks the service worker in Firefox; the kernel then cannot read the
  site's files from `/drive`, so `browser-checks.ipynb` fetches its modules over HTTP.
- Importing `webserial_proto._port` before `serial` fails with a circular import (the import of `serial`
  runs the finder, which imports `_port` again). Phase 2 should not patch from inside the module being imported.
