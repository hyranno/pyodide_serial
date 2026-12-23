# pyodide_serial

[日本語](https://github.com/hyranno/pyodide_serial/blob/main/README.ja.md)

pyserial-compatible **synchronous** serial ports over the [Web Serial API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API)
for [Pyodide](https://pyodide.org/) (JupyterLite, PyScript).

The goal is that an unmodified PyVISA script using pyvisa-py (`@py`) and an `ASRL` resource
runs in the browser just as it does on a PC.

`USB` resources (USBTMC instruments) also run, over the [WebUSB API](https://developer.mozilla.org/en-US/docs/Web/API/WebUSB_API),
but **only under conditions that serial ports do not have**:

- Windows: an administrator must replace the driver of a typical commercial instrument with WinUSB. Programs that use
  NI-VISA or the maker's VISA library then no longer find that instrument.
- Linux: an administrator must add a udev rule and keep the kernel's `usbtmc` module off the instrument.
- Firefox: not available, as it has no WebUSB.

If the instrument has a serial port (RS-232 or virtual COM port), using that instead is usually easier. Details:
[USB instruments](https://github.com/hyranno/pyodide_serial/blob/main/doc/usage.md#usb-instruments).

## Status

Experimental: the API may still change. Checked with a real device in Chrome on Windows, and with mock ports in
Chromium and Firefox on Linux. Real devices on Linux and in Firefox are not checked yet.
USBTMC is checked only with mock devices.

- Try it with your device: [demo](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=demo.ipynb) (read its note on permissions first)
- Check whether your device works, and what it needs: [device check](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=device-check.ipynb)
- How to use it: [doc/usage.md](https://github.com/hyranno/pyodide_serial/blob/main/doc/usage.md)
- For device makers, how to publish notebooks that control your device: [doc/device-sites.md](https://github.com/hyranno/pyodide_serial/blob/main/doc/device-sites.md)

## Development

See [doc/dev/setup.md](https://github.com/hyranno/pyodide_serial/blob/main/doc/dev/setup.md).

## License

Licensed under either of

- Apache License, Version 2.0 ([LICENSE-APACHE](https://github.com/hyranno/pyodide_serial/blob/main/LICENSE-APACHE))
- MIT license ([LICENSE-MIT](https://github.com/hyranno/pyodide_serial/blob/main/LICENSE-MIT))

at your option.

Copyright (c) 2026 hyranno and pyodide_serial contributors
