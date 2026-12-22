# For device makers: notebooks that control your device

How to give your users a page where they connect your device and run Python, with nothing to install: a
[JupyterLite](https://jupyterlite.readthedocs.io/) site, which is static files on any web server.
What users see when they open a port is in [usage.md](usage.md).

## Scripts and libraries

Write them for a PC, with PyVISA or pyserial. The same code runs on both, so you can test it on a PC, and users can
move from the browser to a PC later.

- A Python library for your device should depend on `pyvisa` and `pyvisa-py`, or on `pyserial`, and **not** on
  `pyodide-serial`. That one belongs to the site.
- On Pyodide, only pure-Python wheels and the
  [packages built for Pyodide](https://pyodide.org/en/stable/usage/packages-in-pyodide.html) can be installed.
- Let the user pass the resource name, as it differs between PCs. For the browser, use a name with your device's USB
  IDs, such as `ASRLwebserial-1a86-55d3::INSTR`: the browser's dialog then offers only such devices.
  Many products share the IDs of a USB-to-serial chip, so also check the answer to `*IDN?` before anything else.
- Open the port once and keep it open. Opening, closing and changing the baud rate of an open port change DTR and RTS,
  which restarts some devices. PyVISA sets the baud rate just after opening, so `open_resource()` can do this twice:
  if your device restarts, wait until it is ready (`time.sleep()`) before the first command.

The [device check](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=device-check.ipynb)
tries a device and tells whether it restarts when the port is opened. To offer it to your users, copy
`device-check.ipynb` and `device_check.py` from [`site/content/`](../site/content/) to your site, and adapt the text.

## A minimal site

```text
mysite/
  jupyter-lite.json
  content/            notebooks and Python files for the users
  pypi/               wheels that the site provides
```

Put the wheels in `pypi/`: `pyodide_serial`, and everything that your notebooks install. For example, with the
versions that you tested:

```sh
python -m pip download --no-deps -d pypi pyodide-serial==X.Y.Z pyserial==3.5 pyvisa==1.16.2 pyvisa-py==0.8.1
```

`jupyter-lite.json` installs `pyodide_serial` when a kernel starts. It is then active without a line in the notebooks:

```json
{
  "jupyter-lite-schema-version": 0,
  "jupyter-config-data": {
    "litePluginSettings": {
      "@jupyterlite/pyodide-kernel-extension:kernel": {
        "loadPyodideOptions": {
          "packages": ["../../../../pypi/pyodide_serial-X.Y.Z-py3-none-any.whl"]
        }
      }
    }
  }
}
```

The path is relative to a file of the kernel, so it is the same wherever the site is served.

Build the site, and try it at <http://localhost:8000/>:

```sh
python -m pip install jupyterlite-core jupyterlite-pyodide-kernel jupyter-server
jupyter lite build --contents content --output-dir _output
jupyter lite serve --contents content --output-dir _output
```

Then publish `_output/` with `https://`. A link such as `https://example.com/notebooks/index.html?path=start.ipynb`
opens a notebook directly.

### Notebooks with or without `%pip`

With the site above, a notebook starts as on a PC, and gets the versions in `pypi/`, not the newest ones from PyPI:

```python
%pip install pyvisa pyvisa-py pyserial
```

To leave this line out too, list all the wheels in `packages`. `loadPyodideOptions` does not install dependencies,
so each one must be there. Those that are part of Pyodide, such as `typing-extensions`, are given by name:

```json
"packages": [
  "typing-extensions",
  "../../../../pypi/pyodide_serial-X.Y.Z-py3-none-any.whl",
  "../../../../pypi/pyserial-3.5-py2.py3-none-any.whl",
  "../../../../pypi/pyvisa-1.16.2-py3-none-any.whl",
  "../../../../pypi/pyvisa_py-0.8.1-py3-none-any.whl"
]
```

### Without PyPI

The kernel itself installs `comm` from PyPI. If `pypi/` has its wheel too (`comm==0.2.3`), the site needs nothing
from PyPI, and `"disablePyPIFallback": true`, next to `loadPyodideOptions`, makes sure of it. Without that wheel,
the same setting keeps the kernel from starting. Pyodide still comes from the jsDelivr CDN: see
[the documentation of the kernel](https://jupyterlite-pyodide-kernel.readthedocs.io/) to serve it yourself.

### USB instruments (USBTMC)

For devices with a `USB...::INSTR` resource name, also provide `pyusb` (`pyusb==1.3.1`), and install it with the others.
Read [what the operating system needs](usage.md#what-the-operating-system-needs) first. If you make the device's
firmware, add Microsoft OS 2.0 descriptors that ask for WinUSB: Windows then needs no driver installation.

## Before you publish

- **Use an origin of its own** (scheme, host and port), such as `https://notebooks.example.com/`. The browser gives the
  permission for a port to the origin, not to the path. On a shared one, such as `https://<user>.github.io/` with
  several projects, every page can use the permitted devices.
- Everything that the site loads, such as packages and scripts from a CDN, can use these devices too.
  Take it from sources that you trust, and pin the versions, as above.
- When you change a wheel, change its version: browsers may keep using the old file with the same name.
- If the site is embedded in a page of another origin, that page must allow it: `<iframe allow="serial" ...>`, or `usb` for USB instruments.
- Tell users which browsers work (a recent Chrome, Edge or Firefox on a desktop computer), and whether the device needs
  a driver on their operating system. The browser uses the operating system's driver.

## Without JupyterLite

For a page of your own with Python in it, see "PyScript" in [usage.md](usage.md).
