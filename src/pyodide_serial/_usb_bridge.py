"""Calls into WebUSB.

The unit tests on CPython replace this module with ``tests/fake_usb_bridge.py``.
"""

import errno
from dataclasses import dataclass, field

import js
from pyodide.ffi import can_run_sync
from usb.core import USBError, USBTimeoutError

from . import _js

_ERRNO = {
    "AbortError": errno.EIO,
    "InvalidStateError": errno.EIO,
    "NetworkError": errno.EIO,
    "NotFoundError": errno.ENODEV,
    "SecurityError": errno.EACCES,
}

_STATUS = {
    "stall": ("the device refused the transfer (stall)", errno.EPIPE),
    "babble": ("the device sent more than was asked for", errno.EOVERFLOW),
}

# The browser tells neither which driver holds a device nor whether another program does, so these
# are only the likely reasons.
_HINTS = {
    "Windows": (
        "Probably the driver of a VISA library (NI-VISA, Keysight, ...) holds the device, or it "
        "has no WinUSB driver. To keep using the VISA library, run the script with Python and "
        "PyVISA on the PC. To use the device in the browser, replace its driver with WinUSB "
        "(needs an administrator; VISA programs then no longer find it)."
    ),
    "Linux": (
        "Probably the kernel's usbtmc module holds the device, or you have no permission to use "
        "it. Unload the module, and add a udev rule for the device (needs an administrator)."
    ),
}
_OTHER_HINT = "Probably a driver of the operating system holds the device."


def _open_hint():
    """Return what to try when a device cannot be opened or claimed."""
    data = getattr(js.navigator, "userAgentData", None)
    hint = _HINTS.get(getattr(data, "platform", None), _OTHER_HINT)
    return (
        f"\n{hint}\nIf it is open in another program or browser tab, close it there."
        "\nSee 'USB instruments' in https://github.com/hyranno/pyodide_serial/blob/main/doc/usage.md"
    )


def _error(e, hint=""):
    return USBError(str(e) + hint, e.name, _ERRNO.get(e.name))


def _call(function, *args):
    try:
        return _js.call(function, *args)
    except _js.JsError as e:
        raise _error(e) from e


@dataclass(frozen=True)
class Endpoint:
    address: int
    #: "bulk", "interrupt" or "isochronous"
    type: str
    packet_size: int


@dataclass(frozen=True)
class Alternate:
    """An alternate setting of an interface."""

    number: int
    setting: int
    class_code: int
    subclass: int
    protocol: int
    endpoints: tuple


@dataclass(frozen=True)
class Device:
    """A permitted USB device. Equal when it is the same JavaScript object."""

    key: int
    vid: int = field(compare=False)
    pid: int = field(compare=False)
    manufacturer: str | None = field(compare=False)
    product: str | None = field(compare=False)
    serial: str | None = field(compare=False)
    usb_version: int = field(compare=False)
    device_version: int = field(compare=False)
    #: Class, subclass and protocol
    codes: tuple = field(compare=False)
    #: (value, interfaces) of each configuration; an interface is a tuple of its ``Alternate``s
    configurations: tuple = field(compare=False, repr=False)
    js_device: object = field(default=None, compare=False, repr=False)


def _bcd(major, minor, subminor):
    return major << 8 | minor << 4 | subminor


def _wrap_alternate(number, a):
    endpoints = tuple(
        Endpoint(e.endpointNumber | (0x80 if e.direction == "in" else 0), e.type, e.packetSize)
        for e in a.endpoints
    )
    return Alternate(
        number,
        a.alternateSetting,
        a.interfaceClass,
        a.interfaceSubclass,
        a.interfaceProtocol,
        endpoints,
    )


def _wrap(d):
    configurations = tuple(
        (
            c.configurationValue,
            tuple(
                tuple(_wrap_alternate(i.interfaceNumber, a) for a in i.alternates)
                for i in c.interfaces
            ),
        )
        for c in d.configurations
    )
    return Device(
        d.js_id,
        d.vendorId,
        d.productId,
        d.manufacturerName or None,
        d.productName or None,
        d.serialNumber or None,
        _bcd(d.usbVersionMajor, d.usbVersionMinor, d.usbVersionSubminor),
        _bcd(d.deviceVersionMajor, d.deviceVersionMinor, d.deviceVersionSubminor),
        (d.deviceClass, d.deviceSubclass, d.deviceProtocol),
        configurations,
        d,
    )


