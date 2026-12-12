"""Names of the Web Serial ports.

The browser gives ports no names, and their order changes when another port is permitted.
A port is named after its USB IDs instead, e.g. ``webserial-1a86-55d3``, so a script with
that name works after a reload and in other people's browsers.
"""

import re

from serial.serialutil import SerialException

from . import _bridge

#: Always asks the user to choose a port
ASK = "webserial"

#: Names of the permitted ports, kept while a port is permitted and connected
_names = {}

#: Ports the user has chosen for other names, such as COM3
_chosen = {}


def permitted():
    """Return the permitted ports by name."""
    ports = _bridge.get_ports()
    for name, port in list(_names.items()):
        if port not in ports:
            del _names[name]
    known = {port: name for name, port in _names.items()}
    for port in ports:
        if port not in known:
            known[port] = _new_name(port)
            _names[known[port]] = port
    return {known[port]: port for port in ports}


def _new_name(port):
    # A port that is not USB (Bluetooth, or built in the computer) has no IDs.
    base = f"{ASK}-other" if port.vid is None else f"{ASK}-{port.vid:04x}-{port.pid:04x}"
    name, n = base, 1
    while name in _names:
        n += 1
        name = f"{base}-{n}"
    return name


def _name(port):
    for name, other in permitted().items():
        if other == port:
            return name
    raise SerialException("the port is not permitted, or not connected")


def name_of(js_port):
    return _name(_bridge.wrap_port(js_port))


def resolve(name, timeout=120):
    """Return the port for a name, asking the user if the name does not tell which one it is."""
    if name == ASK:
        return _bridge.choose_port(None, None, timeout)
    ports = permitted()
    if name in ports:
        return ports[name]
    if _chosen.get(name) in ports.values():
        return _chosen[name]
    ids = re.fullmatch(rf"{ASK}-([0-9a-f]{{4}})-([0-9a-f]{{4}})(-\d+)?", name)
    if ids:
        vid, pid = int(ids[1], 16), int(ids[2], 16)
    else:
        # A name written for a PC (COM3, /dev/ttyUSB0): the browser cannot tell which port it is.
        # Ask even if only one port is permitted: it may be another device than the script is for.
        vid = pid = None
    _chosen[name] = _bridge.choose_port(vid, pid, timeout)
    return _chosen[name]


def select(name, timeout):
    port = _bridge.choose_port(None, None, timeout)
    if name is not None:
        _chosen[name] = port
    return _name(port)
