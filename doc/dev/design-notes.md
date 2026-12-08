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
  (and reopened if a setting changes later). Reopening may toggle DTR/RTS; to be checked with the board.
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

## Loading the package at kernel start

- The JupyterLite Pyodide kernel passes `loadPyodideOptions` (site setting of
  `@jupyterlite/pyodide-kernel-extension:kernel`) to `loadPyodide`; its `packages` are installed before
  the kernel starts. A wheel URL is resolved against the kernel worker's location.
- `.pth` files of such wheels are **not** processed.
- Files under the wheel's `<name>.data/data/` are installed relative to `/`, so `etc/ipython/ipython_config.py`
  becomes `/etc/ipython/ipython_config.py`, which IPython reads as a system config directory.
  `pyodide_kernel` starts IPython with `LitePythonShellApp.initialize()`, which runs
  `c.InteractiveShellApp.exec_lines`. This runs code at kernel start without any line in the notebook.
- pyserial may be installed after the kernel starts (`%pip install`), so activation at start installs
  a `sys.meta_path` finder that patches pyserial when it is imported.

## Pyodide in Node.js

- Node.js 26 runs Pyodide with JSPI; `run_sync` works in `runPythonAsync`.
- Node.js's `fetch` ignores `HTTPS_PROXY` unless `NODE_USE_ENV_PROXY=1` is set.
