# Development setup

## Devcontainer

Open the repository in the devcontainer (`.devcontainer/`). It provides:

- Python 3 and [uv](https://docs.astral.sh/uv/)
- Node.js 26 (LTS), to run Pyodide with JSPI in integration tests
- `arduino-cli` with the ESP32 core (`esp32:esp32`), for the firmware of the development board
- Playwright's headless Chromium and Firefox with their system libraries, for checks in a browser without a person
- a released Firefox in `/opt/firefox` (`firefox` on the PATH), as Playwright's Firefox is a patched build

After the container is created, `postCreateCommand` runs:

- `git config core.hooksPath .githooks`, which enables the pre-commit hook
- `uv sync`, which creates `.venv/` with the development dependencies
- `uv run playwright install --with-deps chromium-headless-shell firefox`, which installs the browsers
  to `~/.cache/ms-playwright/` and their system libraries with apt

Check the tools:

```sh
uv run pytest -q
uv run ruff check
node -e 'console.log(process.version, typeof WebAssembly.Suspending)'  # "function" when JSPI is available
arduino-cli core list
```

## Checks

The pre-commit hook (`.githooks/pre-commit`) and CI (`.github/workflows/ci.yml`) run the same checks:

```sh
uv run ruff check
uv run ruff format --check
uv run pytest -q
```

CI also runs the integration tests and builds the JupyterLite site: see [testing.md](testing.md).

## JupyterLite site for manual tests

`site/` holds a JupyterLite site to try the package in a browser.
It installs the package's wheel and activates it at kernel start (`site/jupyter-lite.json`).
`site/content/` holds its notebooks: `check-kernel.ipynb` shows the Python and Pyodide versions
and whether JSPI and Web Serial are available in the kernel; `board-checks.ipynb` is for the development board.

Build it:

```sh
uv build --wheel
cd site
uv run jupyter lite build
```

The output goes to `site/_output/` (not committed).
The kernel (`jupyterlite-pyodide-kernel`) loads Pyodide from the jsDelivr CDN at run time,
so the browser needs Internet access. Its version is in the built files:

```sh
grep -rhoE 'cdn\.jsdelivr\.net/pyodide/v[0-9.a-z]+' _output | sort -u
```

Serve it:

```sh
cd site
uv run jupyter lite serve
```

Then open <http://localhost:8123/> in Chrome or Edge.
VS Code forwards the port from the devcontainer, so a browser on the host (e.g. Windows) can open it.
Web Serial needs a secure context; `localhost` is one.

The port is set to 8123 in `site/jupyter_lite_config.json`, not the default 8000,
to avoid the cache and service worker of other sites served earlier at `localhost:8000`.
If the browser still shows another page, clear the site data in DevTools
(Application → Storage → Clear site data) and reload, or pass another port with `--port`.

The warning `install jupyterlab_server to load translations` is harmless: only the UI translations are skipped.

The Claude Code bash sandbox gives each command its own network,
so a server started there cannot be reached from the browser. Start `jupyter lite serve` in a normal terminal.

## Phase 1 prototype

`prototype/` holds throwaway code to check feasibility, with its own JupyterLite site (port 8124).
See [prototype/README.md](../../prototype/README.md).
`uv run python prototype/browser/run.py` runs its checks in headless Chromium and Firefox with a mock port;
the server and the browsers run in the same command, so it also works in the Claude Code sandbox. Technical findings are in [design-notes.md](design-notes.md).

## Development board

The board for checks with real hardware, its SCPI stub and how to write it: [dev-board.md](dev-board.md).
