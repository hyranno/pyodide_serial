"""PyUSB's backend on WebUSB. Imported as ``usb.backend.libusb1``, which PyUSB tries first.

Descriptors and strings come from what the browser has read already, so that listing the devices
neither opens nor disturbs them.
"""

import array
import errno
from types import SimpleNamespace

import usb.backend
from usb.core import USBError

from pyodide_serial import _usb_bridge as _bridge

_TRANSFER_TYPES = {"isochronous": 1, "bulk": 2, "interrupt": 3}
_REQUEST_TYPES = ["standard", "class", "vendor"]
_RECIPIENTS = ["device", "interface", "endpoint", "other"]

_GET_DESCRIPTOR = 6
_STRING = 3
_LANGUAGE_IDS = bytes([4, _STRING, 0x09, 0x04])  # English, as the browser asks for

#: The interfaces in use: (device, interface number) -> handle
_claims = {}


class _Handle:
    """Opens the device when it is used first: PyUSB takes a handle even to read a string."""

    def __init__(self, device):
        self.device = device
        self._connection = None

    @property
    def connection(self):
        if self._connection is None:
            connection = _bridge.Connection(self.device)
            connection.open()
            self._connection = connection
        return self._connection

    def close(self):
        for key in [key for key, handle in _claims.items() if handle is self]:
            del _claims[key]
        connection, self._connection = self._connection, None
        if connection is not None:
            connection.close()


def _strings(device):
    return [device.manufacturer, device.product, device.serial]


def _string_index(device, position):
    return position + 1 if _strings(device)[position] else 0


class _WebUSB(usb.backend.IBackend):
    def enumerate_devices(self):
        return iter(_bridge.get_devices())

    def get_parent(self, dev):
        return None

    def get_device_descriptor(self, dev):
        return SimpleNamespace(
            bLength=18,
            bDescriptorType=1,
            bcdUSB=dev.usb_version,
            bDeviceClass=dev.codes[0],
            bDeviceSubClass=dev.codes[1],
            bDeviceProtocol=dev.codes[2],
            bMaxPacketSize0=64,  # not told by WebUSB
            idVendor=dev.vid,
            idProduct=dev.pid,
            bcdDevice=dev.device_version,
            iManufacturer=_string_index(dev, 0),
            iProduct=_string_index(dev, 1),
            iSerialNumber=_string_index(dev, 2),
            bNumConfigurations=len(dev.configurations),
            address=dev.key,  # not told either, but PyUSB prints them as numbers
            bus=0,
            port_number=None,
            port_numbers=None,
            speed=None,
        )

    def get_configuration_descriptor(self, dev, config):
        value, interfaces = dev.configurations[config]
        return SimpleNamespace(
            bLength=9,
            bDescriptorType=2,
            wTotalLength=9,  # this and the next ones without a value: not told by WebUSB
            bNumInterfaces=len(interfaces),
            bConfigurationValue=value,
            iConfiguration=0,
            bmAttributes=0x80,
            bMaxPower=0,
            extra_descriptors=[],
        )

    def get_interface_descriptor(self, dev, intf, alt, config):
        a = dev.configurations[config][1][intf][alt]
        return SimpleNamespace(
            bLength=9,
            bDescriptorType=4,
            bInterfaceNumber=a.number,
            bAlternateSetting=a.setting,
            bNumEndpoints=len(a.endpoints),
            bInterfaceClass=a.class_code,
            bInterfaceSubClass=a.subclass,
            bInterfaceProtocol=a.protocol,
            iInterface=0,
            extra_descriptors=[],
        )

    def get_endpoint_descriptor(self, dev, ep, intf, alt, config):
        e = dev.configurations[config][1][intf][alt].endpoints[ep]
        return SimpleNamespace(
            bLength=7,
            bDescriptorType=5,
            bEndpointAddress=e.address,
            bmAttributes=_TRANSFER_TYPES[e.type],
            wMaxPacketSize=e.packet_size,
            bInterval=0,
            bRefresh=0,
            bSynchAddress=0,
            extra_descriptors=[],
        )

    def open_device(self, dev):
        return _Handle(dev)

    def close_device(self, dev_handle):
        dev_handle.close()

    def set_configuration(self, dev_handle, config_value):
        dev_handle.connection.set_configuration(config_value)

    def get_configuration(self, dev_handle):
        return _bridge.active_configuration(dev_handle.device)

    def claim_interface(self, dev_handle, intf):
        # The browser would let two users in one page claim it.
        if _claims.get((dev_handle.device, intf), dev_handle) is not dev_handle:
            raise USBError(
                "the device is already open in this kernel: close it there first",
                None,
                errno.EBUSY,
            )
        try:
            dev_handle.connection.claim(intf)
        except USBError:
            if dev_handle not in _claims.values():
                dev_handle.close()  # so that another program can use the device
            raise
        _claims[dev_handle.device, intf] = dev_handle

    def release_interface(self, dev_handle, intf):
        _claims.pop((dev_handle.device, intf), None)
        dev_handle.connection.release(intf)

    def set_interface_altsetting(self, dev_handle, intf, altsetting):
        dev_handle.connection.set_alternate(intf, altsetting)

    def bulk_write(self, dev_handle, ep, intf, data, timeout):
        return dev_handle.connection.write(ep, data.tobytes(), timeout)

    def bulk_read(self, dev_handle, ep, intf, buff, timeout):
        return _fill(buff, dev_handle.connection.read(ep, len(buff) * buff.itemsize, timeout))

    intr_write = bulk_write
    intr_read = bulk_read

    def ctrl_transfer(self, dev_handle, bmRequestType, bRequest, wValue, wIndex, data, timeout):
        is_in = bmRequestType & 0x80
        if is_in and bRequest == _GET_DESCRIPTOR and wValue >> 8 == _STRING:
            string = _string_descriptor(dev_handle.device, wValue & 0xFF)
            if string is not None:
                return _fill(data, string[: len(data) * data.itemsize])
        setup = {
            "requestType": _REQUEST_TYPES[bmRequestType >> 5 & 3],
            "recipient": _RECIPIENTS[bmRequestType & 0x1F],
            "request": bRequest,
            "value": wValue,
            "index": wIndex,
        }
        connection = dev_handle.connection
        if is_in:
            length = len(data) * data.itemsize
            return _fill(data, connection.control_in(setup, length, timeout))
        return connection.control_out(setup, data.tobytes(), timeout)

    def clear_halt(self, dev_handle, ep):
        dev_handle.connection.clear_halt(ep)

    def reset_device(self, dev_handle):
        dev_handle.connection.reset()


def _fill(buffer: array.array, data):
    memoryview(buffer).cast("B")[: len(data)] = data
    return len(data)


def _string_descriptor(device, index):
    """Return the descriptor of a string that the browser knows, None for another one."""
    if index == 0:
        return _LANGUAGE_IDS
    if index > 3 or not _strings(device)[index - 1]:
        return None
    text = _strings(device)[index - 1].encode("utf-16-le")[:252]
    return bytes([len(text) + 2, _STRING]) + text


_backend = None


def get_backend(find_library=None):
    global _backend
    if _backend is None:
        _backend = _WebUSB()
    return _backend
