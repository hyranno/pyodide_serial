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

To check whether your device works, and whether a script must wait after opening the port, run the
[device check](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=device-check.ipynb).

## Names of ports

A browser does not tell which port is `COM3`, and lists only the ports that the user has permitted for the site.
When it is not clear which port is meant, a button appears in the output of the cell; it opens the browser's
dialog to choose a port.

| Name (pyserial) | Resource (PyVISA) | Port |
|---|---|---|
| `COM3`, `/dev/ttyUSB0`, ... | `ASRLCOM3::INSTR` | the user chooses, once for each name until the kernel restarts |
| `webserial-1a86-55d3` | `ASRLwebserial-1a86-55d3::INSTR` | the device with these USB vendor and product IDs; if it is not permitted yet, the user chooses among such devices |
| `webserial` | `ASRLwebserial::INSTR` | the user always chooses |

`rm.list_resources()` and `serial.tools.list_ports.comports()` list the permitted ports with names of the second kind.
A second device with the same IDs gets `-2` at the end, and a port that is not USB is `webserial-other`.

The choice is asked for even if only one port is permitted, since that may be another device than the script is for.
If you chose the wrong port for `COM3`, choose another one:

```python
import pyodide_serial

pyodide_serial.select_port("COM3")
```

## USB instruments

**If the instrument has an RS-232 port, or its USB port can act as a serial port, use that instead: it is usually easier.**
Use its `ASRL...` resource name, as in the sections above. The browser then works through the serial driver of the
operating system, so the driver changes [below](#what-the-operating-system-needs) are not needed, and other programs
still find the instrument.

- RS-232 needs a serial port on the computer, or a USB adapter whose driver is installed. Also check the kind of cable
  (straight or null modem) and the baud rate in the instrument's manual.
- For USB, look for "virtual COM port", "VCP" or "CDC" in the manual. Some instruments can switch from USBTMC to it.
- On Linux, you may need to be in the group that can use serial ports, such as `dialout`.

The rest of this section is for instruments that have only USBTMC.

Instruments with a USBTMC interface have resource names such as `USB0::0x0957::0x1796::MY12345678::INSTR`, instead of
`ASRL...`. They run over WebUSB, which only Chrome, Edge and other browsers based on Chromium have. It needs PyUSB:

```python
%pip install pyvisa pyvisa-py pyserial pyusb
```

A script with such a name runs as on a PC. If the instrument is not permitted yet, `open_resource()` shows the button to
choose it. `rm.list_resources()` lists the permitted ones. If you do not know the name:

```python
import pyodide_serial

name = pyodide_serial.select_usbtmc()  # shows the button, and returns the resource name
```

Scripts that use PyUSB directly work too: `usb.core.find(idVendor=...)` shows the button if no permitted device matches.

This has been checked only with simulated instruments so far.
[usbtmc.ipynb](https://hyranno.github.io/pyodide_serial/notebooks/index.html?path=usbtmc.ipynb) tries yours.

### What the operating system needs

The browser can open a USB device only if no driver of the operating system holds it. Serial ports do not have this
problem. If opening fails with `NetworkError` or `SecurityError`, this is the usual reason, and the message says what to
try on your system. The browser does not tell which driver or program holds the device, so the message can only guess.

| System | Needed, once for each computer |
|---|---|
| Windows | The WinUSB driver for the instrument, for example with [Zadig](https://zadig.akeo.ie/), as an administrator. It replaces the driver of the VISA library (NI-VISA, Keysight, ...), whose programs then no longer find the instrument, until you uninstall it in the Device Manager. pyvisa-py on a PC needs the same replacement; PyVISA with a VISA library does not. An instrument whose firmware asks for WinUSB (Microsoft OS descriptors) needs nothing |
| Linux | A udev rule that lets you use the device, as for pyvisa-py on a PC, and the kernel's `usbtmc` module must not hold it: `echo "blacklist usbtmc" \| sudo tee /etc/modprobe.d/no-usbtmc.conf`, then `sudo modprobe -r usbtmc`. pyvisa-py on a PC detaches the module by itself, but the browser does not |
| macOS, ChromeOS | Nothing is expected to be needed (not checked) |

### Differences from PyUSB on a PC

- A write or a control transfer that times out is aborted by closing the device and opening it again, as WebUSB
  has no other way.
- Isochronous transfers are not supported, and a few fields of the descriptors, such as `bMaxPower`, are not known.
- The same as on a PC: pyvisa-py ends an answer at `chunk_size` (20 KiB). For longer ones, such as waveforms, set
  it higher: `inst.chunk_size = 1024 * 1024`.

## Safety

The package can use only the serial ports and USB devices that the user has permitted in the browser's dialog.
Within that, these points need care.

When you run notebooks:

- **Check which device answers before sending commands that matter**, such as the output or the voltage of a power
  supply: for example, compare the answer to `*IDN?`. Two devices with the same USB IDs, such as two adapters of the
  same model, cannot be told apart: which one gets `-2` can change after a reload or reconnecting.
- **Run only code that you trust.** The browser remembers the permission for the site, so any code that runs there,
  including packages installed with `%pip`, can use the permitted devices without another dialog.
  It may even be able to replace the firmware of a device.
- Remove permissions that you no longer need in the browser's settings for the site.
- Opening or closing a port changes DTR and RTS, as on a PC, and some devices restart or react to it.

When you publish a site, see also "Before you publish" in [device-sites.md](device-sites.md).

## JupyterLite

A site can install the package when its kernel starts: see [device-sites.md](device-sites.md). It is then active in every
notebook, which installs the rest as on a PC: `%pip install pyvisa pyvisa-py pyserial`, and `pyusb` for USB instruments.

In another site, a notebook can install the package itself (`%pip install pyodide-serial`). Nothing activates it then,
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
