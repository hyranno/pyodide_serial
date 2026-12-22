"""Asks the user for a USB device that is not permitted yet."""

import functools

#: USBTMC, in the terms of WebUSB's USBDeviceFilter
_USBTMC = {"classCode": 0xFE, "subclassCode": 3}


def wrap(core):
    """Make ``usb.core.find()`` show a button if it finds no device for a given vendor ID.

    A backend cannot do this, as PyUSB does not tell it which device is wanted. Without a vendor
    ID, as when listing the devices, ``find()`` never asks.
    """
    find = core.find
    if hasattr(find, "__wrapped__"):
        return

    @functools.wraps(find)
    def find_or_ask(find_all=False, backend=None, custom_match=None, **args):
        def look():
            return find(find_all=find_all, backend=backend, custom_match=custom_match, **args)

        if backend is not None or args.get("idVendor") is None:
            return look()
        found = list(look()) if find_all else look()
        if not found:
            from . import _usb_bridge

            filter = {"vendorId": args["idVendor"]}
            if args.get("idProduct") is not None:
                filter["productId"] = args["idProduct"]
            _usb_bridge.choose_device([filter], 120)
            found = list(look()) if find_all else look()
        return iter(found) if find_all else found

    core.find = find_or_ask


def select_usbtmc(timeout):
    from . import _usb_bridge

    device = _usb_bridge.choose_device([_USBTMC], timeout)
    # In the form of pyvisa-py's list_resources()
    interfaces = device.configurations[0][1]
    index = next(
        (i for i, [a, *_] in enumerate(interfaces) if (a.class_code, a.subclass) == (0xFE, 3)),
        0,
    )
    return f"USB0::{device.vid}::{device.pid}::{device.serial}::{index}::INSTR"
