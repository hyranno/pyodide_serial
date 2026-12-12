import pytest
import serial

NAME = "webserial-1a86-55d3"


def open_port(**kwargs):
    return serial.Serial(NAME, 115200, **kwargs)


def opens(port):
    return [entry for entry in port.log if entry[0] == "open"]


def test_opens_with_the_settings(port):
    s = open_port(bytesize=7, parity="E", stopbits=2)
    _, options, dtr, rts = port.log[0]
    assert options == {
        "baudRate": 115200,
        "dataBits": 7,
        "parity": "even",
        "stopBits": 2,
        "flowControl": "none",
        "bufferSize": 65536,
    }
    assert (dtr, rts) == (True, True)
    s.close()
    assert not port.is_open


def test_lines_set_before_opening(port):
    s = serial.Serial()
    s.port = NAME
    s.dtr = s.rts = False
    s.open()
    assert port.log[0][2:] == (False, False)


def test_hardware_flow_control_leaves_rts_to_the_driver(port):
    open_port(rtscts=True)
    _, options, dtr, rts = port.log[0]
    assert options["flowControl"] == "hardware"
    assert (dtr, rts) == (True, None)


@pytest.mark.parametrize(
    "setting", [{"parity": "M"}, {"bytesize": 5}, {"stopbits": 1.5}, {"xonxoff": True}]
)
def test_unsupported_settings(port, setting):
    with pytest.raises(ValueError):
        open_port(**setting)
    s = open_port()
    with pytest.raises(ValueError):
        setattr(s, *next(iter(setting.items())))
    s.timeout = 1  # the port is still usable
    assert len(opens(port)) == 1


def test_changed_settings_reopen_and_keep_received_data(bridge, port):
    s = open_port(timeout=1)
    port.receive(b"ab")
    assert s.read(1) == b"a"
    s.baudrate = 115200
    s.timeout = s.write_timeout = 2
    assert len(opens(port)) == 1
    s.baudrate = 1000000
    assert [o[1]["baudRate"] for o in opens(port)] == [115200, 1000000]
    assert s.read(1) == b"b"


def test_open_twice_fails(port):
    s = open_port()
    with pytest.raises(serial.SerialException, match="already open"):
        s.open()
    with pytest.raises(serial.SerialException, match="could not open port"):
        open_port()


def test_closed_port(port):
    s = open_port()
    s.close()
    s.close()
    for call in [s.read, s.flush, s.reset_input_buffer, lambda: s.write(b"x"), lambda: s.cts]:
        with pytest.raises(serial.PortNotOpenError):
            call()


def test_read_waits_for_all_bytes(bridge, port):
    s = open_port(timeout=1)
    start = bridge.clock.now
    port.receive(b"ab", after=0.2)
    port.receive(b"cde", after=0.5)
    assert s.read(4) == b"abcd"
    assert bridge.clock.now - start == pytest.approx(0.5)
    assert s.read(1) == b"e"


def test_read_timeout_returns_what_is_there(bridge, port):
    s = open_port(timeout=1)
    start = bridge.clock.now
    port.receive(b"ab", after=0.2)
    assert s.read(4) == b"ab"
    assert bridge.clock.now - start == pytest.approx(1)


def test_read_without_waiting(port):
    s = open_port(timeout=0)
    assert s.read(10) == b""
    port.receive(b"ab")
    port.receive(b"late", after=1)
    assert s.read(10) == b"ab"


def test_read_forever(port):
    s = open_port(timeout=None)
    port.receive(b"x", after=10000)
    assert s.read() == b"x"


def test_inter_byte_timeout(bridge, port):
    s = open_port(timeout=10, inter_byte_timeout=0.1)
    start = bridge.clock.now
    port.receive(b"a", after=1)
    port.receive(b"b", after=1.05)
    port.receive(b"c", after=2)
    assert s.read(3) == b"ab"
    assert bridge.clock.now - start == pytest.approx(1.15)


def test_single_byte_reads_do_not_call_javascript(port):
    s = open_port(timeout=1)
    port.receive(b"x" * 1000)
    s.read(1)
    waits = s._transport.waits
    for _ in range(999):
        assert s.read(1) == b"x"
    assert s._transport.waits == waits


def test_readline_and_read_until(port):
    s = open_port(timeout=1)
    port.receive(b"one\ntwo;three")
    assert s.readline() == b"one\n"
    assert s.read_until(b";") == b"two;"
    assert s.read_until(b";") == b"three"


def test_in_waiting(port):
    s = open_port()
    assert s.in_waiting == 0
    port.receive(b"abc")
    assert s.in_waiting == 3
    assert s.read_all() == b"abc"


def test_reset_input_buffer(port):
    s = open_port(timeout=0)
    port.receive(b"abcd")
    s.read(1)
    port.receive(b"ef")
    s.reset_input_buffer()
    assert s.read(10) == b""


def test_write(port):
    s = open_port()
    assert s.write(b"ab") == 2
    assert s.write(bytearray(b"cd")) == 2
    assert port.written == b"abcd"
    with pytest.raises(TypeError):
        s.write("text")


def test_write_timeout(port):
    port.write_blocks = True
    s = open_port(write_timeout=1)
    with pytest.raises(serial.SerialTimeoutException):
        s.write(b"x")


def test_lost_device(port):
    s = open_port(timeout=1)
    port.receive(b"ab")
    s.read(1)
    port.lost = True
    assert s.read(5) == b"b"
    with pytest.raises(serial.SerialException, match="device has been lost"):
        s.read(5)
    with pytest.raises(serial.SerialException, match="device has been lost"):
        _ = s.in_waiting


def test_control_lines(port):
    s = open_port()
    s.rts = False
    s.dtr = False
    s.break_condition = True
    assert port.log[1:] == [
        ("rts", False, True),
        ("signals", {"dataTerminalReady": False}),
        ("signals", {"break": True}),
    ]
    assert s.cts is True
    assert s.cd is False
