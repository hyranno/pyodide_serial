"""Imported as ``serial.tools.list_ports_posix`` (see ``_activate.py``)."""

from serial.tools.list_ports_common import ListPortInfo

from pyodide_serial import _ports


def comports(include_links=False):
    """List the ports that the user has permitted for this site."""
    infos = []
    for name, port in _ports.permitted().items():
        info = ListPortInfo(name, skip_link_detection=True)
        info.description = "Web Serial port"
        if port.vid is not None:
            info.vid, info.pid = port.vid, port.pid
            info.hwid = f"USB VID:PID={port.vid:04X}:{port.pid:04X}"
        infos.append(info)
    return infos
