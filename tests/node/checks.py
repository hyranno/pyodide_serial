"""Checks of the whole path, from pyvisa-py to JavaScript streams. Run by run.mjs."""

import asyncio
import gc
import time

import pyvisa
import serial
from pyodide.ffi import run_sync
from serial.tools import list_ports

NAME = "webserial-1a86-55d3"
port = ports[0]  # noqa: F821  (set by run.mjs)


def pattern(n):
    return bytes(0x41 + ((i * 7 + (i >> 8)) % 26) for i in range(n))


def sleep(seconds):
    """Let the event loop run, unlike a busy Python program."""
    run_sync(asyncio.sleep(seconds))


def clear_logs():
    port.log.length = port.sent.length = 0


def check_names():
    assert [p.device for p in list_ports.comports()] == [NAME, "webserial-303a-1001"]


def check_lines_and_reopening():
    clear_logs()
    s = serial.Serial(NAME, 9600, timeout=1)
    s.baudrate = 115200
    s.write(b"*IDN?\n")
    assert s.readline() == b"MOCK,WebSerialStub,0,1.0\n"
    assert s.cts is True and s.dsr is False
    s.close()
    on, off = ["DTR on", "RTS on", "DTR on"], ["RTS off", "DTR off"]
    expected = ["open 9600", *on, *off, "close", "open 115200", *on, *off, "close"]
    assert port.log.to_py() == expected, port.log.to_py()


def check_timeouts():
    with serial.Serial(NAME, 115200, timeout=0.2) as s:
        start = time.monotonic()
        assert s.read(1) == b""
        assert 0.15 < time.monotonic() - start < 1
        s.timeout = 0
        assert s.read(1) == b""

        s.write_timeout = 0.1
        port.writeMs = 2000
        start = time.monotonic()
        try:
            s.write(b"LOST\n")
        except serial.SerialTimeoutException:
            assert time.monotonic() - start < 1
        else:
            raise AssertionError("no write timeout")
        finally:
            port.writeMs = 0
        s.timeout = 1
        s.write(b"*IDN?\n")  # the port still works
        assert s.readline().startswith(b"MOCK")


def check_buffers():
    with serial.Serial(NAME, 115200, timeout=0.2) as s:
        s.write(b"*IDN?\n")
        while s.in_waiting < 25:  # polling must let the data in
            pass
        s.reset_input_buffer()
        assert s.read(1) == b""
        # Data that only the JavaScript side has seen
        s.write(b"*IDN?\n")
        sleep(0.05)
        s.reset_input_buffer()
        assert s.read(1) == b""
        s.flush()
        s.reset_output_buffer()
        s.write(b"*IDN?\n")
        assert s.readline().startswith(b"MOCK")


def check_close_sends_everything():
    clear_logs()
    port.writeMs = 100
    s = serial.Serial(NAME, 115200, write_timeout=0)
    s.write(b"OUTP OFF\n")  # does not wait
    assert port.sent.length == 0
    s.close()
    port.writeMs = 0
    assert port.sent.to_py() == ["OUTP OFF"], port.sent.to_py()


def check_errors():
    s = serial.Serial(NAME, 115200, timeout=1)
    try:
        serial.Serial(NAME)
    except serial.SerialException as e:
        assert "already open" in str(e), e
    else:
        raise AssertionError("opened twice")
    port.framingError()
    sleep(0.01)
    s.write(b"*IDN?\n")
    assert s.readline().startswith(b"MOCK")

    s.timeout = None
    s.write(b"*IDN?\n")
    sleep(0.05)
    port.lose()
    assert s.read(100).startswith(b"MOCK")
    for call in [s.read, lambda: s.write(b"x"), s.flush]:
        try:
            call()
        except serial.SerialException as e:
            assert "lost" in str(e), e
        else:
            raise AssertionError("no error after the device was lost")
    try:
        s.close()
    except serial.SerialException:
        pass
    with serial.Serial(NAME):  # connected again
        pass


def check_garbage_collection():
    serial.Serial(NAME)
    gc.collect()
    sleep(0.05)
    assert not port.isOpen


def check_pyvisa():
    rm = pyvisa.ResourceManager("@py")
    assert f"ASRL{NAME}::INSTR" in rm.list_resources()
    for baudrate, repeat in [(115200, 2), (1000000, 50)]:
        inst = rm.open_resource(
            f"ASRL{NAME}::INSTR",
            baud_rate=baudrate,
            read_termination="\n",
            write_termination="\n",
            timeout=10000,
        )
        assert inst.query("*IDN?") == "MOCK,WebSerialStub,0,1.0"
        size = 16 * 1024
        expected = pattern(size) + b"\n"
        start = time.monotonic()
        for _ in range(repeat):
            inst.write(f"FETC:ARR? {size}")
            assert inst.read_raw() == expected
        rate = repeat * size / (time.monotonic() - start) / 1000
        print(f"  {baudrate} bps: {repeat} x {size} B, {rate:.1f} kB/s")
        assert rate > 0.8 * baudrate / 10 / 1000
        inst.close()


def check_called_synchronously():
    try:
        list_ports.comports()
    except serial.SerialException as e:
        assert "async def" in str(e), e
    else:
        raise AssertionError("no error")


for check in [
    check_names,
    check_lines_and_reopening,
    check_timeouts,
    check_buffers,
    check_close_sends_everything,
    check_errors,
    check_garbage_collection,
    check_pyvisa,
]:
    print(check.__name__)
    check()
