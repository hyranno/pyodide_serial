"""Checks of the phase 1 prototype with the development board (board-checks.ipynb).

The board runs the SCPI stub (doc/dev/dev-board.md) and both of its ports are permitted.
Steps 6 (bulk responses) and 7 (DTR/RTS) of the phase 1 plan. Each step prints
``STEP <name>: PASS|FAIL|INFO <details>`` and the remaining steps run even if one fails.
INFO: a measurement with no expected result.
"""

import asyncio
import re
import time
import traceback

import check
import pyvisa
import serial
import serial.tools.list_ports
import webserial_proto._port
from pyodide.ffi import run_sync

UART_VID = 0x1A86  # CH343P -> UART0
USB_VID = 0x303A  # the ESP32-S3's own USB
BAUDRATES = (115200, 1000000)

results = []


def _step(name, fn):
    try:
        ok, details = fn()
    except Exception as e:
        traceback.print_exc()
        ok, details = False, f"{type(e).__name__}: {e}"
    status = {True: "PASS", False: "FAIL", None: "INFO"}[ok]
    results.append((name, status, details))
    print(f"STEP {name}: {status} {details}", flush=True)


def wait(seconds):
    run_sync(asyncio.sleep(seconds))


def port_name(vid, timeout=10):
    """Name of the permitted port with this vendor ID. Looked up each time: a reset of the chip
    disconnects its own USB port, which may change the order of the ports."""
    deadline = time.monotonic() + timeout
    while True:
        names = [p.device for p in serial.tools.list_ports.comports() if p.vid == vid]
        if names:
            return names[0]
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"no permitted port with VID {vid:04x}: choose it, or replug the board"
            )
        wait(0.2)


def open_port(vid, baudrate=115200, dtr=True, rts=True, safe=True):
    """Open with pyserial; the first I/O really opens the port (see WebSerial.open())."""
    port = serial.serial_for_url(
        port_name(vid), do_not_open=True, baudrate=baudrate, timeout=1, write_timeout=5
    )
    port.safe_lines = safe
    port.dtr = dtr
    port.rts = rts
    port.open()
    _ = port.in_waiting
    return port


def settle(port, quiet=0.6, limit=5):
    """Read until nothing has come for a while; return it (the ROM's messages after a reset)."""
    data = b""
    port.timeout = quiet
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        chunk = port.read(1) + port.read(port.in_waiting)
        if not chunk:
            break
        data += chunk
    port.timeout = 1
    return data


def ask(port, command, expected=r".+", tries=3):
    for _ in range(tries):
        port.reset_input_buffer()
        port.write(b"\n" + command.encode() + b"\n")  # "\n" first: end a broken line
        reply = port.readline().decode("latin-1").strip()
        if re.fullmatch(expected, reply):
            return reply
        settle(port)
    raise RuntimeError(f"no valid reply to {command}; last: {reply!r}")


def boot_count(port):
    return int(ask(port, "SYST:BOOT?", r"\d+,\w+,\d+").split(",")[0])


def reset_chip():
    """Reset into the stub with the auto-program circuit, e.g. out of the download mode."""
    port = open_port(UART_VID)
    port.set_lines(False, True)  # EN low
    wait(0.1)
    port.set_lines(False, False)  # run, with GPIO0 high
    wait(1)
    port.close()


def set_uart_baud(baudrate, may_reset=True):
    """Switch the stub's UART to baudrate, whichever of BAUDRATES it uses now."""
    for current in BAUDRATES:
        port = open_port(UART_VID, current)
        try:
            settle(port)
            ask(port, "*IDN?", "PYODIDE_SERIAL,.*", tries=2)
            port.write(f"SYST:BAUD {baudrate}\n".encode())
            wait(0.2)  # let the line out before closing
            return
        except RuntimeError:
            pass
        finally:
            port.close()
    if may_reset:
        print("no answer from the stub: resetting the chip")
        reset_chip()
        return set_uart_baud(baudrate, may_reset=False)
    raise RuntimeError(f"the stub does not answer at any of {BAUDRATES}: press RST on the board")


def identify(vid, name):
    port = open_port(vid)
    try:
        noise = settle(port)
        idn = ask(port, "*IDN?")
        boot = ask(port, "SYST:BOOT?")
    finally:
        port.close()
    ok = idn.startswith(f"PYODIDE_SERIAL,SCPI-STUB,{name},")
    return ok, f"{idn!r}, boot {boot!r}, received after opening: {noise[:80]!r}"


def reopen(dtr, rts, safe, cycles=5):
    """Does opening and closing the CH343P's port reset the chip?"""
    port = open_port(UART_VID, dtr=dtr, rts=rts, safe=safe)
    try:
        settle(port)
        before = boot_count(port)
        port.close()
        for _ in range(cycles):
            wait(0.3)
            port = open_port(UART_VID, dtr=dtr, rts=rts, safe=safe)
            wait(0.3)
            port.close()
        port = open_port(UART_VID, dtr=dtr, rts=rts, safe=safe)
        noise = settle(port)
        after = boot_count(port)
        log = ask(port, "DIAG:LOG?", r"[\w:;,.]*")
    except RuntimeError as e:
        if safe:
            raise
        return None, f"the stub stopped answering ({e})"
    finally:
        port.close()
    # boot_count() is first asked after an open: cycles + 1 closes and opens in between.
    return after == before if safe else None, (
        f"{after - before} reset(s) in {cycles + 1} close/open; GPIO0 log: {log!r}; "
        f"received after the last open: {noise[:80]!r}"
    )


