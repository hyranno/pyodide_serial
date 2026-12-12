# Using pyodide_serial

## What works

PyVISA scripts with pyvisa-py (`@py`) and `ASRL` resources, and pyserial scripts, run unchanged in
JupyterLite and PyScript:

```python
import pyvisa

rm = pyvisa.ResourceManager("@py")
inst = rm.open_resource("ASRLCOM3::INSTR", read_termination="\n", write_termination="\n")
print(inst.query("*IDN?"))
```

The browser needs the Web Serial API and JSPI: a recent Chrome, Edge or Firefox on a desktop computer.
The page must be served with `https://`, or from `localhost`.

## Names of ports

A browser does not tell which port is `COM3`, and lists only the ports that the user has permitted for the site.
When it is not clear which port is meant, a button appears in the output of the cell; it opens the browser's
dialog to choose a port.

| Name (pyserial) | Resource (PyVISA) | Port |
|---|---|---|
| `COM3`, `/dev/ttyUSB0`, ... | `ASRLCOM3::INSTR` | the only permitted port; otherwise the user chooses, once until the kernel restarts |
| `webserial-1a86-55d3` | `ASRLwebserial-1a86-55d3::INSTR` | the device with these USB vendor and product IDs; if it is not permitted yet, the user chooses among such devices |
| `webserial` | `ASRLwebserial::INSTR` | the user always chooses |

`rm.list_resources()` and `serial.tools.list_ports.comports()` list the permitted ports with names of the second kind.
A second device with the same IDs gets `-2` at the end, and a port that is not USB is `webserial-other`.

If `COM3` opens the wrong port, choose another one for it:

```python
import pyodide_serial

pyodide_serial.select_port("COM3")
```

## Adding it to a JupyterLite site

Put the wheel in the site, and let the kernel install it at start. `jupyter_lite_config.json`:

```json
{ "PipliteAddon": { "piplite_urls": ["pyodide_serial-0.0.0-py3-none-any.whl"] } }
```

`jupyter-lite.json`:

```json
{
  "jupyter-lite-schema-version": 0,
  "jupyter-config-data": {
    "litePluginSettings": {
      "@jupyterlite/pyodide-kernel-extension:kernel": {
        "loadPyodideOptions": {
          "packages": ["../../../../pypi/pyodide_serial-0.0.0-py3-none-any.whl"]
        }
      }
    }
  }
}
```

It is then active in every notebook, which installs the rest as on a PC: `%pip install pyvisa pyvisa-py pyserial`.

In a site without these settings, a notebook can install the package itself. Nothing activates it then,
so it needs `import pyodide_serial; pyodide_serial.activate()` before opening a port.

## PyScript

Add the package to `packages` of the configuration, and call `pyodide_serial.activate()` first.
The button appears in the element with the ID `pyodide-serial`, or at the end of the page.

Python can wait for a port only in code that PyScript runs asynchronously: the script itself (without
`async="false"`), and event handlers defined with `async def`.

A page with its own button can call `navigator.serial.requestPort()` in JavaScript;
`pyodide_serial.port_name(port)` returns the name of that port.

## Differences from pyserial on a PC

- Not supported by Web Serial, so they raise `ValueError`: `xonxoff`, mark and space parity, 5 and 6 data bits,
  and 1.5 stop bits.
- Changing the baud rate or another setting of an open port closes it and opens it again, which turns DTR and RTS
  off and on. Boards that restart on DTR, such as many Arduino boards, restart again.
- While Python is busy computing, received data waits in a buffer of 64 KiB, and more than that may be lost.
  During `time.sleep()` and reads, the package keeps receiving without this limit.
