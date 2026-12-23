"""Calls into JavaScript: everything that needs a browser (or Node.js) is here.

The unit tests on CPython replace this module with ``tests/fake_bridge.py``.
"""

from dataclasses import dataclass, field

import js
from pyodide.ffi import can_run_sync
from serial.serialutil import SerialException

from . import _js


def _call(function, *args):
    """Call an async JavaScript function and wait for its result."""
    try:
        return _js.call(function, *args)
    except _js.JsError as e:
        raise SerialException(str(e)) from e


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
            Transport._js_class = _js.load("_transport.js")
        self._js = Transport._js_class.new(port.js_port)

    def open(self, options, dtr, rts):
        _call(self._js.open, _js.to_object(options), dtr, rts)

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
        return _call(self._js.wait, size, _js.ms(timeout))

    def write(self, data, timeout):
        """Return False on timeout."""
        buffer = js.Uint8Array.new(len(data))
        buffer.assign(data)
        return _call(self._js.write, buffer, _js.ms(timeout))

    def drain(self):
        _call(self._js.drain)

    def discard_input(self):
        _call(self._js.discardInput)

    def discard_output(self):
        _call(self._js.discardOutput)

    def set_signals(self, **signals):
        _call(self._js.setSignals, _js.to_object(signals))

    def set_rts(self, rts, dtr):
        _call(self._js.setRts, rts, dtr)

    def get_signal(self, name):
        return bool(getattr(_call(self._js.getSignals), name))


def choose_port(vid, pid, timeout):
    """Show a button that opens the browser's port dialog; return the chosen port."""
    filters = [] if vid is None else [{"usbVendorId": vid, "usbProductId": pid}]
    try:
        answer = _js.choose("serial", filters, timeout)
    except _js.JsError as e:
        raise SerialException(str(e)) from e
    # The port object cannot be sent to a worker, but getPorts() has the same order here.
    # Ask for it only now: the chosen port may be new.
    ports = get_ports()
    if len(ports) != answer.count or not 0 <= answer.index < len(ports):
        raise SerialException("the permitted ports changed while choosing one: try again")
    return ports[answer.index]
