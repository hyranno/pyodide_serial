"""Phase 1 checks run by prototype/browser/run.py in a headless browser (browser-checks.ipynb).

Each step prints one line ``STEP <name>: PASS|FAIL|SKIP <details>`` and never raises,
so that the remaining steps still run (e.g. in Firefox, where some are expected to fail).
The run ends with the line ``BROWSER CHECKS DONE``.

The page has no real serial port: the runner puts a fake ``navigator.serial`` in the page
(``requestPort()`` resolves at once), and the kernel worker uses the mock port of
mock_port.mjs through ``use_mock_port()``.
"""

import io
import os
import sys
import time
import traceback
from contextlib import redirect_stdout


def _step(name, fn):
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            ok, details = fn()
    except BaseException as e:  # noqa: B036 - pyodide's JS errors and SystemExit alike
        ok, details = False, f"{type(e).__name__}: {e}"
        out.write(traceback.format_exc())
    for line in out.getvalue().splitlines():
        print("   ", line)
    status = {True: "PASS", False: "FAIL", None: "SKIP"}[ok]
    print(f"STEP {name}: {status} {details}", flush=True)
    return ok


def environment():
    import js
    import pyodide
    from pyodide.ffi import can_run_sync

    print("ENV user agent:", js.navigator.userAgent)
    print("ENV Python", sys.version.split()[0], "/ Pyodide", pyodide.__version__)
    print("ENV secure context:", js.isSecureContext)
    print("ENV can_run_sync:", can_run_sync())
    print("ENV navigator.serial in the kernel worker:", hasattr(js.navigator, "serial"))
    print("ENV JSPI (WebAssembly.Suspending):", hasattr(js.WebAssembly, "Suspending"))

    def step8():
        config = os.path.exists("/etc/ipython/ipython_config.py")
        active = "webserial_proto" in sys.modules
        return active, f"activated at kernel start: {active}, ipython_config.py: {config}"

    _step("8 activation", step8)


def step1():
    from pyodide.code import run_js
    from pyodide.ffi import run_sync

    promise = run_js("new Promise((resolve) => setTimeout(() => resolve(42), 500))")
    start = time.monotonic()
    value = run_sync(promise)
    elapsed = time.monotonic() - start
    return value == 42 and 0.4 < elapsed < 2, f"run_sync -> {value} after {elapsed:.3f} s"


def step2():
    import js
    from pyodide.ffi import run_sync

    if not hasattr(js.navigator, "serial"):
        return False, "no navigator.serial in the kernel worker"
    ports = run_sync(js.navigator.serial.getPorts())
    return True, f"getPorts() -> {len(ports)} port(s)"


def step5_patched():
    import serial
    import serial.tools.list_ports

    module = serial.serial_for_url.__module__
    return module == "webserial_proto._port", (
        f"serial_for_url from {module}, comports from {serial.tools.list_ports.comports.__module__}"
    )


def steps456():
    import check

    check.use_mock_port()
    out = io.StringIO()
    with redirect_stdout(out):
        check.main()
    print(out.getvalue(), end="")
    lines = out.getvalue().splitlines()
    result = next((line for line in lines if line.startswith("RESULT:")), "RESULT: (none)")
    rates = "; ".join(
        line.split(",")[0] + "," + line.split(",")[2] for line in lines if " bps:" in line
    )
    return result == "RESULT: OK", f"{result}; {rates}"


def step3():
    """Choose a port with the button while open_resource waits (the runner clicks it)."""
    import check
    import pyvisa

    check.use_mock_port()
    rm = pyvisa.ResourceManager("@py")
    inst = rm.open_resource(
        "ASRLwebserial::INSTR", read_termination="\n", write_termination="\n", timeout=5000
    )
    try:
        idn = inst.query("*IDN?")
    finally:
        inst.close()
    return idn.startswith("MOCK,"), f"ASRLwebserial::INSTR via the button -> {idn!r}"


def run_all():
    """Steps after `%pip install pyvisa pyvisa-py pyserial`."""
    _step("1 run_sync", step1)
    _step("2 getPorts in worker", step2)
    if _step("5 pyserial patched", step5_patched):
        _step("3 choose a port with the button", step3)
        _step("4-6 pyvisa-py with mock port", steps456)
    else:
        print("STEP 4-6 pyvisa-py with mock port: SKIP pyserial is not patched")
        print("STEP 3 choose a port with the button: SKIP pyserial is not patched")
    print("BROWSER CHECKS DONE", flush=True)
