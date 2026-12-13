"""Checks whether a device works with pyodide_serial (device-check.ipynb).

Sends only the query that the user gives, through pyserial and at last through PyVISA. The printed
text is the report, which the user can paste into an issue.
"""

import json
import math
import re
import statistics
import time

import pyvisa
import serial

import pyodide_serial

REPEAT = 100  # times to ask the query
REOPEN = 3  # times to close and open the port
QUIET = 3  # s without data after opening, until which the device may be starting
LISTEN_MAX = 15  # s; a device that still sends then does so by itself
ANSWER_TIMEOUT = 2  # s
READY_MAX = 15  # s to wait for the first answer after opening
GAP = 0.2  # s without data that end an answer
GIVE_UP = 5  # answers missing before the rest is not tried


class Stop(Exception):
    """The rest of the checks would mean nothing; the message is the verdict."""


def environment():
    """Return the browser's name and what it lacks."""
    import js

    missing = []
    if not getattr(js, "isSecureContext", True):
        missing.append("a secure context (open the page with https:// or on localhost)")
    if getattr(js.navigator, "serial", None) is None:
        missing.append("Web Serial")
    if not hasattr(js.WebAssembly, "Suspending"):
        missing.append("JSPI")
    return js.navigator.userAgent, missing


def report(name, value):
    print(f"{name + ':':<24}{value}", flush=True)


def shorten(data, limit=200):
    return f"{data[:limit]!r}" + (f" and {len(data) - limit} more bytes" if data[limit:] else "")


def readable(data):
    """Whether the bytes are text; a wrong baud rate gives others."""
    return all(0x20 <= b < 0x7F or b in b"\t\r\n" for b in data)


def open_port(name, baud_rate):
    try:
        return serial.Serial(name, baud_rate, timeout=ANSWER_TIMEOUT, write_timeout=5)
    except serial.SerialException as e:
        raise Stop(
            f"PROBLEM: {e}. Close other programs and browser tabs that use the port, "
            "or disconnect the device and connect it again."
        ) from e


def listen(port):
    """Return what the device sends by itself after opening, when it ended, and whether it did."""
    start = last = time.monotonic()
    data = b""
    port.timeout = 0.1
    while time.monotonic() - last < QUIET:
        if time.monotonic() - start > LISTEN_MAX:
            return data, last - start, False
        if received := port.read(max(1, port.in_waiting)):
            data += received
            last = time.monotonic()
    return data, last - start, True


def read_until_quiet(port, timeout):
    """Wait for the first byte, then return everything until a gap."""
    port.timeout = timeout
    data = port.read(1)
    port.timeout = GAP
    end = time.monotonic() + LISTEN_MAX
    while data and time.monotonic() < end:
        received = port.read(max(1, port.in_waiting))
        if not received:
            break
        data += received
    return data


def first_answer(port, command):
    """Return an answer to compare the others with. The device may still be starting."""
    end = time.monotonic() + READY_MAX
    while time.monotonic() < end:
        port.write(command)
        if read_until_quiet(port, ANSWER_TIMEOUT):
            # It may have been the end of the start, or answers to several commands: ask again.
            port.write(command)
            return read_until_quiet(port, ANSWER_TIMEOUT)
    return b""


def check_answer(answer, command):
    """Return the line ending of the answer, if the other checks can work with it."""
    if not answer:
        raise Stop(
            "PROBLEM: the device does not answer. Check the baud rate, the line ending, and that "
            "the device knows the query. If all are right, it may need other DTR and RTS lines."
        )
    if not readable(answer):
        raise Stop("PROBLEM: the answer is not text. The baud rate is probably wrong.")
    lines = re.split(rb"[\r\n]+", answer.strip())
    if command.strip() in lines:
        raise Stop(
            "CANNOT TELL: the device sends the command back (echo). Receiving and sending work, "
            "but a script must read that line too: turn the echo off if the device can."
        )
    if len(lines) > 1 or not lines[0]:
        raise Stop("CANNOT TELL: choose a query whose answer is one line.")
    ending = re.search(rb"[\r\n]*$", answer)[0]
    if not ending:
        raise Stop(
            "CANNOT TELL: the answer has no line ending. Receiving and sending work, but "
            "query() of PyVISA would wait until its timeout: read a fixed number of bytes instead."
        )
    return ending


def ask_repeatedly(port, command, expected, ending):
    times = []
    missing = different = 0
    asked = 0
    port.reset_input_buffer()
    while asked < REPEAT and missing < GIVE_UP:
        asked += 1
        port.timeout = ANSWER_TIMEOUT
        start = time.monotonic()
        port.write(command)
        answer = port.read_until(ending)
        if answer == expected:
            times.append(time.monotonic() - start)
            continue
        if answer.endswith(ending):
            different += 1
        else:
            missing += 1
        report("  unexpected answer", shorten(answer))
        read_until_quiet(port, GAP)  # so that the next answer is not mixed with the rest of it
    report("same answer", f"{len(times)} of {asked} times")
    if times:
        median, longest = statistics.median(times) * 1000, max(times) * 1000
        report("time to answer", f"median {median:.0f} ms, longest {longest:.0f} ms")
    if missing:
        raise Stop(
            f"PROBLEM: {missing} of {asked} answers were missing or not complete. "
            "Check the cable and the baud rate, and whether the device needs time between commands."
        )
    if different:
        raise Stop(
            f"CANNOT TELL: {different} of {asked} answers were different. If the answer changes by "
            "itself, as a measurement does, choose a query that always has the same answer. "
            "If not, data is lost or changed: check the cable and the baud rate."
        )


