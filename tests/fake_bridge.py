"""Stands in for ``pyodide_serial._bridge`` on CPython: ports in memory, with a simulated clock."""

from dataclasses import dataclass, field


def error(message):
    # Not imported at the top: pyserial imports this module while it is being imported.
    from serial.serialutil import SerialException

    return SerialException(message)


class Clock:
    """Only ``wait()`` and ``sleep()`` advance it, so the tests of timeouts are exact and fast."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


clock = Clock()
ports = []
#: Arguments of choose_port() calls; ``choice`` is the port the "user" chooses
asked = []
choice = None


@dataclass(eq=False)
class Port:
    vid: int | None = 0x1A86
    pid: int | None = 0x55D3
    #: Received data still to come: (time, bytes)
    incoming: list = field(default_factory=list)
    written: bytearray = field(default_factory=bytearray)
    #: Calls that change the port
    log: list = field(default_factory=list)
    is_open: bool = False
    lost: bool = False
    write_blocks: bool = False

    def receive(self, data, after=0.0):
        self.incoming.append((clock.now + after, data))

    def on_open(self, options):
        """For a simulated device to override."""

    def on_write(self, data):
        """For a simulated device to override."""


def reset():
    global choice
    ports.clear()
    asked.clear()
    choice = None


def wrap_port(js_port):
    return js_port


def get_ports():
    return list(ports)


def choose_port(vid, pid, timeout):
    asked.append((vid, pid))
    if choice is None:
        raise error("no serial port was chosen: the dialog was closed")
    if choice not in ports:
        ports.insert(0, choice)  # a new port may come first
    return choice


class Transport:
    def __init__(self, port):
        self.port = port
        self.received = bytearray()
        self.waits = 0

    def _advance(self, until):
        clock.now = max(clock.now, until)
        while self.port.incoming and self.port.incoming[0][0] <= clock.now:
            self.received += self.port.incoming.pop(0)[1]

    def open(self, options, dtr, rts):
        if self.port.is_open:
            raise error("InvalidStateError: The port is already open.")
        self.port.is_open = True
        self.port.log.append(("open", options, dtr, rts))
        self.port.on_open(options)

    def close(self):
        self.port.is_open = False
        self.port.log.append(("close",))

    @property
    def closed(self):
        return self.port.lost

    error = "NetworkError: The device has been lost."

    def take(self):
        data = bytes(self.received)
        self.received.clear()
        return data

    def wait(self, size, timeout):
        self.waits += 1
        deadline = float("inf") if timeout is None else clock.now + timeout
        self._advance(clock.now)
        while len(self.received) < size and not self.closed:
            if not self.port.incoming or self.port.incoming[0][0] > deadline:
                assert timeout is not None, "would wait forever"
                self._advance(deadline)
                return False
            self._advance(self.port.incoming[0][0])
        return True

    def write(self, data, timeout):
        if self.port.write_blocks:
            return False
        self.port.written += data
        self.port.on_write(data)
        return True

    def drain(self):
        self.port.log.append(("drain",))

    def discard_input(self):
        self._advance(clock.now)
        self.received.clear()

    def discard_output(self):
        self.port.log.append(("discard_output",))

    def set_signals(self, **signals):
        self.port.log.append(("signals", signals))

    def set_rts(self, rts, dtr):
        self.port.log.append(("rts", rts, dtr))

    def get_signal(self, name):
        return name == "clearToSend"
