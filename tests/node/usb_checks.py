"""Checks of the whole path, from pyvisa-py's USB resources to WebUSB. Run by run.mjs."""

import asyncio
import gc
import time

import js
import pyvisa
import usb.core
from pyodide.ffi import run_sync

NAME = "USB0::0x0957::0x1796::MY001::INSTR"
device = usb_device  # noqa: F821  (set by run.mjs)
rm = pyvisa.ResourceManager("@py")


def pattern(n):
    return bytes(0x41 + ((i * 7 + (i >> 8)) % 26) for i in range(n))


def open_instrument(**options):
    device.log.length = device.sent.length = 0
    return rm.open_resource(NAME, read_termination="\n", write_termination="\n", **options)


def fails(function, *words):
    try:
        function()
    except Exception as e:
        assert all(word in str(e) for word in words), e
        return
    raise AssertionError("no error")


def check_listing():
    assert "USB0::2391::6038::MY001::1::INSTR" in rm.list_resources()
    assert device.log.length == 0


def check_query():
    inst = open_instrument()
    assert inst.query("*IDN?") == "MOCK,WebUSBStub,0,1.0"
    inst.close()
    assert device.log.to_py() == ["open", "claim 1", "release 1", "close"], device.log.to_py()


def check_long_responses():
    inst = open_instrument(timeout=10000)
    # Around a full packet (512 bytes with the header of 12), where the end is easy to miss
    for size in [498, 499, 500, 1011, 16 * 1024]:
        inst.write(f"FETC:ARR? {size}")
        assert inst.read_raw() == pattern(size) + b"\n", size
    inst.chunk_size = 1024 * 1024
    size = 300_000
    start = time.monotonic()
    inst.write(f"FETC:ARR? {size}")
    assert inst.read_raw() == pattern(size) + b"\n"
    print(f"  {size / (time.monotonic() - start) / 1000:.0f} kB/s")
    inst.close()


def check_read_timeout():
    """An answer after the timeout goes to the next read, and nothing is lost."""
    inst = open_instrument(timeout=100)
    start = time.monotonic()
    fails(lambda: inst.query("SLOW?"), "VI_ERROR_TMO")
    assert 0.08 < time.monotonic() - start < 1
    device.lateAnswer()
    assert inst.read() == "slow"
    assert inst.query("*IDN?") == "MOCK,WebUSBStub,0,1.0"
    inst.close()


def check_shorter_read_after_timeout():
    """The transfer that timed out is longer than the next reads, which share its data."""
    inst = open_instrument(timeout=50)
    fails(lambda: inst.query("SLOW?"), "VI_ERROR_TMO")
    device.lateAnswer()
    endpoint = inst.visalib.sessions[inst.session].interface.usb_recv_ep
    first = endpoint.read(8, 500).tobytes()
    rest = endpoint.read(512, 500).tobytes()
    assert first + rest == b"\x02" + first[1:3] + b"\0\x05\0\0\0\x01\0\0\0slow\n\0\0\0", (
        first,
        rest,
    )
    fails(lambda: endpoint.read(512, 50), "timed out")
    inst.close()


def check_write_timeout():
    """A command that timed out must not reach the instrument later."""
    inst = open_instrument()
    device.busy = True
    fails(lambda: inst.write("OUTP ON"), "timed out")
    device.busy = False
    assert inst.query("*IDN?") == "MOCK,WebUSBStub,0,1.0"
    assert device.sent.to_py() == ["*IDN?"], device.sent.to_py()
    inst.close()


def check_driver():
    device.driver = True
    fails(open_instrument, "NetworkError", "driver of the operating system", "another program")
    assert not device.opened
    for platform, word in [("Windows", "WinUSB"), ("Linux", "udev"), ("macOS", "operating system")]:
        js.navigator.userAgentData = js.JSON.parse(f'{{"platform": "{platform}"}}')
        fails(open_instrument, "NetworkError", word, "another program")
    del js.navigator.userAgentData
    device.driver = False


def check_stall():
    dev = usb.core.find(idVendor=0x0957)
    fails(lambda: dev.ctrl_transfer(0xC0, 1, 0, 0, 8), "stall")
    usb.util.dispose_resources(dev)
    assert not device.opened


def check_garbage_collection():
    dev = usb.core.find(idVendor=0x0957)
    dev.read  # noqa: B018
    usb.util.claim_interface(dev, 1)
    assert device.opened
    del dev
    gc.collect()
    run_sync(asyncio.sleep(0.05))
    assert not device.opened


def check_not_permitted():
    fails(lambda: usb.core.find(idVendor=1), "in a notebook", "requestDevice")


for check in [
    check_listing,
    check_query,
    check_long_responses,
    check_read_timeout,
    check_shorter_read_after_timeout,
    check_write_timeout,
    check_driver,
    check_stall,
    check_garbage_collection,
    check_not_permitted,
]:
    print(check.__name__)
    check()
