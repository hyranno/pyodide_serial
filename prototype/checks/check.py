"""Checks of the phase 1 prototype against a port running the SCPI stub.

Runs on Pyodide: in Node.js with a mock port (run.mjs), or in the browser with the board.
"""

import time
import zlib

import pyvisa


def pattern(n):
    return bytes(0x41 + ((i * 7 + (i >> 8)) % 26) for i in range(n))


def check_names(rm):
    # ASRLwebserial::INSTR always shows a button to choose a port (step 3 cells of the notebook).
    for name in [
        "ASRLwebserial0::INSTR",
        "ASRLCOM3::INSTR",
        "ASRL/dev/ttyUSB0::INSTR",
    ]:
        inst = rm.open_resource(name, read_termination="\n", write_termination="\n")
        print(
            f"{name}: board={inst.visalib.sessions[inst.session].parsed.board!r}",
            "->",
            inst.query("*IDN?"),
        )
        inst.close()


def check_bulk(rm, baudrate, size=16 * 1024, repeat=100, resource="ASRLwebserial0::INSTR"):
    inst = rm.open_resource(
        resource,
        baud_rate=baudrate,
        read_termination="\n",
        write_termination="\n",
        timeout=10000,
    )
    expected = pattern(size)
    bad = 0
    start = time.monotonic()
    for _ in range(repeat):
        inst.write(f"FETC:ARR? {size}")
        data = inst.read_raw()
        if data != expected + b"\n":
            bad += 1
    elapsed = time.monotonic() - start
    opened = inst.visalib.sessions[inst.session].interface.open_count
    inst.close()
    rate = size * repeat / elapsed / 1000
    print(
        f"{baudrate} bps: {repeat} x {size} B, {bad} bad, {elapsed:.2f} s ({rate:.1f} kB/s),",
        f"crc32 {zlib.crc32(expected):08x}, SerialPort.open() called {opened} time(s)",
    )
    return bad


def main(baudrates=None):
    """Run the checks; webserial_proto must be activated (at kernel start or by hand)."""
    rm = pyvisa.ResourceManager("@py")
    print("list_resources:", rm.list_resources())
    check_names(rm)
    bad = 0
    for baudrate in baudrates or [115200, 1000000]:
        repeat = 10 if baudrate < 500000 else 100
        bad += check_bulk(rm, baudrate, repeat=repeat)
    print("RESULT:", "OK" if bad == 0 else f"{bad} bad responses")


def use_mock_port():
    """Use the mock port of mock_port.mjs in place of navigator.serial (no board needed)."""
    from pathlib import Path

    import js
    from pyodide.code import run_js

    src = Path(__file__).with_name("mock_port.mjs").read_text().replace("export ", "")
    mock = run_js(src + "\n({ MockSerialPort, pattern });")
    port = mock.MockSerialPort.new()
    js.globalThis.webserialProtoSerial = run_js("(port) => ({ getPorts: async () => [port] })")(
        port
    )
    return port


def use_web_serial():
    """Use navigator.serial again after use_mock_port()."""
    import js

    js.globalThis.webserialProtoSerial = js.undefined
