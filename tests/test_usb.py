"""Unmodified PyUSB and pyvisa-py on top of the WebUSB backend."""

import gc

import pytest
import pyvisa
import usb.core
import usb.util
from pyvisa import constants

import pyodide_serial

NAME = "USB0::0x0957::0x1796::MY001::INSTR"
LISTED = "USB0::2391::6038::MY001::1::INSTR"


@pytest.fixture
def rm(bridge, usb_bridge):
    rm = pyvisa.ResourceManager("@py")
    yield rm
    rm.close()


def open_instrument(rm, name=NAME):
    return rm.open_resource(name, read_termination="\n", write_termination="\n")


@pytest.mark.parametrize("name", [NAME, LISTED])
def test_query(rm, usb_bridge, instrument, name):
    inst = open_instrument(rm, name)
    assert inst.query("*IDN?") == "MOCK,USBTMC,0,1.0"
    assert usb_bridge.asked == []
    inst.close()
    # 7: GET_CAPABILITIES, 160: REN_CONTROL
    controls = ["control 7 interface", "control 160 interface"]
    assert instrument.log == ["open", "claim 1", *controls, "release 1", "close"]


@pytest.mark.parametrize("size", [51, 52, 53, 5000, 50_000])
def test_long_messages(rm, instrument, size):
    inst = open_instrument(rm)
    inst.chunk_size = 100_000  # pyvisa-py ends a longer answer there, on a PC too
    text = "x" * size
    assert inst.query(f"ECHO {text}") == text


def test_timeout(rm, instrument):
    inst = open_instrument(rm)
    with pytest.raises(pyvisa.VisaIOError) as error:
        inst.read()
    assert error.value.error_code == constants.StatusCode.error_timeout
    assert inst.query("*IDN?") == "MOCK,USBTMC,0,1.0"


def test_listing_neither_opens_nor_asks(rm, usb_bridge, instrument):
    assert rm.list_resources() == (LISTED,)
    assert instrument.log == usb_bridge.asked == []


def test_asks_for_a_device_that_is_not_permitted(rm, usb_bridge):
    usb_bridge.choice = usb_bridge.Device()
    assert open_instrument(rm).query("*IDN?") == "MOCK,USBTMC,0,1.0"
    assert usb_bridge.asked == [{"vendorId": 0x0957, "productId": 0x1796}]


def test_asks_for_another_serial_number(rm, usb_bridge, instrument):
    usb_bridge.choice = usb_bridge.Device(serial="MY002")
    open_instrument(rm, NAME.replace("MY001", "MY002"))
    assert len(usb_bridge.asked) == 1
    assert instrument.log == []


def test_nothing_chosen(rm, usb_bridge):
    with pytest.raises(usb.core.USBError, match="dialog was closed"):
        open_instrument(rm)


def test_select_usbtmc(usb_bridge):
    usb_bridge.choice = usb_bridge.Device()
    assert pyodide_serial.select_usbtmc() == LISTED
    assert usb_bridge.asked == [{"classCode": 0xFE, "subclassCode": 3}]


def test_open_twice(rm, instrument):
    inst = open_instrument(rm)
    with pytest.raises(usb.core.USBError, match="already open"):
        open_instrument(rm)
    assert inst.query("*IDN?") == "MOCK,USBTMC,0,1.0"
    inst.close()
    gc.collect()
    open_instrument(rm).close()


def test_claim_refused(rm, instrument):
    instrument.refuses_claim = True
    with pytest.raises(usb.core.USBError, match="claim"):
        open_instrument(rm)
    assert instrument.log == ["open", "close"]


def test_find(usb_bridge, instrument):
    usb_bridge.devices.append(usb_bridge.Device(pid=2, serial=None))
    assert len(list(usb.core.find(find_all=True))) == 2
    assert usb.core.find(idVendor=0x0957, idProduct=2).serial_number is None
    assert usb.core.find(idProduct=3) is None
    assert usb_bridge.asked == []
    usb_bridge.choice = usb_bridge.Device(vid=1)
    assert usb.core.find(idVendor=1).idVendor == 1
    assert usb_bridge.asked == [{"vendorId": 1}]


def test_descriptors(instrument):
    device = usb.core.find()
    assert (device.manufacturer, device.product) == ("MOCK", "Meter µ")
    assert [i.bInterfaceClass for i in device[0]] == [0xFF, 0xFE]
    assert "Bulk IN" in str(device)
    assert instrument.log == []
