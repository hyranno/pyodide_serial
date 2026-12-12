"""The pyserial-dependent part: imported only when pyserial is."""

import importlib
import sys
import time
import types
from pathlib import Path

import js
import serial
from pyodide.code import run_js
from pyodide.ffi import run_sync, to_js
from serial.serialutil import PortNotOpenError, SerialBase, SerialException
from serial.tools.list_ports_common import ListPortInfo

PREFIX = "webserial"

_Transport = None


def _transport_class():
    global _Transport
    if _Transport is None:
        _Transport = run_js((Path(__file__).parent / "transport.js").read_text())
    return _Transport


def _obj(d):
    """Convert a dict to a JS object."""
    return to_js(d, dict_converter=js.Object.fromEntries)


def _serial_api():
    # globalThis.webserialProtoSerial replaces navigator.serial in tests (e.g. a mock port).
    serial_api = getattr(js.globalThis, "webserialProtoSerial", None)
    if serial_api is None:
        serial_api = getattr(js.navigator, "serial", None)
    if serial_api is None:
        raise SerialException("Web Serial is not available (navigator.serial is missing)")
    return serial_api


def _permitted_ports():
    return list(run_sync(_serial_api().getPorts()))


CHANNEL = "webserial_proto"

_WAIT_JS = """
(id, timeoutMs) => new Promise((resolve) => {
  const channel = new BroadcastChannel("webserial_proto");
  const timer = setTimeout(() => {
    channel.close();
    resolve({ error: "no port was chosen in time" });
  }, timeoutMs);
  channel.onmessage = (event) => {
    if (event.data && event.data.id === id) {
      clearTimeout(timer);
      channel.close();
      resolve(event.data);
    }
  };
})
"""

# Runs in the page (main thread) on click: requestPort() needs a user gesture and a Window.
_CLICK_JS = """
(async (button) => {
  const id = button.dataset.id;
  const status = button.nextElementSibling;
  const channel = new BroadcastChannel('webserial_proto');
  button.disabled = true;
  try {
    const port = await navigator.serial.requestPort();
    const ports = await navigator.serial.getPorts();
    const info = port.getInfo();
    status.textContent = 'Chosen: ' + JSON.stringify(info);
    channel.postMessage({ id, index: ports.indexOf(port), count: ports.length, info });
  } catch (e) {
    status.textContent = e.name + ': ' + e.message;
    channel.postMessage({ id, error: e.name + ': ' + e.message });
  } finally {
    channel.close();
  }
})(this)
"""

_counter = 0


def choose_port(timeout=120):
    """Show a button in the cell output; return the port the user chooses with it."""
    index = choose_index(timeout)  # before getPorts(): the chosen port may be new
    return _permitted_ports()[index]


def _ask_page(request_id, timeout):
    """Kernel worker (JupyterLite): show a button in the cell output, get the answer by channel."""
    import html

    from IPython.display import HTML, display

    # Listen before showing the button, so that no answer is missed.
    answer = run_js(_WAIT_JS)(request_id, timeout * 1000)
    display(
        HTML(
            f'<button data-id="{request_id}" onclick="{html.escape(_CLICK_JS)}">'
            "Choose a serial port</button> <span></span>"
        )
    )
    return run_sync(answer).to_py()


# Main thread (PyScript): the button calls requestPort() in the same thread; no channel needed.
_MAIN_THREAD_JS = """
(id, timeoutMs, parent) => new Promise((resolve) => {
  const button = document.createElement("button");
  const status = document.createElement("span");
  button.dataset.id = id;
  button.textContent = "Choose a serial port";
  const timer = setTimeout(() => {
    button.disabled = true;
    status.textContent = "no port was chosen in time";
    resolve({ error: "no port was chosen in time" });
  }, timeoutMs);
  button.onclick = async () => {
    button.disabled = true;
    clearTimeout(timer);
    try {
      const port = await navigator.serial.requestPort();
      const ports = await navigator.serial.getPorts();
      const info = port.getInfo();
      status.textContent = "Chosen: " + JSON.stringify(info);
      resolve({ id, index: ports.indexOf(port), count: ports.length, info });
    } catch (e) {
      status.textContent = e.name + ": " + e.message;
      resolve({ id, error: e.name + ": " + e.message });
    }
  };
  const p = document.createElement("p");
  p.append(button, " ", status);
  parent.append(p);
})
"""

