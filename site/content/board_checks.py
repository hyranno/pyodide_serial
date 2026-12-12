"""Checks with the development board (board-checks.ipynb), through pyserial and pyvisa only.

The board runs the SCPI stub (doc/dev/dev-board.md in the repository), and both of its ports are
permitted. Every check runs even if another one fails.
"""

import time
import traceback

import pyvisa
import serial
from serial.tools import list_ports

UART_VID = 0x1A86  # CH343P -> UART0 of the ESP32-S3
USB_VID = 0x303A  # the ESP32-S3's own USB


def pattern(n):
    return bytes(0x41 + ((i * 7 + (i >> 8)) % 26) for i in range(n))


def port_name(vid):
    for info in list_ports.comports():
        if info.vid == vid:
            return info.device
    raise RuntimeError(f"no permitted port with VID {vid:04x}: choose it with select_port()")


def open_uart(baudrate=115200, **kwargs):
    return serial.Serial(port_name(UART_VID), baudrate, timeout=1, write_timeout=5, **kwargs)


def ask(port, command):
    port.reset_input_buffer()
    port.write(command.encode() + b"\n")
    return port.readline().decode("latin-1").strip()


def boot_count(port):
    return int(ask(port, "SYST:BOOT?").split(",")[0])


def set_uart_to_115200():
    for baudrate in [115200, 1000000]:
        with open_uart(baudrate) as port:
            port.write(b"\n")  # ends what a wrong baud rate left in the stub
            if ask(port, "*IDN?").startswith("PYODIDE_SERIAL"):
                port.write(b"SYST:BAUD 115200\n")
                return f"was {baudrate} bps"
    raise RuntimeError("the stub does not answer: press RST on the board")


def pyvisa_query(vid):
    rm = pyvisa.ResourceManager("@py")
    with rm.open_resource(
        f"ASRL{port_name(vid)}::INSTR",
        baud_rate=115200,
        read_termination="\n",
        write_termination="\n",
    ) as inst:
        reply = inst.query("*IDN?")
    assert reply.startswith("PYODIDE_SERIAL"), reply
    return reply


def open_and_close_do_not_reset():
    with open_uart() as port:
        before = boot_count(port)
    for _ in range(5):
        with open_uart(9600) as port:  # pyvisa-py opens at 9600 bps, then sets the baud rate
            port.baudrate = 115200
            time.sleep(0.2)
    with open_uart() as port:
        resets = boot_count(port) - before
    assert resets == 0, f"{resets} reset(s)"


def lines_reset_on_purpose():
    with open_uart() as port:
        before = boot_count(port)
        port.dtr = False  # DTR off, RTS on: EN low
        time.sleep(0.1)
        port.dtr = True
        time.sleep(1)
        ask(port, "")  # after the messages of the boot ROM
        resets = boot_count(port) - before
    assert resets == 1, f"{resets} reset(s)"


def flush_waits_for_the_data():
    with open_uart() as port:
        start = time.monotonic()
        port.write(b" " * 5000)
        written = time.monotonic() - start
        port.flush()
        flushed = time.monotonic() - start
        port.write(b"\n")
        assert ask(port, "*IDN?").startswith("PYODIDE_SERIAL")
        port.reset_output_buffer()
        assert ask(port, "*IDN?").startswith("PYODIDE_SERIAL")
    # 5000 bytes take 0.43 s at 115200 bps; chips and drivers keep some of them.
    return f"write() returned after {written:.2f} s, flush() after {flushed:.2f} s"


def close_sends_everything():
    with open_uart() as port:
        port.write(b" " * 5000 + b"\nSYST:BAUD 1000000\n")
    time.sleep(0.1)
    with open_uart(1000000) as port:
        reply = ask(port, "*IDN?")
        port.write(b"SYST:BAUD 115200\n")
    assert reply.startswith("PYODIDE_SERIAL"), f"the command before close() was lost: {reply!r}"


def reset_input_buffer_drops_everything():
    with open_uart() as port:
        port.write(b"FETC:ARR? 4096\n")
        end = time.monotonic() + 0.6
        while time.monotonic() < end:  # Python is busy: the data waits in the browser
            pass
        reply = ask(port, "*IDN?")
    assert reply.startswith("PYODIDE_SERIAL"), repr(reply[:80])


def bulk(vid, baudrate, repeat, size=16 * 1024):
    if vid == UART_VID:
        set_uart_to_115200()  # a check that failed may have left another baud rate
        if baudrate != 115200:
            with open_uart() as port:
                port.write(f"SYST:BAUD {baudrate}\n".encode())
        time.sleep(0.1)
    expected = pattern(size) + b"\n"
    bad = 0
    rm = pyvisa.ResourceManager("@py")
    with rm.open_resource(
        f"ASRL{port_name(vid)}::INSTR", baud_rate=baudrate, write_termination="\n", timeout=5000
    ) as inst:
        start = time.monotonic()
        for _ in range(repeat):
            inst.write(f"FETC:ARR? {size}")
            bad += inst.read_raw() != expected
        rate = repeat * size / (time.monotonic() - start) / 1000
        if vid == UART_VID:
            inst.write("SYST:BAUD 115200")
    assert bad == 0, f"{bad} of {repeat} responses are wrong"
    return f"{repeat} x {size} B, {rate:.1f} kB/s"


def main():
    failed = []

    def check(function, *args):
        name = " ".join([function.__name__, *map(str, args)])
        try:
            print("PASS", name, "|", function(*args) or "", flush=True)
        except Exception as e:
            traceback.print_exc()
            print("FAIL", name, "|", f"{type(e).__name__}: {e}", flush=True)
            failed.append(name)

    print("ports:", [info.device for info in list_ports.comports()])
    check(set_uart_to_115200)
    check(pyvisa_query, UART_VID)
    check(pyvisa_query, USB_VID)
    check(open_and_close_do_not_reset)
    check(lines_reset_on_purpose)
    check(flush_waits_for_the_data)
    check(close_sends_everything)
    check(reset_input_buffer_drops_everything)
    check(bulk, UART_VID, 115200, 5)
    check(bulk, UART_VID, 1000000, 100)
    check(bulk, USB_VID, 115200, 100)
    print("RESULT:", f"FAILED: {', '.join(failed)}" if failed else "OK")
