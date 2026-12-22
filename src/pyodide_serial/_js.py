"""What the bridges to Web Serial (``_bridge.py``) and WebUSB (``_usb_bridge.py``) share."""

import html
import itertools
import time
from importlib.resources import files

import js
from pyodide.code import run_js
from pyodide.ffi import JsException, can_run_sync, run_sync, to_js

_NO_SYNC = (
    "Python cannot wait for the device here, because it was called through a synchronous "
    "JavaScript function. In PyScript, make the event handler 'async def', and do not set "
    'async="false" on the script. The browser also needs JSPI (a recent Chrome, Edge or Firefox).'
)

#: The button to choose a device goes to the element with this id, or to the end of the page
#: (only when Python runs on the page's main thread, as PyScript does by default)
BUTTON_PARENT_ID = "pyodide-serial"


class JsError(Exception):
    """``name`` is that of the JavaScript exception, or None."""

    def __init__(self, message, name=None):
        super().__init__(f"{name}: {message}" if name else message)
        self.name = name


def call(function, *args):
    """Call an async JavaScript function and wait for its result."""
    if not can_run_sync():  # before the call, so that nothing is left half done
        raise JsError(_NO_SYNC)
    try:
        return run_sync(function(*args))
    except JsException as e:
        raise JsError(e.message, e.name) from e


def load(name):
    return run_js(files(__package__).joinpath(name).read_text(encoding="utf-8"))


def to_object(d):
    return to_js(d, dict_converter=js.Object.fromEntries)


def ms(seconds):
    return -1 if seconds is None else seconds * 1000


_chooser = None
_request_ids = itertools.count()


def choose(kind, filters, timeout):
    """Show a button that opens the browser's dialog; return the page's answer.

    ``kind`` is a key of ``KINDS`` in ``_chooser.js``.
    """
    global _chooser
    if _chooser is None:
        _chooser = load("_chooser.js")
    filters = to_object(filters)
    document = getattr(js.globalThis, "document", None)
    if document is not None:
        parent = document.getElementById(BUTTON_PARENT_ID) or document.body
        answer = call(_chooser.inThisThread, kind, filters, ms(timeout), parent)
    else:
        answer = _choose_in_page(kind, filters, timeout)
    if answer.error:
        raise JsError(f"no {_chooser.what(kind)} was chosen: {answer.error}")
    return answer


def _choose_in_page(kind, filters, timeout):
    """In a worker: only the page can open the dialog, so show a button in the cell's output."""
    try:
        from IPython import get_ipython
        from IPython.display import HTML, display
    except ImportError:
        shell = None
    else:
        shell = get_ipython()
    what = _chooser.what(kind)
    if shell is None:
        raise JsError(
            f"a button to choose a {what} can be shown only in a notebook or on the page's "
            f"main thread: call {_chooser.requestName(kind)}() in the page first"
        )
    request_id = f"{time.time_ns()}-{next(_request_ids)}"
    # Listen before showing the button, so that no answer is missed.
    request = _chooser.fromPage(kind, request_id, filters, ms(timeout))
    onclick = html.escape(request.onclick)
    display(HTML(f'<button onclick="{onclick}">Choose a {what}</button> <span></span>'))
    return call(lambda: request.answer)
