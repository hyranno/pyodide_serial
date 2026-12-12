"""Step 9: the phase 1 checks on the main thread with PyScript (run by browser/run_pyscript.py).

Prints ``STEP ...`` lines as browser_checks.py does, into ``<pre id="log">``.
The page activates webserial_proto with a PyScript hook (codeBeforeRun), not with a line here.
"""

import sys

import browser_checks as bc
import js
from pyodide.ffi import can_run_sync


class _Log:
    """Write print() output into <pre id="log"> (and the console)."""

    def __init__(self, console):
        self.console = console
        self.pre = js.document.getElementById("log")

    def write(self, text):
        self.pre.append(text)
        self.console.write(text)
        return len(text)

    def flush(self):
        self.console.flush()


sys.stdout = _Log(sys.stdout)


def environment():
    import pyodide

    print("ENV user agent:", js.navigator.userAgent)
    print("ENV Python", sys.version.split()[0], "/ Pyodide", pyodide.__version__)
    print("ENV script mode:", js.document.getElementById("mode").textContent)
    print("ENV secure context:", js.isSecureContext)
    print("ENV can_run_sync at top level:", can_run_sync())
    print("ENV navigator.serial in the page:", hasattr(js.navigator, "serial"))
    print("ENV JSPI (WebAssembly.Suspending):", hasattr(js.WebAssembly, "Suspending"))

    def activation():
        active = "webserial_proto" in sys.modules
        return active, f"activated by the page's hook: {active}"

    bc._step("9 activation by a hook", activation)


# Expected: run_sync needs Python to be entered through a promising (JSPI) call. PyScript runs
# scripts with runPythonAsync (promising) unless async="false", and calls event handlers as plain
# functions; an async def handler runs as an asyncio task, whose steps are promising.
NO_STACK_SWITCH = "Cannot stack switch"


def expect_no_run_sync(check):
    """Wrap a check that is expected to fail because run_sync cannot be used there."""

    def expected():
        try:
            ok, details = check()
        except RuntimeError as e:
            if NO_STACK_SWITCH in str(e):
                return True, f"fails as expected: {e}"
            raise
        return False, f"run_sync worked, which was not expected: {details}"

    return expected


def handler_checks(how, works=True):
    """Steps 1 and 4 from an event handler: can run_sync be used there too?"""

    def check():
        import check as c
        import pyvisa

        print("can_run_sync in the handler:", can_run_sync())
        ok1, details1 = bc.step1()
        c.use_mock_port()
        rm = pyvisa.ResourceManager("@py")
        inst = rm.open_resource(
            "ASRLwebserial0::INSTR", read_termination="\n", write_termination="\n"
        )
        try:
            idn = inst.query("*IDN?")
        finally:
            inst.close()
        return ok1 and idn.startswith("MOCK,"), f"{details1}; *IDN? -> {idn!r}"

    if works:
        bc._step(f"9 run_sync in a {how} handler", check)
    else:
        bc._step(f"9 no run_sync in a {how} handler", expect_no_run_sync(check))
    print(f"HANDLER DONE {how}", flush=True)


def on_py_click(event):
    handler_checks("py-click", works=False)


async def on_py_click_async(event):
    handler_checks("py-click async def")


def main():
    environment()
    if js.document.getElementById("mode").textContent != 'async="false"':
        bc.run_all()
    else:
        # async="false": the script is run with runPython, which is not promising.
        bc._step("9 no run_sync at top level", expect_no_run_sync(bc.step1))
        print("BROWSER CHECKS DONE", flush=True)

    from pyscript import when

    @when("click", "#when-check")
    def on_when(event):
        handler_checks("@when", works=False)

    @when("click", "#when-async-check")
    async def on_when_async(event):
        handler_checks("@when async def")

    for id_ in ["py-click-check", "when-check", "py-click-async-check", "when-async-check"]:
        js.document.getElementById(id_).disabled = False


main()
