import pytest
import serial
import serial.tools.list_ports

import pyodide_serial


def names():
    return [info.device for info in serial.tools.list_ports.comports()]


def test_names_from_usb_ids(bridge):
    bridge.ports += [bridge.Port(), bridge.Port(0x303A, 0x1001), bridge.Port(), bridge.Port(None)]
    infos = serial.tools.list_ports.comports()
    assert [i.device for i in infos] == [
        "webserial-1a86-55d3",
        "webserial-303a-1001",
        "webserial-1a86-55d3-2",
        "webserial-other",
    ]
    assert (infos[1].vid, infos[1].pid) == (0x303A, 0x1001)
    assert len(list(serial.tools.list_ports.grep("303a:1001"))) == 1


def test_names_do_not_depend_on_the_order(bridge):
    first, second = bridge.Port(), bridge.Port()
    bridge.ports.append(first)
    assert names() == ["webserial-1a86-55d3"]
    bridge.ports.insert(0, second)
    assert names() == ["webserial-1a86-55d3-2", "webserial-1a86-55d3"]
    assert pyodide_serial.port_name(first) == "webserial-1a86-55d3"


def test_name_is_reused_after_reconnecting(bridge):
    bridge.ports.append(bridge.Port())
    assert names() == ["webserial-1a86-55d3"]
    bridge.ports[:] = [bridge.Port()]
    assert names() == ["webserial-1a86-55d3"]


def test_webserial_always_asks_once_per_object(bridge, port):
    bridge.choice = bridge.Port(0x303A, 0x1001)
    s = serial.Serial("webserial")
    assert bridge.choice.log[0][0] == "open"
    s.close()
    s.open()
    assert bridge.asked == [(None, None)]


def test_name_for_a_pc_does_not_take_the_only_port_unasked(bridge, port):
    with pytest.raises(serial.SerialException, match="no serial port was chosen"):
        serial.Serial("COM3")
    assert bridge.asked == [(None, None)]
    assert port.log == []


def test_each_name_for_a_pc_asks(bridge, port):
    bridge.choice = port
    serial.Serial("COM3").close()
    serial.Serial("COM4").close()
    assert len(bridge.asked) == 2


def test_name_for_a_pc_asks_and_remembers(bridge, port):
    other = bridge.Port(0x303A, 0x1001)
    bridge.ports.append(other)
    bridge.choice = other
    serial.Serial("/dev/ttyUSB0").close()
    serial.Serial("/dev/ttyUSB0").close()
    assert len(bridge.asked) == 1
    assert [entry[0] for entry in other.log] == ["open", "close"] * 2


def test_usb_name_that_is_not_permitted_asks_for_that_device(bridge, port):
    bridge.choice = bridge.Port(0x303A, 0x1001)
    serial.Serial("webserial-303a-1001")
    assert bridge.choice.log[0][0] == "open"
    assert bridge.asked == [(0x303A, 0x1001)]


def test_nothing_chosen(bridge):
    with pytest.raises(serial.SerialException, match="no serial port was chosen"):
        serial.Serial("COM3")


def test_select_port(bridge, port):
    bridge.choice = bridge.Port(0x303A, 0x1001)
    assert pyodide_serial.select_port("COM3") == "webserial-303a-1001"
    serial.Serial("COM3")
    assert bridge.choice.log[0][0] == "open"
