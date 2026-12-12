"""Calls into JavaScript: everything that needs a browser (or Node.js) is here.

The unit tests on CPython replace this module with ``tests/fake_bridge.py``.
"""

import html
import itertools
import time
from dataclasses import dataclass, field
from importlib.resources import files

import js
from pyodide.code import run_js
from pyodide.ffi import JsException, can_run_sync, run_sync, to_js
from serial.serialutil import SerialException

_NO_SYNC = (
    "Python cannot wait for the serial port here, because it was called through a synchronous "
    "JavaScript function. In PyScript, make the event handler 'async def', and do not set "
    'async="false" on the script. The browser also needs JSPI (a recent Chrome, Edge or Firefox).'
)

#: The button to choose a port goes to the element with this id, or to the end of the page
#: (only when Python runs on the page's main thread, as PyScript does by default)
BUTTON_PARENT_ID = "pyodide-serial"


def _call(function, *args):
    """Call an async JavaScript function and wait for its result."""
    if not can_run_sync():  # before the call, so that nothing is left half done
        raise SerialException(_NO_SYNC)
    try:
        return run_sync(function(*args))
    except JsException as e:
        raise SerialException(f"{e.name}: {e.message}") from e


def _load(name):
    return run_js(files(__package__).joinpath(name).read_text(encoding="utf-8"))


def _to_object(d):
    return to_js(d, dict_converter=js.Object.fromEntries)


def _ms(seconds):
    return -1 if seconds is None else seconds * 1000


@dataclass(frozen=True)
class Port:
    """A permitted Web Serial port. Equal when it is the same JavaScript object."""

    key: int
    vid: int | None = field(default=None, compare=False)
    pid: int | None = field(default=None, compare=False)
    js_port: object = field(default=None, compare=False, repr=False)


def wrap_port(js_port):
    info = js_port.getInfo()
    return Port(
        js_port.js_id,
        getattr(info, "usbVendorId", None),
        getattr(info, "usbProductId", None),
        js_port,
    )


def get_ports():
    """Return the ports that the user has permitted, in the browser's order."""
    serial_api = getattr(js.navigator, "serial", None)
    if serial_api is None:
        raise SerialException("this browser or page has no Web Serial API (navigator.serial)")
    return [wrap_port(p) for p in _call(serial_api.getPorts)]


class Transport:
    """An open port. The read loop in ``_transport.js`` collects the received bytes."""

    _js_class = None

    def __init__(self, port):
        if Transport._js_class is None:
            Transport._js_class = _load("_transport.js")
        self._js = Transport._js_class.new(port.js_port)

    def open(self, options, dtr, rts):
        _call(self._js.open, _to_object(options), dtr, rts)

    def close(self):
        if can_run_sync():
            _call(self._js.close)
        else:
            self._js.close()  # e.g. from garbage collection: let it finish by itself

    @property
    def closed(self):
        return self._js.closed

    @property
    def error(self):
        return self._js.error

    def take(self):
        """Return all the bytes received so far."""
        return self._js.take().to_bytes() if self._js.size else b""

    def wait(self, size, timeout):
        """Wait until ``size`` bytes are there or the port is closed; False on timeout."""
        return _call(self._js.wait, size, _ms(timeout))

    def write(self, data, timeout):
        """Return False on timeout."""
        buffer = js.Uint8Array.new(len(data))
        buffer.assign(data)
        return _call(self._js.write, buffer, _ms(timeout))

    def drain(self):
        _call(self._js.drain)

    def discard_input(self):
        _call(self._js.discardInput)

    def discard_output(self):
        _call(self._js.discardOutput)

    def set_signals(self, **signals):
        _call(self._js.setSignals, _to_object(signals))

    def set_rts(self, rts, dtr):
        _call(self._js.setRts, rts, dtr)

    def get_signal(self, name):
        return bool(getattr(_call(self._js.getSignals), name))


_chooser = None
_request_ids = itertools.count()


def choose_port(vid, pid, timeout):
    """Show a button that opens the browser's port dialog; return the chosen port."""
    global _chooser
    if _chooser is None:
        _chooser = _load("_chooser.js")
    filters = [] if vid is None else [{"usbVendorId": vid, "usbProductId": pid}]
    filters = to_js(filters, dict_converter=js.Object.fromEntries)
    document = getattr(js.globalThis, "document", None)
    if document is not None:
        parent = document.getElementById(BUTTON_PARENT_ID) or document.body
        answer = _call(_chooser.inThisThread, filters, _ms(timeout), parent)
    else:
        answer = _choose_in_page(filters, timeout)
    if answer.error:
        raise SerialException(f"no serial port was chosen: {answer.error}")
    # The port object cannot be sent to a worker, but getPorts() has the same order here.
    # Ask for it only now: the chosen port may be new.
    ports = get_ports()
    if len(ports) != answer.count or not 0 <= answer.index < len(ports):
        raise SerialException("the permitted ports changed while choosing one: try again")
    return ports[answer.index]


def _choose_in_page(filters, timeout):
    """In a worker: only the page can open the dialog, so show a button in the cell's output."""
    try:
        from IPython import get_ipython
        from IPython.display import HTML, display
    except ImportError:
        shell = None
    else:
        shell = get_ipython()
    if shell is None:
        raise SerialException(
            "a button to choose a serial port can be shown only in a notebook or on the page's "
            "main thread: call navigator.serial.requestPort() in the page first"
        )
    request_id = f"{time.time_ns()}-{next(_request_ids)}"
    # Listen before showing the button, so that no answer is missed.
    request = _chooser.fromPage(request_id, filters, _ms(timeout))
    onclick = html.escape(request.onclick)
    display(HTML(f'<button onclick="{onclick}">Choose a serial port</button> <span></span>'))
    return _call(lambda: request.answer)
