# Testing

| What | Command | Needs | In CI |
|---|---|---|---|
| Unit tests on CPython: timeouts, buffers, names, activation, pyvisa-py | `uv run pytest` | nothing | yes |
| On Pyodide in Node.js: the same path down to JavaScript streams | `tests/node/` | the wheel, Internet | yes |
| In headless browsers: choosing a port and a USB device from JupyterLite and PyScript | `tests/browser/` | Playwright's browsers, Internet | Chromium |
| The device check of the demo site, with simulated devices | `uv run pytest`, `tests/node/` | as above | yes |
| With real ports | `site/content/board-checks.ipynb` | the development board, a person | no |

USB instruments have been tested only with mocks: `site/content/usbtmc.ipynb` is for trying a real one.

All but the last use mock ports. `tests/node/mock_port.mjs` follows the Web Serial specification where the package
depends on it, such as when the port gets a new stream; extend it when a real port is found to behave differently.
`tests/node/mock_usb.mjs` does the same for WebUSB, with a USBTMC instrument.

## On Pyodide in Node.js

```sh
uv build --wheel
cd tests/node
npm ci
node run.mjs
```

`run.mjs` installs the wheel as a site does, and runs `checks.py`.
In the Claude Code sandbox, set `NODE_USE_ENV_PROXY=1` so that Node.js uses the proxy.

## In headless browsers

```sh
uv run python tests/browser/run.py                # builds, then Chromium and Firefox
uv run python tests/browser/run.py moz-firefox    # a released Firefox, /opt/firefox in the devcontainer
```

The script serves the site itself, so it also works in the Claude Code sandbox.
The page's `requestPort()` and `requestDevice()` are mocks: the browser's own dialogs need a person.

## The device check

`site/content/device_check.py` judges users' devices. `tests/test_device_check.py` has simulated devices for its
verdicts (restarts when opened, loses bytes, echoes, ...): add one when a real device is judged wrongly.
With the [development board](dev-board.md), run `device-check.ipynb` on the site built as below; both ports must be `OK`.

## With the development board

Connect the [development board](dev-board.md) to the computer that runs the browser. In a normal terminal:

```sh
uv build --wheel
cd site
uv run jupyter lite build
uv run jupyter lite serve
```

Open `board-checks.ipynb` at <http://localhost:8123/> and run its cells in order. The last line must be `RESULT: OK`.
Repeat it for each browser (Chrome or Edge, Firefox), operating system (Windows, Linux) and, on Windows, with both
drivers of the CH343P (Windows' own and WCH's).
