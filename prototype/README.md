# Phase 1 prototype

Throwaway code to check that the project is feasible: a pyserial-compatible synchronous port over
Web Serial, used by PyVISA (pyvisa-py) in the JupyterLite Pyodide kernel.
The package (`src/pyodide_serial`) is designed again from what is learned here.
Technical findings are kept in [doc/dev/design-notes.md](../doc/dev/design-notes.md).

## Layout

| Path | Contents |
|---|---|
| `webserial_proto/` | The prototype package: `transport.js` (read loop and buffer), `_port.py` (pyserial `SerialBase` subclass, `comports`, `serial_for_url`), `__init__.py` (activation at kernel start) |
| `webserial_proto/ipython_config.py` | Installed to `/etc/ipython/` by the wheel, so that the kernel activates the prototype at start |
| `checks/check.py` | Checks through `pyvisa.ResourceManager("@py")`: resource names, `*IDN?`, 16 KiB responses |
| `checks/mock_port.mjs` | A mock Web Serial port with an SCPI stub, standing in for the development board |
| `node/` | Runs the checks on Pyodide in Node.js with the mock port |
| `browser/run.py` | Runs the checks in headless Chromium and Firefox (Playwright) with the mock port |
| `checks/browser_checks.py` | The steps that `browser/run.py` runs through `site/content/browser-checks.ipynb` |
| `pyscript/` | A PyScript page that runs the same checks on the main thread (step 9), and checks `run_sync` in event handlers |
| `browser/run_pyscript.py` | Runs `pyscript/` in headless Chromium and Firefox |
| `site/` | A JupyterLite site that loads the prototype's wheel at kernel start, with `phase1-checks.ipynb` (manual) and `browser-checks.ipynb` (for `browser/run.py`) |

## Build the wheel

Both the Node.js runner and the site use it:

```sh
cd prototype
uv build --wheel -o dist .
```

## Run the checks in Node.js

Node.js 26 has JSPI enabled, so `run_sync` works as in Chrome.

```sh
cd prototype/node
npm install
node run.mjs              # 115200 and 1000000 bps
node run.mjs 1000000      # only 1 Mbps
```

In the Claude Code sandbox, set `NODE_USE_ENV_PROXY=1` so that Node.js uses the proxy
(Pyodide downloads packages from the jsDelivr CDN and PyPI), and `npm_config_cache` to a writable directory.

## Run the checks in the browser

```sh
cd prototype/site
uv run --project ../.. jupyter lite build
uv run --project ../.. jupyter lite serve      # http://localhost:8124/
```

`--project ../..` runs JupyterLite from the repository's environment: without it, uv finds
`prototype/pyproject.toml` (the prototype's wheel) and creates `prototype/.venv` without JupyterLite.

`site/jupyter_lite_config.json` makes the server send `Cache-Control: no-cache`, so that the browser does not
keep an old wheel after a rebuild (see "Loading the package at kernel start" in the design notes).

Open `phase1-checks.ipynb` in Chrome or Edge and run all cells.
The site loads the wheel from `/pypi/`, so it must be served at the root of the origin.
As with the main site, start the server in a normal terminal, not in the Claude Code sandbox.

## Run the checks with the board

With the [development board](../doc/dev/dev-board.md) connected to the computer that runs the browser,
build and serve the site as above, open `board-checks.ipynb` and run its cells in order.
It covers the bulk responses (step 6) and DTR/RTS (step 7) on both ports of the board.

`node/run_board.mjs` runs the same checks with a mock board (`checks/mock_board.mjs`), to test the checks.
With `--usbser` the mock handles DTR/RTS as Windows' own CDC driver does (see "DTR and RTS" in the design notes).
Steps named "browser's order" are measurements for comparison (INFO); those named "safe order" must pass.

## Run the checks in headless browsers

`browser/run.py` runs the checks without a person, with Playwright's headless Chromium and Firefox
(installed by the devcontainer's `postCreateCommand`). From the repository root:

```sh
uv run python prototype/browser/run.py                       # build, then Chromium and Firefox
uv run python prototype/browser/run.py chromium --no-build   # one browser, without building
uv run python prototype/browser/run.py moz-firefox            # a released Firefox
```

`moz-firefox` drives a released Firefox (the devcontainer's `/opt/firefox`, or `--executable PATH`) over
WebDriver BiDi, since Playwright's own Firefox is a patched build. Like Firefox, it is only recorded.

It builds the wheel and the site, serves the site on `localhost` in the same process
(so it also works in the Claude Code sandbox), opens `browser-checks.ipynb`, runs its cells one at a
time and clicks the button of step 3. `--run-all` uses Run All instead, which breaks step 3 in the headless browser only
(see "Headless browsers" in the design notes). It prints the outputs of the notebook and a summary per browser,
and exits with 1 if a check fails in Chromium. Firefox's results are only recorded.

What it covers, with no board:

| Step | How |
|---|---|
| 1 `run_sync` | as in `phase1-checks.ipynb` |
| 2 `getPorts()` in the kernel worker | the browser's own `navigator.serial` (no permitted port) |
| 3 choosing a port with the button | the page gets a fake `navigator.serial` whose `requestPort()` resolves at once; checks the wiring from the button to the kernel (`BroadcastChannel`) |
| 4-6 | the mock port in the kernel worker, through `pyvisa.ResourceManager("@py")` |
| 8 activation at kernel start | as in `phase1-checks.ipynb` |

The real board, DTR/RTS and the browser's own port dialog still need a manual run of `phase1-checks.ipynb`.
The page loads Pyodide from the jsDelivr CDN and packages from PyPI; the browsers use the proxy in
`HTTPS_PROXY` if it is set. With a proxy, Firefox runs without JupyterLite's service worker.

## Run the checks on PyScript (main thread)

Step 9: the same Python code on the main thread, with PyScript 0.7.31 (Pyodide 314.0.2) from the jsDelivr CDN.
From the repository root:

```sh
uv run python prototype/browser/run_pyscript.py                       # build, then Chromium and Firefox
uv run python prototype/browser/run_pyscript.py chromium --no-build
uv run python prototype/browser/run_pyscript.py moz-firefox
```

It serves `prototype/` on `localhost` and opens two pages: `pyscript/index.html` runs `main.py`
asynchronously (PyScript's default) and `pyscript/sync.html` with `async="false"`.
The page activates the prototype with a PyScript hook (`pyscript/hooks.js`), not with a line in `main.py`.
After the checks, the runner clicks buttons that call the checks from event handlers
(`py-click` and `@when`, each with a plain function and an `async def`).
Some steps check that `run_sync` fails where it is expected to; they pass when it fails as expected.
To try it by hand, serve `prototype/` (e.g. `python -m http.server -d prototype`) and open `/pyscript/index.html`
in Chrome or Edge; without the runner's fake port, the checks need the board.
