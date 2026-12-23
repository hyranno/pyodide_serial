"""Stands in for ``pyodide_serial._usb_bridge`` on CPython: USBTMC instruments in memory."""

import errno
import struct
from collections import namedtuple
from dataclasses import dataclass, field

Endpoint = namedtuple("Endpoint", "address type packet_size")
Alternate = namedtuple("Alternate", "number setting class_code subclass protocol endpoints")

ENDPOINTS = (Endpoint(0x81, "bulk", 64), Endpoint(0x02, "bulk", 64))
#: Interface 0 is something else, and the second one is USBTMC
CONFIGURATIONS = (
    (1, ((Alternate(0, 0, 0xFF, 0, 0, ()),), (Alternate(1, 0, 0xFE, 3, 1, ENDPOINTS),))),
)

devices = []
#: Filters of choose_device() calls; ``choice`` is the device the "user" chooses
asked = []
choice = None


def usb_error(message, number=None, timeout=False):
    # Not imported at the top: PyUSB is imported after this module.
    from usb.core import USBError, USBTimeoutError

    return (USBTimeoutError if timeout else USBError)(message, None, number)


def reset():
    global choice
    devices.clear()
    asked.clear()
    choice = None


def get_devices():
    return list(devices)


def choose_device(filters, timeout):
    asked.extend(filters)
    if choice is None:
        raise usb_error("no USB device was chosen: the dialog was closed")
    if choice not in devices:
        devices.append(choice)
    return choice


def active_configuration(device):
    return 1


@dataclass(eq=False)
class Device:
    key: int = 1
    vid: int = 0x0957
    pid: int = 0x1796
    manufacturer: str | None = "MOCK"
    product: str | None = "Meter µ"
    serial: str | None = "MY001"
    usb_version: int = 0x0200
    device_version: int = 0x0100
    codes: tuple = (0, 0, 0)
    configurations: tuple = CONFIGURATIONS
    #: Calls that change the device
    log: list = field(default_factory=list)
    refuses_claim: bool = False
    command: bytes = b""
    answer: bytes = b""
    transfers: list = field(default_factory=list)

    def receive(self, data):
        kind, tag, _, size, attributes = struct.unpack_from("<BBBxLB", data)
        if kind == 1:
            self.command += data[12 : 12 + size]
            if attributes & 1:
                self.execute(self.command)
                self.command = b""
        elif self.answer:
            part, self.answer = self.answer[:size], self.answer[size:]
            header = struct.pack("<BBBxLBxxx", 2, tag, tag ^ 0xFF, len(part), not self.answer)
            self.transfers.append(header + part + bytes(-len(part) % 4))

    def execute(self, command):
        if command == b"*IDN?\n":
            self.answer = b"MOCK,USBTMC,0,1.0\n"
        elif command.startswith(b"ECHO "):
            self.answer = command[5:]


class Connection:
    def __init__(self, device):
        self.device = device

    def open(self):
        self.device.log.append("open")

    def close(self):
        self.device.log.append("close")

    def claim(self, interface):
        if self.device.refuses_claim:
            raise usb_error("NetworkError: Unable to claim interface.", errno.EIO)
        self.device.log.append(f"claim {interface}")

    def release(self, interface):
        self.device.log.append(f"release {interface}")

    def write(self, endpoint, data, timeout):
        assert endpoint == 0x02
        self.device.receive(data)
        return len(data)

    def read(self, endpoint, length, timeout):
        assert endpoint == 0x81
        if not self.device.transfers:
            raise usb_error("Operation timed out", errno.ETIMEDOUT, timeout=True)
        data = self.device.transfers.pop(0)
        if len(data) > length:
            self.device.transfers.insert(0, data[length:])
        return data[:length]

    def control_in(self, setup, length, timeout):
        assert setup["requestType"] == "class"
        self.device.log.append(f"control {setup['request']} {setup['recipient']}")
        if setup["request"] == 7:  # GET_CAPABILITIES
            return bytes([1]) + bytes(13) + bytes([0b110]) + bytes(9)
        if setup["request"] == 3:  # INITIATE_ABORT_BULK_IN: nothing to abort
            return bytes([0x81, 0])
        return bytes([1])
