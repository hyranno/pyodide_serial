"""Substitutes the platform modules of pyserial and PyUSB with the ones of this package.

pyserial keeps what depends on the platform in ``serial.serialposix`` and
``serial.tools.list_ports_posix`` (Pyodide's ``os.name`` is ``posix``). A finder supplies these two
from this package, so the rest of pyserial, and pyvisa-py, run unchanged. In the same way it
supplies PyUSB's backend. PyUSB's ``find()`` must also ask the user for a device, so it is wrapped
when ``usb.core`` is imported.
"""

import contextlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys
from pathlib import Path

_FILES = {
    "serial.serialposix": "_serialposix.py",
    "serial.tools.list_ports_posix": "_list_ports_posix.py",
    "usb.backend.libusb1": "_usb_backend.py",
}


class _UsbCoreLoader(importlib.machinery.SourceFileLoader):
    def exec_module(self, module):
        super().exec_module(module)
        _wrap_find(module)


def _wrap_find(core):
    from . import _usb_find

    _usb_find.wrap(core)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name == "usb.core":
            spec = importlib.machinery.PathFinder.find_spec(name, path, target)
            if spec is not None and spec.origin:
                spec.loader = _UsbCoreLoader(name, spec.origin)
            return spec
        if name not in _FILES:
            return None
        return importlib.util.spec_from_file_location(name, Path(__file__).with_name(_FILES[name]))


_finder = _Finder()


def install():
    if _finder in sys.meta_path:
        return
    sys.meta_path.insert(0, _finder)
    if "serial" in sys.modules:
        _replace_imported()
    if "usb.core" in sys.modules:
        sys.modules.pop("usb.backend.libusb1", None)
        _wrap_find(sys.modules["usb.core"])
    if "pyvisa_py.sessions" in sys.modules:
        # pyvisa-py has registered ASRL and USB as unavailable: importing its modules again
        # registers them.
        for name in ["pyvisa_py.serial", "pyvisa_py.usb"]:
            sys.modules.pop(name, None)
            with contextlib.suppress(ImportError, OSError):  # pyserial or PyUSB is not installed
                importlib.import_module(name)


def _replace_imported():
    """pyserial was imported before: replace what it took from its own platform module."""
    for name in [*_FILES, "serial.tools.list_ports"]:
        sys.modules.pop(name, None)
    platform_module = importlib.import_module("serial.serialposix")
    for name in ["Serial", "PosixPollSerial", "VTIMESerial"]:
        setattr(sys.modules["serial"], name, getattr(platform_module, name))


def problems():
    """Return why Web Serial cannot be used here, with what to do about it."""
    import js

    found = []
    if not getattr(js, "isSecureContext", True):
        found.append("the page is not a secure context (open it with https:// or on localhost)")
    elif getattr(js.navigator, "serial", None) is None:
        found.append("this browser has no Web Serial API (use a recent Chrome, Edge or Firefox)")
    if not hasattr(js.WebAssembly, "Suspending"):
        found.append(
            "this browser has no JSPI, which synchronous calls need "
            "(use a recent Chrome, Edge or Firefox)"
        )
    return found
