"""Run the phase 1 checks in headless browsers (Playwright) with the mock port.

Usage, from the repository root:

    uv run python prototype/browser/run.py                  # Chromium and Firefox
    uv run python prototype/browser/run.py chromium --no-build
    uv run python prototype/browser/run.py moz-firefox --executable /path/to/firefox

"moz-firefox" drives a release build of Firefox over WebDriver BiDi (Playwright's own "firefox"
is a patched build). Without --executable, it uses `firefox` on the PATH (the devcontainer's).

Builds the prototype's wheel and the JupyterLite site (prototype/site), serves the site on
localhost in this process, opens site/content/browser-checks.ipynb, runs its cells one at a time
and clicks the button of step 3. The page gets a fake navigator.serial whose requestPort()
resolves at once; the kernel worker uses the mock port (checks/mock_port.mjs). Prints the outputs
of the notebook and a summary per browser.

Exits with 1 if a check fails in Chromium. Firefox is only recorded: it is not required.
The real board, DTR/RTS and the browser's own port dialog still need a manual run.
"""

import argparse
import functools
import http.server
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

PROTOTYPE = Path(__file__).resolve().parents[1]
SITE = PROTOTYPE / "site"
NOTEBOOK = "browser-checks.ipynb"
DONE = "BROWSER CHECKS DONE"

# Stands in for navigator.serial in the page (main thread) only: the kernel worker keeps its own.
# There is one fake port, as the mock port is the only port in the kernel, so the index matches.
FAKE_SERIAL_JS = """
(() => {
  const port = { getInfo: () => ({ usbVendorId: 0x1a86, usbProductId: 0x55d3 }) };
  const serial = {
    requestPort: async () => port,
    getPorts: async () => [port],
  };
  Object.defineProperty(Navigator.prototype, "serial", { get: () => serial, configurable: true });
})();
"""

KERNEL_IDLE_JS = """
() => window.jupyterapp.shell.currentWidget?.sessionContext?.session?.kernel?.status === "idle"
"""

CODE_CELLS_JS = """
() => window.jupyterapp.shell.currentWidget.content.widgets.flatMap(
  (cell, index) => (cell.model.type === "code" ? [index] : [])
)
"""

# Not awaited: the runner clicks the button of step 3 while the cell runs.
RUN_CELL_JS = """
(index) => {
  const notebook = window.jupyterapp.shell.currentWidget.content;
  notebook.activeCellIndex = index;
  window.runnerCellDone = false;
  window.jupyterapp.commands
    .execute("notebook:run-cell")
    .finally(() => (window.runnerCellDone = true));
}
"""

OUTPUTS_JS = """
() => [...document.querySelectorAll(".jp-Notebook .jp-CodeCell")].map(
  (cell) => cell.querySelector(".jp-OutputArea")?.innerText ?? ""
)
"""


def build():
    subprocess.run(["uv", "build", "--wheel", "-o", "dist", "."], cwd=PROTOTYPE, check=True)
    subprocess.run([sys.executable, "-m", "jupyter", "lite", "build"], cwd=SITE, check=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".json": "application/json",
        ".whl": "application/octet-stream",
    }

    def log_message(self, format, *args):
        pass


def serve(directory=SITE / "_output"):
    handler = functools.partial(Handler, directory=directory)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://localhost:{server.server_address[1]}"


def proxy_settings():
    """Playwright's proxy option from HTTPS_PROXY (the page loads Pyodide and PyPI packages)."""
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


def log(*args):
    print(*args, flush=True)


def proxy_prefs():
    """The proxy as Firefox prefs: over WebDriver BiDi, the proxy option misses the workers."""
    proxy = proxy_settings()
    if not proxy:
        return {}
    server = urllib.parse.urlsplit(proxy["server"])
    return {
        "network.proxy.type": 1,
        "network.proxy.http": server.hostname,
        "network.proxy.http_port": server.port,
        "network.proxy.ssl": server.hostname,
        "network.proxy.ssl_port": server.port,
        "network.proxy.no_proxies_on": proxy["bypass"],
        "network.proxy.allow_hijacking_localhost": False,
    }


def launch(playwright, name, executable, env):
    if name.startswith("moz-firefox"):
        # The proxy option still answers the proxy's authentication.
        return playwright.firefox.launch(
            channel=name,
            executable_path=executable or shutil.which("firefox"),
            proxy=proxy_settings(),
            firefox_user_prefs=proxy_prefs(),
            env=env,
        )
    return getattr(playwright, name).launch(
        executable_path=executable, proxy=proxy_settings(), env=env
    )


