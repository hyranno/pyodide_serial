# pyodide_serial

[日本語](README.ja.md)

pyserial-compatible **synchronous** serial ports over the [Web Serial API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API)
for [Pyodide](https://pyodide.org/) (JupyterLite, PyScript).

The goal is that an unmodified PyVISA script using pyvisa-py (`@py`) and an `ASRL` resource
runs in the browser just as it does on a PC.

## Status

Experimental, and not published on PyPI yet. It works in Chromium and Firefox with mock ports;
the checks with real hardware are in progress.

How to use it: [doc/usage.md](doc/usage.md).

## Development

See [doc/dev/setup.md](doc/dev/setup.md).

## License

Licensed under either of

- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE))
- MIT license ([LICENSE-MIT](LICENSE-MIT))

at your option.

Copyright (c) 2026 hyranno and pyodide_serial contributors
