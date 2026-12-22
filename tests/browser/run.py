"""Run the package in headless browsers, with mock serial ports and USB devices.

Usage, from the repository root:

    uv run python tests/browser/run.py                       # Chromium and Firefox
    uv run python tests/browser/run.py chromium --no-build
    uv run python tests/browser/run.py moz-firefox           # a released Firefox

Builds the wheel and the JupyterLite site with content/browser-test.ipynb, serves them in this
process below a path (as a project page on GitHub Pages is), and checks in each browser that
open_resource() shows a button, and that the port or USB device chosen with it opens:

- jupyterlite: Python in the kernel's worker, the button in the page
- pyscript: Python on the page's main thread

The browser's own dialogs and real devices need a person: see doc/dev/testing.md.
"""

import argparse
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SERVED = HERE / "_output"  # holds the site in the folder BASE
BASE = "project"
MOCK_PORT = ROOT / "tests" / "node" / "mock_port.mjs"
MOCK_USB = ROOT / "tests" / "node" / "mock_usb.mjs"
PASSED = "BROWSER TEST PASSED"

KERNEL_IDLE_JS = """
() => window.jupyterapp?.shell.currentWidget?.sessionContext?.session?.kernel?.status === "idle"
"""

# One cell at a time, as with Shift+Enter. With Run All in headless Chromium, the page's answer
# reaches the kernel only after the cell ends (see "Headless browsers" in the design notes).
RUN_CELL_JS = """
(index) => {
  window.jupyterapp.shell.currentWidget.content.activeCellIndex = index;
  window.cellDone = false;
  window.jupyterapp.commands.execute("notebook:run-cell").finally(() => (window.cellDone = true));
}
"""


def fake_apis_js():
    """The page's navigator.serial and navigator.usb: the user always chooses the second one."""
    return (
        "(() => {"
        + MOCK_PORT.read_text().replace("export ", "")
        + MOCK_USB.read_text().replace("export ", "")
        + """
        const ports = [new MockSerialPort(0x1a86, 0x55d3), new MockSerialPort(0x303a, 0x1001)];
        const serial = { getPorts: async () => ports, requestPort: async () => ports[1] };
        Object.defineProperty(Navigator.prototype, "serial", { get: () => serial });
        const devices = ["MY001", "MY002"].map((n) => new MockUsbDevice(0x0957, 0x1796, n));
        let permitted = 1;
        const usb = {
          getDevices: async () => devices.slice(0, permitted),
          requestDevice: async () => devices[(permitted = 2) - 1],
        };
        Object.defineProperty(Navigator.prototype, "usb", { get: () => usb });
        })()"""
    )


def build():
    shutil.rmtree(ROOT / "dist", ignore_errors=True)
    subprocess.run(["uv", "build", "--wheel"], cwd=ROOT, check=True)
    shutil.rmtree(SERVED, ignore_errors=True)
    site = SERVED / BASE
    # What JupyterLite believes is already built: it is per source folder, not per output folder,
    # so it must not be shared with builds of the site by hand.
    state = ROOT / "site" / ".jupyterlite.doit.db"
    state.unlink(missing_ok=True)
    subprocess.run(
        [sys.executable, "-m", "jupyter", "lite", "build"]
        + ["--contents", HERE / "content", "--output-dir", site],
        cwd=ROOT / "site",
        check=True,
    )
    state.unlink()
    shutil.copy(MOCK_PORT, SERVED)
    shutil.copy(MOCK_USB, SERVED)
    [wheel] = (ROOT / "dist").glob("*.whl")
    html = (HERE / "pyscript.html").read_text().replace("WHEEL", wheel.name)
    (site / "pyscript.html").write_text(html)


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".json": "application/json",
    }

    def log_message(self, format, *args):
        pass


def serve():
    handler = functools.partial(Handler, directory=SERVED)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{server.server_address[1]}/{BASE}"


def proxy_settings():
    """Playwright's proxy option from HTTPS_PROXY: the pages load Pyodide and PyPI packages."""
    url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not url:
        return None
    parsed = urllib.parse.urlsplit(url)
    proxy = {
        "server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}",
        "bypass": "localhost,127.0.0.1",
    }
    if parsed.username:
        proxy["username"] = urllib.parse.unquote(parsed.username)
        proxy["password"] = urllib.parse.unquote(parsed.password or "")
    return proxy


