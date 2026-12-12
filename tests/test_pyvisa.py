"""Unmodified pyvisa-py on top of the package."""

import pytest
import pyvisa
from pyvisa import constants


@pytest.fixture
def rm():
    rm = pyvisa.ResourceManager("@py")
    yield rm
    rm.close()


@pytest.mark.parametrize("name", ["webserial-1a86-55d3", "COM3", "/dev/ttyUSB0"])
def test_query(rm, bridge, port, name):
    bridge.choice = port
    inst = rm.open_resource(f"ASRL{name}::INSTR", read_termination="\n", write_termination="\n")
    port.receive(b"MOCK,Stub\n", after=0.1)
    assert inst.query("*IDN?") == "MOCK,Stub"
    assert port.written == b"*IDN?\n"


def test_list_resources(rm, port):
    assert rm.list_resources() == ("ASRLwebserial-1a86-55d3::INSTR",)


def test_settings(rm, bridge, port):
    bridge.choice = port
    inst = rm.open_resource(
        "ASRLCOM3::INSTR", baud_rate=1000000, parity=constants.Parity.even, timeout=100
    )
    assert port.log[-1][1]["baudRate"] == 1000000
    assert port.log[-1][1]["parity"] == "even"
    with pytest.raises(pyvisa.VisaIOError) as error:
        inst.read()
    assert error.value.error_code == constants.StatusCode.error_timeout
    inst.flush(constants.BufferOperation.discard_read_buffer)
    inst.close()
    assert not port.is_open