def run_browser(playwright, name, base_url, timeout, run_all=False, executable=None):
    log(f"[{name}] launching")
    firefox = "firefox" in name
    # Firefox writes under $HOME, which may be read-only (e.g. in the Claude Code sandbox).
    home = tempfile.mkdtemp(prefix="run-browser-home-")
    env = {**os.environ, "HOME": home} if firefox else None
    browser = launch(playwright, name, executable, env)
    version = browser.version
    # Playwright's Firefox fails the service worker's fetches through an authenticating proxy
    # (Pyodide from the CDN). Without the service worker, the kernel reads files another way.
    blocked = firefox and proxy_settings() is not None
    context = browser.new_context(service_workers="block" if blocked else "allow")
    context.add_init_script(FAKE_SERIAL_JS)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(30_000)
    clicks = 0
    try:
        page.goto(f"{base_url}/notebooks/index.html?path={NOTEBOOK}")
        page.wait_for_function("window.jupyterapp !== undefined", timeout=60_000)
        page.wait_for_selector(".jp-Notebook .jp-CodeCell", timeout=60_000)
        page.wait_for_function(
            "window.jupyterapp.commands.isEnabled('notebook:run-all-cells')", timeout=60_000
        )
        # Cells run before the kernel is ready are dropped without an error.
        log(f"[{name}] waiting for the kernel")
        page.wait_for_function(KERNEL_IDLE_JS, timeout=180_000)
        deadline = time.monotonic() + timeout
        if run_all:
            # With Run All, the page's answer to the button of step 3 reaches the kernel worker
            # only after the cell ends in headless Chromium 159 (not in a desktop Chrome).
            log(f"[{name}] running all cells")
            page.evaluate("window.jupyterapp.commands.execute('notebook:run-all-cells')")
            cells = None
        else:
            cells = page.evaluate(CODE_CELLS_JS)
        last = None
        while time.monotonic() < deadline:
            if cells is not None and page.evaluate("window.runnerCellDone ?? true"):
                if not cells:
                    break
                # One cell at a time, as with Shift+Enter.
                log(f"[{name}] running cell {cells[0] + 1}")
                page.evaluate(RUN_CELL_JS, cells.pop(0))
            button = page.locator("button[data-id^='webserial-proto-']:enabled")
            if button.count():
                log(f"[{name}] clicking the button of step 3")
                button.first.click()
                clicks += 1
            outputs = page.evaluate(OUTPUTS_JS)
            lines = "\n".join(outputs).strip().splitlines()
            if lines and lines[-1] != last:
                last = lines[-1]
                log(f"[{name}] {last[:120]}")
            if any(DONE in text for text in outputs):
                break
            page.wait_for_timeout(500)
        else:
            log(f"[{name}] timed out after {timeout:.0f} s")
        outputs = page.evaluate(OUTPUTS_JS)
    finally:
        browser.close()
        shutil.rmtree(home, ignore_errors=True)
    return version, outputs, errors, clicks


def summarize(name, version, outputs, errors, clicks):
    text = "\n".join(outputs)
    print(f"\n===== {name} {version}: notebook outputs =====")
    for i, output in enumerate(outputs, 1):
        print(f"--- cell {i} ---")
        print(output.rstrip())
    if errors:
        print("--- page errors ---")
        print("\n".join(errors))
    steps = re.findall(r"^STEP (.+?): (PASS|FAIL|SKIP) ?(.*)$", text, re.MULTILINE)
    env = re.findall(r"^ENV (.*)$", text, re.MULTILINE)
    done = DONE in text
    print(f"\n===== {name} {version}: summary =====")
    for line in env:
        print(" ", line)
    for step, status, details in steps:
        print(f"  {status:4}  {step}: {details}")
    print(f"  button clicks: {clicks}; finished: {done}")
    return done and bool(steps) and all(status == "PASS" for _, status, _ in steps)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--no-build", action="store_true", help="use the built wheel and site")
    parser.add_argument(
        "--run-all", action="store_true", help="run all cells at once instead of one by one"
    )
    parser.add_argument("--timeout", type=float, default=300, help="seconds per browser")
    parser.add_argument("--executable", help="the browser's executable (one browser only)")
    args = parser.parse_args()
    if args.executable and len(args.browsers) != 1:
        parser.error("--executable needs exactly one browser")

    if not args.no_build:
        build()
    server, base_url = serve()
    results = {}
    with sync_playwright() as playwright:
        for name in args.browsers:
            try:
                result = run_browser(
                    playwright, name, base_url, args.timeout, args.run_all, args.executable
                )
                results[name] = summarize(name, *result)
            except Exception as e:  # e.g. a browser that is not installed
                print(f"\n===== {name}: could not run: {type(e).__name__}: {e}")
                results[name] = False
    server.shutdown()

    print("\n===== result =====")
    for name, ok in results.items():
        required = name == "chromium"
        print(f"  {name}: {'PASS' if ok else 'FAIL'}{'' if required else ' (recorded only)'}")
    sys.exit(0 if results.get("chromium", True) else 1)


if __name__ == "__main__":
    main()