def launch(playwright, name, executable, home):
    proxy = proxy_settings()
    if name == "chromium":
        return playwright.chromium.launch(executable_path=executable, proxy=proxy)
    # Firefox writes under $HOME, which may be read-only (e.g. in the Claude Code sandbox).
    options = {"proxy": proxy, "env": {**os.environ, "HOME": home}}
    if name == "firefox":
        return playwright.firefox.launch(executable_path=executable, **options)
    if proxy:
        # Over WebDriver BiDi, the proxy option does not reach the workers; these prefs do.
        server = urllib.parse.urlsplit(proxy["server"])
        options["firefox_user_prefs"] = {
            "network.proxy.type": 1,
            "network.proxy.http": server.hostname,
            "network.proxy.http_port": server.port,
            "network.proxy.ssl": server.hostname,
            "network.proxy.ssl_port": server.port,
            "network.proxy.no_proxies_on": proxy["bypass"],
        }
    return playwright.firefox.launch(
        channel=name, executable_path=executable or shutil.which("firefox"), **options
    )


def wait_and_click(page, finished, deadline):
    """Click the button to choose a device when it appears; return whether ``finished()``."""
    button = page.locator("button:enabled", has_text="Choose a ")
    while time.monotonic() < deadline:
        if button.count():
            print("  clicking the button", flush=True)
            button.first.click()
        if finished():
            return True
        page.wait_for_timeout(200)
    print("  timed out")
    return False


def run_jupyterlite(page, base_url, deadline):
    page.goto(f"{base_url}/notebooks/index.html?path=browser-test.ipynb")
    page.wait_for_selector(".jp-Notebook .jp-CodeCell", timeout=60_000)
    # Cells run before the kernel is ready are dropped without an error.
    page.wait_for_function(KERNEL_IDLE_JS, timeout=180_000)
    cells = page.evaluate(
        "() => window.jupyterapp.shell.currentWidget.content.widgets"
        ".flatMap((cell, i) => (cell.model.type === 'code' ? [i] : []))"
    )
    output = page.locator(".jp-Notebook")
    for cell in cells:
        page.evaluate(RUN_CELL_JS, cell)
        if not wait_and_click(page, lambda: page.evaluate("window.cellDone"), deadline):
            break
    page.wait_for_timeout(500)
    return output.locator(".jp-OutputArea-output").all_inner_texts()


def run_pyscript(page, base_url, deadline):
    page.goto(f"{base_url}/pyscript.html")
    output = page.locator("#log")
    wait_and_click(page, lambda: PASSED in output.inner_text(), deadline)
    return [page.locator("body").inner_text()]


def run(browser, test, base_url, timeout):
    # Playwright's Firefox fails the service worker's fetches through an authenticating proxy.
    blocked = browser.browser_type.name == "firefox" and proxy_settings() is not None
    context = browser.new_context(service_workers="block" if blocked else "allow")
    context.add_init_script(fake_apis_js())
    page = context.new_page()
    page.on("pageerror", lambda e: print("  page error:", e))
    outputs = test(page, base_url, time.monotonic() + timeout)
    context.close()
    print("\n".join("  | " + line for text in outputs for line in text.splitlines()))
    return any(line.strip() == PASSED for text in outputs for line in text.splitlines())


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--no-build", action="store_true", help="use what the last run built")
    parser.add_argument("--timeout", type=float, default=240, help="seconds per page")
    parser.add_argument("--executable", help="the browser's executable (one browser only)")
    args = parser.parse_args()
    if args.executable and len(args.browsers) != 1:
        parser.error("--executable needs exactly one browser")

    if not args.no_build:
        build()
    base_url = serve()
    results = {}
    with sync_playwright() as playwright:
        for name in args.browsers:
            home = tempfile.mkdtemp(prefix="browser-home-")
            browser = launch(playwright, name, args.executable, home)
            for test in [run_jupyterlite, run_pyscript]:
                label = f"{name} {browser.version} {test.__name__.removeprefix('run_')}"
                print(f"== {label}", flush=True)
                try:
                    results[label] = run(browser, test, base_url, args.timeout)
                except Exception as e:
                    print(f"  {type(e).__name__}: {e}")
                    results[label] = False
            browser.close()
            shutil.rmtree(home, ignore_errors=True)

    print("== results")
    for label, ok in results.items():
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
