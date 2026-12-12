"""pyserial-compatible synchronous serial ports over Web Serial for Pyodide.

``activate()`` makes pyserial, and so pyvisa-py's ASRL resources, use Web Serial.
A JupyterLite site that installs this package before its kernel starts needs no call:
IPython runs it at kernel start.
"""

import sys
import warnings

__version__ = "0.1.0"
__all__ = ["activate", "port_name", "select_port"]


def activate():
    """Make pyserial use Web Serial, whether it is already imported, or installed later.

    Warns if this page or browser cannot use Web Serial. Does nothing outside Pyodide,
    where pyserial works by itself, so a library may call it unconditionally.
    """
    if sys.platform != "emscripten":
        return
    from . import _activate

    for problem in _activate.problems():
        warnings.warn(f"pyodide_serial cannot open serial ports: {problem}", stacklevel=2)
    _activate.install()


def select_port(name=None, timeout=120):
    """Show a button to choose a serial port, and return the port's name.

    The name works in ``serial.Serial(name)`` and ``open_resource(f"ASRL{name}::INSTR")``.
    If ``name`` is given (e.g. ``"COM3"``), it means the chosen port from now on in this kernel.
    """
    return _load_ports().select(name, timeout)


def port_name(js_port):
    """Return the name of a JavaScript ``SerialPort`` that is already permitted."""
    return _load_ports().name_of(js_port)


def _load_ports():
    # pyserial first: it imports this package's modules while it is being imported,
    # so importing them before it would be circular.
    import serial  # noqa: F401

    from . import _ports

    return _ports
