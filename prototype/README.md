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
| `site/` | A JupyterLite site that loads the prototype's wheel at kernel start, with `phase1-checks.ipynb` |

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

Open `phase1-checks.ipynb` in Chrome or Edge and run all cells.
The site loads the wheel from `/pypi/`, so it must be served at the root of the origin.
As with the main site, start the server in a normal terminal, not in the Claude Code sandbox.