#: Id of the element that gets the button in the main thread (PyScript); document.body if missing
BUTTON_PARENT_ID = "webserial-proto-output"


def _in_main_thread():
    return getattr(js.globalThis, "document", None) is not None


def choose_index(timeout=120):
    """Like choose_port(), but return the index of the port among the permitted ports."""
    global _counter
    _counter += 1
    request_id = f"webserial-proto-{_counter}-{time.time_ns()}"
    if _in_main_thread():
        parent = js.document.getElementById(BUTTON_PARENT_ID) or js.document.body
        result = run_sync(run_js(_MAIN_THREAD_JS)(request_id, timeout * 1000, parent)).to_py()
    else:
        result = _ask_page(request_id, timeout)
    print("webserial_proto: answer from the page:", result)
    if "error" in result:
        raise SerialException(f"no serial port was chosen: {result['error']}")
    ports = _permitted_ports()
    index = result["index"]
    if len(ports) != result["count"] or not 0 <= index < len(ports):
        raise SerialException(
            f"the chosen port was not found in the kernel: index {index}, "
            f"{result['count']} permitted in the page, {len(ports)} in the kernel"
        )
    port = ports[index]
    info = port.getInfo().to_py()
    print(
        f"webserial_proto: port {index} in the kernel:", info, "same info:", info == result["info"]
    )
    return index


def _resolve(name):
    """Return the Web Serial port for a port name."""
    if name == PREFIX:
        return choose_port()
    ports = _permitted_ports()
    if name.startswith(PREFIX) and name[len(PREFIX) :].isdigit():
        index = int(name[len(PREFIX) :])
        if index >= len(ports):
            raise SerialException(f"{name}: no such permitted port ({len(ports)} permitted)")
        return ports[index]
    if len(ports) == 1:
        return ports[0]
    # A name written for a PC (COM3, /dev/ttyUSB0): the browser cannot tell which port it is.
    return choose_port()


