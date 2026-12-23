"""Runs pyserial and pyvisa-py on CPython with this package's modules and a fake bridge."""

import importlib
import sys

import fake_bridge
import fake_usb_bridge
import pytest

from pyodide_serial import _activate

sys.modules["pyodide_serial._bridge"] = fake_bridge
sys.modules["pyodide_serial._usb_bridge"] = fake_usb_bridge
_activate.install()  # before the tests import pyserial and PyUSB


@pytest.fixture
def bridge(monkeypatch):
    fake_bridge.reset()
    ports = importlib.import_module("pyodide_serial._ports")
    ports._names.clear()
    ports._chosen.clear()
    monkeypatch.setattr(sys.modules["serial.serialposix"], "time", fake_bridge.clock)
    return fake_bridge


@pytest.fixture
def port(bridge):
    port = bridge.Port()
    bridge.ports.append(port)
    return port


@pytest.fixture
def usb_bridge():
    fake_usb_bridge.reset()
    importlib.import_module("usb.backend.libusb1")._claims.clear()
    return fake_usb_bridge


@pytest.fixture
def instrument(usb_bridge):
    instrument = usb_bridge.Device()
    usb_bridge.devices.append(instrument)
    return instrument