def time_until_ready(port, command, expected, ending):
    """Return after how many seconds the device answers: 0 if at once, None if never."""
    start = time.monotonic()
    first = True
    while time.monotonic() - start < READY_MAX:
        port.write(command)
        retry = time.monotonic() + ANSWER_TIMEOUT / 2
        while (left := retry - time.monotonic()) > 0:
            port.timeout = left
            answer = port.read_until(ending)
            if answer.endswith(expected):  # what it sends when it starts may come before
                elapsed = 0 if first and answer == expected else time.monotonic() - start
                read_until_quiet(port, GAP)
                return elapsed
            first = False
    return None


def reopen(name, baud_rate, command, expected, ending):
    """Open the port as pyvisa-py does: at 9600 bps, then again with the baud rate."""
    times = []
    for _ in range(REOPEN):
        with open_port(name, 9600) as port:
            port.baudrate = baud_rate
            times.append(time_until_ready(port, command, expected, ending))
        if times[-1] is None:
            break
    report(
        "answer after reopening",
        ", ".join("never" if t is None else f"after {t:.1f} s" if t else "at once" for t in times),
    )
    if None in times:
        raise Stop(
            "PROBLEM: the device does not answer after closing and opening the port, which changes "
            "DTR and RTS. Disconnect it and connect it again. A script may work if it opens the "
            "port only once, with pyserial."
        )
    return max(times)


def script(name, baud_rate, query, line_ending, ending, wait):
    """Return a PyVISA script for this device, which sets ``answer``."""
    lines = [
        "import pyvisa",
        "",
        'rm = pyvisa.ResourceManager("@py")',
        "inst = rm.open_resource(",
        f'    "ASRL{name}::INSTR",',
        f"    baud_rate={baud_rate},",
        f"    read_termination={json.dumps(ending.decode())},",
        f"    write_termination={json.dumps(line_ending)},",
        ")",
    ]
    if wait:
        lines.insert(0, "import time")
        lines += [
            f"time.sleep({wait:g})  # until the device is ready",
            "inst.flush(pyvisa.constants.BufferOperation.discard_read_buffer)",
        ]
    lines += [f"answer = inst.query({json.dumps(query)})", "print(answer)"]
    return "\n".join(lines)


def run_script(text, expected):
    variables = {"print": lambda *args: None}
    try:
        exec(text, variables)
    except pyvisa.VisaIOError as e:
        raise Stop(f"PROBLEM: the script above failed: {e}") from e
    finally:
        if "inst" in variables:
            variables["inst"].close()
    if variables["answer"] != expected:
        raise Stop(f"PROBLEM: the script above got another answer: {variables['answer']!r}")


def check(query, baud_rate, line_ending, port_name):
    browser, missing = environment()
    report("browser", browser)
    report("pyodide_serial", pyodide_serial.__version__)
    if missing:
        raise Stop(
            f"PROBLEM: this browser or page lacks {' and '.join(missing)}. "
            "Use a recent Chrome, Edge or Firefox on a desktop computer."
        )
    name = port_name or pyodide_serial.select_port()
    report("port", name)
    report("settings", f"{baud_rate} bps, query {query!r}, line ending {line_ending!r}")

    command = (query + line_ending).encode()
    with open_port(name, baud_rate) as port:
        sent, duration, ended = listen(port)
        if sent:
            until = f"until {duration:.1f} s after opening" if ended else "all the time"
            report("data without asking", f"{shorten(sent)}, {until}")
        else:
            report("data without asking", "none")
        if not query or not ended:
            if not sent:
                raise Stop("CANNOT TELL: the device sent nothing, and there is no query to ask.")
            if not readable(sent):
                raise Stop(
                    "CANNOT TELL: the device sends data that is not text. If it should be text, "
                    "the baud rate is wrong."
                )
            raise Stop("RECEIVING WORKS: the device sends text by itself. No query was checked.")
        expected = first_answer(port, command)
        report("answer", shorten(expected) if expected else "none")
        ending = check_answer(expected, command)
        ask_repeatedly(port, command, expected, ending)

    ready = max(reopen(name, baud_rate, command, expected, ending), duration)
    wait = math.ceil((ready + 0.5) * 2) / 2 if ready else 0  # with a margin, in steps of 0.5 s
    text = script(name, baud_rate, query, line_ending, ending, wait)
    print("\nScript for this device:\n\n" + text + "\n", flush=True)
    run_script(text, expected.removesuffix(ending).decode())
    if wait:
        return f"OK, if the script waits {wait:g} s after opening the port, as above."
    return "OK: the script above works."


def main(query="*IDN?", baud_rate=115200, line_ending="\n", port_name=None):
    """Run the checks and print the report. Without ``port_name``, a button asks for the port."""
    try:
        verdict = check(query, baud_rate, line_ending, port_name)
    except Stop as e:
        verdict = str(e)
    except serial.SerialException as e:
        verdict = f"PROBLEM: the checks stopped: {e}"
    print("RESULT:", verdict)
