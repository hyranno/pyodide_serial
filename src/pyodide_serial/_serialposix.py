"""Imported as ``serial.serialposix`` (see ``_activate.py``): ``Serial`` on Web Serial."""

import time

from serial.serialutil import (
    EIGHTBITS,
    PARITY_EVEN,
    PARITY_NONE,
    PARITY_ODD,
    SEVENBITS,
    STOPBITS_ONE,
    STOPBITS_TWO,
    PortNotOpenError,
    SerialBase,
    SerialException,
    SerialTimeoutException,
    to_bytes,
)

from pyodide_serial import _bridge, _ports

#: What the browser holds while Python is busy and the read loop cannot run (its default is 255)
BUFFER_SIZE = 64 * 1024

_PARITY = {PARITY_NONE: "none", PARITY_EVEN: "even", PARITY_ODD: "odd"}


class Serial(SerialBase):
    """Serial port with pyserial's interface, on a Web Serial port."""

    # What Web Serial supports; the setters of SerialBase raise ValueError for the rest.
    BYTESIZES = (SEVENBITS, EIGHTBITS)
    PARITIES = tuple(_PARITY)
    STOPBITS = (STOPBITS_ONE, STOPBITS_TWO)

    def __init__(self, *args, **kwargs):
        self._web_port = None
        self._web_port_name = None
        self._transport = None
        self._options = None
        self._buffer = bytearray()
        super().__init__(*args, **kwargs)

    @property
    def xonxoff(self):
        return self._xonxoff

    @xonxoff.setter
    def xonxoff(self, xonxoff):
        if xonxoff:
            raise ValueError("Web Serial has no software flow control (xonxoff)")
        self._xonxoff = False

    # Opening and settings

    def open(self):
        if self._port is None:
            raise SerialException("Port must be configured before it can be used.")
        if self.is_open:
            raise SerialException("Port is already open.")
        # Opening the same object again must not ask the user again.
        if self._web_port is None or self._web_port_name != self._port:
            self._web_port = _ports.resolve(self._port)
            self._web_port_name = self._port
        self._buffer.clear()
        self._open_transport()
        self.is_open = True

    def _port_options(self):
        return {
            "baudRate": self._baudrate,
            "dataBits": self._bytesize,
            "stopBits": self._stopbits,
            "parity": _PARITY[self._parity],
            "flowControl": "hardware" if self._rtscts else "none",
            "bufferSize": BUFFER_SIZE,
        }

    def _open_transport(self):
        options = self._port_options()
        transport = _bridge.Transport(self._web_port)
        try:
            transport.open(
                options,
                bool(self._dtr_state),
                None if self._rtscts else bool(self._rts_state),
            )
        except SerialException as e:
            raise SerialException(f"could not open port {self._port}: {e}") from e
        self._transport = transport
        self._options = options

    def _reconfigure_port(self):
        # Web Serial cannot change the settings of an open port: open it again.
        # pyserial also calls this for the timeouts, which need nothing.
        if self._port_options() == self._options:
            return
        self._pull()
        self._close_transport()
        try:
            self._open_transport()
        except SerialException:
            self.is_open = False
            raise

    def _close_transport(self):
        transport, self._transport = self._transport, None
        transport.close()

    def close(self):
        if self.is_open:
            self.is_open = False
            self._close_transport()

    def _opened(self):
        if not self.is_open:
            raise PortNotOpenError()
        return self._transport

    # Input

    def _pull(self):
        self._buffer += self._transport.take()

    def _check_connected(self):
        """Raise if the port closed by itself and everything it received has been read."""
        if self._transport.closed and not self._buffer:
            raise SerialException(f"the port was closed: {self._transport.error}")

    @property
    def in_waiting(self):
        transport = self._opened()
        self._pull()
        transport.wait(1, 0)  # lets the read loop run, for programs that poll this
        self._pull()
        self._check_connected()
        return len(self._buffer)

    def read(self, size=1):
        transport = self._opened()
        # pyvisa-py reads one byte at a time: no call into JavaScript if the bytes are here.
        if len(self._buffer) < size:
            self._fill(transport, size)
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data

    def _fill(self, transport, size):
        """Wait until the buffer has ``size`` bytes, or a timeout."""
        deadline = None if self._timeout is None else time.monotonic() + self._timeout
        while True:
            self._pull()
            missing = size - len(self._buffer)
            if missing <= 0:
                return
            if transport.closed:
                self._check_connected()
                return
            timeout = None if deadline is None else max(0, deadline - time.monotonic())
            if self._inter_byte_timeout is not None:
                missing = 1
                if self._buffer:
                    gap = self._inter_byte_timeout
                    timeout = gap if timeout is None else min(gap, timeout)
            if not transport.wait(missing, timeout):
                self._pull()
                return

    def reset_input_buffer(self):
        self._opened().discard_input()
        self._buffer.clear()

    # Output

    def write(self, data):
        transport = self._opened()
        data = to_bytes(data)
        if data and not transport.write(data, self._write_timeout):
            raise SerialTimeoutException("Write timeout")
        return len(data)

    def flush(self):
        self._opened().drain()

    def reset_output_buffer(self):
        self._opened().discard_output()

    # Control lines

    def _update_dtr_state(self):
        self._transport.set_signals(dataTerminalReady=bool(self._dtr_state))

    def _update_rts_state(self):
        self._transport.set_rts(bool(self._rts_state), bool(self._dtr_state))

    def _update_break_state(self):
        self._transport.set_signals(**{"break": bool(self._break_state)})

    @property
    def cts(self):
        return self._opened().get_signal("clearToSend")

    @property
    def dsr(self):
        return self._opened().get_signal("dataSetReady")

    @property
    def ri(self):
        return self._opened().get_signal("ringIndicator")

    @property
    def cd(self):
        return self._opened().get_signal("dataCarrierDetect")


# pyserial imports these names from its POSIX module too.
PosixPollSerial = Serial
VTIMESerial = Serial
