"""Activation in a new interpreter, as the order of the imports matters."""

import subprocess
import sys

import pytest

FILE = "import serial; file = serial.Serial.__init__.__code__.co_filename\n"
OURS = FILE + "assert file.endswith('_serialposix.py'), file\n"
FAKE = "import sys, fake_bridge; sys.modules['pyodide_serial._bridge'] = fake_bridge\n"
INSTALL = FAKE + "from pyodide_serial import _activate; _activate.install()\n"
VISA = (
    "import pyvisa; rm = pyvisa.ResourceManager('@py')\n"
    "fake_bridge.ports.append(fake_bridge.Port())\n"
    "assert rm.list_resources() == ('ASRLwebserial-1a86-55d3::INSTR',), rm.list_resources()\n"
)


@pytest.mark.parametrize(
    "code",
    [
        INSTALL + OURS + VISA,
        "import serial\n" + INSTALL + OURS + VISA,
        "import serial.tools.list_ports\n" + INSTALL + OURS + VISA,
        "import pyvisa; pyvisa.ResourceManager('@py')\n" + INSTALL + OURS + VISA,
        INSTALL + INSTALL + OURS,
    ],
    ids=["first", "after serial", "after list_ports", "after pyvisa-py", "twice"],
)
def test_order(code):
    subprocess.run([sys.executable, "-c", code], cwd="tests", check=True)


def test_does_nothing_outside_pyodide():
    code = (
        "import pyodide_serial; pyodide_serial.activate()\n"
        + FILE
        + "assert file.endswith('serialutil.py'), file"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