def get_devices():
    """Return the devices that the user has permitted: none without WebUSB, e.g. in Firefox."""
    usb = getattr(js.navigator, "usb", None)
    return [] if usb is None else [_wrap(d) for d in _call(usb.getDevices)]


def choose_device(filters, timeout):
    """Show a button that opens the browser's dialog; return the chosen device.

    ``filters`` are dicts of WebUSB's ``USBDeviceFilter``.
    """
    if getattr(js.navigator, "usb", None) is None:
        raise USBError(
            "this browser or page has no WebUSB API: use a recent Chrome or Edge, "
            "as Firefox has none, and open the page with https:// or on localhost"
        )
    try:
        answer = _js.choose("usb", filters, timeout)
    except _js.JsError as e:
        raise _error(e) from e
    # The device object cannot be sent to a worker: find it here by what identifies it, and
    # tell equal devices (without a serial number) apart by their place in the list.
    wanted = (answer.vendorId, answer.productId, answer.serialNumber or None)
    devices = get_devices()
    found = [d for d in devices if (d.vid, d.pid, d.serial) == wanted]
    if len(found) > 1 and len(devices) == answer.count and devices[answer.index] in found:
        return devices[answer.index]
    if len(found) != 1:
        raise USBError("the permitted devices changed while choosing one: try again")
    return found[0]


class Connection:
    """An open device. The timeouts are in ms, and 0 means none, as in PyUSB."""

    _js_devices = None

    def __init__(self, device):
        if Connection._js_devices is None:
            Connection._js_devices = _js.load("_usb.js")
        self._device = device.js_device
        self._js = Connection._js_devices.of(device.js_device)

    def open(self):
        self._call_with_hint(self._js.open)

    def claim(self, interface):
        self._call_with_hint(self._js.claim, interface)

    def _call_with_hint(self, function, *args):
        try:
            _js.call(function, *args)
        except _js.JsError as e:
            hint = _open_hint() if e.name in ("NetworkError", "SecurityError") else ""
            raise _error(e, hint) from e

    def close(self):
        self._finish(self._js.close)

    def release(self, interface):
        self._finish(self._js.release, interface)

    def _finish(self, function, *args):
        if can_run_sync():
            _call(function, *args)
        else:
            function(*args)  # e.g. from garbage collection: let it finish by itself

    def set_configuration(self, value):
        _call(self._js.setConfiguration, value)

    def set_alternate(self, interface, setting):
        _call(self._js.setAlternate, interface, setting)

    def read(self, endpoint, length, timeout):
        return self._data(_call(self._js.read, endpoint & 0x0F, length, timeout))

    def write(self, endpoint, data, timeout):
        result = _call(self._js.write, endpoint & 0x0F, self._buffer(data), timeout)
        return self._check(result).bytesWritten

    def control_in(self, setup, length, timeout):
        return self._data(_call(self._js.controlIn, _js.to_object(setup), length, timeout))

    def control_out(self, setup, data, timeout):
        result = _call(self._js.controlOut, _js.to_object(setup), self._buffer(data), timeout)
        return self._check(result).bytesWritten

    def clear_halt(self, endpoint):
        _call(self._js.clearHalt, "in" if endpoint & 0x80 else "out", endpoint & 0x0F)

    def reset(self):
        _call(self._js.reset)

    @staticmethod
    def _buffer(data):
        buffer = js.Uint8Array.new(len(data))
        buffer.assign(data)
        return buffer

    @staticmethod
    def _check(result):
        if result.status == "timeout":
            raise USBTimeoutError("Operation timed out", None, errno.ETIMEDOUT)
        if result.status != "ok":
            message, number = _STATUS[result.status]
            raise USBError(message, result.status, number)
        return result

    @classmethod
    def _data(cls, result):
        return cls._check(result).data.to_bytes()


def active_configuration(device):
    """Return the value of the active configuration, 0 if there is none."""
    configuration = device.js_device.configuration
    return configuration.configurationValue if configuration else 0