class WebSerial(SerialBase):
    """pyserial ``Serial`` subclass on top of a Web Serial ``SerialPort``."""

    #: bufferSize given to SerialPort.open() (its default is 255 bytes)
    buffer_size = 64 * 1024

    #: Change DTR and RTS in an order that does not reset ESP32 boards (see transport.js)
    safe_lines = True

    def __init__(self, *args, **kwargs):
        self._web_port = None
        self._transport = None
        self._transport_options = None
        self._rx = bytearray()
        super().__init__(*args, **kwargs)

    def _options(self):
        return {
            "baudRate": self._baudrate,
            "dataBits": self._bytesize,
            "stopBits": 2 if self._stopbits == serial.STOPBITS_TWO else 1,
            "parity": {"N": "none", "E": "even", "O": "odd"}.get(self._parity, "none"),
            "flowControl": "hardware" if self._rtscts else "none",
            "bufferSize": self.buffer_size,
        }

    def open(self):
        # The port is chosen here, but opened at the first I/O: pyvisa-py sets the baud rate
        # and other settings after open(), and Web Serial cannot change them on an open port.
        if self._port is None:
            raise SerialException("Port must be configured before it can be used.")
        if self.is_open:
            raise SerialException("Port is already open.")
        self._web_port = self._port if not isinstance(self._port, str) else _resolve(self._port)
        self._rx = bytearray()
        self.is_open = True

    def _ensure(self):
        """Return the transport, opening the port with the current settings if needed."""
        if not self.is_open:
            raise PortNotOpenError()
        if self._transport is None:
            options = self._options()
            transport = _transport_class().new(self._web_port)
            run_sync(
                transport.open(
                    _obj(options),
                    self._dtr_state,
                    self._rts_state,
                    self.safe_lines,
                )
            )
            self._transport = transport
            self._transport_options = options
            self.open_count += 1
        return self._transport

    #: How many times SerialPort.open() was called (to see reopening in the checks)
    open_count = 0

    def close(self):
        if self._transport is not None:
            run_sync(self._transport.close())
            self._transport = None
        self.is_open = False

    def _reconfigure_port(self):
        # Called for timeout changes too: reopen only when the port options changed.
        if self._transport is not None and self._options() != self._transport_options:
            self._pull()
            run_sync(self._transport.close())
            self._transport = None

    def _set_signals(self, **signals):
        if self._transport is not None:
            run_sync(self._transport.setSignals(_obj(signals)))

    def _update_dtr_state(self):
        self._set_signals(dataTerminalReady=self._dtr_state)

    def _update_rts_state(self):
        self._set_signals(requestToSend=self._rts_state)
        if self.safe_lines:
            self._set_signals(dataTerminalReady=self._dtr_state)  # for usbser.sys: sends RTS

    def set_lines(self, dtr, rts):
        """Set both lines at once (not in pyserial)."""
        self._dtr_state, self._rts_state = dtr, rts
        if self._transport is not None:
            run_sync(self._transport.setLines(dtr, rts))

    def _update_break_state(self):
        self._set_signals(**{"break": self._break_state})

    def _signal(self, key):
        return bool(getattr(run_sync(self._ensure().getSignals()), key))

    @property
    def cts(self):
        return self._signal("clearToSend")

    @property
    def dsr(self):
        return self._signal("dataSetReady")

    @property
    def ri(self):
        return self._signal("ringIndicator")

    @property
    def cd(self):
        return self._signal("dataCarrierDetect")

    def _pull(self):
        """Move everything the JS side has buffered into the Python buffer."""
        if self._transport is not None and self._transport.size:
            self._rx += self._transport.take(-1).to_bytes()

    @property
    def in_waiting(self):
        self._ensure()
        self._pull()
        return len(self._rx)

    def read(self, size=1):
        if not self.is_open:
            raise PortNotOpenError()
        if len(self._rx) >= size:
            # Fast path: pyvisa-py reads one byte at a time.
            data = bytes(self._rx[:size])
            del self._rx[:size]
            return data
        self._ensure()
        deadline = None if self._timeout is None else time.monotonic() + self._timeout
        while True:
            self._pull()
            if len(self._rx) >= size:
                break
            if self._transport.closed:
                if self._rx:
                    break
                raise SerialException(f"port closed: {self._transport.error}")
            if deadline is None:
                wait_ms = -1
            else:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                wait_ms = remaining * 1000
            run_sync(self._transport.wait(size - len(self._rx), wait_ms))
        data = bytes(self._rx[:size])
        del self._rx[:size]
        return data

    def write(self, data):
        transport = self._ensure()
        data = bytes(data)
        buf = js.Uint8Array.new(len(data))
        buf.assign(data)
        run_sync(transport.write(buf))
        return len(data)

    def flush(self):
        pass

    def reset_input_buffer(self):
        self._ensure().clear()
        self._rx = bytearray()

    def reset_output_buffer(self):
        pass


def comports(include_links=False):
    infos = []
    for i, port in enumerate(_permitted_ports()):
        info = ListPortInfo(f"{PREFIX}{i}", skip_link_detection=True)
        port_info = port.getInfo()
        info.vid = getattr(port_info, "usbVendorId", None)
        info.pid = getattr(port_info, "usbProductId", None)
        info.description = "Web Serial port"
        infos.append(info)
    return infos


def serial_for_url(url, *args, **kwargs):
    do_not_open = kwargs.pop("do_not_open", False)
    port = WebSerial(None, *args, **kwargs)
    port.port = url
    if not do_not_open:
        port.open()
    return port


def install():
    """Make pyserial and pyvisa-py use Web Serial."""
    list_ports = types.ModuleType("serial.tools.list_ports")
    list_ports.comports = comports
    sys.modules["serial.tools.list_ports"] = list_ports
    importlib.import_module("serial.tools").list_ports = list_ports
    serial.serial_for_url = serial_for_url
    serial.Serial = WebSerial

    if "pyvisa_py.sessions" in sys.modules:
        # pyvisa-py was imported first and registered ASRL as unavailable: register it again.
        sys.modules.pop("pyvisa_py.serial", None)
        importlib.import_module("pyvisa_py.serial")