def signals(description, changes, expected_resets, safe=False):
    """Apply changes on an open port and count the resets: dicts for setSignals() as they are
    (what the browser and driver do), or (dtr, rts) for set_lines() (the safe order)."""
    port = open_port(UART_VID, safe=safe)
    try:
        settle(port)
        before = boot_count(port)
        ask(port, "DIAG:LOG?", r"[\w:;,.]*")
        for change in changes:
            if isinstance(change, dict):
                port._set_signals(**change)
            else:
                port.set_lines(*change)
            wait(0.1)
        noise = settle(port)
        try:
            resets = boot_count(port) - before
        except RuntimeError as e:
            if expected_resets is not None:
                raise
            return None, f"{description}: the stub stopped answering ({e}), received {noise!r}"
        log = ask(port, "DIAG:LOG?", r"[\w:;,.]*")
    finally:
        port.close()
    ok = None if expected_resets is None else resets == expected_resets
    return ok, f"{description}: {resets} reset(s), GPIO0 log {log!r}, received {noise[:80]!r}"


DTR, RTS = "dataTerminalReady", "requestToSend"


def visa_query(vid, name):
    """The user's way, with no settling after opening."""
    resource = f"ASRL{port_name(vid)}::INSTR"
    rm = pyvisa.ResourceManager("@py")
    inst = rm.open_resource(
        resource, baud_rate=115200, read_termination="\n", write_termination="\n", timeout=3000
    )
    try:
        idn = inst.query("*IDN?")
    finally:
        inst.close()
    return f",{name}," in idn, f"{resource} -> {idn!r}"


def bulk(vid, baudrate, repeat):
    if vid == UART_VID:
        set_uart_baud(baudrate)
    rm = pyvisa.ResourceManager("@py")
    resource = f"ASRL{port_name(vid)}::INSTR"
    bad = check.check_bulk(rm, baudrate, repeat=repeat, resource=resource)
    return bad == 0, f"{repeat} x 16 KiB at {baudrate} bps, {bad} bad (rate above)"


def usb_lines(safe):
    """What the device sees when the port is opened, changed and closed."""
    port = open_port(USB_VID, safe=safe)
    settle(port)
    ask(port, "DIAG:LOG?", r"[\w:;,.]*")
    port.close()
    wait(0.5)
    port = open_port(USB_VID, baudrate=9600, safe=safe)
    wait(0.3)
    port.set_lines(False, False)
    wait(0.3)
    port.set_lines(True, True)
    wait(0.3)
    log = ask(port, "DIAG:LOG?", r"[\w:;,.]*")
    line = ask(port, "DIAG:LINE?")
    port.close()
    ok = line.startswith("1,1,9600,8,0,") and "USB,0,1" not in log
    return ok if safe else None, (
        f"close, open at 9600, both off, both on -> {log!r}; now {line!r}"
    )


def usb_dtr_off():
    port = open_port(USB_VID, dtr=False, rts=False)
    try:
        port.write(b"\n*IDN?\n")
        reply = port.readline()
    finally:
        port.close()
    return None, f"reply with DTR off: {reply!r} (the stub's USB library sends nothing)"


def main():
    results.clear()
    if not hasattr(webserial_proto._port.WebSerial, "set_lines"):
        raise RuntimeError(
            "the browser loaded an old wheel of webserial_proto from its cache: "
            "empty the cache, reload the page and restart the kernel"
        )
    print("ports:", [(p.device, p.vid, p.pid) for p in serial.tools.list_ports.comports()])
    _step("UART baud", lambda: (set_uart_baud(115200), (True, "115200 bps"))[1])
    _step("UART identify", lambda: identify(UART_VID, "UART0"))
    _step("USB identify", lambda: identify(USB_VID, "USB"))
    # "safe order": what the prototype does. "browser's order": both lines in one setSignals().
    off, on = {DTR: False, RTS: False}, {DTR: True, RTS: True}
    _step("7 UART reopen, DTR/RTS on, safe order", lambda: reopen(True, True, True))
    _step("7 UART reopen, DTR/RTS off, safe order", lambda: reopen(False, False, True))
    _step(
        "7 UART both lines, safe order",
        lambda: signals("off, on", [(False, False), (True, True)], 0, safe=True),
    )
    # It shows that a reset is detected, and that the port survives it.
    _step(
        "7 UART reset on purpose",
        lambda: signals("DTR off, both on", [(False, True), (True, True)], 1, safe=True),
    )
    _step("7 UART reopen, DTR/RTS on, browser's order", lambda: reopen(True, True, False))
    _step("7 UART reopen, DTR/RTS off, browser's order", lambda: reopen(False, False, False))
    _step("7 UART both lines, browser's order", lambda: signals("off, on", [off, on], None))
    _step("UART recover", lambda: (set_uart_baud(115200), (True, "115200 bps"))[1])
    _step("5 UART pyvisa", lambda: visa_query(UART_VID, "UART0"))
    _step("6 UART 115200 bps", lambda: bulk(UART_VID, 115200, 10))
    _step("6 UART 1 Mbps", lambda: bulk(UART_VID, 1000000, 100))
    _step("UART back to 115200", lambda: (set_uart_baud(115200), (True, ""))[1])
    _step("7 USB lines, safe order", lambda: usb_lines(True))
    _step("7 USB lines, browser's order", lambda: usb_lines(False))
    _step("7 USB DTR off", usb_dtr_off)
    _step("5 USB pyvisa", lambda: visa_query(USB_VID, "USB"))
    _step("6 USB", lambda: bulk(USB_VID, 115200, 100))
    failed = [name for name, status, _ in results if status == "FAIL"]
    print("RESULT:", f"FAILED: {', '.join(failed)}" if failed else "OK")
