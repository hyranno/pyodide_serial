"""Phase 1 prototype: a pyserial-compatible synchronous serial port over Web Serial.

Throwaway code to check feasibility; the package is redesigned in phase 2.

``install()`` makes pyvisa-py's ASRL sessions use Web Serial:

- ``serial.tools.list_ports`` gets a ``comports()`` that lists the permitted Web Serial ports
  as ``webserial0``, ``webserial1``, ... (pyserial has no implementation for Pyodide).
- ``serial.serial_for_url`` opens those names, and other names (``webserial``, ``COM3``,
  ``/dev/ttyUSB0``) with the only permitted port.
- If pyvisa-py was imported before, its ASRL session is registered again.
"""

import importlib.abc
import importlib.machinery
import sys
import warnings

import js


def install():
    """Make pyserial and pyvisa-py use Web Serial (imports pyserial)."""
    from . import _port

    _port.install()


class _Finder(importlib.abc.MetaPathFinder):
    """Install the Web Serial parts when pyserial is imported after activate()."""

    def find_spec(self, name, path, target=None):
        if name != "serial":
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is None or spec.loader is None:
            return None
        exec_module = spec.loader.exec_module

        class Loader(importlib.abc.Loader):
            def create_module(self, spec):
                return None

            def exec_module(self, module):
                exec_module(module)
                sys.meta_path.remove(_finder)
                install()

        spec.loader = Loader()
        return spec


_finder = _Finder()


def _problems():
    problems = []
    if not getattr(js, "isSecureContext", True):
        problems.append("the page is not a secure context (use https:// or localhost)")
    if getattr(js.navigator, "serial", None) is None:
        problems.append("this browser has no Web Serial API (use Chrome or Edge)")
    return problems


def activate():
    """Called at kernel start: use Web Serial for pyserial, now or when it is imported."""
    for problem in _problems():
        warnings.warn(f"webserial_proto cannot be used: {problem}", stacklevel=2)
    if "serial" in sys.modules:
        install()
    elif _finder not in sys.meta_path:
        sys.meta_path.insert(0, _finder)


def select_port(timeout=120):
    """Two-step alternative: choose a port in its own cell; it becomes webserial<N>."""
    from . import _port

    index = _port.choose_index(timeout)
    print(f"Open it with ASRL{_port.PREFIX}{index}::INSTR")
